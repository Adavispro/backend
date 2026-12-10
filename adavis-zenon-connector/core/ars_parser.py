"""
Zenon .ARS (Archive Server Batch Metadata) Parser.
Extracts batch identity, product recipe, operator, and production timestamps.
"""

import os
import struct
import hashlib
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

from models.batch import BatchMetadata

logger = logging.getLogger("adavis.zenon.ars_parser")


def compute_file_sha256(filepath: str) -> str:
    """Computes SHA-256 checksum of an archive file for 21 CFR Part 11 data integrity."""
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def parse_ars_file(filepath: str, equipment_id: str = "UNKNOWN") -> Optional[BatchMetadata]:
    """
    Parses a single Zenon .ARS batch archive metadata file.
    
    Args:
        filepath: Full path to the .ARS file.
        equipment_id: Machine identifier (e.g. CF-02).
        
    Returns:
        BatchMetadata object or None if file is empty or non-batch archive.
    """
    if not os.path.exists(filepath):
        logger.warning("ARS file not found: %s", filepath)
        return None

    try:
        with open(filepath, "rb") as f:
            data = f.read()

        if len(data) <= 33:
            return None

        # Archive Identifier in header
        archive_id = data[3:33].decode("utf-16le", errors="ignore").strip("\x00")
        pos = 33
        fields = []

        while pos < len(data):
            if pos + 7 > len(data):
                break
            flag = data[pos]
            if flag == 1:
                _, slen = struct.unpack("<IH", data[pos + 1 : pos + 7])
                pos += 7
                s = data[pos : pos + slen * 2].decode("utf-16le", errors="ignore")
                fields.append(s.strip())
                pos += slen * 2
            else:
                pos += 1

        if len(fields) < 5:
            logger.debug("File %s had fewer than 5 fields (%d)", filepath, len(fields))
            return None

        operator = fields[0]
        start_time_raw = fields[1]
        end_time_raw = fields[2]
        recipe = fields[3]
        batch_id = fields[4]

        # Convert timestamps (%d.%m.%Y %H:%M:%S)
        st_ts, st_iso = None, start_time_raw
        try:
            st_dt = datetime.strptime(start_time_raw, "%d.%m.%Y %H:%M:%S")
            st_ts = int(st_dt.timestamp())
            st_iso = st_dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass

        et_ts, et_iso = None, end_time_raw
        try:
            et_dt = datetime.strptime(end_time_raw, "%d.%m.%Y %H:%M:%S")
            et_ts = int(et_dt.timestamp())
            et_iso = et_dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass

        duration_sec = (et_ts - st_ts) if (et_ts and st_ts) else None
        duration_fmt = None
        if duration_sec is not None and duration_sec >= 0:
            h = duration_sec // 3600
            m = (duration_sec % 3600) // 60
            s = duration_sec % 60
            duration_fmt = f"{h:02d}h {m:02d}m {s:02d}s"

        checksum = compute_file_sha256(filepath)

        return BatchMetadata(
            batch_id=batch_id,
            equipment_id=equipment_id,
            equipment_type="CAPSULE_FILLER" if "capsule" in recipe.lower() else "GENERAL",
            product_recipe=recipe,
            operator=operator,
            start_time=st_iso,
            end_time=et_iso,
            start_timestamp=st_ts,
            end_timestamp=et_ts,
            duration_seconds=duration_sec,
            duration_formatted=duration_fmt,
            status="COMPLETED",
            archive_id=archive_id,
            source_file=str(Path(filepath).resolve()),
            checksum_sha256=checksum,
        )

    except Exception as ex:
        logger.error("Failed to parse ARS file %s: %s", filepath, ex, exc_info=True)
        return None


def parse_all_ars_batches(directory: str, equipment_id: str = "UNKNOWN") -> List[BatchMetadata]:
    """Finds and parses all .ARS batch archives in a Zenon runtime directory."""
    batches = []
    ars_files = sorted(Path(directory).glob("*.ARS"))
    for f in ars_files:
        if f.name.upper() == "AS.ARS" or f.name.upper() == "RP.ARS":
            continue  # Default active placeholders
        parsed = parse_ars_file(str(f), equipment_id=equipment_id)
        if parsed and parsed.batch_id:
            batches.append(parsed)

    logger.info("Discovered and parsed %d batch archives from %s", len(batches), directory)
    return batches
