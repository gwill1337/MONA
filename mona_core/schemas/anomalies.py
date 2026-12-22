from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AnomalySchema(BaseModel):
    id: int
    metric_id: int
    cpu: float
    ram: float
    timestamp: datetime
    reason: str
    score: float
    detected_at: datetime
    device: str

    model_config = ConfigDict(from_attributes=True)


class AnomalyOut(BaseModel):
    items: list[AnomalySchema]
    limit: int
    offset: int
