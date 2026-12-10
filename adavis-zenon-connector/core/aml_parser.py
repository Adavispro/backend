"""
Zenon .AML (Alarm Message List) Parser.
Extracts machine alarms, error conditions, and stoppage events.
Decodes 409-byte binary records containing alarm tag IDs and occurrence timestamps.
"""

import os
import struct
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from models.alarm import AlarmRecord

logger = logging.getLogger("adavis.zenon.aml_parser")

AML_HEADER_SIZE = 256
AML_RECORD_SIZE = 409


def parse_aml_file(
    filepath: str,
    start_ts: Optional[int] = None,
    end_ts: Optional[int] = None,
    batch_id: Optional[str] = None,
) -> List[AlarmRecord]:
    """
    Parses a single Zenon .AML alarm archive file.
    
    Args:
        filepath: Full path to .AML file.
        start_ts: Optional start timestamp filter.
        end_ts: Optional end timestamp filter.
        batch_id: Optional batch ID to attach to parsed alarms.
        
    Returns:
        List of AlarmRecord objects.
    """
    if not os.path.exists(filepath):
        return []

    try:
        with open(filepath, "rb") as f:
            data = f.read()

        if len(data) < AML_HEADER_SIZE:
            return []

        alarms = []
        n_recs = (len(data) - AML_HEADER_SIZE) // AML_RECORD_SIZE

        for r in range(n_recs):
            rec = data[AML_HEADER_SIZE + r * AML_RECORD_SIZE : AML_HEADER_SIZE + (r + 1) * AML_RECORD_SIZE]
            var_id = struct.unpack("<I", rec[:4])[0]
            ts = struct.unpack("<I", rec[20:24])[0]
            ms = struct.unpack("<I", rec[24:28])[0]

            if not (1577836800 < ts < 2208988800):
                continue

            if start_ts is not None and ts < start_ts:
                continue
            if end_ts is not None and ts > end_ts:
                continue

            dt = datetime.fromtimestamp(ts)
            alarms.append(
                AlarmRecord(
                    timestamp=dt.strftime("%Y-%m-%d %H:%M:%S"),
                    unix_timestamp=ts,
                    milliseconds=ms,
                    alarm_variable_id=var_id,
                    alarm_variable_hex=hex(var_id),
                    batch_id=batch_id,
                )
            )

        return alarms

    except Exception as ex:
        logger.error("Error reading AML file %s: %s", filepath, ex, exc_info=True)
        return []


def parse_aml_directory(
    directory: str,
    start_ts: Optional[int] = None,
    end_ts: Optional[int] = None,
    batch_id: Optional[str] = None,
) -> List[AlarmRecord]:
    """Scans and extracts alarms across all .AML files in a Zenon directory."""
    all_alarms = []
    aml_files = sorted(Path(directory).glob("*.AML"))
    for f in aml_files:
        alarms = parse_aml_file(str(f), start_ts=start_ts, end_ts=end_ts, batch_id=batch_id)
        all_alarms.extend(alarms)

    all_alarms.sort(key=lambda x: (x.unix_timestamp, x.milliseconds))
    return all_alarms
