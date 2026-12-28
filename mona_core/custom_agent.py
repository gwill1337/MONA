"""OpenAI-compatible model discovery and non-streaming anomaly analysis."""

import asyncio
import json
import socket
from ipaddress import IPv6Address, ip_address, ip_network
from urllib.parse import urlsplit

import httpx2
from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr

from mona_core.config import settings
from mona_core.db.tables import Agent
from mona_core.schemas.agent import AgentModels, AnalysisCreate
from mona_core.schemas.anomalies import AnomalySchema


class AgentError(Exception):
    """Safe to display without including remote responses or credentials."""


def api_root(value: str) -> str:
    url = value.rstrip("/")
    try:
        parts = urlsplit(url)
        parts.port  # Validate port syntax and range.
    except ValueError:
        raise AgentError("Invalid Custom Agent URL.") from None
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or not url.isprintable()
        or " " in url
        or any(c in url for c in "?#\\")
    ):
        raise AgentError("Invalid Custom Agent URL.")
    return url if parts.path else url + "/v1"


def endpoint(value: str) -> str:
    root = api_root(value)
    allowed = settings.custom_agent_urls
    if allowed is not None and root not in {api_root(entry) for entry in allowed}:
        raise AgentError("Base URL is not in CUSTOM_AGENT_URLS.")
    return root


PRIVATE_NETWORKS = tuple(
    ip_network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
)


def permitted(address: str, host: str, *, private: bool = False) -> bool:
    ip = ip_address(address)
    if isinstance(ip, IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour or ip.teredo or ip in ip_network("64:ff9b::/96"):
            return False
    if ip.is_multicast or ip.is_reserved or str(ip) == "168.63.129.16":
        return False
    if ip.is_global:
        return True
    # Only explicit roots or the Docker Desktop gateway may reach a LAN.
    return (private or host == "host.docker.internal") and any(
        ip in network for network in PRIVATE_NETWORKS
    )


async def destination(root: str, *, private: bool = False) -> tuple[httpx2.URL, str]:
    url = httpx2.URL(root)
    host = url.raw_host.decode("ascii")
    if not host or "%" in host or url.userinfo or url.port == 0:
        raise AgentError("Invalid Custom Agent URL.")
    records = await asyncio.get_running_loop().getaddrinfo(
        host, url.port, type=socket.SOCK_STREAM
    )
    addresses = [str(record[4][0]) for record in records]
    if not addresses or not all(
        permitted(address, host, private=private) for address in addresses
    ):
        raise AgentError(
            "Blocked network address. Private servers require an explicit allowlist."
        )
    # Pin the checked IP so DNS cannot change between validation and connect.
    address = next((ip for ip in addresses if ":" not in ip), addresses[0])
    return url.copy_with(host=address), host


def cipher() -> Fernet:
    key = settings.custom_agent_encryption_key
    if key:
        try:
            return Fernet(key.get_secret_value())
        except ValueError:
            pass
    raise AgentError("Configure CUSTOM_AGENT_ENCRYPTION_KEY on API and worker.")


def credentials(key: SecretStr | None) -> str:
    value = key.get_secret_value().strip() if key else ""
    if value and (not value.isascii() or not value.isprintable() or " " in value):
        raise AgentError("Invalid API key.")
    return value


def stored_key(agent: Agent) -> str:
    token = agent.settings.get("encrypted_api_key")
    if not isinstance(token, str):
        return ""
    try:
        return cipher().decrypt(token).decode()
    except InvalidToken:
        raise AgentError("Cannot decrypt the saved API key.") from None


def save_key(agent: Agent, key: SecretStr | None) -> None:
    value = credentials(key)
    agent.settings.pop("encrypted_api_key", None)
    if value:
        if not agent.settings.get("base_url"):
            raise AgentError("Set a URL before saving a key.")
        agent.settings["encrypted_api_key"] = cipher().encrypt(value.encode()).decode()


def configure(agent: Agent, key: SecretStr | None, replace: bool) -> None:
    url = agent.settings.get("base_url")
    if agent.provider.lower() != "custom":
        if url or key:
            raise AgentError("Connection settings require a custom agent.")
        if agent.has_api_key:
            del agent.settings["encrypted_api_key"]
        return

    if url and (agent.enabled or replace):
        endpoint(str(url))
    if agent.enabled and (not url or not agent.model):
        raise AgentError("Base URL and Model / Agent are required to enable analysis.")
    if replace:
        save_key(agent, key)


async def request(url: str, key: str, payload: dict | None = None):
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    timeout = 120 if payload else 8
    path = "/chat/completions" if payload else "/models"
    try:
        async with (
            asyncio.timeout(timeout),
            httpx2.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=timeout
            ) as client,
        ):
            root = endpoint(url)
            target, host = await destination(
                root + path, private=settings.custom_agent_urls is not None
            )
            headers["Host"] = httpx2.URL(root).netloc.decode("ascii")
            async with client.stream(
                "POST" if payload else "GET",
                target,
                extensions={"sni_hostname": host},
                headers=headers,
                json=payload,
            ) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 4 * 1024 * 1024:
                        raise AgentError("Custom Agent response too large.")
                return json.loads(data)
    except httpx2.HTTPStatusError as exc:
        raise AgentError(
            f"Custom Agent returned HTTP {exc.response.status_code}."
        ) from None
    except (httpx2.HTTPError, httpx2.InvalidURL, OSError, ValueError) as exc:
        raise AgentError("Check the Custom Agent URL and server availability.") from exc


async def discover(url: str, key: str) -> AgentModels:
    result = await request(url, key)
    try:
        return AgentModels(
            models=list(dict.fromkeys(item["id"] for item in result["data"]))[:500]
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise AgentError("Invalid model list. Enter the ID manually.") from exc


async def analyze(agent: Agent, event: AnomalySchema) -> str:
    result = await request(
        str(agent.settings["base_url"]),
        stored_key(agent),
        {
            "model": agent.model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": f"{agent.prompt}\n\nMONA anomaly (JSON)\n{event.model_dump_json()}",
                }
            ],
        },
    )
    try:
        content = result["choices"][0]["message"]["content"]
        return AnalysisCreate(anomaly_id=event.id, response=content).response
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise AgentError("Invalid chat completion.") from exc
