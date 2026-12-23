from datetime import UTC, datetime
from typing import Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    field_validator,
)


class ApiKeyCreate(BaseModel):
    name: str
    write_access: StrictBool = False
    expires_at: AwareDatetime | None = None

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value <= datetime.now(UTC):
            raise ValueError("Expiration must be in the future")
        return value.astimezone(UTC)


class ApiKeyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    write_access: StrictBool


class ApiKeyInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    write_access: bool
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    status: Literal["active", "expired", "revoked"]

    @field_validator("created_at", "expires_at", "revoked_at", "last_used_at")
    @classmethod
    def utc_dates(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class ApiKeyIssued(ApiKeyInfo):
    api_key: str = Field(serialization_alias="apiKey")
