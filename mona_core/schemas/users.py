from typing import Literal

from pydantic import BaseModel, ConfigDict


class CreateUser(BaseModel):
    username: str
    password: str
    role: Literal["user", "admin"]


class UserGetOut(BaseModel):
    id: int
    username: str
    role: Literal["user", "admin"]

    model_config = ConfigDict(from_attributes=True)


class ChangePassword(BaseModel):
    username: str
    new_password: str


class ChangeRole(BaseModel):
    role: Literal["user", "admin"]
