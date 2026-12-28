"""
MongoDB Loader and Data Synchronizer for FBP-02 (Fluid Bed Processor).
Synchronizes batches, alarms, 21 CFR Part 11 audit trails, and live status into MongoDB.
Maintains stateful watermarks in .state.json for incremental sync.
"""

from __future__ import annotations

import json
import logging
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pymongo import MongoClient, UpdateOne

logger = logging.getLogger("fbp.mongo_loader")

STATE_FILE = Path(__file__).resolve().parent.parent / ".state.json"

TENANT_ID = "TNT-0001"
PLANT_ID = "PLNT-0001"
BLOCK_ID = os.getenv("ADAVIS_BLOCK_ID", "PB2")
AREA_DRYING = "AREA-GRAN"
ROOM_FBP = "RM-FBD-01"


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Attach UTC tzinfo to naive SQL datetime."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _strip_xml_ns(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def parse_recipe_operations(recipe_steps_xml: Optional[str]) -> List[Dict[str, Any]]:
    """Parse Megaview prXmlRecipes.RecipeSteps XML into iiot_batch_summary.recipeOperations."""
    if not recipe_steps_xml or not isinstance(recipe_steps_xml, str):
        return []
    try:
        root = ET.fromstring(recipe_steps_xml)
    except ET.ParseError:
        return []

    steps_by_num: Dict[str, Dict[str, Any]] = {}
    for elem in root:
        if _strip_xml_ns(elem.tag) != "PARAMETER":
            continue
        fields = {_strip_xml_ns(c.tag): (c.text or "").strip() for c in elem}
        step_num = fields.get("StepNum", "0")
        step_name = fields.get("StepName", "")
        param_name = fields.get("ParameterName", "")
        if not step_name or step_name == "---" or not param_name:
            continue
        if step_num not in steps_by_num:
            steps_by_num[step_num] = {"stepName": step_name, "params": []}
        steps_by_num[step_num]["params"].append({
            "name": param_name,
            "unit": fields.get("Unit", ""),
            "setpoint": fields.get("Setpoint", ""),
            "safety": fields.get("Safety", ""),
            "loAlarm": fields.get("LowAlarmSP", ""),
            "hiAlarm": fields.get("HighAlarmSP", ""),
            "settlingTime": fields.get("AlarmSettlingTime", ""),
        })

    return [steps_by_num[k] for k in sorted(steps_by_num, key=lambda x: int(x) if x.isdigit() else 999)]


def parse_recipe_header_metadata(recipe_header_xml: Optional[str]) -> Dict[str, str]:
    """Extract recipeCreated, recipeChanged, and recipeAuthorized from Megaview prXmlRecipes.RecipeHeader XML."""
    if not recipe_header_xml or not isinstance(recipe_header_xml, str):
        return {}
    stripped = recipe_header_xml.strip()
    if not stripped:
        return {}
    try:
        root = ET.fromstring(f"<Root>{stripped}</Root>")
    except ET.ParseError:
        try:
            root = ET.fromstring(stripped)
        except ET.ParseError:
            return {}

    fields: Dict[str, str] = {}
    for elem in root.iter():
        tag = _strip_xml_ns(elem.tag)
        text = (elem.text or "").strip()
        if text and text != "/" and tag.lower() not in fields:
            fields[tag.lower()] = text

    def pick(*keys: str) -> str:
        for k in keys:
            val = fields.get(k.lower(), "").strip()
            if val and val != "/":
                return val
        return ""

    out: Dict[str, str] = {}
    direct_created = pick("RecipeCreated")
    direct_changed = pick("RecipeChanged")
    direct_auth = pick("RecipeAuthorised", "RecipeAuthorized")

    if direct_created:
        out["recipeCreated"] = direct_created
    else:
        c_user = pick("CreateUser", "CreatedBy", "Creator", "CreateUserName")
        c_date = pick("CreateDate", "CreatedDate", "CreationDate", "LoCreateTime")
        if c_user and c_date:
            out["recipeCreated"] = f"{c_date} by {c_user}"
        elif c_user or c_date:
            out["recipeCreated"] = c_user or c_date

    if direct_changed:
        out["recipeChanged"] = direct_changed

    if direct_auth:
        out["recipeAuthorized"] = direct_auth
    else:
        a_user = pick("AuthUser", "AuthorizedBy", "Authorizer", "ReleaseUser", "ReleasedBy", "ApproveUser")
        a_date = pick("AuthDate", "AuthorizedDate", "AuthorizationDate", "ReleaseDate", "ReleasedDate", "LoAuthTime")
        if a_user and a_date:
            out["recipeAuthorized"] = f"{a_date} by {a_user}"
        elif a_user or a_date:
            out["recipeAuthorized"] = a_user or a_date
    return out


def _resolve_batch_no(
    ts_utc: Optional[datetime],
    batch_windows: Optional[List[Tuple[datetime, Optional[datetime], str]]],
) -> str:
    """Find the active batchNo whose [start, end] UTC window contains ts_utc."""
    if not ts_utc or not batch_windows:
        return "SYSTEM"
    for start_utc, end_utc, batch_no in batch_windows:
        if start_utc <= ts_utc and (end_utc is None or ts_utc <= end_utc):
            return batch_no
    return "SYSTEM"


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

        # Collections: prefer sanitized underscore name (e.g. FBP_01) unless it is a MongoDB view
        col_suffix = self.equipment_code.strip().replace("-", "_").upper()
        batch_col_name = f"iiot_ts_batch_{col_suffix}"
        view_names = {c["name"] for c in self.db.list_collections(filter={"type": "view"})}
        if batch_col_name in view_names:
            col_suffix = self.equipment_code
        self.batch_summary_col = self.db["iiot_batch_summary"]
        self.batch_ts_col = self.db[f"iiot_ts_batch_{col_suffix}"]
        self.alarm_ts_col = self.db[f"iiot_ts_alarm_{col_suffix}"]
        self.audit_ts_col = self.db[f"iiot_ts_audit_{col_suffix}"]
        self.recipe_col = self.db["iiot_batch_recipes"]
        self.live_status_col = self.db["iiot_equipment_live_status"]

        self._ensure_indexes()

    def _ensure_indexes(self):
        """Create necessary indexes for performance and deduplication."""
        try:
            self.batch_ts_col.create_index([("batch_history_id", 1)], unique=True, sparse=True)
            self.batch_ts_col.create_index([("source.sampleId", 1)], unique=True, sparse=True)
            self.batch_ts_col.create_index([("meta.batchNo", 1), ("observedAt", 1)])
            self.alarm_ts_col.create_index([("alarm_id", 1)], unique=True, sparse=True)
            self.audit_ts_col.create_index([("audit_event_id", 1)], unique=True, sparse=True)
            self.audit_ts_col.create_index([("meta.batchNo", 1), ("event_time", -1)])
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

    def sync_batches(
        self,
        batch_rows: List[Dict[str, Any]],
        recipe_ops_map: Optional[Dict[Tuple[str, str], List[Dict[str, Any]]]] = None,
        recipe_meta_map: Optional[Dict[Tuple[str, str], Dict[str, str]]] = None,
    ) -> int:
        """
        Upsert batches into iiot_batch_summary and equipment time-series collection.
        Returns count of processed records.
        """
        if not batch_rows:
            return 0

        now = datetime.now(timezone.utc)

        # Process each batch into iiot_batch_summary
        for row in batch_rows:
            batch_no = str(row["BatchNumber"]).strip()
            start_time = _to_utc(row.get("UcStartTime")) or _to_utc(row["StartTime"])
            end_time = _to_utc(row.get("UcEndTime")) or _to_utc(row["EndTime"])
            is_closed = bool(row["DatasetClosed"])
            recipe_name = str(row["RecipeName"]).strip() if row["RecipeName"] else ""
            recipe_ver = str(row["RecipeVersion"]).strip() if row["RecipeVersion"] else "1.00"
            lot_no = str(row.get("SubBatchNumber") or "NA").strip()
            product_code = recipe_name[:60] if recipe_name else batch_no

            recipe_ops: List[Dict[str, Any]] = []
            if recipe_ops_map:
                recipe_ops = (
                    recipe_ops_map.get((recipe_name, recipe_ver))
                    or recipe_ops_map.get((recipe_name, ""))
                    or []
                )
            recipe_meta: Dict[str, str] = {}
            if recipe_meta_map:
                recipe_meta = (
                    recipe_meta_map.get((recipe_name, recipe_ver))
                    or recipe_meta_map.get((recipe_name, ""))
                    or {}
                )

            status = "COMPLETED" if is_closed else ("IN_PROGRESS" if start_time else "NOT_STARTED")

            duration_minutes = None
            if start_time and end_time:
                duration_minutes = round((end_time - start_time).total_seconds() / 60.0, 2)

            stage_fbp_data = {
                "stageId": self.stage_id,
                "stageName": self.stage_name,
                "equipmentType": "FBP" if "FBP" in self.equipment_code.upper() else "FBD",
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
                if recipe_ops and not existing.get("recipeOperations"):
                    update_fields["recipeOperations"] = recipe_ops
                if recipe_meta.get("recipeCreated") and not existing.get("recipeCreated"):
                    update_fields["recipeCreated"] = recipe_meta["recipeCreated"]
                if recipe_meta.get("recipeAuthorized") and not existing.get("recipeAuthorized"):
                    update_fields["recipeAuthorized"] = recipe_meta["recipeAuthorized"]
                if existing.get("equipmentCode") == self.equipment_code or len(stages) == 1:
                    update_fields["batchStatus"] = status
                    update_fields["overallStatus"] = status
                    if start_time is not None:
                        update_fields["batchStartAt"] = start_time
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
                    if recipe_ops and not existing_batch.get("recipeOperations"):
                        update_fields_existing["recipeOperations"] = recipe_ops
                    if existing_batch.get("equipmentCode") == self.equipment_code or len(stages) == 1:
                        update_fields_existing["batchStatus"] = status
                        update_fields_existing["overallStatus"] = status
                        if start_time is not None:
                            update_fields_existing["batchStartAt"] = start_time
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
                        "equipmentId": self.equipment_code,
                        "equipmentCode": self.equipment_code,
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
                    if recipe_ops:
                        new_summary["recipeOperations"] = recipe_ops
                    if recipe_meta.get("recipeCreated"):
                        new_summary["recipeCreated"] = recipe_meta["recipeCreated"]
                    if recipe_meta.get("recipeAuthorized"):
                        new_summary["recipeAuthorized"] = recipe_meta["recipeAuthorized"]
                    try:
                        self.batch_summary_col.insert_one(new_summary)
                    except Exception:
                        self.batch_summary_col.update_one(
                            {"batchNo": batch_no},
                            {"$set": new_summary},
                            upsert=True,
                        )

        return len(batch_rows)

    def sync_telemetry(
        self,
        batch_meta_map: Dict[int, Dict[str, Any]],
        sample_rows: List[Dict[str, Any]],
        tag_map: Dict[int, str],
    ) -> int:
        """
        Pivot and upsert process telemetry samples into iiot_ts_batch_FBP_02
        matching IiotOperationsService.queryCppData schema.
        """
        if not sample_rows:
            return 0

        now = datetime.now(timezone.utc)
        grouped: Dict[Tuple[int, int], Dict[str, Any]] = {}

        for r in sample_rows:
            bh_id = int(r["BatchHistoryId"])
            sample_id = int(r["HistoricalDataSampleId"])
            key = (bh_id, sample_id)
            if key not in grouped:
                step_name = str(r.get("StepName") or "").strip() or "Process"
                step_num = r.get("StepNumber")
                step_counter = r.get("StepCounter")
                grouped[key] = {
                    "uc_ts": _to_utc(r["UcTimeStamp"]),
                    "lo_ts": r["LoTimeStamp"],
                    "step_name": step_name,
                    "step_num": int(step_num) if step_num is not None else 0,
                    "step_counter": int(step_counter) if step_counter is not None else 0,
                    "metrics": {},
                }
            tag_name = tag_map.get(int(r["HistoricalDataId"]))
            if tag_name and r.get("DataValue") is not None:
                try:
                    grouped[key]["metrics"][tag_name] = float(r["DataValue"])
                except (TypeError, ValueError):
                    pass

        ops = []
        for (bh_id, sample_id), info in grouped.items():
            meta_info = batch_meta_map.get(bh_id)
            if not meta_info or not info["uc_ts"]:
                continue
            batch_no = meta_info["batchNo"]
            lot_no = meta_info["lotNo"]
            status = meta_info["status"]
            lo_str = info["lo_ts"].strftime("%Y-%m-%d %H:%M:%S.000") if info["lo_ts"] else ""

            doc = {
                "tenantId": TENANT_ID,
                "plantId": PLANT_ID,
                "blockId": BLOCK_ID,
                "observedAt": info["uc_ts"],
                "observed_at": lo_str,
                "event_time": info["uc_ts"],
                "batchNo": batch_no,
                "lotNo": lot_no,
                "stepName": info["step_name"],
                "stepNumber": info["step_num"],
                "stepCounter": info["step_counter"],
                "equipmentId": self.equipment_code,
                "equipmentCode": self.equipment_code,
                "equipment_code": self.equipment_code,
                "meta": {
                    "tenantId": TENANT_ID,
                    "plantId": PLANT_ID,
                    "blockId": BLOCK_ID,
                    "equipmentId": self.equipment_code,
                    "equipmentCode": self.equipment_code,
                    "equipment_code": self.equipment_code,
                    "equipmentType": "FBP",
                    "batchNo": batch_no,
                    "lotNo": lot_no,
                    "status": status,
                },
                "metrics": info["metrics"],
                "source": {
                    "assetCode": self.equipment_code,
                    "blockId": BLOCK_ID,
                    "plantId": PLANT_ID,
                    "tenantId": TENANT_ID,
                    "sampleId": sample_id,
                    "batchHistoryId": bh_id,
                },
                "ingestedAt": now,
            }
            ops.append(
                UpdateOne(
                    {"source.sampleId": sample_id},
                    {"$set": doc},
                    upsert=True,
                )
            )

        if ops:
            for i in range(0, len(ops), 2000):
                self.batch_ts_col.bulk_write(ops[i:i + 2000], ordered=False)

        return len(ops)

    def sync_alarms(
        self,
        alarm_rows: List[Dict[str, Any]],
        batch_windows: Optional[List[Tuple[datetime, Optional[datetime], str]]] = None,
    ) -> int:
        """
        Upsert alarms into iiot_ts_alarm_FBP_02 with IiotOperationsService-compatible fields.
        """
        if not alarm_rows:
            return 0

        now = datetime.now(timezone.utc)
        alarm_ops = []

        for row in alarm_rows:
            alarm_id = str(row["AlarmId"])
            uc_time = _to_utc(row.get("UcAlarmTime")) or _to_utc(row.get("AlarmTime"))
            lo_time = row.get("AlarmTime")
            lo_str = lo_time.strftime("%Y-%m-%d %H:%M:%S.000") if lo_time else ""
            uc_str = uc_time.strftime("%Y-%m-%d %H:%M:%S.000") if uc_time else ""
            batch_no = _resolve_batch_no(uc_time, batch_windows)
            alarm_text = str(row["AlarmText"]).strip() if row.get("AlarmText") else ""
            alarm_no = row.get("AlarmNo")

            alarm_doc = {
                "tenantId": TENANT_ID,
                "plantId": PLANT_ID,
                "blockId": BLOCK_ID,
                "alarm_id": alarm_id,
                "alarm_no": alarm_no,
                "alarm_sub_no": row.get("AlarmSubNo"),
                "alarmCode": f"ALM-{alarm_no}" if alarm_no is not None else "ALM",
                "alarmName": alarm_text,
                "alarmGroup": row.get("Description") or "",
                "description": alarm_text or row.get("Description") or "",
                "alarm_text": alarm_text or None,
                "status_id": row.get("AlarmStatusId"),
                "severity": "WARNING",
                "status": "RESOLVED" if row.get("AlarmStatusId") == 0 else "ACTIVE",
                "eventCategory": "ALARM",
                "batchNo": batch_no,
                "batch_no": batch_no,
                "equipmentId": self.equipment_code,
                "equipmentCode": self.equipment_code,
                "equipment_code": self.equipment_code,
                "meta": {
                    "tenantId": TENANT_ID,
                    "plantId": PLANT_ID,
                    "blockId": BLOCK_ID,
                    "equipmentId": self.equipment_code,
                    "equipmentCode": self.equipment_code,
                    "batchNo": batch_no,
                },
                "event_time": uc_time,
                "eventAt": uc_str,
                "occurredTime": lo_str,
                "timestamp": lo_str or uc_time,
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

    def sync_audit_events(
        self,
        audit_rows: List[Dict[str, Any]],
        batch_windows: Optional[List[Tuple[datetime, Optional[datetime], str]]] = None,
    ) -> int:
        """
        Upsert 21 CFR Part 11 audit events into iiot_ts_audit_FBP_02 with IiotOperationsService-compatible fields.
        """
        if not audit_rows:
            return 0

        now = datetime.now(timezone.utc)
        audit_ops = []

        for row in audit_rows:
            event_id = f"AUD-SYS-{row['Id']}"
            uc_time = _to_utc(row.get("UcTimestamp")) or _to_utc(row.get("Timestamp"))
            lo_time = row.get("Timestamp")
            lo_str = lo_time.strftime("%Y-%m-%d %H:%M:%S.000") if lo_time else ""
            uc_str = uc_time.strftime("%Y-%m-%d %H:%M:%S.000") if uc_time else ""
            batch_no = _resolve_batch_no(uc_time, batch_windows)

            op_login = str(row.get("OperatorLogin") or "").strip() or None
            op_name = str(row.get("OperatorName") or "").strip() or None
            desc = str(row.get("Description") or "").strip()
            old_val = str(row.get("OldText") or "").strip()
            new_val = str(row.get("NewText") or "").strip()
            action_str = f"{desc}: {old_val} -> {new_val}" if (old_val or new_val) else desc

            audit_doc = {
                "tenantId": TENANT_ID,
                "plantId": PLANT_ID,
                "blockId": BLOCK_ID,
                "audit_event_id": event_id,
                "event_id": event_id,
                "source_id": row["Id"],
                "audit_code": row.get("AuditCode"),
                "eventCategory": "EVENT",
                "category": "PARAMETER_CHANGE" if (old_val or new_val) else "AUDIT",
                "event_time": uc_time,
                "eventAt": uc_str,
                "occurredTime": lo_str,
                "timestamp": lo_str or uc_time,
                "batchNo": batch_no,
                "batch_no": batch_no,
                "equipmentId": self.equipment_code,
                "equipmentCode": self.equipment_code,
                "equipment_code": self.equipment_code,
                "meta": {
                    "tenantId": TENANT_ID,
                    "plantId": PLANT_ID,
                    "blockId": BLOCK_ID,
                    "equipmentId": self.equipment_code,
                    "equipmentCode": self.equipment_code,
                    "batchNo": batch_no,
                },
                "user": op_login or "",
                "userName": op_name or op_login or "",
                "operator_login": op_login,
                "operator_name": op_name,
                "computer_node": row.get("ComputerNode"),
                "action": action_str,
                "parameter": desc,
                "description": desc,
                "oldValue": old_val,
                "newValue": new_val,
                "old_text": row.get("OldText"),
                "new_text": row.get("NewText"),
                "reason": row.get("Reason") or "",
                "comment": row.get("Comment") or "",
                "regulatoryStatement": "21 CFR Part 11 Electronic Audit Record",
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
            for i in range(0, len(audit_ops), 2000):
                self.audit_ts_col.bulk_write(audit_ops[i:i + 2000], ordered=False)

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
            header_meta = parse_recipe_header_metadata(row.get("RecipeHeader"))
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
            if header_meta.get("recipeCreated"):
                recipe_doc["recipeCreated"] = header_meta["recipeCreated"]
            if header_meta.get("recipeAuthorized"):
                recipe_doc["recipeAuthorized"] = header_meta["recipeAuthorized"]

            recipe_ops.append(
                UpdateOne(
                    {"xml_recipe_id": recipe_id},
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
            "equipmentId": self.equipment_code,
            "equipmentCode": self.equipment_code,
            "equipment_id": self.equipment_code,
            "equipment_code": self.equipment_code,
            "equipmentName": self.equipment_name,
            "equipmentType": "FBP" if "FBP" in self.equipment_code.upper() else "FBD",
            "equipment_type": "FBP" if "FBP" in self.equipment_code.upper() else "FBD",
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

        self.live_status_col.update_one(
            {"equipmentId": self.equipment_code},
            {"$set": live_doc, "$setOnInsert": {"createdAt": now}},
            upsert=True,
        )
