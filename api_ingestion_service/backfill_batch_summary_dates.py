"""
Non-destructive backfill script for iiot_batch_summary start/end dates.

Reads Batch_Info API response JSON files for the 4 API-ingested equipment
(MB003/RMG, MB004/FBD, MB005/Blender, MB041/AutoCoater), parses BatchStartDate
and BatchEndDate as IST -> UTC using core.cleaner.clean_batch_info_row, and
updates matching stageStartAt / stageEndAt + batchStartAt / batchEndAt in
iiot_batch_summary WITHOUT deleting any batches, approvals, or history.

Usage:
  python3 backfill_batch_summary_dates.py --dry-run \
    --rmg "/path/to/RMG - MB003 - 10094" \
    --fbd "/path/to/FBD - MB004 - 10110" \
    --blender "/path/to/Blender - MB005 - 10012" \
    --coater "/path/to/AutoCoater-MB041-10021"

  # To apply changes to MongoDB:
  python3 backfill_batch_summary_dates.py --apply ...
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core.cleaner import clean_batch_info_row  # noqa: E402


EQUIPMENT_STAGE_MAP: Dict[str, Tuple[str, str]] = {
    "MB003": ("RMG", "Granulation"),
    "MB004": ("FBD", "Drying"),
    "MB005": ("BLE", "Blending"),
    "MB041": ("COAT", "Coating"),
}


def load_mongo_settings(config_path: Optional[str]) -> Tuple[str, str]:
    env_path = Path(__file__).resolve().parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)

    cfg: Dict[str, Any] = {}
    cfg_file = Path(config_path) if config_path else Path(__file__).resolve().parent / "config" / "ingestion_config.json"
    if cfg_file.exists():
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))

    mongo_cfg = cfg.get("mongodb", {})
    mongo_uri = os.getenv("MONGO_URI") or mongo_cfg.get("uri") or ""
    db_name = os.getenv("MONGO_DB_NAME") or mongo_cfg.get("database") or "adavis_platform"
    if not mongo_uri:
        raise RuntimeError("MONGO_URI is not configured in .env or ingestion_config.json")
    return mongo_uri, db_name


def parse_api_file(file_path: str) -> List[Dict[str, Any]]:
    raw = json.loads(Path(file_path).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    return [clean_batch_info_row(row) for row in raw if isinstance(row, dict)]


def stage_matches(stg: Dict[str, Any], eq_code: str, eq_type: str) -> bool:
    return (
        str(stg.get("equipmentCode") or "").upper() == eq_code
        or str(stg.get("equipmentId") or "").upper() == eq_code
        or str(stg.get("equipmentType") or "").upper() == eq_type
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill iiot_batch_summary stage/batch dates from Batch_Info API responses.")
    parser.add_argument("--config", type=str, default=None, help="Path to ingestion_config.json")
    parser.add_argument("--rmg", type=str, default=None, help="Path to MB003 (RMG) Batch_Info JSON")
    parser.add_argument("--fbd", type=str, default=None, help="Path to MB004 (FBD) Batch_Info JSON")
    parser.add_argument("--blender", type=str, default=None, help="Path to MB005 (Blender) Batch_Info JSON")
    parser.add_argument("--coater", type=str, default=None, help="Path to MB041 (AutoCoater) Batch_Info JSON")
    parser.add_argument("--apply", action="store_true", help="Write updates to MongoDB (omit for dry-run)")
    parser.add_argument("--dry-run", action="store_true", help="Preview updates without writing to MongoDB")
    args = parser.parse_args()

    dry_run = not args.apply
    file_map = {
        "MB003": args.rmg,
        "MB004": args.fbd,
        "MB005": args.blender,
        "MB041": args.coater,
    }
    provided = {k: v for k, v in file_map.items() if v}
    if not provided:
        parser.error("Provide at least one of --rmg, --fbd, --blender, --coater")

    mongo_uri, db_name = load_mongo_settings(args.config)
    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000)
    col = client[db_name]["iiot_batch_summary"]

    total_rows = 0
    matched_docs = 0
    updated_docs = 0

    for eq_code, file_path in provided.items():
        eq_type, _ = EQUIPMENT_STAGE_MAP[eq_code]
        rows = parse_api_file(file_path)
        print(f"[{eq_code}] Loaded {len(rows)} rows from {file_path}")

        for row in rows:
            total_rows += 1
            batch_no = row["batch_no"]
            lot_no = row["lot_no"]
            start_dt = row["start_time"]
            end_dt = row["end_time"]
            if not batch_no or start_dt is None:
                continue

            # Match batchNo + lotNo (or batchNo when lotNo is NA)
            query: Dict[str, Any] = {"batchNo": batch_no}
            if lot_no and lot_no != "NA":
                query["lotNo"] = lot_no

            docs = list(col.find(query))
            for doc in docs:
                matched_docs += 1
                stages = list(doc.get("stages") or [])
                changed = False
                for stg in stages:
                    if stage_matches(stg, eq_code, eq_type):
                        if stg.get("stageStartAt") != start_dt:
                            stg["stageStartAt"] = start_dt
                            changed = True
                        if end_dt is not None and stg.get("stageEndAt") != end_dt:
                            stg["stageEndAt"] = end_dt
                            changed = True

                if not changed:
                    continue

                all_starts = [s.get("stageStartAt") for s in stages if s.get("stageStartAt") is not None]
                all_ends = [s.get("stageEndAt") for s in stages if s.get("stageEndAt") is not None]
                new_batch_start = min(all_starts) if all_starts else doc.get("batchStartAt")
                new_batch_end = max(all_ends) if all_ends else doc.get("batchEndAt")

                updated_docs += 1
                print(
                    f"  {'[DRY-RUN]' if dry_run else '[APPLY]'} {eq_code} batch={batch_no} lot={doc.get('lotNo')}: "
                    f"stageStartAt={start_dt} stageEndAt={end_dt} | batchStartAt={new_batch_start} batchEndAt={new_batch_end}"
                )
                if not dry_run:
                    col.update_one(
                        {"_id": doc["_id"]},
                        {
                            "$set": {
                                "stages": stages,
                                "batchStartAt": new_batch_start,
                                "batchEndAt": new_batch_end,
                                "updatedAt": datetime.now(timezone.utc),
                            }
                        },
                    )

    print(
        f"Summary ({'DRY-RUN' if dry_run else 'APPLIED'}): "
        f"rows={total_rows}, matched_docs={matched_docs}, updated_docs={updated_docs}"
    )


if __name__ == "__main__":
    main()
