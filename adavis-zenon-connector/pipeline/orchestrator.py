"""
Main Pipeline Orchestrator.
Coordinates: Discovery -> Parsing -> Aggregation -> Transport -> State Tracking.
"""

import os
import json
import csv
import logging
from pathlib import Path
from typing import List, Optional, Dict, Any

from config.settings import settings
from models.batch import BatchMetadata, BatchSummaryPayload
from core.ars_parser import parse_all_ars_batches, compute_file_sha256
from core.arx_parser import parse_arx_measurements
from core.cel_parser import parse_cel_directory
from core.aml_parser import parse_aml_directory
from pipeline.discovery import ZenonDiscovery
from pipeline.state_tracker import StateTracker
from transport.mongo_loader import MongoLoader

logger = logging.getLogger("adavis.zenon.orchestrator")


class IngestionOrchestrator:
    """Coordinates end-to-end Zenon SCADA extraction and ADAVIS ingestion."""

    def __init__(
        self,
        override_dir: Optional[str] = None,
        override_equipment_id: Optional[str] = None,
        dry_run: bool = False,
    ):
        self.dry_run = dry_run
        self.discovery = ZenonDiscovery(override_dir, override_equipment_id)
        self.state_tracker = StateTracker()
        self.loader = MongoLoader()

    def run_cycle(self) -> Dict[str, Any]:
        """
        Executes one full ingestion cycle.
        Returns execution statistics.
        """
        stats = {
            "discovered_batches": 0,
            "processed_batches": 0,
            "skipped_batches": 0,
            "failed_batches": 0,
            "equipment_id": None,
        }

        # 1. Dynamic Discovery
        zenon_dir = self.discovery.locate_zenon_directory()
        equipment_id, equipment_type = self.discovery.resolve_equipment_identity(zenon_dir)
        stats["equipment_id"] = equipment_id

        logger.info(
            "=== Starting Ingestion Cycle for %s (%s) from %s ===",
            equipment_id,
            equipment_type,
            zenon_dir,
        )

        # 2. Discover all historical batches
        discovered_batches = parse_all_ars_batches(str(zenon_dir), equipment_id=equipment_id)
        stats["discovered_batches"] = len(discovered_batches)

        # 3. Process batches
        for batch_meta in discovered_batches:
            batch_id = batch_meta.batch_id
            archive_id = batch_meta.archive_id
            checksum = batch_meta.checksum_sha256

            # Check if already processed (keyed by unique archive_id)
            if self.state_tracker.is_batch_processed(archive_id, checksum):
                stats["skipped_batches"] += 1
                continue

            logger.info("Processing Batch: %s (Recipe: %s, Archive: %s)", batch_id, batch_meta.product_recipe, archive_id)

            try:
                payload = self._build_batch_payload(zenon_dir, batch_meta)

                # Export local copies if configured
                if settings.export_local_copy:
                    self._export_local_files(payload)

                # Transmit to ADAVIS MongoDB
                if not self.dry_run:
                    success = self.loader.ingest_batch(payload)
                    if success:
                        self.state_tracker.mark_batch_completed(batch_id, batch_meta.archive_id, checksum)
                        stats["processed_batches"] += 1
                        logger.info("Successfully ingested Batch %s to MongoDB", batch_id)
                    else:
                        stats["failed_batches"] += 1
                        logger.error("Failed to ingest Batch %s to MongoDB", batch_id)
                else:
                    logger.info("[DRY RUN] Ingestion simulated for Batch %s", batch_id)
                    stats["processed_batches"] += 1

            except Exception as ex:
                stats["failed_batches"] += 1
                logger.error("Error processing batch %s: %s", batch_id, ex, exc_info=True)

        logger.info(
            "Cycle Complete: %d processed, %d skipped, %d failed",
            stats["processed_batches"],
            stats["skipped_batches"],
            stats["failed_batches"],
        )
        return stats

    def _build_batch_payload(self, zenon_dir: Path, meta: BatchMetadata) -> BatchSummaryPayload:
        """Aggregates all measurement and event archives for a single batch."""
        ts_suffix = meta.archive_id.replace("AS", "")

        pm_path = zenon_dir / f"PM{ts_suffix}.ARX"
        as_path = zenon_dir / f"AS{ts_suffix}.ARX"
        rp_path = zenon_dir / f"RP{ts_suffix}.ARX"

        # 1. Parse Measurements
        pm_measurements = parse_arx_measurements(str(pm_path), header_offset=389)
        as_measurements = parse_arx_measurements(str(as_path))
        rp_measurements = parse_arx_measurements(str(rp_path))

        # 2. Parse Audit Events & Alarms in time window
        st_ts = meta.start_timestamp
        et_ts = meta.end_timestamp
        margin = settings.batch_window_margin_seconds

        st_window = (st_ts - margin) if st_ts else None
        et_window = (et_ts + margin) if et_ts else None

        audit_events = parse_cel_directory(
            str(zenon_dir),
            start_ts=st_window,
            end_ts=et_window,
            batch_id=meta.batch_id,
        )

        alarms = parse_aml_directory(
            str(zenon_dir),
            start_ts=st_window,
            end_ts=et_window,
            batch_id=meta.batch_id,
        )

        payload = BatchSummaryPayload(
            metadata=meta,
            production_measurements=pm_measurements,
            summary_process_values=as_measurements,
            report_values=rp_measurements,
            audit_events=audit_events,
            alarms=alarms,
        )
        payload.compute_counts()
        return payload

    def _export_local_files(self, payload: BatchSummaryPayload) -> None:
        """Exports batch data as CSV and JSON into the local export directory."""
        clean_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in payload.metadata.batch_id)
        export_root = Path(settings.local_export_dir)
        batch_folder = export_root / f"{payload.metadata.equipment_id}_{clean_id}_{payload.metadata.archive_id}"
        batch_folder.mkdir(parents=True, exist_ok=True)

        # 1. Complete JSON
        with open(batch_folder / "complete_batch.json", "w", encoding="utf-8") as f:
            f.write(payload.model_dump_json(indent=2))

        # 2. Batch Info CSV
        with open(batch_folder / "batch_info.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(payload.metadata.model_dump().keys()))
            w.writeheader()
            w.writerow(payload.metadata.model_dump())

        # 3. Measurements CSV
        if payload.production_measurements:
            with open(batch_folder / "production_measurements.csv", "w", newline="", encoding="utf-8") as f:
                fn = list(payload.production_measurements[0].model_dump().keys())
                w = csv.DictWriter(f, fieldnames=fn)
                w.writeheader()
                for m in payload.production_measurements:
                    w.writerow(m.model_dump())

        # 4. Audit Events CSV
        if payload.audit_events:
            with open(batch_folder / "audit_events.csv", "w", newline="", encoding="utf-8") as f:
                fn = list(payload.audit_events[0].model_dump().keys())
                w = csv.DictWriter(f, fieldnames=fn)
                w.writeheader()
                for e in payload.audit_events:
                    w.writerow(e.model_dump())

        # 5. Alarms CSV
        if payload.alarms:
            with open(batch_folder / "alarms.csv", "w", newline="", encoding="utf-8") as f:
                fn = list(payload.alarms[0].model_dump().keys())
                w = csv.DictWriter(f, fieldnames=fn)
                w.writeheader()
                for a in payload.alarms:
                    w.writerow(a.model_dump())
