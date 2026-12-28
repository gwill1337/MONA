from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from mona_core.schemas.metrics import MetricPoint
from mona_core.schemas.models import ModelInfo


class DashboardAnomaly(BaseModel):
    id: int
    cpu: float
    ram: float
    timestamp: datetime
    reason: str
    score: float
    device: str

    model_config = ConfigDict(from_attributes=True)


class DashboardMetric(MetricPoint):
    pass


class DashboardOut(BaseModel):
    devices: list[str]
    model: Optional[ModelInfo]
    metrics: list[DashboardMetric]
    anomalies: list[DashboardAnomaly]
