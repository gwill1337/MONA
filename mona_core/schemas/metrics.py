from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class MetricPoint(BaseModel):
    id: int | None
    cpu: float
    ram: float
    device: str
    timestamp: datetime

    interval_seconds: int = 0
    sample_count: int = 1
    cpu_min: float | None = None
    cpu_max: float | None = None
    ram_min: float | None = None
    ram_max: float | None = None

    model_config = ConfigDict(from_attributes=True)


class MetricSchema(MetricPoint):
    is_anomaly: bool


class MetricsOut(BaseModel):
    items: list[MetricSchema]
    next_cursor: Optional[datetime]
    next_cursor_id: int | None = None
