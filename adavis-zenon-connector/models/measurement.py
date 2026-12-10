"""
Time-Series Process Measurement Model.
Represents individual sensor, tag, or setpoint measurements from Zenon .ARX files.
Built with standard library dataclasses for zero-dependency portability.
"""

from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any


@dataclass
class ProcessMeasurement:
    """Zenon Sensor / Tag Process Measurement."""
    timestamp: str
    unix_timestamp: int
    variable_index: int
    value: float
    milliseconds: int = 0
    variable_name: Optional[str] = None
    variable_id_hex: Optional[str] = None
    unit: Optional[str] = None
    status_hex: str = "0x0"

    def model_dump(self) -> Dict[str, Any]:
        """Pydantic compatibility method."""
        return asdict(self)
