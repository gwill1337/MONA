from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from mona_core.schemas.anomalies import AnomalySchema

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


PermissionMode = Literal["restricted", "read-only", "full-access"]


class AnalysisOut(BaseModel):
    id: int
    agent_name: str
    provider: str
    model: str | None
    duration_ms: int | None
    created_at: datetime
    response: str
    anomaly: AnomalySchema


class AnalysisPage(BaseModel):
    items: list[AnalysisOut]
    has_more: bool


class AgentModels(BaseModel):
    permissions: list[PermissionMode] | None = None
    models: list[Annotated[NonEmptyStr, Field(max_length=200)]] = Field(max_length=500)


class AgentSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reasoning_effort: NonEmptyStr | None = None
    base_url: NonEmptyStr | None = None
    cooldown_seconds: int = Field(default=300, ge=0)
    output: Literal["chat", "markdown", "both"] = "chat"
    output_directory: NonEmptyStr | None = None
    open_in_chat: bool = True
    save_in_mona: bool = Field(default=False, strict=True)
    use_mona_mcp: bool = True
    permissions: PermissionMode = "restricted"
    working_directory: NonEmptyStr | None = None

    def normalize_output(self, provider: str) -> None:
        key = provider.lower().translate(str.maketrans("", "", " _-"))
        if key == "webhook":
            if "cooldown_seconds" not in self.model_fields_set:
                self.cooldown_seconds = 0
            self.save_in_mona = False
            self.use_mona_mcp = False
        if key == "custom":
            self.save_in_mona = True
            self.use_mona_mcp = False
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
    api_key: SecretStr | None = None


class ModelDiscovery(BaseModel):
    base_url: NonEmptyStr
    agent_id: UUID | None = None
    api_key: SecretStr | None = None


class WebhookTest(ModelDiscovery):
    prompt: str = ""


class AgentUpdate(BaseModel):
    """Use model_dump(exclude_unset=True) and merge settings into the stored JSON."""

    model_config = ConfigDict(extra="forbid")

    name: NonEmptyStr | None = None
    api_key: SecretStr | None = None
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
    has_api_key: bool = False

    @field_validator("settings", mode="before")
    @classmethod
    def public_settings(cls, value):
        if isinstance(value, dict):
            return {k: v for k, v in value.items() if k != "encrypted_api_key"}
        return value


class AnalysisCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anomaly_id: int = Field(gt=0, le=2**31 - 1, strict=True)
    response: str = Field(max_length=262144)
    duration_ms: int | None = Field(default=None, ge=0, le=2**31 - 1, strict=True)
    agent_updated_at: datetime | None = None

    @field_validator("response")
    @classmethod
    def validate_report(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Expected a non-empty text report")
        return value


class AgentPollResponse(AnomalySchema):
    last_hit_at: datetime | None
    agent: AgentOut
