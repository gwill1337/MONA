from collections.abc import Sequence
from uuid import UUID

from fastapi import Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mona_core import custom_agent, webhook_delivery
from mona_core.analyses import save_analysis
from mona_core.config import redis_client
from mona_core.db import Agent, AgentAnalysis, Anomaly
from mona_core.schemas.agent import (
    AgentCreate,
    AgentModels,
    AgentOut,
    AgentSettings,
    AgentUpdate,
    AnalysisCreate,
    AnalysisOut,
    AnalysisPage,
    ModelDiscovery,
)
from mona_core.schemas.anomalies import AnomalySchema
from mona_core.schemas.auth import UserSession
from mona_core.security import admin_router, get_current_user, get_db, user_router

AGENTS = "/integrations/agents"
AGENT = AGENTS + "/{agent_id:uuid}"


def require_agent(db: Session, agent_id: UUID, *, lock: bool = False) -> Agent:
    agent = db.get(Agent, agent_id, with_for_update=lock)
    if agent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    return agent


@user_router.get(AGENTS, response_model=list[AgentOut])
def list_agents(
    enabled: bool | None = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: UserSession = Depends(get_current_user),
) -> Sequence[Agent]:
    query = select(Agent)
    if user.role != "admin":
        query = query.where(func.lower(Agent.provider) != "webhook")
    if enabled is not None:
        query = query.where(Agent.enabled.is_(enabled))
    query = query.order_by(Agent.created_at, Agent.id).offset(offset).limit(limit)
    return db.scalars(query).all()


@user_router.get(AGENT, response_model=AgentOut)
def get_agent(
    agent_id: UUID,
    db: Session = Depends(get_db),
    user: UserSession = Depends(get_current_user),
) -> Agent:
    agent = require_agent(db, agent_id)
    if agent.provider.lower() == "webhook" and user.role != "admin":
        raise HTTPException(403, "Administrator required")
    return agent


def catalog_key(
    agent: Agent = Depends(get_agent), user: UserSession = Depends(get_current_user)
) -> str:
    if agent.provider.lower() in {"custom", "webhook"}:
        raise HTTPException(409, "This integration does not use Bridge catalogs")
    # CLI access depends on the local account. Never mix different MONA users.
    return f"agent_models:{user.id}:{agent.id}:{agent.provider}"


@user_router.get(AGENT + "/models", response_model_exclude_none=True)
async def list_models(key: str = Depends(catalog_key)) -> AgentModels:
    cached = await redis_client.get(key)
    return AgentModels.model_validate_json(cached) if cached else AgentModels(models=[])


@user_router.put(AGENT + "/models", status_code=status.HTTP_204_NO_CONTENT)
async def report_models(body: AgentModels, key: str = Depends(catalog_key)) -> None:
    await redis_client.set(key, body.model_dump_json(), ex=900)


def request_key(body: ModelDiscovery, db: Session, provider: str) -> str:
    if not body.agent_id or "api_key" in body.model_fields_set:
        return custom_agent.credentials(body.api_key)
    agent = require_agent(db, body.agent_id)
    if (
        agent.provider.lower() != provider
        or agent.settings.get("base_url") != body.base_url
    ):
        raise HTTPException(409, "Re-enter the key for a different endpoint")
    key = custom_agent.stored_key(agent)
    db.close()
    return key


def configure(agent: Agent, body: AgentCreate | AgentUpdate, replace: bool):
    if agent.provider.lower() != "webhook":
        custom_agent.configure(agent, body.api_key, replace)
        return
    if agent.enabled or agent.settings.get("base_url"):
        webhook_delivery.endpoint(str(agent.settings.get("base_url") or ""))
    if replace:
        custom_agent.save_key(agent, body.api_key)


@admin_router.post(AGENTS + "/custom/models")
async def discover_models(
    body: ModelDiscovery, db: Session = Depends(get_db)
) -> AgentModels:
    try:
        key = request_key(body, db, "custom")
        return await custom_agent.discover(body.base_url, key)
    except custom_agent.AgentError as exc:
        raise HTTPException(400, str(exc)) from None


@admin_router.post(AGENTS, response_model=AgentOut, status_code=status.HTTP_201_CREATED)
def create_agent(body: AgentCreate, db: Session = Depends(get_db)) -> Agent:
    agent = Agent(**body.model_dump(exclude={"api_key"}))
    try:
        configure(agent, body, replace=True)
    except custom_agent.AgentError as exc:
        raise HTTPException(422, str(exc)) from None
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


@admin_router.patch(AGENT, response_model=AgentOut)
def update_agent(
    agent_id: UUID, body: AgentUpdate, db: Session = Depends(get_db)
) -> Agent:
    # Serialize concurrent edits so two partial JSON updates cannot overwrite each other.
    agent = require_agent(db, agent_id, lock=True)
    changes = body.model_dump(exclude_unset=True, exclude={"api_key"})
    settings = changes.pop("settings", {})
    old_url = agent.settings.get("base_url")
    if (
        "provider" in changes
        and changes["provider"].lower() != agent.provider.lower()
        and "webhook" in (agent.provider.lower(), changes["provider"].lower())
    ):
        raise HTTPException(422, "Create a separate webhook integration")
    for field, value in changes.items():
        setattr(agent, field, value)
    if settings or "provider" in changes:
        stored = dict(agent.settings)
        token = stored.pop("encrypted_api_key", None)
        merged = AgentSettings.model_validate({**stored, **settings})
        merged.normalize_output(agent.provider)
        agent.settings = merged.model_dump()
        if token:
            agent.settings["encrypted_api_key"] = token
    replace = "api_key" in body.model_fields_set
    if agent.has_api_key and old_url != agent.settings.get("base_url") and not replace:
        raise HTTPException(
            422, "Replace or remove the saved key when changing Base URL"
        )
    try:
        configure(agent, body, replace or old_url != agent.settings.get("base_url"))
    except custom_agent.AgentError as exc:
        raise HTTPException(422, str(exc)) from None
    db.commit()
    db.refresh(agent)
    return agent


@user_router.get("/agent-analyses")
def list_analyses(
    before_id: int | None = Query(None, ge=1),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> AnalysisPage:
    query = select(AgentAnalysis, Anomaly).join(Anomaly)
    if before_id is not None:
        query = query.where(AgentAnalysis.id < before_id)
    rows = db.execute(query.order_by(AgentAnalysis.id.desc()).limit(limit + 1)).all()
    return AnalysisPage(
        items=[
            AnalysisOut(
                id=report.id,
                agent_name=report.agent_name,
                provider=report.provider,
                model=report.model,
                duration_ms=report.duration_ms,
                created_at=report.created_at,
                response=report.response,
                anomaly=AnomalySchema.model_validate(anomaly),
            )
            for report, anomaly in rows[:limit]
        ],
        has_more=len(rows) > limit,
    )


@admin_router.post(AGENT + "/analyses", status_code=status.HTTP_201_CREATED)
def report_analysis(
    agent_id: UUID, body: AnalysisCreate, db: Session = Depends(get_db)
) -> dict[str, int]:
    agent = require_agent(db, agent_id, lock=True)
    if (
        not agent.enabled
        or agent.provider.lower()
        not in {
            "codex",
            "claude-code",
            "opencode",
            "github-copilot",
            "cursor",
            "antigravity",
        }
        or agent.settings.get("save_in_mona") is not True
        or (
            body.agent_updated_at is not None
            and body.agent_updated_at != agent.updated_at
        )
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Agent changed or reporting disabled"
        )
    if (
        db.get(
            Anomaly, body.anomaly_id, with_for_update={"read": True, "key_share": True}
        )
        is None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Anomaly not found")
    report_id = save_analysis(
        db, agent, body.anomaly_id, body.response, body.duration_ms
    )
    if report_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Report already saved")
    db.commit()
    return {"id": report_id}


@admin_router.delete(AGENT, status_code=status.HTTP_204_NO_CONTENT)
def delete_agent(agent_id: UUID, db: Session = Depends(get_db)) -> None:
    db.delete(require_agent(db, agent_id, lock=True))
    db.commit()
