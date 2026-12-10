"""
Settings and environment configuration for the ADAVIS Zenon Ingestion Connector.
Supports dynamic loading from .env, environment variables, or default fallbacks.
Includes native fallback parser for zero-dependency portability.
"""

import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional


def _load_env_file(filepath: Path) -> None:
    """Native .env parser that works without external python-dotenv package."""
    if not filepath.exists() or not filepath.is_file():
        return
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except Exception:
        pass


# Dynamically resolve environment file candidates
connector_root = Path(__file__).resolve().parent.parent
backend_root = connector_root.parent
adavis_root = backend_root.parent

for candidate in [
    connector_root / ".env",
    backend_root / ".env",
    adavis_root / ".env",
]:
    if candidate.exists():
        _load_env_file(candidate)


@dataclass
class Settings:
    """Connector Configuration Settings."""

    # 1. SCADA File Paths & Machine Identity
    zenon_data_dir: Optional[str] = field(
        default_factory=lambda: os.getenv("ZENON_DATA_DIR")
    )
    equipment_id: Optional[str] = field(
        default_factory=lambda: os.getenv("ADAVIS_EQUIPMENT_ID")
    )
    equipment_type: str = field(
        default_factory=lambda: os.getenv("ADAVIS_EQUIPMENT_TYPE", "CAPSULE_FILLER")
    )
    tenant_id: str = field(
        default_factory=lambda: os.getenv("ADAVIS_TENANT_ID", "TNT-0001")
    )
    plant_id: str = field(
        default_factory=lambda: os.getenv("ADAVIS_PLANT_ID", "PLNT-0001")
    )
    block_id: str = field(
        default_factory=lambda: os.getenv("ADAVIS_BLOCK_ID", "PB1")
    )
    area_id: str = field(
        default_factory=lambda: os.getenv("ADAVIS_AREA_ID", "AREA-PROD-01")
    )
    room_id: str = field(
        default_factory=lambda: os.getenv("ADAVIS_ROOM_ID", "RM-CAP-01")
    )
    line_id: str = field(
        default_factory=lambda: os.getenv("ADAVIS_LINE_ID", "LINE-02")
    )
    stage_id: str = field(
        default_factory=lambda: os.getenv("ADAVIS_STAGE_ID", "STAGE-5")
    )
    stage_name: str = field(
        default_factory=lambda: os.getenv("ADAVIS_STAGE_NAME", "Capsule Filling")
    )
    stage_order: int = field(
        default_factory=lambda: int(os.getenv("ADAVIS_STAGE_ORDER", "5"))
    )

    # 2. ADAVIS Platform Direct MongoDB Settings
    mongo_uri: str = field(
        default_factory=lambda: os.getenv(
            "MONGO_URI",
            "mongodb://admin:Admin123!@localhost:37017/adavis_platform?authSource=admin",
        )
    )
    mongo_db_name: str = field(
        default_factory=lambda: os.getenv("MONGO_DB_NAME", "adavis_platform")
    )

    # 4. Polling & Orchestration
    poll_interval_seconds: int = field(
        default_factory=lambda: int(os.getenv("POLL_INTERVAL_SECONDS", "60"))
    )
    continuous_run: bool = field(
        default_factory=lambda: os.getenv("CONTINUOUS_RUN", "true").lower()
        in ("true", "1", "yes")
    )
    batch_window_margin_seconds: int = field(
        default_factory=lambda: int(os.getenv("BATCH_WINDOW_MARGIN_SECONDS", "30"))
    )

    # 5. Local State & Offline Buffer
    data_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "CONNECTOR_DATA_DIR",
                str(Path(__file__).resolve().parent.parent / "data"),
            )
        )
    )
    export_local_copy: bool = field(
        default_factory=lambda: os.getenv("EXPORT_LOCAL_COPY", "true").lower()
        in ("true", "1", "yes")
    )
    local_export_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "LOCAL_EXPORT_DIR",
                str(Path(__file__).resolve().parent.parent / "extracted_data"),
            )
        )
    )

    # 6. Logging
    log_level: str = field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper()
    )
    log_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "LOG_DIR",
                str(Path(__file__).resolve().parent.parent / "logs"),
            )
        )
    )

    def __post_init__(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        if self.export_local_copy:
            self.local_export_dir.mkdir(parents=True, exist_ok=True)

    @property
    def state_file_path(self) -> Path:
        return self.data_dir / "ingestion_state.json"

    @property
    def offline_db_path(self) -> Path:
        return self.data_dir / "offline_buffer.db"


settings = Settings()
