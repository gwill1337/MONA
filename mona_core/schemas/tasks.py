from typing import Any, Optional

from pydantic import BaseModel


class TaskStatusOut(BaseModel):
    task_id: str
    state: Optional[str]
    result: Optional[Any]
