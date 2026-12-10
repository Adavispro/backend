"""
Audit Trail Event Model (21 CFR Part 11).
Extracted from Zenon Chronological Event List (.CEL) files.
Built with standard library dataclasses for zero-dependency portability.
"""

from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any


@dataclass
class AuditEvent:
    """Zenon Chronological Event List (Audit Trail) record."""
    timestamp: str
    unix_timestamp: int
    event_description: str
    milliseconds: int = 0
    user: str = ""
    station: str = ""
    batch_id: Optional[str] = None
    event_category: Optional[str] = None

    def model_dump(self) -> Dict[str, Any]:
        """Pydantic compatibility method."""
        return asdict(self)
