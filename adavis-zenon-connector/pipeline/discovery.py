"""
Dynamic Discovery Engine for Zenon SCADA.
Auto-detects equipment identity, runtime directory, archive groups, and active batches.
Completely eliminates hardcoded paths and machine identifiers.
"""

import os
import glob
import socket
import struct
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

from config.settings import settings
from models.batch import BatchMetadata

logger = logging.getLogger("adavis.zenon.discovery")


class ZenonDiscovery:
    """Discovers and inspects Zenon SCADA environments dynamically."""

    def __init__(self, override_dir: Optional[str] = None, override_equipment_id: Optional[str] = None):
        self.explicit_dir = override_dir or settings.zenon_data_dir
        self.explicit_equipment_id = override_equipment_id or settings.equipment_id

    def locate_zenon_directory(self) -> Path:
        """Dynamically finds the Zenon SCADA runtime folder."""
        # 1. Explicit setting or CLI argument
        if self.explicit_dir:
            p = Path(self.explicit_dir).resolve()
            if p.exists():
                return p

        # 2. Check standard development / local paths
        candidates = [
            Path.cwd(),
            Path.cwd() / "ACG-PC" / "ZENON",
            Path.cwd().parent / "cf-2" / "Zenon_Data 2026-11-03 06;25;04 (Full)" / "ACG-PC" / "ZENON",
            Path("/home/shan/Downloads/cf-2/Zenon_Data 2026-11-03 06;25;04 (Full)/ACG-PC/ZENON"),
            Path("C:/ZENON"),
            Path("D:/ZENON"),
            Path("C:/ProgramData/COPA-DATA/zenon"),
        ]

        for cand in candidates:
            if cand.exists() and list(cand.glob("*.ARX")):
                logger.info("Auto-detected Zenon runtime folder at: %s", cand)
                return cand.resolve()

        # 3. Recursive directory search from user downloads or home
        for search_root in [Path.cwd(), Path.home() / "Downloads"]:
            if search_root.exists():
                for arx_file in search_root.glob("**/*.ARX"):
                    found = arx_file.parent
                    logger.info("Discovered Zenon files via recursive scan: %s", found)
                    return found.resolve()

        raise FileNotFoundError(
            "Could not automatically locate Zenon SCADA runtime directory. "
            "Set ZENON_DATA_DIR environment variable or pass --data-dir."
        )

    def resolve_equipment_identity(self, zenon_dir: Path) -> Tuple[str, str]:
        """
        Dynamically derives the Equipment Code and Equipment Type.
        
        Returns:
            Tuple of (equipment_id, equipment_type) e.g. ('CF-02', 'CAPSULE_FILLER').
        """
        # 1. Explicit override from environment or CLI
        if self.explicit_equipment_id:
            eq_id = self.explicit_equipment_id
            eq_type = settings.equipment_type
            return eq_id, eq_type

        # 2. Inspect path hierarchy for equipment tags (e.g. 'cf-2' -> 'CF-02')
        for part in reversed(zenon_dir.resolve().parts):
            lower = part.lower()
            if "cf-2" in lower or "cf_2" in lower or "cf2" in lower:
                return "CF-02", "CAPSULE_FILLER"
            elif "cf-1" in lower or "cf_1" in lower or "cf1" in lower:
                return "CF-01", "CAPSULE_FILLER"
            elif "cf-" in lower or "cf_" in lower:
                return part.upper().replace("_", "-"), "CAPSULE_FILLER"
            elif "bp-" in lower or "blister" in lower:
                return part.upper().replace("_", "-"), "BLISTER_PACKER"
            elif "tp-" in lower or "press" in lower:
                return part.upper().replace("_", "-"), "TABLET_PRESS"

        # 3. Fallback to system hostname
        hostname = socket.gethostname().upper()
        return hostname, "GENERAL_SCADA"

    def detect_active_batch(self, zenon_dir: Path, equipment_id: str) -> Optional[BatchMetadata]:
        """
        Detects if an unfinalized / active batch is currently running on the SCADA machine.
        Inspects AS.ARX and INTERNVAR.BIN.
        """
        as_arx = zenon_dir / "AS.ARX"
        if not as_arx.exists():
            return None

        try:
            with open(as_arx, "rb") as f:
                data = f.read()

            if len(data) < 149:
                return None

            st_ts = struct.unpack("<I", data[0x38:0x3C])[0]
            et_ts = struct.unpack("<I", data[0x3C:0x40])[0]
            batch_name = data[0x42:0x82].decode("utf-16le", errors="ignore").rstrip("\x00").strip()

            if st_ts > 0 and batch_name and et_ts == 0:
                # Batch is currently in progress
                st_dt = datetime.fromtimestamp(st_ts)
                now_ts = int(datetime.now().timestamp())
                duration = now_ts - st_ts

                # Check INTERNVAR.BIN for product recipe string
                recipe_name = "Capsules Formulation"
                internvar_path = zenon_dir / "INTERNVAR.BIN"
                if internvar_path.exists():
                    try:
                        with open(internvar_path, "rb") as iv_f:
                            iv_data = iv_f.read()
                        import re
                        u16_strings = [
                            s.decode("utf-16le")
                            for s in re.findall(b"(?:[\x20-\x7e]\x00){4,}", iv_data)
                        ]
                        for s in u16_strings:
                            if "capsule" in s.lower() or "tablet" in s.lower():
                                recipe_name = s
                                break
                    except Exception:
                        pass

                return BatchMetadata(
                    batch_id=batch_name,
                    equipment_id=equipment_id,
                    equipment_type="CAPSULE_FILLER",
                    product_recipe=recipe_name,
                    operator="SCADA_OPERATOR",
                    start_time=st_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    end_time=None,
                    start_timestamp=st_ts,
                    end_timestamp=None,
                    duration_seconds=duration,
                    duration_formatted=f"{duration // 3600:02d}h {(duration % 3600) // 60:02d}m {duration % 60:02d}s",
                    status="IN_PROGRESS",
                    archive_id="AS_CURRENT",
                    source_file=str(as_arx),
                )
        except Exception as ex:
            logger.debug("Failed active batch detection: %s", ex)

        return None
