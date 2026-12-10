"""
Zenon .ARX (Archive Data File) Dynamic Parser.
Extracts time-series sensor measurements, summary parameters, and report data.
Decodes 24-byte binary record structures without hardcoded channel counts.
"""

import os
import struct
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple

from models.measurement import ProcessMeasurement

logger = logging.getLogger("adavis.zenon.arx_parser")


def parse_arx_header(filepath: str) -> Optional[Dict[str, Any]]:
    """
    Parses the header block of any Zenon .ARX archive.
    
    Returns:
        Dict with archive_name, archive_type, batch_name, start_ts, end_ts.
    """
    if not os.path.exists(filepath):
        return None

    try:
        with open(filepath, "rb") as f:
            data = f.read(256)

        if len(data) < 149:
            return None

        # Archive identifier at offset 8 (fixed 30 bytes in Zenon SCADA)
        arch_name = data[8:38].decode("utf-16le", errors="ignore").rstrip("\x00")

        # Archive type string
        pos = 38
        tlen = struct.unpack("<H", data[pos : pos + 2])[0]
        pos += 2
        arch_type = data[pos : pos + tlen * 2].decode("utf-16le", errors="ignore").rstrip("\x00")
        pos += tlen * 2

        # Reserved / flags (8 bytes)
        pos += 8

        # Timestamps: start_ts (4 bytes) + end_ts (4 bytes)
        st_ts, et_ts = struct.unpack("<II", data[pos : pos + 8])
        pos += 8

        # Batch name length and string
        blen = struct.unpack("<H", data[pos : pos + 2])[0]
        pos += 2
        batch_name = data[pos : pos + blen].decode("utf-16le", errors="ignore").rstrip("\x00").strip()

        return {
            "archive_name": arch_name,
            "archive_type": arch_type,
            "batch_name": batch_name,
            "start_timestamp": st_ts if 1500000000 < st_ts < 2200000000 else None,
            "end_timestamp": et_ts if 1500000000 < et_ts < 2200000000 else None,
        }
    except Exception as ex:
        logger.debug("Could not parse ARX header for %s: %s", filepath, ex)
        return None


def parse_arx_measurements(
    filepath: str,
    header_offset: Optional[int] = None,
    parameter_map: Optional[Dict[int, str]] = None,
) -> List[ProcessMeasurement]:
    """
    Dynamically extracts all 24-byte process measurements from a Zenon .ARX file.
    
    Structure of each record (24 bytes):
      - 2 bytes: record flag/prefix
      - 2 bytes uint16: variable index (channel)
      - 4 bytes uint32: unix timestamp in seconds
      - 4 bytes uint32: milliseconds
      - 8 bytes float64: process value (IEEE 754 double)
      - 4 bytes uint32: Zenon status word
    """
    if not os.path.exists(filepath):
        return []

    try:
        with open(filepath, "rb") as f:
            data = f.read()

        if len(data) < 149:
            return []

        best_start = None

        if header_offset is not None and header_offset < len(data):
            best_start = header_offset
        else:
            # Dynamically detect measurement offset matching 24-byte alignment
            for offset in range(149, min(len(data), 3000)):
                if (len(data) - offset) % 24 == 0:
                    if offset + 24 <= len(data):
                        ts = struct.unpack("<I", data[offset + 4 : offset + 8])[0]
                        # Valid timestamp window: 2020 to 2040
                        if 1577836800 < ts < 2208988800:
                            best_start = offset
                            break

            # Fallback scan across file
            if best_start is None:
                for offset in range(149, len(data) - 24):
                    ts = struct.unpack("<I", data[offset + 4 : offset + 8])[0]
                    if 1577836800 < ts < 2208988800:
                        best_start = offset
                        break

        if best_start is None:
            return []

        measurements = []
        n_recs = (len(data) - best_start) // 24

        for i in range(n_recs):
            chunk = data[best_start + i * 24 : best_start + (i + 1) * 24]
            _, var_idx, ts, ms, val, status = struct.unpack("<2s H I I d I", chunk)

            if 1577836800 < ts < 2208988800:
                dt = datetime.fromtimestamp(ts)
                clean_val = round(val, 6) if abs(val) < 1e12 else val
                param_name = parameter_map.get(var_idx) if parameter_map else None

                measurements.append(
                    ProcessMeasurement(
                        timestamp=dt.strftime("%Y-%m-%d %H:%M:%S"),
                        unix_timestamp=ts,
                        milliseconds=ms,
                        variable_index=var_idx,
                        variable_name=param_name,
                        value=clean_val,
                        status_hex=hex(status),
                    )
                )

        return measurements

    except Exception as ex:
        logger.error("Error parsing ARX measurements in %s: %s", filepath, ex, exc_info=True)
        return []
