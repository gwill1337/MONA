import asyncio
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, Query, Request, Response, status
from sqlalchemy import func, select

from mona_core.db.session import SessionLocal
from mona_core.db.tables import Anomaly
from mona_core.routers.agents.crud import AGENT, AGENTS, require_agent
from mona_core.schemas.agent import AgentOut, AgentPollResponse
from mona_core.schemas.anomalies import AnomalySchema
from mona_core.security import user_router


class Episode(AnomalySchema):
    last_hit_at: datetime | None


def latest_id() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.max(Anomaly.id))) or 0


def next_episode(
    after: int, agent_id: UUID | None
) -> Episode | AgentPollResponse | None:
    with SessionLocal() as db:
        agent = require_agent(db, agent_id) if agent_id is not None else None
        if agent is not None and agent.provider.lower() in {"custom", "webhook"}:
            raise HTTPException(409, "This integration runs directly in MONA")
        if agent is not None and not agent.enabled:
            raise HTTPException(status.HTTP_409_CONFLICT, "Agent is disabled")
        row = db.scalar(
            select(Anomaly).where(Anomaly.id > after).order_by(Anomaly.id).limit(1)
        )
        if row is None:
            return None
        episode = Episode.model_validate(row)
        if agent is None:
            return episode
        return AgentPollResponse(
            **episode.model_dump(), agent=AgentOut.model_validate(agent)
        )


@user_router.get(
    AGENTS + "/poll",
    response_model=AgentPollResponse | Episode,
    responses={204: {"description": "No new episode"}},
)
@user_router.get(
    AGENT + "/poll",
    response_model=AgentPollResponse,
    responses={204: {"description": "No new episode"}},
)
async def poll(
    request: Request,
    response: Response,
    agent_id: UUID | None = None,
    after: int | None = Query(None, ge=0),
    timeout: int = Query(25, ge=1, le=30),
):
    """Wait for the next anomaly. Omit after to start at the current head."""
    response.headers["Cache-Control"] = "no-store"
    if after is None:
        after = await asyncio.to_thread(latest_id)

    # Capture before SELECT so an insert during the query also wakes us.
    changed = request.app.state.anomaly_event
    if episode := await asyncio.to_thread(next_episode, after, agent_id):
        return episode

    try:
        await asyncio.wait_for(changed.wait(), timeout)
    except TimeoutError:
        pass

    # A final read also catches missed notifications.
    if episode := await asyncio.to_thread(next_episode, after, agent_id):
        return episode
    return Response(
        status_code=204, headers={"X-Cursor": str(after), "Cache-Control": "no-store"}
    )
