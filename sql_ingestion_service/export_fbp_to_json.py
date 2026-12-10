#!/usr/bin/env python3
"""
Export FBP-02 (Glatt MEGAVIEW) data from /home/shan/Downloads/Export_CSV.zip
into separate per-batch JSON folders matching the ADAVIS extracted JSON format.
"""

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ZIP_PATH = Path("/home/shan/Downloads/Export_CSV.zip")
OUT_DIR = Path("/home/shan/Development/adavis source/fbp_json_export")


def fmt_dt(dt_str: str) -> str | None:
    if not dt_str:
        return None
    s = dt_str.strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace(" ", "T").rstrip("Z"))
        return dt.strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return s


def safe_dir_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "UNKNOWN").strip()).strip("_") or "UNKNOWN"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(ZIP_PATH) as z:
        # 1. Load recent batches (>= 2026-09-01, matching the trend/alarm/event window)
        batches: dict[str, dict] = {}
        with z.open("Export_CSV/flat/batches.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                if (row.get("Open_Local") or "") >= "2026-09-01":
                    batches[row["BatchHistoryId"]] = row

        # 2. Load alarms grouped by BatchHistoryId
        alarms_by_batch: dict[str, list[dict]] = defaultdict(list)
        with z.open("Export_CSV/flat/alarms.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                bid = (row.get("BatchHistoryId") or "").strip()
                if bid in batches:
                    alarms_by_batch[bid].append(
                        {
                            "Alarm No": row.get("AlarmNo"),
                            "Alarm SubNo": row.get("AlarmSubNo"),
                            "Description": row.get("AlarmText"),
                            "Alarm Group": row.get("AlarmGroup"),
                            "Coming Time": fmt_dt(row.get("Coming_Local", "")),
                            "Ack Time": fmt_dt(row.get("ComingAck_Local", "")),
                            "Ack By": row.get("ComingAckBy") or None,
                            "Going Time": fmt_dt(row.get("Going_Local", "")),
                            "Going Ack By": row.get("GoingAckBy") or None,
                            "Active Minutes": float(row["ActiveMinutes"]) if row.get("ActiveMinutes") else 0.0,
                            "Step": row.get("StepName") or None,
                        }
                    )

        # 3. Load events (audit trail) grouped by BatchHistoryId
        events_by_batch: dict[str, list[dict]] = defaultdict(list)
        with z.open("Export_CSV/flat/events.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                bid = (row.get("BatchHistoryId") or "").strip()
                if bid in batches:
                    param = (row.get("Parameter") or "").strip()
                    ev_txt = (row.get("EventText") or "").strip()
                    desc = f"{ev_txt}: {param}" if param else ev_txt
                    events_by_batch[bid].append(
                        {
                            "Date Time": fmt_dt(row.get("Timestamp_Local", "")),
                            "Description": desc,
                            "Old Value": row.get("OldValue") or "-",
                            "New Value": row.get("NewValue") or "-",
                            "Reason": row.get("StepName") or "-",
                            "User Name": f"{row.get('UserLogin') or ''} ({row.get('UserName') or ''})".strip(),
                        }
                    )

        # 4. Load recipe/batch parameters grouped by BatchHistoryId
        params_by_batch: dict[str, list[dict]] = defaultdict(list)
        with z.open("Export_CSV/flat/batch_parameters.csv") as f:
            for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                bid = (row.get("BatchHistoryId") or "").strip()
                if bid in batches:
                    p = (row.get("Parameter") or "").strip()
                    vt = (row.get("ValueType") or "").strip()
                    unit = (row.get("Unit") or "").strip()
                    val = (row.get("Value") or "").strip()
                    params_by_batch[bid].append(
                        {
                            "Parameter": f"{p} ({vt})" if vt else p,
                            "value": f"{val} {unit}".strip() if unit else val,
                        }
                    )

        # 5. Load trend values pivoted by (BatchHistoryId, Timestamp_Local)
        trends_by_batch: dict[str, dict[str, dict]] = defaultdict(dict)
        min_max_tracker: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        for trend_file in [
            "Export_CSV/flat/trend_values_202609.csv",
            "Export_CSV/flat/trend_values_202610.csv",
            "Export_CSV/flat/trend_values_202611.csv",
        ]:
            with z.open(trend_file) as f:
                for row in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                    bid = (row.get("BatchHistoryId") or "").strip()
                    if bid not in batches:
                        continue
                    ts = fmt_dt(row.get("Timestamp_Local", "")) or ""
                    tag = (row.get("TagName") or "").strip()
                    vt = (row.get("ValueType") or "").strip()
                    unit = (row.get("Unit") or "").strip()
                    col_key = f"{tag} ({vt})" if vt == "Set Point" else tag
                    try:
                        val = round(float(row["Value"]), 4)
                    except (ValueError, TypeError):
                        continue

                    if ts not in trends_by_batch[bid]:
                        trends_by_batch[bid][ts] = {"TIME": ts}
                        if row.get("StepName"):
                            trends_by_batch[bid][ts]["Step"] = row["StepName"]
                    trends_by_batch[bid][ts][col_key] = val

                    mm_key = f"{col_key} ({unit})" if unit else col_key
                    min_max_tracker[bid][mm_key].append(val)

        # 6. Write per-batch JSON files
        written = 0
        for bid, b in batches.items():
            bnum = b.get("BatchNumber") or "UNKNOWN"
            bdir = OUT_DIR / f"{safe_dir_name(bnum)}_{bid}"
            bdir.mkdir(parents=True, exist_ok=True)

            dur_h = float(b["Duration_h"]) if b.get("Duration_h") else None
            batch_summary = [
                {
                    "Batch Number": bnum,
                    "Batch History Id": bid,
                    "Lot Number": None,
                    "Product Name": b.get("RecipeName") or None,
                    "Recipe Name": b.get("RecipeName") or None,
                    "Recipe Version": b.get("RecipeVersion") or None,
                    "Process": b.get("Process") or None,
                    "Start Time": fmt_dt(b.get("Open_Local", "")),
                    "End Time": fmt_dt(b.get("Close_Local", "")),
                    "Batch Duration in Hours": dur_h,
                    "Opened By": b.get("OpenedBy") or None,
                    "Closed By": b.get("ClosedBy") or None,
                }
            ]
            machine_summary = [
                {
                    "Equipment Name": "FLUID BED PROCESSOR",
                    "Equipment ID": "FBP-02",
                    "Scada Node": b.get("ScadaNode") or "CN015179",
                    "Make": "GLATT MEGAVIEW",
                    "Block": "PB2",
                }
            ]
            op_data = [
                trends_by_batch[bid][ts]
                for ts in sorted(trends_by_batch.get(bid, {}).keys())
            ]
            min_max = [
                {"Parameter": k, "MIN": min(vals), "MAX": max(vals)}
                for k, vals in min_max_tracker.get(bid, {}).items()
                if vals
            ]

            files = {
                "batch_summary.json": batch_summary,
                "machine_summary.json": machine_summary,
                "fbd_operational_data.json": op_data,
                "fbd_recipe.json": params_by_batch.get(bid, []),
                "fbd_min_max.json": min_max,
                "audit_trail.json": events_by_batch.get(bid, []),
                "alarms.json": alarms_by_batch.get(bid, []),
            }
            for fname, payload in files.items():
                (bdir / fname).write_text(
                    json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
                )
            written += 1

        print(f"Exported {written} batch folders to {OUT_DIR}")


if __name__ == "__main__":
    main()
