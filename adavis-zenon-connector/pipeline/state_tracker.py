"""
State Tracker and Watermarking Engine.
Ensures idempotent ingestion and tracks processed file checksums.
Prevents re-processing completed historical batches.
"""

import os
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

from config.settings import settings

logger = logging.getLogger("adavis.zenon.state_tracker")


class StateTracker:
    """Manages ingestion checkpoints, processed batches, and file checksums."""

    def __init__(self, state_file_path: Optional[Path] = None):
        self.state_file = state_file_path or settings.state_file_path
        self.state: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        """Loads state from disk, initializing if missing or corrupted."""
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    logger.debug("Loaded state tracker with %d processed batches", len(data.get("batches", {})))
                    return data
            except Exception as ex:
                logger.warning("Could not read state file (%s). Rebuilding state: %s", self.state_file, ex)

        return {
            "version": "1.0",
            "last_run_timestamp": None,
            "archives": {},  # archive_id -> { "batch_id": str, "archive_id": str, "checksum": str, "status": str, "ingested_at": str }
            "batches": {},   # batch_id -> latest archive record
            "streaming_checkpoints": {
                "cel_last_timestamp": 0,
                "aml_last_timestamp": 0,
            },
        }

    def save(self) -> None:
        """Atomically saves state to disk."""
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.state_file.with_suffix(".tmp")
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self.state, f, indent=2)
            tmp_path.replace(self.state_file)
        except Exception as ex:
            logger.error("Failed to save state file: %s", ex, exc_info=True)

    def is_batch_processed(self, identifier: str, checksum: Optional[str] = None) -> bool:
        """
        Checks if a batch/archive has already been ingested.
        Supports lookup by archive_id (primary) or batch_id (secondary).
        If checksum is provided, verifies if the underlying file has changed.
        """
        record = self.state.get("archives", {}).get(identifier) or self.state.get("batches", {}).get(identifier)
        if not record:
            return False

        if checksum and record.get("checksum") != checksum:
            logger.info("Identifier %s checksum changed. Needs re-ingestion.", identifier)
            return False

        return record.get("status") == "COMPLETED"

    def mark_batch_completed(self, batch_id: str, archive_id: str, checksum: str) -> None:
        """Marks a batch archive as successfully processed and ingested."""
        if "archives" not in self.state:
            self.state["archives"] = {}
        if "batches" not in self.state:
            self.state["batches"] = {}

        import datetime
        entry = {
            "batch_id": batch_id,
            "archive_id": archive_id,
            "checksum": checksum,
            "status": "COMPLETED",
            "ingested_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
        }
        self.state["archives"][archive_id] = entry
        self.state["batches"][batch_id] = entry
        self.save()

    def get_streaming_checkpoint(self, key: str) -> int:
        """Returns the last processed timestamp for CEL/AML logs."""
        return self.state.get("streaming_checkpoints", {}).get(key, 0)

    def update_streaming_checkpoint(self, key: str, timestamp: int) -> None:
        """Updates timestamp checkpoint for streaming files."""
        if "streaming_checkpoints" not in self.state:
            self.state["streaming_checkpoints"] = {}
        if timestamp > self.state["streaming_checkpoints"].get(key, 0):
            self.state["streaming_checkpoints"][key] = timestamp
            self.save()
