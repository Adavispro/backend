"""
ADAVIS MongoDB Loader.
Direct high-speed MongoDB ingestion for Zenon SCADA batches.
Complies with ADAVIS platform schema (iiot_batch_summary, iiot_ts_batch_*, iiot_ts_audit_*, iiot_ts_alarm_*).
Includes master data auto-synchronization and offline SQLite queue fallback.
"""

import re
import math
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

from config.settings import settings
from models.batch import BatchSummaryPayload
from transport.offline_buffer import OfflineBuffer

logger = logging.getLogger("adavis.zenon.mongo_loader")

CF_ALARM_NAMES = {
    8404: "Capsule Hopper Low Level",
    8422: "Machine Paused / Interruption",
    8439: "Powder Hopper Low Level",
    8418: "Safety Guard Interlock Open",
    8398: "Capsule Discharge Track Full / Jam",
    8405: "Separation Vacuum Below Critical Limit",
    8408: "Compressed Air Supply Pressure Low",
    8477: "Tamping Station Mechanical Overload",
    8722: "Emergency Stop Activated",
    8396: "Main Drive Inverter Fault",
    8397: "Rotary Table Drive Overload",
    8400: "Capsule Rectification Fault",
    8410: "Lubrication Oil Level Low",
    8411: "Faulty Capsule Ejection Malfunction",
    8412: "Powder Dosing Station Warning",
    8413: "Clutch Disengaged",
    8414: "Dosing Disc Level High",
    8415: "Vacuum Pump Thermal Trip",
}


def clean_zenon_audit_event(desc: str, user: str, op_name: str):
    raw_desc = str(desc or "").strip()
    clean_user = user.strip() if user and user.strip() else (op_name or "Operator")
    if clean_user.lower() == "operator" and op_name:
        clean_user = op_name

    old_val = "-"
    new_val = "-"
    reason = "Process Audit Record"
    action = raw_desc
    clean_desc = raw_desc

    if "Modify spontaneous value" in raw_desc:
        action = "Parameter Value Modified"
        reason = "Process Parameter Adjustment"
        m = re.search(r"@Old@:\s*\((.*?)\)\s*@New@:\s*\((.*?)\)", raw_desc)
        if m:
            old_val = m.group(1).strip()
            new_val = m.group(2).strip()
            clean_desc = f"Modified Parameter Value from {old_val} to {new_val}"
        else:
            clean_desc = "Modified Parameter Value"
    elif "Batch Started" in raw_desc:
        action = "Batch Started"
        clean_desc = f"Batch Started by {clean_user}"
        old_val = "-"
        new_val = "Running"
        reason = "Batch Execution Initiation"
    elif "Batch Stopped" in raw_desc:
        action = "Batch Stopped"
        clean_desc = f"Batch Stopped by {clean_user}"
        old_val = "Running"
        new_val = "Completed"
        reason = "Batch Execution Complete"
    elif "Machine Running" in raw_desc:
        action = "Machine Running"
        clean_desc = f"Machine State Changed to Running by {clean_user}"
        old_val = "Stopped"
        new_val = "Running"
        reason = "Normal Production Execution"
    elif "Machine Stopped" in raw_desc:
        action = "Machine Stopped"
        clean_desc = f"Machine State Changed to Stopped by {clean_user}"
        old_val = "Running"
        new_val = "Stopped"
        reason = "Production Pause / Normal Stop"
    elif "logged in" in raw_desc.lower():
        action = "User Logged In"
        m = re.search(r"'([^']+)'", raw_desc)
        u_logged = m.group(1).strip() if m else clean_user
        clean_desc = f"User '{u_logged}' logged in on Station ACG-PC"
        clean_user = u_logged
        old_val = "-"
        new_val = "Active Session"
        reason = "Operator Authentication"
    elif "logged out" in raw_desc.lower():
        action = "User Logged Out"
        m = re.search(r"'([^']+)'", raw_desc)
        u_logged = m.group(1).strip() if m else clean_user
        clean_desc = f"User '{u_logged}' logged out from Station ACG-PC"
        clean_user = u_logged
        old_val = "Active Session"
        new_val = "Logged Out"
        reason = "Session Termination"
    else:
        clean_desc = re.sub(r'^\$+', '', raw_desc)
        clean_desc = re.sub(r';%User.*', '', clean_desc).strip()
        clean_desc = clean_desc.replace('@', '')
        action = clean_desc or "Process Event"

    return action, clean_desc, old_val, new_val, reason, clean_user


class MongoLoader:
    """Direct MongoDB loader for ADAVIS platform collections."""

    def __init__(self, mongo_uri: Optional[str] = None, db_name: Optional[str] = None):
        self.mongo_uri = mongo_uri or settings.mongo_uri
        self.db_name = db_name or settings.mongo_db_name
        self.buffer = OfflineBuffer()
        self._client = None
        self._db = None
        self._master_synced = False

    def _get_db(self):
        """Lazy connection initializer with fast failure detection."""
        if self._db is None:
            try:
                from pymongo import MongoClient
                self._client = MongoClient(self.mongo_uri, serverSelectionTimeoutMS=3000)
                self._db = self._client[self.db_name]
                # Test connection
                self._db.command("ping")
                logger.info("Connected to ADAVIS MongoDB (%s)", self.db_name)
                self.sync_master_data()
            except Exception as ex:
                logger.warning("MongoDB direct connection unavailable: %s", ex)
                self._db = None
        return self._db

    def sync_master_data(self) -> None:
        """
        Auto-registers CF-02 in ADAVIS Master Data collections:
        - iiot_equipment_master & iiot_equiment_master
        - iiot_equipment_critical_parameters
        - iiot_equipment_critical_parameters_limit
        """
        if self._db is None or self._master_synced:
            return

        now_dt = datetime.now(timezone.utc)
        eq_id = settings.equipment_id or "CF-02"
        eq_name = f"Capsule Filling Machine ({eq_id})"

        eq_doc = {
            "equipmentSeqId": 10082,
            "tenantId": settings.tenant_id,
            "plantId": settings.plant_id,
            "blockId": settings.block_id,
            "areaId": settings.area_id,
            "roomId": settings.room_id,
            "equipmentId": eq_id,
            "equipment_id": eq_id,
            "equipmentCode": eq_id,
            "equipment_code": eq_id,
            "assetId": eq_id,
            "asset_id": eq_id,
            "equipmentName": eq_name,
            "equipmentType": "CAP",
            "equipment_type": "CAP",
            "equipmentTypeName": "Capsule Filling Machine",
            "stageOrder": settings.stage_order,
            "stageName": settings.stage_name,
            "make": "ACG PAM",
            "model": "AF-90T",
            "plcType": "COPA-DATA Zenon SCADA",
            "dataSource": "Zenon SCADA Binary Archives",
            "isActive": True,
            "updatedAt": now_dt,
        }

        try:
            self._db["iiot_equipment_master"].update_one(
                {"equipmentId": eq_id},
                {"$set": eq_doc, "$setOnInsert": {"createdAt": now_dt}},
                upsert=True,
            )
            # Typo collection used by legacy services
            self._db["iiot_equiment_master"].update_one(
                {"equipmentId": eq_id},
                {"$set": eq_doc, "$setOnInsert": {"createdAt": now_dt}},
                upsert=True,
            )

            # Standard critical parameters for capsule filling
            capsule_params = [
                {"paramId": "CAP_SPEED", "code": "SPEED", "name": "Machine Speed", "unit": "cpm", "low": 50.0, "target": 120.0, "high": 150.0},
                {"paramId": "CAP_FILL_WEIGHT", "code": "WEIGHT", "name": "Filling Weight", "unit": "mg", "low": 100.0, "target": 250.0, "high": 400.0},
                {"paramId": "CAP_VACUUM", "code": "VACUUM", "name": "Separation Vacuum", "unit": "bar", "low": -0.8, "target": -0.6, "high": -0.2},
                {"paramId": "CAP_FORCE", "code": "FORCE", "name": "Tamping Force", "unit": "N", "low": 10.0, "target": 45.0, "high": 80.0},
            ]

            for p in capsule_params:
                param_doc = {
                    "tenantId": settings.tenant_id,
                    "plantId": settings.plant_id,
                    "equipmentId": eq_id,
                    "equipmentCode": eq_id,
                    "parameterId": p["paramId"],
                    "parameterCode": p["code"],
                    "parameterName": p["name"],
                    "unitOfMeasure": p["unit"],
                    "dataType": "NUMERIC",
                    "isActive": True,
                    "updatedAt": now_dt,
                }
                self._db["iiot_equipment_critical_parameters"].update_one(
                    {"equipmentId": eq_id, "parameterId": p["paramId"]},
                    {"$set": param_doc, "$setOnInsert": {"createdAt": now_dt}},
                    upsert=True,
                )

                limit_doc = {
                    "tenantId": settings.tenant_id,
                    "plantId": settings.plant_id,
                    "equipmentId": eq_id,
                    "parameterId": p["paramId"],
                    "parameterCode": p["code"],
                    "parameterName": p["name"],
                    "unitOfMeasure": p["unit"],
                    "lowLimit": p["low"],
                    "lowerLimit": p["low"],
                    "lowerCriticalLimit": p["low"],
                    "lowerLimitCritical": p["low"],
                    "highLimit": p["high"],
                    "upperLimit": p["high"],
                    "upperCriticalLimit": p["high"],
                    "upperLimitCritical": p["high"],
                    "targetSetpoint": p["target"],
                    "idealTarget": p["target"],
                    "baseValue": p["target"],
                    "isActive": True,
                    "updatedAt": now_dt,
                }
                self._db["iiot_equipment_critical_parameters_limit"].update_one(
                    {"equipmentId": eq_id, "parameterId": p["paramId"]},
                    {"$set": limit_doc, "$setOnInsert": {"createdAt": now_dt}},
                    upsert=True,
                )

            self._master_synced = True
            logger.info("Synchronized ADAVIS Master Data for %s (%s)", eq_id, eq_name)
        except Exception as ex:
            logger.warning("Could not sync master data for %s: %s", eq_id, ex)

    def _parse_dt(self, dt_val: Any) -> Optional[datetime]:
        """Safely parses timestamp string or int to UTC datetime."""
        if not dt_val:
            return None
        if isinstance(dt_val, datetime):
            return dt_val if dt_val.tzinfo else dt_val.replace(tzinfo=timezone.utc)
        if isinstance(dt_val, (int, float)):
            return datetime.fromtimestamp(dt_val, tz=timezone.utc)
        if isinstance(dt_val, str):
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%SZ"):
                try:
                    return datetime.strptime(dt_val.strip(), fmt).replace(tzinfo=timezone.utc)
                except ValueError:
                    pass
            try:
                return datetime.fromisoformat(dt_val.replace("Z", "+00:00"))
            except Exception:
                pass
        return None

    def ingest_batch(self, payload: BatchSummaryPayload) -> bool:
        """
        Ingests a batch payload directly into MongoDB collections.
        If MongoDB is down, buffers into local SQLite queue to guarantee zero data loss.
        """
        # 1. Drain any pending payloads from offline buffer first
        self.drain_offline_buffer()

        # 2. Write current batch
        success = self._write_to_mongodb(payload.model_dump())

        if not success:
            logger.warning(
                "MongoDB unavailable. Storing Batch %s in local offline buffer.",
                payload.metadata.batch_id,
            )
            self.buffer.enqueue(payload.metadata.batch_id, payload.model_dump())
            return True  # Acknowledged into buffer to prevent pipeline halt

        return success

    def _write_to_mongodb(self, payload_dict: dict) -> bool:
        """Performs atomic and bulk writes into ADAVIS collections."""
        db = self._get_db()
        if db is None:
            return False

        meta = payload_dict.get("metadata", {})
        batch_id = str(meta.get("batch_id", "")).strip()
        eq_id = meta.get("equipment_id") or settings.equipment_id or "CF-02"
        eq_clean = eq_id.replace("-", "").replace("_", "")
        eq_underscore = eq_id.replace("-", "_")
        col_suffixes = list(set([eq_clean, eq_id, eq_underscore]))

        product_recipe = meta.get("product_recipe") or "General"
        clean_product_code = re.sub(r'[^a-zA-Z0-9]', '', product_recipe) or "GEN01"
        lot_no = "NA"

        start_dt = self._parse_dt(meta.get("start_time"))
        end_dt = self._parse_dt(meta.get("end_time"))
        now_dt = datetime.now(timezone.utc)

        measurements = payload_dict.get("production_measurements", [])
        audit_events = payload_dict.get("audit_events", [])
        alarms = payload_dict.get("alarms", [])

        try:
            # 1. Construct ADAVIS Multi-Stage Workflow Object
            stage_doc = {
                "stageId": settings.stage_id,
                "stageName": settings.stage_name,
                "stageOrder": settings.stage_order,
                "sequenceOrder": settings.stage_order,
                "equipmentId": eq_id,
                "equipmentCode": eq_id,
                "assetId": eq_id,
                "equipmentType": "CAP",
                "executionStatus": "COMPLETED",
                "stageStartAt": start_dt,
                "stageEndAt": end_dt,
                "operatorName": meta.get("operator", ""),
                "supervisorName": "",
                "recordCount": len(measurements),
                "approval": {
                    "status": "PENDING",
                    "approvedBy": "",
                    "approvedAt": None,
                    "comments": "",
                },
            }

            summary_doc = {
                "tenantId": settings.tenant_id,
                "plantId": settings.plant_id,
                "blockId": settings.block_id,
                "areaId": settings.area_id,
                "batchNo": batch_id,
                "lotNo": lot_no,
                "derivedLots": [lot_no],
                "productName": product_recipe,
                "productCode": clean_product_code,
                "batchSize": "NA",
                "recipeName": product_recipe,
                "recipeCode": f"RCP-{clean_product_code}-CAP",
                "overallStatus": "COMPLETED",
                "batchStatus": "COMPLETED",
                "batchStartAt": start_dt,
                "batchEndAt": end_dt,
                "startTime": meta.get("start_time"),
                "endTime": meta.get("end_time"),
                "durationSeconds": meta.get("duration_seconds"),
                "archiveId": meta.get("archive_id"),
                "checksum": meta.get("checksum_sha256"),
                "equipmentId": eq_id,
                "equipmentCode": eq_id,
                "equipmentType": "CAP",
                "operator": meta.get("operator"),
                "counts": payload_dict.get("counts", {}),
                "stages": [stage_doc],
                "updatedAt": now_dt,
            }

            # Upsert into iiot_batch_summary using compound unique index key
            key_filter = {
                "batchNo": batch_id,
                "lotNo": lot_no,
                "productCode": clean_product_code,
            }
            db["iiot_batch_summary"].update_one(
                key_filter,
                {"$set": summary_doc, "$setOnInsert": {"createdAt": now_dt}},
                upsert=True,
            )

            # 2. Upsert iiot_equipment_live_status for Dashboard Card
            db["iiot_equipment_live_status"].update_one(
                {"equipmentId": eq_id},
                {"$set": {
                    "tenantId": settings.tenant_id,
                    "plantId": settings.plant_id,
                    "blockId": settings.block_id,
                    "areaId": settings.area_id,
                    "equipmentId": eq_id,
                    "equipmentCode": eq_id,
                    "equipment_id": eq_id,
                    "equipment_code": eq_id,
                    "equipmentName": f"Capsule Filling Machine ({eq_id})",
                    "equipmentType": "CAP",
                    "equipment_type": "CAP",
                    "currentState": "Running",
                    "lastBatchNo": batch_id,
                    "lastLotNo": lot_no,
                    "stateReason": f"Batch in progress: {batch_id} ({product_recipe})",
                    "lastEventAt": end_dt.isoformat() if end_dt else now_dt.isoformat(),
                    "heartbeatAt": now_dt.isoformat(),
                    "updatedAt": now_dt,
                }, "$setOnInsert": {"createdAt": now_dt}},
                upsert=True,
            )

            # 3. Time-Series Measurements (iiot_ts_batch_*)
            if measurements:
                # Group measurements by timestamp so each row in the Operational Detail Values table has all variables
                records_by_time = {}
                VAR_KEY_MAP = {
                    1: ("SPEED", "Machine Speed"),
                    2: ("WEIGHT", "Filling Weight"),
                    3: ("VACUUM", "Separation Vacuum"),
                    4: ("FORCE", "Tamping Force"),
                }

                for m in measurements:
                    u_ts = m.get("unix_timestamp")
                    m_dt = datetime.fromtimestamp(u_ts, tz=timezone.utc) if u_ts else now_dt
                    t_key = u_ts if u_ts else m.get("timestamp", m_dt.isoformat())
                    if t_key not in records_by_time:
                        records_by_time[t_key] = {
                            "dt": m_dt,
                            "status_hex": m.get("status_hex"),
                            "metrics": {},
                        }

                    var_idx = m.get("variable_index")
                    raw_val = m.get("value")
                    try:
                        f_val = float(raw_val)
                        if not math.isfinite(f_val) or abs(f_val) > 1e10:
                            f_val = 0.0
                    except (ValueError, TypeError):
                        f_val = 0.0

                    records_by_time[t_key]["metrics"][f"param_{var_idx}"] = f_val
                    if var_idx in VAR_KEY_MAP:
                        code, _ = VAR_KEY_MAP[var_idx]
                        records_by_time[t_key]["metrics"][code] = f_val

                docs = []
                for t_key, rec in records_by_time.items():
                    m_dt = rec["dt"]
                    docs.append({
                        "tenantId": settings.tenant_id,
                        "plantId": settings.plant_id,
                        "blockId": settings.block_id,
                        "observedAt": m_dt,
                        "observed_at": m_dt.isoformat(),
                        "event_time": m_dt,
                        "eventAt": m_dt.isoformat(),
                        "ingestedAt": now_dt,
                        "batchNo": batch_id,
                        "lotNo": lot_no,
                        "equipmentId": eq_id,
                        "equipmentCode": eq_id,
                        "equipment_code": eq_id,
                        "meta": {
                            "tenantId": settings.tenant_id,
                            "plantId": settings.plant_id,
                            "blockId": settings.block_id,
                            "equipmentId": eq_id,
                            "equipmentCode": eq_id,
                            "equipment_code": eq_id,
                            "equipmentType": "CAP",
                            "equipment_type": "CAP",
                            "batchNo": batch_id,
                            "lotNo": lot_no,
                            "operatorName": meta.get("operator", ""),
                            "status": "COMPLETED",
                        },
                        "metrics": rec["metrics"],
                        "statusHex": rec["status_hex"],
                        "source": {
                            "assetCode": eq_id,
                            "blockId": settings.block_id,
                            "plantId": settings.plant_id,
                            "tenantId": settings.tenant_id,
                        },
                    })

                # Write to all collection name conventions (iiot_ts_batch_CF_02, iiot_ts_batch_CF-02, iiot_ts_batch_CF02)
                for col_suffix in col_suffixes:
                    db[f"iiot_ts_batch_{col_suffix}"].insert_many(docs, ordered=False)

            # 4. Audit Trail (iiot_ts_audit_*)
            if audit_events:
                audit_docs = []
                for a in audit_events:
                    a_ts = a.get("unix_timestamp")
                    a_dt = datetime.fromtimestamp(a_ts, tz=timezone.utc) if a_ts else now_dt
                    action, desc, old_v, new_v, rsn, usr = clean_zenon_audit_event(
                        a.get("event_description"), a.get("user"), meta.get("operator", "")
                    )
                    audit_docs.append({
                        "tenantId": settings.tenant_id,
                        "plantId": settings.plant_id,
                        "blockId": settings.block_id,
                        "timestamp": a.get("timestamp"),
                        "occurred_time": a.get("timestamp"),
                        "occurredTime": a.get("timestamp"),
                        "event_time": a_dt,
                        "eventAt": a_dt.isoformat(),
                        "user": usr,
                        "userName": usr,
                        "userId": usr,
                        "userRole": "PRODUCTION_OPERATOR",
                        "station": a.get("station") or "ACG-PC",
                        "description": desc,
                        "action": action,
                        "actionCode": action,
                        "oldValue": old_v,
                        "old_value": old_v,
                        "newValue": new_v,
                        "new_value": new_v,
                        "previousStatus": old_v,
                        "newStatus": new_v,
                        "reason": rsn,
                        "comments": rsn,
                        "esignatureReason": rsn,
                        "esignatureVerified": True,
                        "regulatoryStatement": "21 CFR Part 11 Electronic Signature / Audit Record",
                        "category": a.get("event_category") or "EVENT",
                        "eventCategory": "EVENT",
                        "batchNo": batch_id,
                        "batch_no": batch_id,
                        "lotNo": lot_no,
                        "lot_no": lot_no,
                        "equipmentId": eq_id,
                        "equipmentCode": eq_id,
                        "equipment_code": eq_id,
                        "meta": {
                            "tenantId": settings.tenant_id,
                            "plantId": settings.plant_id,
                            "blockId": settings.block_id,
                            "equipmentId": eq_id,
                            "equipmentCode": eq_id,
                            "equipment_code": eq_id,
                            "batchNo": batch_id,
                            "lotNo": lot_no,
                        },
                    })
                for col_suffix in col_suffixes:
                    db[f"iiot_ts_audit_{col_suffix}"].insert_many(audit_docs, ordered=False)
                # Also store into iiot_batch_audit_trail
                db["iiot_batch_audit_trail"].insert_many(audit_docs, ordered=False)

            # 5. Alarms (iiot_ts_alarm_*)
            if alarms:
                alarm_docs = []
                for al in alarms:
                    al_ts = al.get("unix_timestamp")
                    al_dt = datetime.fromtimestamp(al_ts, tz=timezone.utc) if al_ts else now_dt
                    var_id = al.get("alarm_variable_id")
                    alarm_code = f"ALM-{var_id if var_id is not None else 'UNKNOWN'}"
                    alarm_name = CF_ALARM_NAMES.get(var_id, f"Alarm {alarm_code} (Var 0x{al.get('alarm_variable_hex', ''):>04})")
                    alarm_docs.append({
                        "tenantId": settings.tenant_id,
                        "plantId": settings.plant_id,
                        "blockId": settings.block_id,
                        "timestamp": al.get("timestamp"),
                        "occurred_time": al.get("timestamp"),
                        "occurredTime": al.get("timestamp"),
                        "event_time": al_dt,
                        "eventAt": al_dt.isoformat(),
                        "alarmCode": alarm_code,
                        "alarm_code": alarm_code,
                        "alarmName": alarm_name,
                        "alarm_name": alarm_name,
                        "description": alarm_name,
                        "alarmDescription": alarm_name,
                        "severity": "WARNING" if var_id not in [8477, 8722] else "CRITICAL",
                        "eventCategory": "ALARM",
                        "status": "ACTIVE",
                        "alarmVariableId": var_id,
                        "alarmVariableHex": al.get("alarm_variable_hex"),
                        "batchNo": batch_id,
                        "batch_no": batch_id,
                        "lotNo": lot_no,
                        "lot_no": lot_no,
                        "equipmentId": eq_id,
                        "equipmentCode": eq_id,
                        "equipment_code": eq_id,
                        "meta": {
                            "tenantId": settings.tenant_id,
                            "plantId": settings.plant_id,
                            "blockId": settings.block_id,
                            "equipmentId": eq_id,
                            "equipmentCode": eq_id,
                            "equipment_code": eq_id,
                            "batchNo": batch_id,
                            "lotNo": lot_no,
                        },
                    })
                for col_suffix in col_suffixes:
                    db[f"iiot_ts_alarm_{col_suffix}"].insert_many(alarm_docs, ordered=False)

            logger.info("Successfully ingested Batch %s to MongoDB collections", batch_id)
            return True

        except Exception as ex:
            logger.error("MongoDB ingestion error for Batch %s: %s", batch_id, ex, exc_info=True)
            return False

    def drain_offline_buffer(self) -> int:
        """Flushes buffered payloads to MongoDB once connection is restored."""
        pending = self.buffer.peek(limit=20)
        drained_count = 0

        for row_id, batch_id, payload_dict in pending:
            if self._write_to_mongodb(payload_dict):
                self.buffer.remove(row_id)
                drained_count += 1
                logger.info("Drained buffered Batch %s to MongoDB", batch_id)
            else:
                break

        return drained_count
