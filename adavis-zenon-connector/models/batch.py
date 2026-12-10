"""
Batch Metadata and Payload Models.
Compliant with ADAVIS eBR and IIoT microservice schemas.
Built with standard library dataclasses for zero-dependency portability.
"""

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any

from .measurement import ProcessMeasurement
from .audit_event import AuditEvent
from .alarm import AlarmRecord


@dataclass
class BatchMetadata:
    """Core Batch Information Model."""
    batch_id: str
    equipment_id: str
    product_recipe: str
    operator: str
    start_time: str
    archive_id: str
    batch_number: Optional[int] = None
    equipment_type: str = "CAPSULE_FILLER"
    end_time: Optional[str] = None
    start_timestamp: Optional[int] = None
    end_timestamp: Optional[int] = None
    duration_seconds: Optional[int] = None
    duration_formatted: Optional[str] = None
    status: str = "COMPLETED"
    source_file: Optional[str] = None
    checksum_sha256: Optional[str] = None

    def model_dump(self) -> Dict[str, Any]:
        """Pydantic compatibility method."""
        return asdict(self)


@dataclass
class BatchSummaryPayload:
    """Complete consolidated batch payload transmitted to ADAVIS Ingestion Gateway."""
    metadata: BatchMetadata
    production_measurements: List[ProcessMeasurement] = field(default_factory=list)
    summary_process_values: List[ProcessMeasurement] = field(default_factory=list)
    report_values: List[ProcessMeasurement] = field(default_factory=list)
    audit_events: List[AuditEvent] = field(default_factory=list)
    alarms: List[AlarmRecord] = field(default_factory=list)
    counts: Dict[str, int] = field(default_factory=dict)
    ingested_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    )

    def compute_counts(self) -> None:
        """Helper to populate record counters."""
        self.counts = {
            "production_measurements": len(self.production_measurements),
            "summary_process_values": len(self.summary_process_values),
            "report_values": len(self.report_values),
            "audit_events": len(self.audit_events),
            "alarms": len(self.alarms),
        }

    def model_dump(self) -> Dict[str, Any]:
        """Pydantic compatibility method."""
        return asdict(self)

    def model_dump_json(self, indent: int = 2) -> str:
        """Pydantic compatibility method for JSON serialization."""
        return json.dumps(self.model_dump(), indent=indent, ensure_ascii=False)
