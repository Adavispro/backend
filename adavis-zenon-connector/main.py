#!/usr/bin/env python3
"""
ADAVIS Real-Time Zenon SCADA Ingestion Connector.
Production entrypoint for continuous edge ingestion and batch extraction.
"""

import sys
import time
import signal
import argparse
from pathlib import Path

# Add project root to sys.path
connector_root = Path(__file__).resolve().parent
if str(connector_root) not in sys.path:
    sys.path.insert(0, str(connector_root))

from config.settings import settings
from config.logging_config import setup_logging
from pipeline.orchestrator import IngestionOrchestrator


running = True


def handle_shutdown(signum, frame):
    """Graceful shutdown handler for OS signals."""
    global running
    logging_logger = setup_logging()
    logging_logger.info("Shutdown signal received (%s). Stopping ingestion loop...", signum)
    running = False


def main():
    parser = argparse.ArgumentParser(
        description="ADAVIS Enterprise Zenon SCADA Ingestion Connector"
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Path to Zenon runtime folder containing .ARX/.ARS/.CEL/.AML",
    )
    parser.add_argument(
        "--equipment-id",
        default=None,
        help="Machine identity code (e.g. CF-02, BP-01). Auto-detected if omitted.",
    )
    parser.add_argument(
        "--run-once",
        action="store_true",
        help="Run a single extraction cycle and exit (useful for cron or batch test)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate extraction and processing without sending data to ADAVIS",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Polling interval in seconds (overrides settings.poll_interval_seconds)",
    )

    args = parser.parse_args()

    logger = setup_logging(
        log_dir=settings.log_dir,
        log_level=settings.log_level,
        service_name="adavis-zenon-connector",
    )

    logger.info("Initializing ADAVIS Zenon Connector...")
    logger.info("Target MongoDB Database: %s", settings.mongo_db_name)

    # Register OS signals for graceful shutdown
    signal.signal(signal.SIGINT, handle_shutdown)
    signal.signal(signal.SIGTERM, handle_shutdown)

    orchestrator = IngestionOrchestrator(
        override_dir=args.data_dir,
        override_equipment_id=args.equipment_id,
        dry_run=args.dry_run,
    )

    poll_interval = args.interval or settings.poll_interval_seconds

    if args.run_once or not settings.continuous_run:
        logger.info("Executing single ingestion run...")
        stats = orchestrator.run_cycle()
        logger.info("Completed single run: %s", stats)
        return

    logger.info("Starting continuous edge monitoring loop (poll interval: %d sec)...", poll_interval)
    while running:
        try:
            orchestrator.run_cycle()
        except Exception as ex:
            logger.error("Unhandled error in pipeline cycle: %s", ex, exc_info=True)

        # Sleep in small increments to respond quickly to shutdown signals
        for _ in range(poll_interval):
            if not running:
                break
            time.sleep(1)

    logger.info("ADAVIS Zenon Connector stopped gracefully.")


if __name__ == "__main__":
    main()
