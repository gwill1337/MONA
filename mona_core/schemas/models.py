from datetime import datetime
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict


class ModelInfo(BaseModel):
    id: int
    trained_at: datetime
    trained_by: str
    points_count: int
    period_from: Optional[datetime] = None
    period_to: Optional[datetime] = None
    note: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ModelListOut(BaseModel):
    items: list[ModelInfo]


class ModelInfoOk(BaseModel):
    auto_devices: list[str]
    auto_device_count: int
    status: Literal["ok"]
    model: ModelInfo


class ModelInfoEmpty(BaseModel):
    status: Literal["no_model"]
    message: str


ModelInfoOut = Union[ModelInfoOk, ModelInfoEmpty]


class TrainModelOut(BaseModel):
    status: str
    message: str
    task_id: str


class DeleteModelOut(BaseModel):
    status: Literal["ok", "error"] = "ok"
    deleted: int
    message: str
