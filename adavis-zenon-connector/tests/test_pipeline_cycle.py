"""
Integration test for full Zenon pipeline lifecycle & idempotency.
Works with python -m unittest.
"""

import tempfile
import unittest
from pathlib import Path

from config.settings import settings
from pipeline.orchestrator import IngestionOrchestrator
from pipeline.state_tracker import StateTracker
from transport.offline_buffer import OfflineBuffer
from transport.mongo_loader import MongoLoader


class TestPipelineLifecycle(unittest.TestCase):
    """End-to-end integration tests for orchestrator, idempotency, and offline buffer."""

    def test_full_cycle_idempotency_and_export(self):
        """
        Verify:
        1. First run processes all batches, generates local export files, and updates state.
        2. Second run detects state and skips 100% of batches without duplicates.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            state_file = tmp_path / "data" / "state.json"
            buffer_db = tmp_path / "data" / "buffer.db"
            export_dir = tmp_path / "extracted_data"

            # Create custom orchestrator with isolated state and export directories
            orchestrator = IngestionOrchestrator(
                override_dir=Path("/home/shan/Downloads/cf-2/Zenon_Data 2026-11-03 06;25;04 (Full)/ACG-PC/ZENON"),
                override_equipment_id="CF-02",
                dry_run=False,
            )

            # Override internal paths for test isolation
            orchestrator.state_tracker = StateTracker(state_file_path=state_file)
            orchestrator.loader = MongoLoader(mongo_uri="mongodb://localhost:9999/adavis_test")
            orchestrator.loader.buffer = OfflineBuffer(db_path=buffer_db)

            # Point local export to temp folder
            original_export = settings.local_export_dir
            settings.local_export_dir = str(export_dir)

            try:
                # Cycle 1: First Run
                stats_run1 = orchestrator.run_cycle()
                self.assertEqual(stats_run1["discovered_batches"], 121)
                self.assertEqual(stats_run1["processed_batches"], 121)
                self.assertEqual(stats_run1["skipped_batches"], 0)
                self.assertEqual(stats_run1["failed_batches"], 0)

                # Verify state file was saved
                self.assertTrue(state_file.exists())
                self.assertEqual(len(orchestrator.state_tracker.state.get("archives", {})), 121)

                # Verify local export files were generated
                batch_folders = [f for f in export_dir.iterdir() if f.is_dir()]
                self.assertEqual(len(batch_folders), 121)

                # Verify offline buffer received all 121 payloads since Mongo was offline
                buffered_count = orchestrator.loader.buffer.count()
                self.assertEqual(buffered_count, 121)

                # Cycle 2: Second Run (Idempotency test)
                stats_run2 = orchestrator.run_cycle()
                self.assertEqual(stats_run2["discovered_batches"], 121)
                self.assertEqual(stats_run2["processed_batches"], 0)
                self.assertEqual(stats_run2["skipped_batches"], 121)
                self.assertEqual(stats_run2["failed_batches"], 0)

                # Offline buffer count must not increase (remains 121)
                self.assertEqual(orchestrator.loader.buffer.count(), 121)

            finally:
                settings.local_export_dir = original_export


if __name__ == "__main__":
    unittest.main()
