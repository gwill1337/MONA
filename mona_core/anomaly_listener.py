"""Fan out PostgreSQL anomaly notifications to Bridge and background jobs."""

import asyncio
import logging
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI

from mona_core.agent_tasks import dispatch_analyses
from mona_core.config import settings
from mona_core.db.session import engine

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
        except (ValueError, asyncio.QueueFull):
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
