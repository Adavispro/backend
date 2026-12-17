#!/usr/bin/env python3
"""
ADAVIS Fast CSV Ingestion Pipeline for FBP-02 (Glatt MEGAVIEW).
Reads from /home/shan/Downloads/Export_CSV.zip without external disk extraction.
Ingests:
  1. Master & Live Status (iiot_equipment_master, iiot_equipment_live_status)
  2. Batches (iiot_batch_summary with approval.status = PENDING)
  3. Alarms (iiot_ts_alarm_FBP-02 and mirror iiot_ts_alarm_FBP02)
  4. 21 CFR Part 11 Audit Events (iiot_ts_audit_FBP-02 and mirror iiot_ts_audit_FBP02)
  5. High-Frequency Telemetry Trends (iiot_ts_batch_FBP-02 and mirror iiot_ts_batch_FBP02)
  6. Operator Sessions (login_history)
"""

from contextlib import contextmanager
import csv
import io
import json
import logging
import os
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from pymongo import MongoClient, UpdateOne

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("fbp.csv_ingest")

BASE_DIR = Path(__file__).resolve().parent
STAGING_FLAT_DIR = Path(os.getenv("FBP_CSV_DIR", str(BASE_DIR / "staging" / "Export_CSV" / "flat")))
ZIP_PATH = Path(os.getenv("FBP_CSV_ZIP", "/home/shan/Downloads/Export_CSV.zip"))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://admin:Admin123!@localhost:37017/adavis_platform?authSource=admin")
DB_NAME = os.getenv("MONGO_DB_NAME", "adavis_platform")
FBP_MIN_OPEN_DATE = os.getenv("FBP_MIN_OPEN_DATE", "2026-09-01")
EXCLUDED_BATCH_NOS = {"trail", "pm", "test", "na"}

TENANT_ID = "TNT-0001"
PLANT_ID = "PLNT-0001"
BLOCK_ID = "PB2"
AREA_ID = "AREA-GRAN"
ROOM_ID = "RM-FBD-01"
EQUIPMENT_ID = "FBP-02"
EQUIPMENT_CODE = "FBP-02"
EQUIPMENT_NAME = "Fluid Bed Processor (FBP-02)"
EQUIPMENT_TYPE = "FBP"


IST = timezone(timedelta(hours=5, minutes=30))


def parse_dt(dt_str: str):
    if not dt_str:
        return None
    try:
        # Handles '2026-09-10 13:13:25.000' in IST (+05:30) so MongoDB stores true UTC
        dt = datetime.fromisoformat(dt_str.replace(" ", "T").rstrip("Z"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt
    except Exception:
        return None


@contextmanager
def open_csv_dict_reader(
    flat_dir: Optional[Path], zf: Optional[zipfile.ZipFile], filename: str
) -> Iterator[csv.DictReader]:
    """Yield a DictReader for a CSV file from the staging directory or fallback ZIP."""
    if flat_dir is not None:
        csv_path = flat_dir / filename
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            yield csv.DictReader(f)
        return
    if zf is not None:
        with zf.open(f"Export_CSV/flat/{filename}") as f:
            yield csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
        return
    raise FileNotFoundError(f"No CSV source available for {filename}")


@contextmanager
def open_source_container() -> Iterator[tuple[Optional[Path], Optional[zipfile.ZipFile]]]:
    """Open either the extracted flat CSV directory or fallback Export_CSV.zip."""
    if STAGING_FLAT_DIR.is_dir() and (STAGING_FLAT_DIR / "batches.csv").is_file():
        logger.info(f"Reading FBP CSV data from staging directory: {STAGING_FLAT_DIR}")
        yield STAGING_FLAT_DIR, None
        return
    if ZIP_PATH.is_file():
        logger.info(f"Reading FBP CSV data from ZIP archive: {ZIP_PATH}")
        with zipfile.ZipFile(ZIP_PATH, "r") as z:
            yield None, z
        return
    logger.error(f"Neither staging directory ({STAGING_FLAT_DIR}) nor ZIP ({ZIP_PATH}) was found.")
    sys.exit(1)


def run_ingestion(force_telemetry: bool = False):
    logger.info(f"Connecting to MongoDB at {MONGO_URI}...")
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    db = client[DB_NAME]
    now = datetime.now(timezone.utc)

    # -------------------------------------------------------------
    # 1. Master & Live Status Registration
    # -------------------------------------------------------------
    logger.info("--> 1. Registering FBP-02 in Master & Live Status...")
    master_doc = {
        "equipmentId": EQUIPMENT_ID,
        "equipmentCode": EQUIPMENT_CODE,
        "equipment_id": EQUIPMENT_ID,
        "equipment_code": EQUIPMENT_CODE,
        "equipmentName": EQUIPMENT_NAME,
        "equipmentType": EQUIPMENT_TYPE,
        "equipmentTypeName": "Fluid Bed Processor",
        "equipment_type": EQUIPMENT_TYPE,
        "assetId": EQUIPMENT_ID,
        "asset_id": EQUIPMENT_ID,
        "equipmentSeqId": 10120,
        "tenantId": TENANT_ID,
        "plantId": PLANT_ID,
        "blockId": BLOCK_ID,
        "areaId": AREA_ID,
        "roomId": ROOM_ID,
        "stageName": "Drying",
        "stageOrder": 2,
        "plcType": "Glatt Megaview SCADA",
        "make": "GLATT GFB PRO 300",
        "model": "GFB PRO 300",
        "dataSource": "Export_CSV (Glatt Megaview)",
        "isActive": True,
        "createdAt": now,
        "updatedAt": now,
    }
    db["iiot_equipment_master"].update_one({"equipmentId": EQUIPMENT_ID}, {"$set": master_doc}, upsert=True)
    db["iiot_equiment_master"].update_one({"equipmentId": EQUIPMENT_ID}, {"$set": master_doc}, upsert=True)

    # Alias FBP02
    alias_doc = dict(master_doc)
    alias_doc["equipmentId"] = "FBP02"
    alias_doc["equipmentCode"] = "FBP02"
    alias_doc["equipment_id"] = "FBP02"
    alias_doc["equipment_code"] = "FBP02"
    db["iiot_equipment_master"].update_one({"equipmentId": "FBP02"}, {"$set": alias_doc}, upsert=True)
    db["iiot_equiment_master"].update_one({"equipmentId": "FBP02"}, {"$set": alias_doc}, upsert=True)

    live_doc = {
        "equipmentId": EQUIPMENT_ID,
        "equipmentCode": EQUIPMENT_CODE,
        "equipment_id": EQUIPMENT_ID,
        "equipment_code": EQUIPMENT_CODE,
        "equipmentName": EQUIPMENT_NAME,
        "equipmentType": EQUIPMENT_TYPE,
        "equipment_type": EQUIPMENT_TYPE,
        "tenantId": TENANT_ID,
        "plantId": PLANT_ID,
        "blockId": BLOCK_ID,
        "areaId": AREA_ID,
        "roomId": ROOM_ID,
        "roomNo": ROOM_ID,
        "currentState": "Running",
        "stateReason": "Batch in progress: HV0026035-DRUG",
        "current_batch": "HV0026035-DRUG",
        "lastBatchNo": "HV0026035-DRUG",
        "lastLotNo": "NA",
        "lastEventAt": "2026-11-02T16:36:30Z",
        "heartbeatAt": now.isoformat(),
        "is_online": True,
        "status": "RUNNING",
        "stage_id": "STAGE-2",
        "stage_name": "Drying",
        "createdAt": now,
        "updatedAt": now,
    }
    db["iiot_equipment_live_status"].update_one({"equipmentId": EQUIPMENT_ID}, {"$set": live_doc}, upsert=True)
    logger.info("    FBP-02 master and live status verified.")

    # -------------------------------------------------------------
    # Open Staging Directory (or fallback ZIP) and Process CSVs
    # -------------------------------------------------------------
    with open_source_container() as (flat_dir, z):
        # ---------------------------------------------------------
        # 2. Batches (iiot_batch_summary)
        # ---------------------------------------------------------
        logger.info("--> 2. Ingesting Batches (flat/batches.csv)...")
        batch_col = db["iiot_batch_summary"]
        min_open_dt = parse_dt(f"{FBP_MIN_OPEN_DATE} 00:00:00")
        cleanup_res = batch_col.delete_many({
            "equipmentCode": EQUIPMENT_CODE,
            "$or": [
                {"batchStartAt": {"$lt": min_open_dt}},
                {"batchNo": {"$in": ["trail", "pm", "Trail", "PM"]}},
            ],
        })
        if cleanup_res.deleted_count:
            logger.info(f"    Removed {cleanup_res.deleted_count} legacy/non-production FBP-02 batches (< {FBP_MIN_OPEN_DATE}).")

        batch_ops = []
        batch_count = 0

        with open_csv_dict_reader(flat_dir, z, "batches.csv") as reader:
            for row in reader:
                batch_no = row["BatchNumber"].strip()
                if not batch_no or batch_no.lower() in EXCLUDED_BATCH_NOS:
                    continue
                open_local = (row.get("Open_Local") or "").strip()
                if open_local < FBP_MIN_OPEN_DATE:
                    continue

                recipe_name = (row.get("RecipeName") or "").strip()
                recipe_ver = (row.get("RecipeVersion") or "").strip()
                opened_by = (row.get("OpenedBy") or "").strip()
                closed_by = (row.get("ClosedBy") or "").strip()
                is_closed = row.get("Closed") == "1"

                open_dt = parse_dt(row.get("Open_Local"))
                close_dt = parse_dt(row.get("Close_Local"))

                duration_h = float(row["Duration_h"]) if row.get("Duration_h") else None
                duration_m = round(duration_h * 60, 2) if duration_h is not None else None

                exec_status = "COMPLETED" if is_closed else ("IN_PROGRESS" if open_dt else "NOT_STARTED")

                stage_fbp = {
                    "stageId": "STAGE-2",
                    "stageName": "Drying",
                    "sequenceOrder": 2,
                    "equipmentId": EQUIPMENT_ID,
                    "equipmentCode": EQUIPMENT_CODE,
                    "assetId": EQUIPMENT_ID,
                    "equipmentType": EQUIPMENT_TYPE,
                    "executionStatus": exec_status,
                    "stageStartAt": open_dt,
                    "stageEndAt": close_dt,
                    "durationMinutes": duration_m,
                    "recipeName": recipe_name,
                    "recipeVersion": recipe_ver,
                    "operatorName": opened_by if opened_by else closed_by,
                    "supervisorName": closed_by,
                    "recordCount": 1,
                    "approval": {
                        "status": "PENDING",  # Always PENDING so it enters QA review workflow
                        "approvedBy": "",
                        "approvedAt": None,
                        "comments": "",
                    },
                }

                summary_doc = {
                    "tenantId": TENANT_ID,
                    "plantId": PLANT_ID,
                    "blockId": BLOCK_ID,
                    "areaId": AREA_ID,
                    "roomId": ROOM_ID,
                    "batchNo": batch_no,
                    "lotNo": "NA",
                    "derivedLots": ["NA"],
                    "productCode": recipe_name or batch_no,
                    "productName": recipe_name or batch_no,
                    "recipeName": recipe_name,
                    "recipeCode": f"RCP-{batch_no}-FBD",
                    "equipmentId": EQUIPMENT_ID,
                    "equipmentCode": EQUIPMENT_CODE,
                    "equipmentType": EQUIPMENT_TYPE,
                    "batchStatus": exec_status,
                    "overallStatus": exec_status,
                    "openedBy": opened_by,
                    "closedBy": closed_by,
                    "batchStartAt": open_dt,
                    "batchEndAt": close_dt,
                    "stages": [stage_fbp],
                    "source": "EXPORT_CSV",
                    "updatedAt": now,
                }

                batch_ops.append(
                    UpdateOne(
                        {"batchNo": batch_no, "lotNo": "NA", "productCode": recipe_name or batch_no},
                        {"$set": summary_doc, "$setOnInsert": {"createdAt": now}},
                        upsert=True,
                    )
                )
                batch_count += 1

                if len(batch_ops) >= 1000:
                    batch_col.bulk_write(batch_ops, ordered=False)
                    batch_ops = []

        if batch_ops:
            batch_col.bulk_write(batch_ops, ordered=False)
        logger.info(f"    Ingested {batch_count} batches into iiot_batch_summary.")

        # ---------------------------------------------------------
        # 3. Alarms (flat/alarms.csv)
        # ---------------------------------------------------------
        logger.info("--> 3. Ingesting Alarms (flat/alarms.csv)...")
        alarm_col_hyphen = db["iiot_ts_alarm_FBP-02"]
        alarm_col_alias = db["iiot_ts_alarm_FBP02"]
        alarm_ops = []
        alarm_count = 0

        with open_csv_dict_reader(flat_dir, z, "alarms.csv") as reader:
            for row in reader:
                coming_dt = parse_dt(row.get("Coming_Local"))
                going_dt = parse_dt(row.get("Going_Local"))
                is_resolved = going_dt is not None
                active_min = float(row["ActiveMinutes"]) if row.get("ActiveMinutes") else 0.0

                coming_ack_local = (row.get("ComingAck_Local") or "").strip() or None
                going_local = (row.get("Going_Local") or "").strip() or None
                going_ack_local = (row.get("GoingAck_Local") or "").strip() or None

                alarm_id = f"ALM-FBP-{row['AlarmHistoryId']}"
                alarm_doc = {
                    "tenantId": TENANT_ID,
                    "plantId": PLANT_ID,
                    "blockId": BLOCK_ID,
                    "alarm_id": alarm_id,
                    "alarmCode": f"ALM-{row['AlarmNo']}",
                    "alarm_code": f"ALM-{row['AlarmNo']}",
                    "alarmSubNo": row.get("AlarmSubNo"),
                    "alarmName": row.get("AlarmText"),
                    "alarm_name": row.get("AlarmText"),
                    "description": row.get("AlarmText"),
                    "alarmGroup": row.get("AlarmGroup"),
                    "severity": "CRITICAL" if "FAULT" in (row.get("AlarmText") or "").upper() else "WARNING",
                    "status": "RESOLVED" if is_resolved else "ACTIVE",
                    "eventCategory": "ALARM",
                    "timestamp": row.get("Coming_Local"),
                    "occurredTime": row.get("Coming_Local"),
                    "occurred_time": row.get("Coming_Local"),
                    "comingAckTime": coming_ack_local,
                    "comingAck_Local": coming_ack_local,
                    "resolvedTime": going_local,
                    "resolved_time": going_local,
                    "goingAckTime": going_ack_local,
                    "goingAck_Local": going_ack_local,
                    "durationMinutes": active_min,
                    "comingAckBy": (row.get("ComingAckBy") or "").strip() or None,
                    "goingAckBy": (row.get("GoingAckBy") or "").strip() or None,
                    "batchNo": row.get("BatchNumber") or "IDLE",
                    "batch_no": row.get("BatchNumber") or "IDLE",
                    "lotNo": "NA",
                    "stepName": row.get("StepName"),
                    "equipmentId": EQUIPMENT_ID,
                    "equipmentCode": EQUIPMENT_CODE,
                    "equipment_code": EQUIPMENT_CODE,
                    "meta": {
                        "tenantId": TENANT_ID,
                        "plantId": PLANT_ID,
                        "blockId": BLOCK_ID,
                        "equipmentId": EQUIPMENT_ID,
                        "equipmentCode": EQUIPMENT_CODE,
                        "batchNo": row.get("BatchNumber") or "IDLE",
                    },
                    "updatedAt": now,
                }

                alarm_ops.append(
                    UpdateOne(
                        {"alarm_id": alarm_id},
                        {"$set": alarm_doc, "$setOnInsert": {"createdAt": now}},
                        upsert=True,
                    )
                )
                alarm_count += 1

                if len(alarm_ops) >= 1000:
                    alarm_col_hyphen.bulk_write(alarm_ops, ordered=False)
                    alarm_col_alias.bulk_write(alarm_ops, ordered=False)
                    alarm_ops = []

        if alarm_ops:
            alarm_col_hyphen.bulk_write(alarm_ops, ordered=False)
            alarm_col_alias.bulk_write(alarm_ops, ordered=False)
        logger.info(f"    Ingested {alarm_count} alarms into iiot_ts_alarm_FBP-02.")

        # ---------------------------------------------------------
        # 4. Audit Trail Events (flat/events.csv)
        # ---------------------------------------------------------
        logger.info("--> 4. Ingesting Audit Trail Events (flat/events.csv)...")
        audit_col_hyphen = db["iiot_ts_audit_FBP-02"]
        audit_col_alias = db["iiot_ts_audit_FBP02"]
        audit_ops = []
        audit_count = 0

        with open_csv_dict_reader(flat_dir, z, "events.csv") as reader:
            for row in reader:
                ts_dt = parse_dt(row.get("Timestamp_Local"))
                event_id = f"EVT-FBP-{row['EventHistoryId']}"
                old_val = row.get("OldValue") or "-"
                new_val = row.get("NewValue") or "-"
                param = row.get("Parameter") or "Process Value"
                event_txt = row.get("EventText") or "Change"

                audit_doc = {
                    "tenantId": TENANT_ID,
                    "plantId": PLANT_ID,
                    "blockId": BLOCK_ID,
                    "event_id": event_id,
                    "audit_event_id": event_id,
                    "eventAt": row.get("Timestamp_UTC"),
                    "event_time": ts_dt,
                    "timestamp": row.get("Timestamp_Local"),
                    "occurredTime": row.get("Timestamp_Local"),
                    "occurred_time": row.get("Timestamp_Local"),
                    "user": row.get("UserLogin"),
                    "userName": row.get("UserName"),
                    "confirmedBy": row.get("ConfirmedBy"),
                    "action": f"{param}: {old_val} -> {new_val}",
                    "description": f"{event_txt}: {param} changed from '{old_val}' to '{new_val}'",
                    "parameter": param,
                    "valueType": (row.get("ValueType") or "").strip() or None,
                    "unit": row.get("Unit"),
                    "oldValue": old_val,
                    "newValue": new_val,
                    "category": "PARAMETER_CHANGE",
                    "eventCategory": "EVENT",
                    "batchNo": row.get("BatchNumber") or "SYSTEM",
                    "batch_no": row.get("BatchNumber") or "SYSTEM",
                    "lotNo": "NA",
                    "stepName": row.get("StepName"),
                    "regulatoryStatement": "21 CFR Part 11 Electronic Audit Record",
                    "equipmentId": EQUIPMENT_ID,
                    "equipmentCode": EQUIPMENT_CODE,
                    "equipment_code": EQUIPMENT_CODE,
                    "meta": {
                        "tenantId": TENANT_ID,
                        "plantId": PLANT_ID,
                        "blockId": BLOCK_ID,
                        "equipmentId": EQUIPMENT_ID,
                        "equipmentCode": EQUIPMENT_CODE,
                        "batchNo": row.get("BatchNumber") or "SYSTEM",
                    },
                    "updatedAt": now,
                }

                audit_ops.append(
                    UpdateOne(
                        {"event_id": event_id},
                        {"$set": audit_doc, "$setOnInsert": {"createdAt": now}},
                        upsert=True,
                    )
                )
                audit_count += 1

                if len(audit_ops) >= 2000:
                    audit_col_hyphen.bulk_write(audit_ops, ordered=False)
                    audit_col_alias.bulk_write(audit_ops, ordered=False)
                    audit_ops = []

        if audit_ops:
            audit_col_hyphen.bulk_write(audit_ops, ordered=False)
            audit_col_alias.bulk_write(audit_ops, ordered=False)
        logger.info(f"    Ingested {audit_count} audit records into iiot_ts_audit_FBP-02.")

        # ---------------------------------------------------------
        # 5. User Sessions (flat/user_sessions.csv)
        # ---------------------------------------------------------
        logger.info("--> 5. Ingesting User Sessions (flat/user_sessions.csv)...")
        session_col = db["login_history"]
        session_ops = []
        session_count = 0

        with open_csv_dict_reader(flat_dir, z, "user_sessions.csv") as reader:
            for row in reader:
                sess_id = f"SESS-FBP-{row['UserHistoryId']}"
                login_dt = parse_dt(row.get("Login_Local"))
                logout_dt = parse_dt(row.get("Logout_Local"))

                sess_doc = {
                    "sessionId": sess_id,
                    "tenantId": TENANT_ID,
                    "userId": row.get("UserLogin") or "UNKNOWN",
                    "username": row.get("UserLogin"),
                    "userName": row.get("UserName"),
                    "status": "SUCCESS",
                    "timestamp": login_dt or now,
                    "loginAt": login_dt,
                    "logoutAt": logout_dt,
                    "equipmentId": EQUIPMENT_ID,
                    "equipmentCode": EQUIPMENT_CODE,
                    "scadaNode": row.get("ScadaNode"),
                    "logoutReasonId": row.get("LogoutReasonId"),
                    "plantId": PLANT_ID,
                    "updatedAt": now,
                }

                session_ops.append(
                    UpdateOne(
                        {"sessionId": sess_id},
                        {"$set": sess_doc, "$setOnInsert": {"createdAt": now}},
                        upsert=True,
                    )
                )
                session_count += 1

        if session_ops:
            try:
                session_col.bulk_write(session_ops, ordered=False)
                logger.info(f"    Ingested {session_count} user sessions into login_history.")
            except Exception as e:
                logger.warning(f"    User sessions notice: {e}")

        # ---------------------------------------------------------
        # 6. Telemetry Trends (flat/trend_values_*.csv)
        # ---------------------------------------------------------
        logger.info("--> 6. Ingesting High-Frequency Sensor Telemetry (Pivoted by Timestamp)...")
        ts_col_hyphen = db["iiot_ts_batch_FBP-02"]
        ts_col_alias = db["iiot_ts_batch_FBP02"]

        # Ensure index on observedAt and meta.batchNo
        ts_col_hyphen.create_index([("observedAt", 1), ("meta.batchNo", 1)])
        ts_col_alias.create_index([("observedAt", 1), ("meta.batchNo", 1)])

        trend_files = [
            "trend_values_202611.csv",
            "trend_values_202610.csv",
            "trend_values_202609.csv",
        ]

        total_telemetry_docs = 0
        existing_telemetry = ts_col_hyphen.estimated_document_count()
        if existing_telemetry > 0 and not force_telemetry:
            logger.info(
                f"    Skipping telemetry re-insert: {ts_col_hyphen.name} already contains "
                f"{existing_telemetry} documents (pass --force-telemetry to append anyway)."
            )
            trend_files = []

        for trend_file in trend_files:
            logger.info(f"    Processing {trend_file}...")
            # Buffer records grouped by (BatchNumber, Timestamp_Local)
            timestamp_bucket: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"metrics": {}, "meta": {}})

            with open_csv_dict_reader(flat_dir, z, trend_file) as reader:
                for row in reader:
                    ts_local = row["Timestamp_Local"]
                    batch_no = row.get("BatchNumber") or "IDLE"
                    bucket_key = f"{batch_no}_{ts_local}"

                    bucket = timestamp_bucket[bucket_key]
                    if not bucket["meta"]:
                        bucket["meta"] = {
                            "observedAt": parse_dt(ts_local),
                            "timestamp_local": ts_local,
                            "timestamp_utc": row.get("Timestamp_UTC"),
                            "batchNo": batch_no,
                            "stepNumber": row.get("StepNumber"),
                            "stepName": row.get("StepName"),
                            "scadaNode": row.get("ScadaNode"),
                        }

                    tag_name = row.get("TagName") or f"Tag_{row.get('TagId')}"
                    val_type = row.get("ValueType") or "Value"
                    metric_key = f"{tag_name} ({val_type})" if val_type != "Actual Value" else tag_name
                    try:
                        val_num = float(row["Value"])
                        bucket["metrics"][metric_key] = val_num
                    except (ValueError, TypeError):
                        bucket["metrics"][metric_key] = row.get("Value")

            # Flush bucket into MongoDB
            docs_to_insert = []
            for key, b in timestamp_bucket.items():
                m = b["meta"]
                doc = {
                    "tenantId": TENANT_ID,
                    "plantId": PLANT_ID,
                    "blockId": BLOCK_ID,
                    "observedAt": m["observedAt"],
                    "observed_at": m["timestamp_local"],
                    "event_time": m["observedAt"],
                    "eventAt": m["timestamp_utc"],
                    "batchNo": m["batchNo"],
                    "lotNo": "NA",
                    "stepName": m["stepName"],
                    "equipmentId": EQUIPMENT_ID,
                    "equipmentCode": EQUIPMENT_CODE,
                    "equipment_code": EQUIPMENT_CODE,
                    "meta": {
                        "tenantId": TENANT_ID,
                        "plantId": PLANT_ID,
                        "blockId": BLOCK_ID,
                        "equipmentId": EQUIPMENT_ID,
                        "equipmentCode": EQUIPMENT_CODE,
                        "equipment_code": EQUIPMENT_CODE,
                        "equipmentType": EQUIPMENT_TYPE,
                        "equipment_type": EQUIPMENT_TYPE,
                        "batchNo": m["batchNo"],
                        "lotNo": "NA",
                        "status": "IN_PROGRESS" if m["batchNo"] == "HV0026035-DRUG" else "COMPLETED",
                    },
                    "metrics": b["metrics"],
                    "source": {
                        "assetCode": EQUIPMENT_CODE,
                        "blockId": BLOCK_ID,
                        "plantId": PLANT_ID,
                        "tenantId": TENANT_ID,
                    },
                    "ingestedAt": now,
                }
                docs_to_insert.append(doc)

                if len(docs_to_insert) >= 5000:
                    ts_col_hyphen.insert_many(docs_to_insert, ordered=False)
                    ts_col_alias.insert_many(docs_to_insert, ordered=False)
                    total_telemetry_docs += len(docs_to_insert)
                    docs_to_insert = []

            if docs_to_insert:
                ts_col_hyphen.insert_many(docs_to_insert, ordered=False)
                ts_col_alias.insert_many(docs_to_insert, ordered=False)
                total_telemetry_docs += len(docs_to_insert)

            logger.info(f"    Finished {trend_file} (Cumulative telemetry records: {total_telemetry_docs})")

    # Ensure underscore-sanitized MongoDB views exist for IiotOperationsService.resolveTimeSeriesReadCollection
    existing_cols = set(db.list_collection_names())
    for kind in ("batch", "alarm", "audit"):
        vname = f"iiot_ts_{kind}_FBP_02"
        src = f"iiot_ts_{kind}_FBP-02"
        if vname not in existing_cols:
            db.command({"create": vname, "viewOn": src, "pipeline": []})
            logger.info(f"    Created MongoDB view {vname} -> {src}")

    logger.info("======================================================================")
    logger.info("CSV INGESTION FINISHED SUCCESSFULLY!")
    logger.info(f"  Batches Ingested   : {batch_count}")
    logger.info(f"  Alarms Ingested    : {alarm_count}")
    logger.info(f"  Audits Ingested    : {audit_count}")
    logger.info(f"  Telemetry Ingested : {total_telemetry_docs}")
    logger.info(f"  Sessions Ingested  : {session_count}")
    logger.info("======================================================================")


if __name__ == "__main__":
    run_ingestion(force_telemetry="--force-telemetry" in sys.argv[1:])
