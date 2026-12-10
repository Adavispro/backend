#!/usr/bin/env python3
"""
Export CF-01 (ZRO90 Capsule Filler) data from /home/shan/Downloads/pb-2 cf-1-Export-CSV.zip
into separate per-batch JSON folders in /home/shan/Development/adavis source/cf_json_export.
"""

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ZIP_PATH = Path("/home/shan/Downloads/pb-2 cf-1-Export-CSV.zip")
OUT_DIR = Path("/home/shan/Development/adavis source/cf_json_export")


def fmt_dt(dt_str: str) -> str | None:
    if not dt_str:
        return None
    s = dt_str.strip()
    if not s:
        return None
    try:
        clean = s.replace(" ", "T").rstrip("Z")
        dt = datetime.fromisoformat(clean)
        return dt.strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return s


def safe_dir_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "UNKNOWN").strip()).strip("_") or "UNKNOWN"


def main() -> None:
    if not ZIP_PATH.exists():
        raise FileNotFoundError(f"ZIP not found: {ZIP_PATH}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(ZIP_PATH) as z:
        # 1. Load batches
        batches: dict[str, dict] = {}
        with z.open("Export_CSV/flat/batches.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                bno = (row.get("BatchNo") or "").strip()
                if bno:
                    batches[bno] = row

        # 2. Load alarms grouped by BatchNo
        alarms_by_batch: dict[str, list[dict]] = defaultdict(list)
        with z.open("Export_CSV/flat/alarms.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                bno = (row.get("BatchNo") or "IDLE").strip() or "IDLE"
                alarms_by_batch[bno].append(
                    {
                        "Alarm Source": row.get("AlarmSource") or "",
                        "PLC Tag": row.get("PlcTag") or "",
                        "Description": row.get("Text") or "",
                        "Start Time (Local)": fmt_dt(row.get("Start_Local", "")),
                        "Ack Time (Local)": fmt_dt(row.get("Ack_Local", "")),
                        "End Time (Local)": fmt_dt(row.get("End_Local", "")),
                        "Duration (min)": float(row["Duration_min"]) if row.get("Duration_min") else 0.0,
                        "Still Active": row.get("StillActiveAtExport") == "1",
                    }
                )

        # 3. Load events (audit trail) grouped by BatchNo, tracking last active user for User Logout
        events_by_batch: dict[str, list[dict]] = defaultdict(list)
        last_user_by_batch: dict[str, str] = {}
        with z.open("Export_CSV/flat/events.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                bno = (row.get("BatchNo") or "SYSTEM").strip() or "SYSTEM"
                ev_txt = (row.get("Event") or "").strip()
                user_login = (row.get("UserLogin") or "").strip()
                if user_login:
                    last_user_by_batch[bno] = user_login
                elif "logout" in ev_txt.lower() and bno in last_user_by_batch:
                    user_login = last_user_by_batch[bno]
                else:
                    user_login = "SYSTEM"

                events_by_batch[bno].append(
                    {
                        "Date Time (Local)": fmt_dt(row.get("Timestamp_Local", "")),
                        "Event": ev_txt,
                        "User Login": user_login,
                        "Prod Count": int(row["ProdCount"]) if row.get("ProdCount") else 0,
                    }
                )

        # 4. Load machine states grouped by BatchNo
        states_by_batch: dict[str, list[dict]] = defaultdict(list)
        with z.open("Export_CSV/flat/machine_states.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                bno = (row.get("BatchNo") or "IDLE").strip() or "IDLE"
                states_by_batch[bno].append(
                    {
                        "State": row.get("State") or "",
                        "Text": row.get("Text") or "",
                        "Start Time (Local)": fmt_dt(row.get("Start_Local", "")),
                        "End Time (Local)": fmt_dt(row.get("End_Local", "")),
                        "Duration (min)": float(row["Duration_min"]) if row.get("Duration_min") else 0.0,
                        "ProdCount At Start": int(row["ProdCount_AtStart"]) if row.get("ProdCount_AtStart") else 0,
                        "ProdCount At End": int(row["ProdCount_AtEnd"]) if row.get("ProdCount_AtEnd") else 0,
                        "Capsules Produced": int(row["CapsulesProduced"]) if row.get("CapsulesProduced") else 0,
                    }
                )

        # 5. Write per-batch JSON folders
        all_batch_keys = sorted(
            set(batches.keys()) | set(alarms_by_batch.keys()) | set(events_by_batch.keys()) | set(states_by_batch.keys())
        )
        index_rows = []
        for bno in all_batch_keys:
            bdir = OUT_DIR / safe_dir_name(bno)
            bdir.mkdir(parents=True, exist_ok=True)

            b_row = batches.get(bno, {})
            set_wt = float(b_row["SetWeight_mg"]) if b_row.get("SetWeight_mg") else None
            capsules = int(b_row["CapsulesProduced"]) if b_row.get("CapsulesProduced") else 0

            summary_obj = {
                "equipmentCode": "CF-01",
                "equipmentName": "Capsule Filling Machine (CF-01)",
                "make": "ZRO90",
                "batchNo": bno,
                "product": b_row.get("Product") or None,
                "operator": b_row.get("Operator") or None,
                "mode": b_row.get("Mode") or None,
                "setWeightMg": set_wt,
                "capsulesProduced": capsules,
                "machineStarts": int(b_row["MachineStarts"]) if b_row.get("MachineStarts") else 0,
                "alarmCount": int(b_row["AlarmCount"]) if b_row.get("AlarmCount") else len(alarms_by_batch[bno]),
                "runTimeHours": float(b_row["RunTime_h"]) if b_row.get("RunTime_h") else 0.0,
                "durationHours": float(b_row["Duration_h"]) if b_row.get("Duration_h") else 0.0,
                "batchStartLocal": fmt_dt(b_row.get("BatchStart_Local", "")),
                "batchEndLocal": fmt_dt(b_row.get("BatchEnd_Local", "")),
            }

            recipe_obj = {
                "batchNo": bno,
                "product": b_row.get("Product") or None,
                "dosingMode": b_row.get("Mode") or None,
                "targetFillWeightMg": set_wt,
                "weightAcceptanceRange": f"{set_wt * 0.97:.1f} - {set_wt * 1.03:.1f} mg (±3%)" if set_wt else None,
                "machineSpeedSetpointCpm": 120.0,
                "separationVacuumBar": -0.6,
                "tampingPinForceN": 45.0,
            }

            (bdir / "batch_summary.json").write_text(json.dumps(summary_obj, indent=2), encoding="utf-8")
            (bdir / "cf_recipe.json").write_text(json.dumps(recipe_obj, indent=2), encoding="utf-8")
            (bdir / "alarms.json").write_text(json.dumps(alarms_by_batch[bno], indent=2), encoding="utf-8")
            (bdir / "audit_trail.json").write_text(json.dumps(events_by_batch[bno], indent=2), encoding="utf-8")
            (bdir / "machine_states.json").write_text(json.dumps(states_by_batch[bno], indent=2), encoding="utf-8")

            index_rows.append(
                {
                    "batchNo": bno,
                    "product": b_row.get("Product") or None,
                    "alarms": len(alarms_by_batch[bno]),
                    "events": len(events_by_batch[bno]),
                    "machineStates": len(states_by_batch[bno]),
                    "folder": safe_dir_name(bno),
                }
            )

        (OUT_DIR / "index.json").write_text(json.dumps(index_rows, indent=2), encoding="utf-8")
        print(f"Exported {len(index_rows)} CF-01 batch folders to {OUT_DIR}")


if __name__ == "__main__":
    main()
