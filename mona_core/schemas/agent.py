from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from mona_core.schemas.anomalies import AnomalySchema

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AgentModels(BaseModel):
    models: list[Annotated[NonEmptyStr, Field(max_length=200)]] = Field(max_length=500)


class AgentSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reasoning_effort: NonEmptyStr | None = None
    cooldown_seconds: int = Field(default=300, ge=0)
    output: Literal["chat", "markdown", "both"] = "chat"
    output_directory: NonEmptyStr | None = None
    open_in_chat: bool = True
    use_mona_mcp: bool = True
    permissions: Literal[
        "restricted", "read-only", "workspace-write", "full-access"
    ] = "restricted"
    working_directory: NonEmptyStr | None = None

    def normalize_output(self, provider: str) -> None:
        key = provider.lower().translate(str.maketrans("", "", " _-"))
        if key not in {"codex", "claude", "claudecode", "opencode"}:
            self.output = "markdown"
            self.open_in_chat = False


class AgentBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonEmptyStr
    provider: NonEmptyStr
    model: NonEmptyStr | None = None
    prompt: str = ""
    settings: AgentSettings = Field(default_factory=AgentSettings)
    enabled: bool = False

    @model_validator(mode="after")
    def normalize_output(self) -> Self:
        self.settings.normalize_output(self.provider)
        return self


class AgentCreate(AgentBase):
    pass


class AgentUpdate(BaseModel):
    """Use model_dump(exclude_unset=True) and merge settings into the stored JSON."""

    model_config = ConfigDict(extra="forbid")

    name: NonEmptyStr | None = None
    provider: NonEmptyStr | None = None
    model: NonEmptyStr | None = None
    prompt: str | None = None
    settings: AgentSettings | None = None
    enabled: bool | None = None

    @field_validator("name", "provider", "prompt", "settings", "enabled")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")
        return value


class AgentOut(AgentBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    updated_at: datetime


class AgentPollResponse(AnomalySchema):
    last_hit_at: datetime | None
    agent: AgentOut
