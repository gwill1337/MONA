from collections.abc import Sequence
from uuid import UUID

from fastapi import Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from mona_core.config import redis_client
from mona_core.db import Agent
from mona_core.schemas.agent import (
    AgentCreate,
    AgentModels,
    AgentOut,
    AgentSettings,
    AgentUpdate,
)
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
) -> Sequence[Agent]:
    query = select(Agent)
    if enabled is not None:
        query = query.where(Agent.enabled.is_(enabled))
    query = query.order_by(Agent.created_at, Agent.id).offset(offset).limit(limit)
    return db.scalars(query).all()


@user_router.get(AGENT, response_model=AgentOut)
def get_agent(agent_id: UUID, db: Session = Depends(get_db)) -> Agent:
    return require_agent(db, agent_id)


def catalog_key(
    agent: Agent = Depends(get_agent), user: UserSession = Depends(get_current_user)
) -> str:
    # CLI access depends on the local account. Never mix different MONA users.
    return f"agent_models:{user.id}:{agent.id}:{agent.provider}"


@user_router.get(AGENT + "/models")
async def list_models(key: str = Depends(catalog_key)) -> AgentModels:
    cached = await redis_client.get(key)
    return AgentModels.model_validate_json(cached) if cached else AgentModels(models=[])


@user_router.put(AGENT + "/models", status_code=status.HTTP_204_NO_CONTENT)
async def report_models(body: AgentModels, key: str = Depends(catalog_key)) -> None:
    await redis_client.set(key, body.model_dump_json(), ex=900)


@admin_router.post(AGENTS, response_model=AgentOut, status_code=status.HTTP_201_CREATED)
def create_agent(body: AgentCreate, db: Session = Depends(get_db)) -> Agent:
    agent = Agent(**body.model_dump())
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
    changes = body.model_dump(exclude_unset=True)
    settings = changes.pop("settings", {})
    for field, value in changes.items():
        setattr(agent, field, value)
    if settings or "provider" in changes:
        merged = AgentSettings.model_validate({**agent.settings, **settings})
        merged.normalize_output(agent.provider)
        agent.settings = merged.model_dump()
    db.commit()
    db.refresh(agent)
    return agent


@admin_router.delete(AGENT, status_code=status.HTTP_204_NO_CONTENT)
def delete_agent(agent_id: UUID, db: Session = Depends(get_db)) -> None:
    db.delete(require_agent(db, agent_id, lock=True))
    db.commit()
