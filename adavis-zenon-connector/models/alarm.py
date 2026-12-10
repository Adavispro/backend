"""
Alarm Record Model.
Extracted from Zenon Alarm Message List (.AML) files.
Built with standard library dataclasses for zero-dependency portability.
"""

from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any


@dataclass
class AlarmRecord:
    """Zenon Alarm Message List Record."""
    timestamp: str
    unix_timestamp: int
    alarm_variable_id: int
    alarm_variable_hex: str
    milliseconds: int = 0
    alarm_text: Optional[str] = None
    cleared_timestamp: Optional[str] = None
    cleared_unix_timestamp: Optional[int] = None
    duration_seconds: Optional[int] = None
    batch_id: Optional[str] = None

    def model_dump(self) -> Dict[str, Any]:
        """Pydantic compatibility method."""
        return asdict(self)
