import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

import asyncpg
from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select

from mona_core.agent_tasks import dispatch_analyses
from mona_core.config import settings
from mona_core.db import Anomaly, SessionLocal, engine
from mona_core.routers.agents.crud import AGENT, AGENTS, require_agent
from mona_core.schemas.agent import AgentOut, AgentPollResponse
from mona_core.schemas.anomalies import AnomalySchema
from mona_core.security import user_router

logger = logging.getLogger(__name__)


async def consume(queue: asyncio.Queue[int]) -> None:
    while True:
        ids = [await queue.get()]
        while not queue.empty() and len(ids) < 100:
            ids.append(queue.get_nowait())
        try:
            await asyncio.to_thread(dispatch_analyses, ids)
        except Exception:
            logger.exception("Anomaly dispatch failed")


async def subscribe(notify):
    conn = await asyncpg.connect(settings.postgres_url, timeout=10)
    disconnected = asyncio.Event()
    try:
        conn.add_termination_listener(lambda _: disconnected.set())
        await conn.add_listener("mona_anomaly", notify)
    except BaseException:
        conn.terminate()
        raise
    return conn, disconnected


async def maintain(conn, disconnected, notify):
    try:
        while True:
            await disconnected.wait()
            logger.warning("Anomaly listener disconnected")
            delay = 1
            while True:
                await asyncio.sleep(delay)
                try:
                    conn, disconnected = await subscribe(notify)
                    break
                except Exception:
                    logger.exception("Cannot reconnect anomaly listener")
                    delay = min(delay * 2, 30)
    finally:
        await conn.close(timeout=5)


@asynccontextmanager
async def listen(app: FastAPI):
    app.state.anomaly_event = asyncio.Event()
    if engine.dialect.name != "postgresql":  # SQLite tests
        yield
        return

    queue: asyncio.Queue[int] = asyncio.Queue(maxsize=10000)

    def notify(_conn, _pid, _channel, payload: str):
        app.state.anomaly_event.set()
        app.state.anomaly_event = asyncio.Event()
        try:
            event_id = int(payload)
            if event_id > 0:
                queue.put_nowait(event_id)
        except ValueError, asyncio.QueueFull:
            logger.warning("Invalid anomaly notification or dispatch queue full")

    conn, disconnected = await subscribe(notify)
    async with asyncio.TaskGroup() as group:
        listener = group.create_task(maintain(conn, disconnected, notify))
        consumer = group.create_task(consume(queue))
        try:
            yield
        finally:
            listener.cancel()
            consumer.cancel()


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
        if agent is not None and agent.provider.lower() == "custom":
            raise HTTPException(409, "Custom agents run directly in MONA")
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
