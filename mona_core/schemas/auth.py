from typing import Literal

from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginOut(BaseModel):
    status: Literal["ok"]
    message: str
    role: Literal["user", "admin"]


class MeOut(BaseModel):
    authenticated: bool


class UserSession(BaseModel):
    id: int
    username: str
    role: Literal["user", "admin"]
