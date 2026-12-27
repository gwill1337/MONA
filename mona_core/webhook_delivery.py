"""Outgoing anomaly notifications. Never include endpoint URLs in errors."""

import asyncio
import logging

import httpx2

from mona_core.config import settings
from mona_core.custom_agent import AgentError, destination
from mona_core.schemas.anomalies import AnomalySchema

# Both API and Celery may log full request URLs, including webhook secrets.
for name in ("httpx2", "httpcore2"):
    logging.getLogger(name).setLevel(logging.WARNING)


def endpoint(url: str) -> httpx2.URL:
    try:
        parsed = httpx2.URL(url)
    except (ValueError, httpx2.InvalidURL):
        raise AgentError("Invalid webhook URL.") from None
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.host
        or parsed.userinfo
        or parsed.port == 0
        or "#" in url
        or "\\" in url
        or not url.isprintable()
        or " " in url
    ):
        raise AgentError("Enter a complete HTTP or HTTPS webhook URL.")
    if settings.webhook_urls is not None and url not in settings.webhook_urls:
        raise AgentError("Endpoint URL is not in WEBHOOK_URLS.")
    return parsed


def payload(prompt: str, anomaly: AnomalySchema) -> dict:
    return {
        "prompt": prompt.strip() or None,
        "anomaly": anomaly.model_dump(mode="json"),
    }


SAMPLE = AnomalySchema.model_validate(
    {
        "id": 0,
        "metric_id": 0,
        "device": "MONA-test",
        "cpu": 99.5,
        "ram": 97.8,
        "timestamp": "2026-01-01T00:00:00Z",
        "detected_at": "2026-01-01T00:00:03Z",
        "reason": "Test anomaly",
        "score": 0.99,
    }
)


async def send(url: str, key: str, prompt: str, anomaly: AnomalySchema) -> int:
    parsed = endpoint(url)
    headers = {"Host": parsed.netloc.decode("ascii")}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        async with (
            asyncio.timeout(5),
            httpx2.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=5
            ) as client,
        ):
            target, host = await destination(
                url, private=settings.webhook_urls is not None
            )
            async with client.stream(
                "POST",
                target,
                headers=headers,
                extensions={"sni_hostname": host},
                json=payload(prompt, anomaly),
            ) as response:
                if not response.is_success:
                    raise AgentError(f"Webhook returned HTTP {response.status_code}.")
                return response.status_code
    except (httpx2.HTTPError, httpx2.InvalidURL, OSError, ValueError):
        raise AgentError("Webhook unreachable or timed out.") from None
