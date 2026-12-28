"""Outgoing anomaly notifications. Never include endpoint URLs in errors."""

import asyncio
import logging
import socket
import ssl
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from enum import StrEnum
from math import ceil

import httpx2

from mona_core.config import settings
from mona_core.custom_agent import AgentError, destination
from mona_core.schemas.anomalies import AnomalySchema

# Both API and Celery may log full request URLs, including webhook secrets.
for name in ("httpx2", "httpcore2"):
    logging.getLogger(name).setLevel(logging.WARNING)

TIMEOUT = 5


class Failure(StrEnum):
    CONNECTION = "temporary connection failure"
    RATE_LIMIT = "rate limited"
    CONFIGURATION = "configuration or access error"
    SERVER = "server error"
    UNKNOWN = "delivery outcome unknown"


class WebhookError(AgentError):
    def __init__(
        self, kind: Failure, status: int | None = None, retry_after: int = 0
    ) -> None:
        self.kind = kind
        self.status = status
        self.retry_after = retry_after
        super().__init__(
            f"Webhook returned HTTP {status}."
            if status is not None
            else "Webhook unreachable or timed out."
        )


def retry_after(value: str) -> int:
    value = value.strip()
    if value.isascii() and value.isdecimal():
        # Bound conversion of untrusted input. Larger delays exceed any retry window.
        return int((value.lstrip("0") or "0")[:9])
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=UTC)
        return max(0, ceil((date - datetime.now(UTC)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return 0


def connection_failure(exc: BaseException | None) -> Failure:
    # HTTPX and AnyIO wrap the original socket/TLS error.
    while exc is not None:
        if isinstance(exc, ssl.SSLError):
            return Failure.CONFIGURATION
        if isinstance(exc, socket.gaierror):
            return (
                Failure.CONNECTION
                if exc.errno == socket.EAI_AGAIN
                else Failure.CONFIGURATION
            )
        if isinstance(
            exc, (ConnectionRefusedError, TimeoutError, httpx2.ConnectTimeout)
        ):
            return Failure.CONNECTION
        exc = exc.__cause__
    return Failure.UNKNOWN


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

    # The overall timeout can fire before HTTPX's own connect timeout. Only
    # retry it while resolving DNS or inside a known TCP/TLS connection phase.
    connecting = True

    async def trace(name: str, info: dict) -> None:
        nonlocal connecting
        connecting = name in (
            "connection.connect_tcp.started",
            "connection.connect_tcp.failed",
            "connection.start_tls.started",
            "connection.start_tls.failed",
        )

    try:
        async with (
            asyncio.timeout(TIMEOUT),
            httpx2.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=TIMEOUT
            ) as client,
        ):
            target, host = await destination(
                url, private=settings.webhook_urls is not None
            )
            connecting = False
            async with client.stream(
                "POST",
                target,
                headers=headers,
                extensions={"sni_hostname": host, "trace": trace},
                json=payload(prompt, anomaly),
            ) as response:
                status = response.status_code
                if response.is_success:
                    return status
                if status == 429:
                    raise WebhookError(
                        Failure.RATE_LIMIT,
                        status,
                        retry_after(response.headers.get("Retry-After", "")),
                    )
                if response.is_server_error:
                    raise WebhookError(Failure.SERVER, status)
                raise WebhookError(Failure.CONFIGURATION, status)
    except (
        httpx2.ConnectError,
        httpx2.ConnectTimeout,
        socket.gaierror,
        ConnectionRefusedError,
        ssl.SSLError,
    ) as exc:
        raise WebhookError(connection_failure(exc)) from None
    except TimeoutError:
        raise WebhookError(
            Failure.CONNECTION if connecting else Failure.UNKNOWN
        ) from None
    except (httpx2.InvalidURL, ValueError):
        raise WebhookError(Failure.CONFIGURATION) from None
    except (httpx2.HTTPError, OSError):
        raise WebhookError(Failure.UNKNOWN) from None
