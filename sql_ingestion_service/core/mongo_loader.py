"""
MongoDB Loader and Data Synchronizer for FBP-02 (Fluid Bed Processor).
Synchronizes batches, alarms, 21 CFR Part 11 audit trails, and live status into MongoDB.
Maintains stateful watermarks in .state.json for incremental sync.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from pymongo import MongoClient, UpdateOne

logger = logging.getLogger("fbp.mongo_loader")

STATE_FILE = Path(__file__).resolve().parent.parent / ".state.json"

TENANT_ID = "TNT-0001"
PLANT_ID = "PLNT-0001"
BLOCK_ID = os.getenv("ADAVIS_BLOCK_ID", "PB2")
AREA_DRYING = "AREA-GRAN"
ROOM_FBP = "RM-FBD-01"


class MongoSqlLoader:
    """Loads transformed SQL Server records into ADAVIS MongoDB collections."""

    def __init__(
        self,
        mongo_uri: str = "mongodb://admin:Admin123!@localhost:37017/adavis_platform?authSource=admin",
        db_name: str = "adavis_platform",
        equipment_code: str = "FBP02",
        equipment_name: str = "FBP-02 Fluid Bed Processor",
        stage_order: int = 2,
        stage_name: str = "Drying",
        stage_id: str = "STAGE-2",
    ):
        self.client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[db_name]
        self.equipment_code = equipment_code
        self.equipment_name = equipment_name
        self.stage_order = stage_order
        self.stage_name = stage_name
        self.stage_id = stage_id

        # Collections
        self.batch_summary_col = self.db["iiot_batch_summary"]
        self.batch_ts_col = self.db[f"iiot_ts_batch_{self.equipment_code}"]
        self.alarm_ts_col = self.db[f"iiot_ts_alarm_{self.equipment_code}"]
        self.audit_ts_col = self.db[f"iiot_ts_audit_{self.equipment_code}"]
        self.recipe_col = self.db["iiot_batch_recipes"]
        self.live_status_col = self.db["iiot_equipment_live_status"]

        self._ensure_indexes()

    def _ensure_indexes(self):
        """Create necessary indexes for performance and deduplication."""
        try:
            self.batch_ts_col.create_index([("batch_history_id", 1)], unique=True, sparse=True)
            self.alarm_ts_col.create_index([("alarm_id", 1)], unique=True, sparse=True)
            self.audit_ts_col.create_index([("audit_event_id", 1)], unique=True, sparse=True)
            self.recipe_col.create_index([("xml_recipe_id", 1)], unique=True, sparse=True)
            self.live_status_col.create_index([("equipment_code", 1)], unique=True)
        except Exception as e:
            logger.warning(f"Index creation notice: {e}")

    def load_state(self) -> Dict[str, Any]:
        """Load persistent watermark state from disk."""
        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "last_batch_history_id": 0,
            "open_batch_history_ids": [],
            "last_audit_scada_id": 0,
            "last_audit_security_id": 0,
            "last_alarm_time": None,
            "last_recipe_id": 0,
            "last_sync_at": None,
            "total_batches_synced": 0,
            "total_audits_synced": 0,
            "total_alarms_synced": 0,
        }

    def save_state(self, state: Dict[str, Any]):
        """Persist watermark state to disk."""
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, default=str)
        except Exception as e:
            logger.error(f"Failed to persist state: {e}")

    def sync_batches(self, batch_rows: List[Dict[str, Any]]) -> int:
        """
        Upsert batches into iiot_batch_summary and equipment time-series collection.
        Returns count of processed records.
        """
        if not batch_rows:
            return 0

        ts_ops = []
        now = datetime.now(timezone.utc)

        # Process each batch into iiot_batch_summary and time-series
        for row in batch_rows:
            batch_no = str(row["BatchNumber"]).strip()
            history_id = row["BatchHistoryId"]
            start_time = row["StartTime"]
            end_time = row["EndTime"]
            is_closed = bool(row["DatasetClosed"])
            recipe_name = str(row["RecipeName"]).strip() if row["RecipeName"] else ""
            recipe_ver = str(row["RecipeVersion"]).strip() if row["RecipeVersion"] else "1.00"
            lot_no = str(row.get("SubBatchNumber") or "NA").strip()
            product_code = recipe_name[:60] if recipe_name else batch_no

            status = "COMPLETED" if is_closed else ("IN_PROGRESS" if start_time else "NOT_STARTED")

            duration_minutes = None
            if start_time and end_time:
                duration_minutes = round((end_time - start_time).total_seconds() / 60.0, 2)

            stage_fbp_data = {
                "stageId": self.stage_id,
                "stageName": self.stage_name,
                "equipmentType": "FBD",
                "equipmentCode": self.equipment_code,
                "equipmentId": self.equipment_code,
                "assetId": self.equipment_code,
                "sequenceOrder": self.stage_order,
                "executionStatus": status,
                "stageStartAt": start_time,
                "stageEndAt": end_time,
                "durationMinutes": duration_minutes,
                "recipeName": recipe_name,
                "recipeVersion": recipe_ver,
                "operatorName": "",
                "supervisorName": "",
                "recordCount": 1,
                "approval": {
                    "status": "PENDING",
                    "approvedBy": "",
                    "approvedAt": None,
                    "comments": "",
                },
            }

            # Update or Insert in iiot_batch_summary
            summary_filter = {"batchNo": batch_no, "lotNo": lot_no, "productCode": product_code}
            existing = self.batch_summary_col.find_one(summary_filter)

            if existing:
                stages = list(existing.get("stages") or [])
                idx = next((i for i, s in enumerate(stages) if s.get("stageId") == self.stage_id), None)
                if idx is not None:
                    stages[idx] = stage_fbp_data
                else:
                    stages.append(stage_fbp_data)

                update_fields: Dict[str, Any] = {
                    "stages": stages,
                    "updatedAt": now,
                    "source": "MEGAVIEW_SQL",
                }
                if existing.get("equipmentCode") == "FBP-02" or len(stages) == 1:
                    update_fields["batchStatus"] = status
                    update_fields["overallStatus"] = status
                    if end_time is not None:
                        update_fields["batchEndAt"] = end_time

                self.batch_summary_col.update_one(
                    summary_filter,
                    {"$set": update_fields},
                )
            else:
                # Also check if batch exists by batchNo alone
                existing_batch = self.batch_summary_col.find_one({"batchNo": batch_no})
                if existing_batch:
                    stages = list(existing_batch.get("stages") or [])
                    idx = next((i for i, s in enumerate(stages) if s.get("stageId") == self.stage_id), None)
                    if idx is not None:
                        stages[idx] = stage_fbp_data
                    else:
                        stages.append(stage_fbp_data)

                    update_fields_existing: Dict[str, Any] = {
                        "stages": stages,
                        "updatedAt": now,
                        "source": "MEGAVIEW_SQL",
                    }
                    if existing_batch.get("equipmentCode") == "FBP-02" or len(stages) == 1:
                        update_fields_existing["batchStatus"] = status
                        update_fields_existing["overallStatus"] = status
                        if end_time is not None:
                            update_fields_existing["batchEndAt"] = end_time

                    self.batch_summary_col.update_one(
                        {"_id": existing_batch["_id"]},
                        {"$set": update_fields_existing},
                    )
                else:
                    new_summary = {
                        "tenantId": TENANT_ID,
                        "plantId": PLANT_ID,
                        "blockId": BLOCK_ID,
                        "areaId": AREA_DRYING,
                        "roomId": ROOM_FBP,
                        "batchNo": batch_no,
                        "lotNo": lot_no,
                        "derivedLots": [lot_no],
                        "productCode": product_code,
                        "productName": recipe_name or batch_no,
                        "recipeName": recipe_name,
                        "recipeCode": f"RCP-{batch_no}-FBD",
                        "equipmentId": "FBP-02",
                        "equipmentCode": "FBP-02",
                        "equipmentType": "FBP" if "FBP" in self.equipment_code.upper() else "FBD",
                        "batchStatus": status,
                        "overallStatus": status,
                        "batchStartAt": start_time,
                        "batchEndAt": end_time,
                        "stages": [stage_fbp_data],
                        "source": "MEGAVIEW_SQL",
                        "createdAt": now,
                        "updatedAt": now,
                    }
                    try:
                        self.batch_summary_col.insert_one(new_summary)
                    except Exception as e:
                        # Fallback upsert
                        self.batch_summary_col.update_one(
                            {"batchNo": batch_no},
                            {"$set": new_summary},
                            upsert=True
                        )

            # Detailed record for iiot_ts_batch_FBP02
            ts_doc = {
                "batch_history_id": history_id,
                "batch_id": str(row["BatchId"]),
                "batchNo": batch_no,
                "sub_batch_number": lot_no,
                "recipe_name": recipe_name,
                "recipe_version": recipe_ver,
                "start_time": start_time,
                "end_time": end_time,
                "is_closed": is_closed,
                "status": status,
                "equipment_code": self.equipment_code,
                "updated_at": now,
            }

            ts_ops.append(
                UpdateOne(
                    {"batch_history_id": history_id},
                    {"$set": ts_doc, "$setOnInsert": {"created_at": now}},
                    upsert=True,
                )
            )

        if ts_ops:
            self.batch_ts_col.bulk_write(ts_ops, ordered=False)

        return len(batch_rows)

    def sync_alarms(self, alarm_rows: List[Dict[str, Any]]) -> int:
        """
        Upsert alarms into iiot_ts_alarm_FBP02.
        """
        if not alarm_rows:
            return 0

        now = datetime.now(timezone.utc)
        alarm_ops = []

        for row in alarm_rows:
            alarm_id = str(row["AlarmId"])
            alarm_doc = {
                "alarm_id": alarm_id,
                "alarm_no": row["AlarmNo"],
                "alarm_sub_no": row["AlarmSubNo"],
                "description": row.get("Description"),
                "alarm_text": str(row["AlarmText"]).strip() if row.get("AlarmText") else None,
                "status_id": row.get("AlarmStatusId"),
                "timestamp": row.get("AlarmTime"),
                "equipment_code": self.equipment_code,
                "updated_at": now,
            }

            alarm_ops.append(
                UpdateOne(
                    {"alarm_id": alarm_id},
                    {"$set": alarm_doc, "$setOnInsert": {"created_at": now}},
                    upsert=True,
                )
            )

        if alarm_ops:
            self.alarm_ts_col.bulk_write(alarm_ops, ordered=False)

        return len(alarm_rows)

    def sync_audit_events(self, audit_rows: List[Dict[str, Any]]) -> int:
        """
        Upsert 21 CFR Part 11 audit events into iiot_ts_audit_FBP02.
        """
        if not audit_rows:
            return 0

        now = datetime.now(timezone.utc)
        audit_ops = []

        for row in audit_rows:
            event_id = f"AUD-SYS-{row['Id']}"
            audit_doc = {
                "audit_event_id": event_id,
                "source_id": row["Id"],
                "audit_code": row.get("AuditCode"),
                "timestamp": row.get("Timestamp"),
                "operator_login": str(row.get("OperatorLogin") or "").strip() or None,
                "operator_name": str(row.get("OperatorName") or "").strip() or None,
                "computer_node": row.get("ComputerNode"),
                "description": row.get("Description"),
                "old_text": row.get("OldText"),
                "new_text": row.get("NewText"),
                "reason": row.get("Reason"),
                "comment": row.get("Comment"),
                "equipment_code": self.equipment_code,
                "audit_type": "SCADA_SYSTEM",
                "updated_at": now,
            }

            audit_ops.append(
                UpdateOne(
                    {"audit_event_id": event_id},
                    {"$set": audit_doc, "$setOnInsert": {"created_at": now}},
                    upsert=True,
                )
            )

        if audit_ops:
            self.audit_ts_col.bulk_write(audit_ops, ordered=False)

        return len(audit_rows)

    def sync_recipes(self, recipe_rows: List[Dict[str, Any]]) -> int:
        """
        Upsert recipes into iiot_batch_recipes.
        """
        if not recipe_rows:
            return 0

        now = datetime.now(timezone.utc)
        recipe_ops = []

        for row in recipe_rows:
            recipe_id = row["XmlRecipeId"]
            recipe_doc = {
                "tenantId": TENANT_ID,
                "plantId": PLANT_ID,
                "blockId": BLOCK_ID,
                "batchNo": f"RCP-{recipe_id}",
                "lotNo": "NA",
                "equipmentCode": self.equipment_code,
                "equipmentId": self.equipment_code,
                "equipment_id": self.equipment_code,
                "xml_recipe_id": recipe_id,
                "recipe_group": row.get("RecipeGroup"),
                "recipe_type": row.get("RecipeType"),
                "process_type": row.get("ProcessType"),
                "recipe_name": str(row.get("RecipeName") or "").strip(),
                "recipe_version": row.get("RecipeVersion"),
                "recipe_header": row.get("RecipeHeader"),
                "recipe_steps": row.get("RecipeSteps"),
                "recipe_schema": row.get("RecipeSchema"),
                "updated_at": now,
            }

            recipe_ops.append(
                UpdateOne(
                    {"batchNo": f"RCP-{recipe_id}", "lotNo": "NA", "equipmentCode": self.equipment_code},
                    {"$set": recipe_doc, "$setOnInsert": {"createdAt": now}},
                    upsert=True,
                )
            )

        if recipe_ops:
            self.recipe_col.bulk_write(recipe_ops, ordered=False)

        return len(recipe_rows)

    def update_live_status(
        self,
        latest_batch: Optional[Dict[str, Any]] = None,
        is_online: bool = True,
    ):
        """Update real-time equipment card in iiot_equipment_live_status."""
        now = datetime.now(timezone.utc)
        status_text = "OFFLINE"
        current_batch_no = None

        if is_online:
            if latest_batch and not latest_batch.get("DatasetClosed"):
                status_text = "RUNNING"
                current_batch_no = latest_batch.get("BatchNumber")
            else:
                status_text = "IDLE"

        current_state = "Running" if status_text == "RUNNING" else ("Idle" if is_online else "Offline")
        live_doc = {
            "equipmentId": "FBP-02",
            "equipmentCode": "FBP-02",
            "equipment_id": "FBP-02",
            "equipment_code": "FBP-02",
            "equipmentName": "Fluid Bed Processor (FBP-02)",
            "equipmentType": "FBD",
            "equipment_type": "FBD",
            "tenantId": TENANT_ID,
            "plantId": PLANT_ID,
            "blockId": BLOCK_ID,
            "areaId": AREA_DRYING,
            "roomId": ROOM_FBP,
            "roomNo": ROOM_FBP,
            "currentState": current_state,
            "stateReason": f"Batch in progress: {current_batch_no}" if current_batch_no else f"Equipment {current_state}",
            "current_batch": current_batch_no,
            "lastBatchNo": current_batch_no,
            "lastLotNo": "NA",
            "lastEventAt": now.isoformat(),
            "heartbeatAt": now.isoformat(),
            "is_online": is_online,
            "status": status_text,
            "stage_id": self.stage_id,
            "stage_name": self.stage_name,
            "updated_at": now,
        }

        self.live_status_col.delete_many({"equipment_code": "FBP02"})
        self.live_status_col.update_one(
            {"equipmentId": "FBP-02"},
            {"$set": live_doc, "$setOnInsert": {"createdAt": now}},
            upsert=True,
        )
