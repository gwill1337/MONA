from typing import Literal

from pydantic import BaseModel


class LivenessProbe(BaseModel):
    status: Literal["alive"]


class ReadinessProbe(BaseModel):
    status: Literal["ready"]
