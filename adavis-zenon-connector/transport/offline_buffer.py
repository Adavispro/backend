"""
Offline Buffer Engine (SQLite).
Safely persists unsent batch payloads during network interruptions.
Automatically drains buffered records when connection is restored.
"""

import sqlite3
import json
import logging
from contextlib import closing
from pathlib import Path
from typing import List, Optional, Tuple

from config.settings import settings

logger = logging.getLogger("adavis.zenon.offline_buffer")


class OfflineBuffer:
    """Persistent local FIFO queue backed by SQLite."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or settings.offline_db_path
        self._init_db()

    def _init_db(self) -> None:
        """Initializes buffer table and indexes."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db_path)) as conn:
            with conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS pending_payloads (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        batch_id TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        attempts INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_batch_id ON pending_payloads(batch_id)")

    def enqueue(self, batch_id: str, payload_dict: dict) -> None:
        """Stores a payload in the offline buffer."""
        try:
            payload_str = json.dumps(payload_dict)
            with closing(sqlite3.connect(self.db_path)) as conn:
                with conn:
                    conn.execute(
                        "INSERT INTO pending_payloads (batch_id, payload_json) VALUES (?, ?)",
                        (batch_id, payload_str),
                    )
            logger.info("Enqueued Batch %s to local offline buffer", batch_id)
        except Exception as ex:
            logger.error("Failed to enqueue payload: %s", ex, exc_info=True)

    def peek(self, limit: int = 10) -> List[Tuple[int, str, dict]]:
        """Retrieves oldest pending payloads."""
        items = []
        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, batch_id, payload_json FROM pending_payloads ORDER BY id ASC LIMIT ?",
                    (limit,),
                )
                for row_id, b_id, p_json in cursor.fetchall():
                    items.append((row_id, b_id, json.loads(p_json)))
        except Exception as ex:
            logger.error("Failed to read offline buffer: %s", ex)
        return items

    def remove(self, row_id: int) -> None:
        """Removes an acknowledged payload from the buffer."""
        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                with conn:
                    conn.execute("DELETE FROM pending_payloads WHERE id = ?", (row_id,))
        except Exception as ex:
            logger.error("Failed to delete buffered row %d: %s", row_id, ex)

    def count(self) -> int:
        """Returns total buffered items count."""
        try:
            with closing(sqlite3.connect(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM pending_payloads")
                return cursor.fetchone()[0]
        except Exception:
            return 0
