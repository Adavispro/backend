"""
Continuous Background Scheduler for ADAVIS SQL Ingestion (FBP-02).
Polls Megaview SQL Server periodically, captures incremental deltas,
and streams batches, alarms, and 21 CFR Part 11 audit trails into MongoDB.
"""

from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# Load .env if present
env_file = BASE_DIR / ".env"
if env_file.exists():
    from dotenv import load_dotenv

    load_dotenv(env_file)

from ingest_sql_run import load_config, run_sync

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        RotatingFileHandler(
            LOG_DIR / "sql_ingestion_scheduler.log",
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        ),
    ],
)
logger = logging.getLogger("fbp.scheduler")

RUNNING = True


def signal_handler(signum, frame):
    global RUNNING
    logger.info("Graceful shutdown signal received. Terminating scheduler...")
    RUNNING = False


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def main():
    parser = argparse.ArgumentParser(description="ADAVIS SQL Ingestion Scheduler Daemon (FBP-02)")
    parser.add_argument("--interval", type=int, default=0, help="Override polling interval in seconds")
    parser.add_argument("--once", action="store_true", help="Run once and exit")
    parser.add_argument("--dry-run", action="store_true", help="Run without persisting to MongoDB")
    args = parser.parse_args()

    config = load_config()
    interval_seconds = args.interval or (config["ingestion"].get("schedule_minutes", 15) * 60)

    logger.info("=" * 70)
    logger.info("Starting ADAVIS SQL Ingestion Daemon for FBP-02")
    logger.info(f"Interval : {interval_seconds} seconds ({round(interval_seconds/60, 1)} min)")
    logger.info(f"Mode     : {'ONCE' if args.once else 'CONTINUOUS DAEMON'}")
    logger.info("=" * 70)

    while RUNNING:
        start_time = time.time()
        try:
            logger.info("--> Executing scheduled ingestion cycle...")
            summary = run_sync(full_sync=False, limit=config["ingestion"].get("batch_chunk_size", 200), dry_run=args.dry_run)
            logger.info(f"--> Cycle completed. Summary: {summary}")
        except Exception as e:
            logger.error(f"Error during ingestion cycle: {e}", exc_info=True)

        if args.once or not RUNNING:
            break

        elapsed = time.time() - start_time
        sleep_time = max(5, interval_seconds - elapsed)
        logger.info(f"Sleeping for {round(sleep_time, 1)} seconds until next cycle...\n")

        # Sleep in small slices to respond promptly to signals
        slept = 0
        while slept < sleep_time and RUNNING:
            time.sleep(1)
            slept += 1

    logger.info("Scheduler stopped cleanly.")


if __name__ == "__main__":
    main()
