"""
Zenon .CEL (Chronological Event List / Audit Trail) Parser.
Complies with US FDA 21 CFR Part 11 electronic audit trail requirements.
Decodes 627-byte structured records containing operator actions and recipe executions.
"""

import os
import struct
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from models.audit_event import AuditEvent

logger = logging.getLogger("adavis.zenon.cel_parser")

CEL_HEADER_SIZE = 256
CEL_RECORD_SIZE = 627


def parse_cel_file(
    filepath: str,
    start_ts: Optional[int] = None,
    end_ts: Optional[int] = None,
    batch_id: Optional[str] = None,
) -> List[AuditEvent]:
    """
    Parses a single Zenon .CEL audit trail file.
    
    Args:
        filepath: Full path to .CEL file.
        start_ts: Optional start timestamp filter.
        end_ts: Optional end timestamp filter.
        batch_id: Optional batch ID to attach to parsed events.
        
    Returns:
        List of AuditEvent objects.
    """
    if not os.path.exists(filepath):
        return []

    try:
        with open(filepath, "rb") as f:
            data = f.read()

        if len(data) < CEL_HEADER_SIZE:
            return []

        events = []
        n_recs = (len(data) - CEL_HEADER_SIZE) // CEL_RECORD_SIZE

        for r in range(n_recs):
            rec = data[CEL_HEADER_SIZE + r * CEL_RECORD_SIZE : CEL_HEADER_SIZE + (r + 1) * CEL_RECORD_SIZE]
            ts = struct.unpack("<I", rec[20:24])[0]
            ms = struct.unpack("<I", rec[24:28])[0]

            # Validate timestamp bounds
            if not (1577836800 < ts < 2208988800):
                continue

            if start_ts is not None and ts < start_ts:
                continue
            if end_ts is not None and ts > end_ts:
                continue

            user = rec[220:260].decode("utf-16le", errors="ignore").split("\x00")[0].strip()
            station = rec[262:300].decode("utf-16le", errors="ignore").split("\x00")[0].strip()
            text = rec[371:550].decode("utf-16le", errors="ignore").split("\x00")[0].strip()

            # Classify event category
            lower_text = text.lower()
            category = "SYSTEM"
            if "modify spontaneous" in lower_text:
                category = "PARAM_CHANGE"
            elif "logged in" in lower_text or "logged out" in lower_text or "login" in lower_text:
                category = "SECURITY"
            elif "recipe" in lower_text:
                category = "RECIPE_EXECUTION"
            elif "batch" in lower_text:
                category = "BATCH_LIFECYCLE"

            dt = datetime.fromtimestamp(ts)
            events.append(
                AuditEvent(
                    timestamp=dt.strftime("%Y-%m-%d %H:%M:%S"),
                    unix_timestamp=ts,
                    milliseconds=ms,
                    user=user,
                    station=station,
                    event_description=text,
                    batch_id=batch_id,
                    event_category=category,
                )
            )

        return events

    except Exception as ex:
        logger.error("Error reading CEL file %s: %s", filepath, ex, exc_info=True)
        return []


def parse_cel_directory(
    directory: str,
    start_ts: Optional[int] = None,
    end_ts: Optional[int] = None,
    batch_id: Optional[str] = None,
) -> List[AuditEvent]:
    """Scans and extracts audit events across all .CEL files in a Zenon directory."""
    all_events = []
    cel_files = sorted(Path(directory).glob("*.CEL"))
    for f in cel_files:
        events = parse_cel_file(str(f), start_ts=start_ts, end_ts=end_ts, batch_id=batch_id)
        all_events.extend(events)

    all_events.sort(key=lambda x: (x.unix_timestamp, x.milliseconds))
    return all_events
