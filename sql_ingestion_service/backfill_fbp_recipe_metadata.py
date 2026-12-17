#!/usr/bin/env python3
"""
Extract Recipe Created, Recipe Changed, Recipe Authorized, and per-operation
Set Parameter & Alarm Limits (recipeOperations) from the Glatt BatchReports PDFs
and backfill them into MongoDB iiot_batch_summary for FBP-02.
"""

import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from pymongo import MongoClient, UpdateOne

DEFAULT_PDF_DIR = Path("/home/shan/Development/Office/adavis source/pb-2 fbp-2/BatchReports 2026-11-03 07;00;06 (Full)")
PDF_DIR = Path(os.getenv("FBP_REPORTS_PDF_DIR", str(DEFAULT_PDF_DIR)))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://admin:Admin123!@localhost:37017/adavis_platform?authSource=admin")
DB_NAME = os.getenv("MONGO_DB_NAME", "adavis_platform")


def parse_recipe_operations(txt: str) -> List[Dict[str, Any]]:
    """Parse per-operation parameter & alarm setpoints from Recipe Report pages."""
    ops: List[Dict[str, Any]] = []
    for page in txt.split("\x0c"):
        if "Recipe Report" not in page:
            continue
        lines = page.splitlines()
        i = 0
        while i < len(lines):
            line = lines[i]
            if "Parameter Name" in line and "Lo-Alarm" in line and "Hi-Alarm" in line:
                step_name = ""
                for j in range(i - 1, -1, -1):
                    cand = lines[j].strip()
                    if cand:
                        step_name = cand
                        break

                u_idx = line.index("Unit")
                sp_idx = line.index("Setpoint")
                sf_idx = line.index("Safety")
                lo_idx = line.index("Lo-Alarm")
                hi_idx = line.index("Hi-Alarm")
                st_idx = line.index("Alarm Settling") if "Alarm Settling" in line else len(line) + 20

                centers = [
                    ("unit", u_idx + 2),
                    ("setpoint", sp_idx + 4),
                    ("safety", sf_idx + 3),
                    ("loAlarm", lo_idx + 11),
                    ("hiAlarm", hi_idx + 11),
                    ("settlingTime", st_idx + 9),
                ]

                params: List[Dict[str, str]] = []
                i += 1
                while i < len(lines):
                    row = lines[i]
                    stripped = row.strip()
                    if not stripped:
                        i += 1
                        continue
                    if ("Parameter Name" in row and "Trip Point" in row) or "Print Date/Time:" in row:
                        break
                    if stripped.startswith("No recipe parameters"):
                        i += 1
                        continue

                    name = row[:u_idx - 1].strip()
                    vals = {k: "" for k, _ in centers}
                    for m in re.finditer(r"\S+", row[u_idx - 1:]):
                        pos = (u_idx - 1) + (m.start() + m.end()) / 2.0
                        best_k = min(centers, key=lambda c: abs(c[1] - pos))[0]
                        vals[best_k] = (vals[best_k] + " " + m.group(0)).strip()
                    if name:
                        params.append({"name": name, **vals})
                    i += 1

                if step_name:
                    ops.append({"stepName": step_name, "params": params})
                continue
            i += 1
    return ops


def parse_pdf_report(pdf_path: Path) -> Optional[Dict[str, Any]]:
    txt = subprocess.check_output(["pdftotext", "-layout", str(pdf_path), "-"], text=True)
    head = "\n".join(txt.splitlines()[:45])

    m_batch = re.search(r"Batch Number:\s+([^\s\r\n]+)", head)
    if not m_batch:
        return None
    batch_no = m_batch.group(1).strip()

    def grab(label: str) -> str:
        m = re.search(rf"{re.escape(label)}:\s*(.+)", head)
        return m.group(1).strip() if m else ""

    return {
        "batchNo": batch_no,
        "recipeCreated": grab("Recipe Created"),
        "recipeChanged": grab("Recipe Changed"),
        "recipeAuthorized": grab("Recipe Authorized"),
        "recipeOperations": parse_recipe_operations(txt),
    }


def main() -> None:
    if not PDF_DIR.is_dir():
        print(f"FBP BatchReports PDF directory not found, skipping backfill: {PDF_DIR}")
        return

    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    ops = []
    parsed = 0
    for pdf in pdfs:
        info = parse_pdf_report(pdf)
        if not info:
            continue
        parsed += 1
        fields: Dict[str, Any] = {}
        if info["recipeCreated"]:
            fields["recipeCreated"] = info["recipeCreated"]
        if info["recipeChanged"]:
            fields["recipeChanged"] = info["recipeChanged"]
        if info["recipeAuthorized"]:
            fields["recipeAuthorized"] = info["recipeAuthorized"]
        if info["recipeOperations"]:
            fields["recipeOperations"] = info["recipeOperations"]
        if fields:
            ops.append(
                UpdateOne(
                    {"equipmentCode": "FBP-02", "batchNo": info["batchNo"]},
                    {"$set": fields},
                )
            )

    client = MongoClient(MONGO_URI)
    db = client[DB_NAME]
    res = db.iiot_batch_summary.bulk_write(ops, ordered=False) if ops else None
    print(f"Parsed {parsed} PDFs, bulk_write ops={len(ops)}")
    if res:
        print(f"MongoDB iiot_batch_summary: matched={res.matched_count}, modified={res.modified_count}")
    sample = db.iiot_batch_summary.find_one(
        {"equipmentCode": "FBP-02", "batchNo": "HV0026034-DRUG"},
        {"_id": 0, "batchNo": 1, "recipeCreated": 1, "recipeChanged": 1, "recipeAuthorized": 1, "recipeOperations": 1},
    )
    if sample:
        op_names = [op.get("stepName") for op in (sample.get("recipeOperations") or [])]
        print(
            "HV0026034-DRUG:",
            {
                "batchNo": sample.get("batchNo"),
                "recipeCreated": sample.get("recipeCreated"),
                "recipeAuthorized": sample.get("recipeAuthorized"),
                "recipeOperationsCount": len(op_names),
                "recipeOperationSteps": op_names,
            },
        )


if __name__ == "__main__":
    main()
