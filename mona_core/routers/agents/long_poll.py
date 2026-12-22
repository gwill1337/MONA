import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

import asyncpg
from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select

from mona_core.config import settings
from mona_core.db import Anomaly, SessionLocal, engine
from mona_core.routers.agents.crud import AGENT, AGENTS, require_agent
from mona_core.schemas.agent import AgentOut, AgentPollResponse
from mona_core.schemas.anomalies import AnomalySchema
from mona_core.security import user_router


@asynccontextmanager
async def listen(app: FastAPI):
    app.state.anomaly_event = asyncio.Event()

    def notify(*_):
        app.state.anomaly_event.set()
        app.state.anomaly_event = asyncio.Event()

    if engine.dialect.name != "postgresql":  # SQLite tests
        yield
        return

    conn = await asyncpg.connect(settings.postgres_url)
    try:
        await conn.add_listener("mona_anomaly", notify)
        yield
    finally:
        await conn.close()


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
