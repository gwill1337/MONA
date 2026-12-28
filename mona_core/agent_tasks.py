"""Dispatch only committed episodes. No credentials or prompts enter Celery."""

import asyncio
import logging
from collections.abc import Sequence
from hashlib import sha256
from time import monotonic, time
from uuid import UUID

from redis import Redis
from sqlalchemy import func, select

from mona_core import webhook_delivery
from mona_core.analyses import save_analysis
from mona_core.celery_conf import app
from mona_core.config import settings
from mona_core.custom_agent import AgentError, analyze, stored_key
from mona_core.db.session import SessionLocal
from mona_core.db.tables import Agent, AgentAnalysis, Anomaly
from mona_core.schemas.anomalies import AnomalySchema
from mona_core.webhook_delivery import Failure, WebhookError

logger = logging.getLogger(__name__)

WEBHOOK_DELAYS = (5, 10, 20)
WEBHOOK_WINDOW = 60


def dispatch_analyses(ids: Sequence[int]) -> None:
    try:
        with SessionLocal() as db:
            agents = db.execute(
                select(Agent.id, func.lower(Agent.provider)).where(
                    Agent.enabled, func.lower(Agent.provider).in_(("custom", "webhook"))
                )
            ).all()
    except Exception:
        logger.exception("Cannot list integrations after anomaly commit")
        return
    if not agents:
        return
    with Redis.from_url(settings.redis_url, socket_timeout=3) as redis:
        for event_id in ids:
            for agent_id, provider in agents:
                # Every replica receives NOTIFY. Reserve before publishing, even
                # when the per-device cooldown is disabled.
                key = f"agent:queued:{agent_id}:{event_id}"
                try:
                    if not redis.set(key, "1", nx=True, ex=3600):
                        continue
                    task = send_webhook if provider == "webhook" else analyze_episode
                    task.apply_async(args=(str(agent_id), event_id), retry=False)
                except Exception:
                    logger.exception(
                        "Cannot queue analysis for %s / %s", agent_id, event_id
                    )


def claim(agent: Agent, device: str) -> bool:
    seconds = int(str(agent.settings.get("cooldown_seconds", 300)))
    if not seconds:
        return True
    with Redis.from_url(settings.redis_url, socket_timeout=3) as redis:
        return bool(
            redis.set(f"agent:cooldown:{agent.id}:{device}", "1", nx=True, ex=seconds)
        )


@app.task(name="ml.send_webhook", ignore_result=True)
def send_webhook(
    agent_id: str,
    event_id: int,
    *,
    attempt: int = 1,
    url_hash: str | None = None,
    deadline: float | None = None,
) -> None:
    label = f"Webhook {agent_id} / anomaly {event_id} / attempt {attempt}"
    with SessionLocal() as db:
        agent = db.get(Agent, UUID(agent_id))
        if not agent or not agent.enabled or agent.provider.lower() != "webhook":
            logger.info("%s stopped: disabled or missing webhook", label)
            return
        url = agent.settings.get("base_url")
        row = db.get(Anomaly, event_id)
        if not isinstance(url, str) or not url or not row:
            logger.info("%s stopped: missing destination or anomaly", label)
            return
        event = AnomalySchema.model_validate(row)

    # Only the initial delivery claims cooldown. The URL itself may contain secrets.
    current_hash = sha256(url.encode()).hexdigest()
    if attempt == 1:
        if not claim(agent, event.device):
            logger.info("%s skipped: cooldown", label)
            return
        deadline = time() + WEBHOOK_WINDOW
    elif current_hash != url_hash:
        logger.info("%s stopped: destination changed", label)
        return
    if deadline is None or time() + webhook_delivery.TIMEOUT > deadline:
        logger.info("%s stopped: delivery window expired", label)
        return

    try:
        status = asyncio.run(
            webhook_delivery.send(url, stored_key(agent), agent.prompt, event)
        )
    except WebhookError as exc:
        reason = f"{exc.kind} (HTTP {exc.status})" if exc.status else exc.kind
        if exc.kind not in (Failure.CONNECTION, Failure.RATE_LIMIT):
            logger.warning("%s stopped: %s", label, reason)
            return
        if attempt > len(WEBHOOK_DELAYS):
            logger.warning("%s stopped: %s, attempt limit reached", label, reason)
            return
        delay = max(WEBHOOK_DELAYS[attempt - 1], exc.retry_after)
        if time() + delay + webhook_delivery.TIMEOUT > deadline:
            logger.warning(
                "%s stopped: %s, delay exceeds delivery window", label, reason
            )
            return
        send_webhook.apply_async(
            args=(agent_id, event_id),
            kwargs={
                "attempt": attempt + 1,
                "url_hash": current_hash,
                "deadline": deadline,
            },
            countdown=delay,
            retry=False,
        )
        logger.warning("%s: %s, retry in %s seconds", label, reason, delay)
    except AgentError:
        logger.warning("%s stopped: %s", label, Failure.CONFIGURATION)
    else:
        logger.info("%s delivered (HTTP %s)", label, status)


@app.task(name="ml.analyze_episode", ignore_result=True)
def analyze_episode(agent_id: str, event_id: int) -> None:
    with SessionLocal() as db:
        agent = db.get(Agent, UUID(agent_id))
        if not agent or not agent.enabled or agent.provider.lower() != "custom":
            return
        row = db.get(Anomaly, event_id)
        if not row or not agent.model or not agent.settings.get("base_url"):
            return
        if db.scalar(
            select(AgentAnalysis.id).where(
                AgentAnalysis.agent_id == agent.id, AgentAnalysis.anomaly_id == event_id
            )
        ):
            return
        event = AnomalySchema.model_validate(row)

    # Release the DB connection during inference. Keep the detached agent snapshot.
    if not claim(agent, event.device):
        return
    start = monotonic()
    try:
        response = asyncio.run(analyze(agent, event))
    except AgentError as exc:
        logger.warning("Custom agent %s / anomaly %s: %s", agent_id, event_id, exc)
        return
    duration = round((monotonic() - start) * 1000)
    with SessionLocal.begin() as db:
        if db.get(Anomaly, event_id, with_for_update={"read": True, "key_share": True}):
            save_analysis(db, agent, event_id, response, duration)
