from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class MetricSchema(BaseModel):
    id: int
    is_anomaly: bool
    cpu: float
    ram: float
    device: str
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


class MetricsOut(BaseModel):
    items: list[MetricSchema]
    next_cursor: Optional[datetime]
    next_cursor_id: int | None = None
