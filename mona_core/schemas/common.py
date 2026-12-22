from typing import Literal

from pydantic import BaseModel


class MessageResponse(BaseModel):
    status: Literal["ok", "error"] = "ok"
    message: str
