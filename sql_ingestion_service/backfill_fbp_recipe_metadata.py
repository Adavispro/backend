#!/usr/bin/env python3
"""
Extract Recipe Created, Recipe Changed, and Recipe Authorized from the Glatt
BatchReports PDFs and backfill them into MongoDB iiot_batch_summary for FBP-02.
"""

import glob
import re
import subprocess
from pathlib import Path
from pymongo import MongoClient, UpdateOne

PDF_DIR = Path("/home/shan/Development/adavis source/pb-2 fbp-2/BatchReports 2026-11-03 07;00;06 (Full)")
MONGO_URI = "mongodb://admin:Admin123!@localhost:37017/adavis_platform?authSource=admin"


def parse_pdf_header(pdf_path: Path) -> dict | None:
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
    }


def main() -> None:
    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    ops = []
    parsed = 0
    for pdf in pdfs:
        info = parse_pdf_header(pdf)
        if not info:
            continue
        parsed += 1
        fields = {}
        if info["recipeCreated"]:
            fields["recipeCreated"] = info["recipeCreated"]
        if info["recipeChanged"]:
            fields["recipeChanged"] = info["recipeChanged"]
        if info["recipeAuthorized"]:
            fields["recipeAuthorized"] = info["recipeAuthorized"]
        if fields:
            ops.append(
                UpdateOne(
                    {"equipmentCode": "FBP-02", "batchNo": info["batchNo"]},
                    {"$set": fields},
                )
            )

    client = MongoClient(MONGO_URI)
    db = client["adavis_platform"]
    res = db.iiot_batch_summary.bulk_write(ops, ordered=False) if ops else None
    print(f"Parsed {parsed} PDFs, bulk_write ops={len(ops)}")
    if res:
        print(f"MongoDB iiot_batch_summary: matched={res.matched_count}, modified={res.modified_count}")
    sample = db.iiot_batch_summary.find_one(
        {"equipmentCode": "FBP-02", "batchNo": "HV0026034-DRUG"},
        {"_id": 0, "batchNo": 1, "recipeCreated": 1, "recipeChanged": 1, "recipeAuthorized": 1},
    )
    print("HV0026034-DRUG:", sample)


if __name__ == "__main__":
    main()
