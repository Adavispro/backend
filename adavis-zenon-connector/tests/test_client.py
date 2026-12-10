"""
Unit tests for OfflineBuffer, StateTracker, and MongoLoader logic.
Works with both pytest and python -m unittest.
"""

import tempfile
import unittest
from pathlib import Path

from transport.offline_buffer import OfflineBuffer
from transport.mongo_loader import MongoLoader
from pipeline.state_tracker import StateTracker
from models.batch import BatchMetadata, BatchSummaryPayload


class TestClientAndBuffer(unittest.TestCase):
    """Test suite for offline queue and state tracker."""

    def test_offline_buffer_lifecycle(self):
        """Verify offline SQLite queue enqueue, peek, count, and remove."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "test_buffer.db"
            buffer = OfflineBuffer(db_path=db_path)

            self.assertEqual(buffer.count(), 0)

            # Enqueue 2 test payloads
            buffer.enqueue("BATCH_001", {"batch_id": "BATCH_001", "val": 100})
            buffer.enqueue("BATCH_002", {"batch_id": "BATCH_002", "val": 200})

            self.assertEqual(buffer.count(), 2)

            # Peek
            items = buffer.peek(limit=10)
            self.assertEqual(len(items), 2)
            self.assertEqual(items[0][1], "BATCH_001")
            self.assertEqual(items[1][1], "BATCH_002")

            # Remove first
            buffer.remove(items[0][0])
            self.assertEqual(buffer.count(), 1)

            remaining = buffer.peek(limit=10)
            self.assertEqual(len(remaining), 1)
            self.assertEqual(remaining[0][1], "BATCH_002")

    def test_state_tracker_idempotency(self):
        """Verify that StateTracker detects already processed batches and checksum updates."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_path = Path(tmp_dir) / "test_state.json"
            tracker = StateTracker(state_file_path=state_path)

            # Initially not processed
            self.assertFalse(tracker.is_batch_processed("BATCH_TEST", checksum="hash123"))

            # Mark completed
            tracker.mark_batch_completed("BATCH_TEST", "AS_ARCH_01", checksum="hash123")

            # Now processed
            self.assertTrue(tracker.is_batch_processed("BATCH_TEST", checksum="hash123"))

            # If checksum changes, it should signal not processed
            self.assertFalse(tracker.is_batch_processed("BATCH_TEST", checksum="hash_NEW_999"))

    def test_mongo_loader_offline_fallback(self):
        """Verify that MongoLoader buffers data to SQLite when MongoDB is unreachable."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Point to unreachable Mongo port
            loader = MongoLoader(mongo_uri="mongodb://localhost:9999/adavis_test")
            loader.buffer = OfflineBuffer(db_path=Path(tmp_dir) / "fallback.db")

            meta = BatchMetadata(
                batch_id="TEST_FALLBACK_BATCH",
                equipment_id="CF-02",
                product_recipe="Test Recipe",
                operator="test_user",
                start_time="2026-04-14 20:00:00",
                archive_id="AS_TEST",
            )
            payload = BatchSummaryPayload(metadata=meta)
            loader.ingest_batch(payload)

            # Verified: buffered to SQLite queue!
            self.assertEqual(loader.buffer.count(), 1)

    def test_mongo_loader_drain_buffer(self):
        """Verify that offline buffered batches are drained once connection is restored."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            loader = MongoLoader(mongo_uri="mongodb://localhost:9999/adavis_test")
            loader.buffer = OfflineBuffer(db_path=Path(tmp_dir) / "drain_test.db")

            # Enqueue 3 payloads
            for i in range(1, 4):
                loader.buffer.enqueue(f"BATCH_00{i}", {"batch_id": f"BATCH_00{i}", "dummy": True})
            self.assertEqual(loader.buffer.count(), 3)

            # Mock _write_to_mongodb to simulate restored connection
            loader._write_to_mongodb = lambda payload: True

            drained = loader.drain_offline_buffer()
            self.assertEqual(drained, 3)
            self.assertEqual(loader.buffer.count(), 0)


if __name__ == "__main__":
    unittest.main()
