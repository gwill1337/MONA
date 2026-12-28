"""Metric collection task."""

import logging
import os
from datetime import UTC, datetime

import httpx2
from sqlalchemy import select

from mona_core.celery_conf import app
from mona_core.db.session import SessionLocal
from mona_core.db.tables import Device, Metric

logger = logging.getLogger(__name__)

PROMETHEUS_URL = os.getenv(
    "PROMETHEUS_URL",
    "http://prometheus-main-metrics.mona.svc:9090",
).rstrip("/")


PROMETHEUS_TIMEOUT_SECONDS = 5.0


_WIN_RAM_OS = (
    "avg by (job) ((1 - ("
    'windows_os_physical_memory_free_bytes{physical_pc="true"} / '
    'windows_cs_physical_memory_bytes{physical_pc="true"})) * 100)'
)
_WIN_RAM_MEMORY = (
    "avg by (job) ((1 - ("
    'windows_memory_available_bytes{physical_pc="true"} / '
    'windows_cs_physical_memory_bytes{physical_pc="true"})) * 100)'
)

EXPORTER_QUERIES: dict[str, tuple[str, str]] = {
    "linux": (
        "100 * (1 - avg by (job) ("
        'rate(node_cpu_seconds_total{physical_pc="true",mode="idle"}[1m])))',
        "avg by (job) ((1 - ("
        'node_memory_MemAvailable_bytes{physical_pc="true"} / '
        'node_memory_MemTotal_bytes{physical_pc="true"})) * 100)',
    ),
    "windows": (
        "100 * (1 - avg by (job) ("
        'rate(windows_cpu_time_total{physical_pc="true",mode="idle"}[1m])))',
        f"({_WIN_RAM_OS}) or ({_WIN_RAM_MEMORY})",
    ),
}


def _union(queries) -> str:
    return " or ".join(f"({q})" for q in queries)


LIVE_JOBS = 'max by (job) (up{physical_pc="true"}) == 1'
CPU_QUERY = f"({_union(cpu for cpu, _ in EXPORTER_QUERIES.values())}) and on (job) ({LIVE_JOBS})"
RAM_QUERY = f"({_union(ram for _, ram in EXPORTER_QUERIES.values())}) and on (job) ({LIVE_JOBS})"


def _query_prometheus(
    client: httpx2.Client, query: str, at: float | None = None
) -> dict[str, float]:
    """Return {job: value} for a grouped query; empty when the query fails."""
    try:
        response = client.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": query} if at is None else {"query": query, "time": at},
        )
        response.raise_for_status()
        series_list = response.json().get("data", {}).get("result", [])

        values: dict[str, float] = {}
        for series in series_list:
            job = series["metric"].get("job")
            value = float(series["value"][1])
            if job and 0 <= value <= 100:
                values[job] = value
        return values
    except (httpx2.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        logger.warning("Prometheus query failed; skipping collection: %s", exc)
        return {}


def _parse_exporters() -> dict[str, tuple[str, int]]:
    """Parse EXPORTERS="name:ip[:port],..." into {name: (ip, port)}."""
    exporters: dict[str, tuple[str, int]] = {}
    for entry in os.getenv("EXPORTERS", "").split(","):
        parts = [part.strip() for part in entry.split(":")]
        if len(parts) == 2:
            name, ip = parts
            port = 9100
        elif len(parts) == 3:
            name, ip, port_value = parts
            try:
                port = int(port_value)
            except ValueError:
                continue
            if not 1 <= port <= 65535:
                continue
        else:
            continue

        if name and ip:
            exporters[name] = (ip, port)
    return exporters


@app.task(name="tasks.collect_and_save")
def collect_and_save():
    """Collect CPU/RAM metrics from configured physical-PC exporters."""
    db = SessionLocal()
    try:
        existing = {device.name: device for device in db.scalars(select(Device)).all()}
        for name, (ip, port) in _parse_exporters().items():
            device = existing.get(name)
            if device is None:
                db.add(Device(name=name, ip=ip, port=port, is_active=True))
            elif device.ip != ip or device.port != port:
                device.ip = ip
                device.port = port
        db.commit()

        active_devices = db.scalars(
            select(Device).where(Device.is_active.is_(True))
        ).all()

        with httpx2.Client(timeout=PROMETHEUS_TIMEOUT_SECONDS) as client:
            collected_at = datetime.now(UTC)
            at = collected_at.timestamp()
            cpu_by_job = _query_prometheus(client, CPU_QUERY, at)
            ram_by_job = _query_prometheus(client, RAM_QUERY, at)

        results = []
        for device in active_devices:
            if device.name not in cpu_by_job or device.name not in ram_by_job:
                continue
            cpu, ram = cpu_by_job[device.name], ram_by_job[device.name]
            db.add(
                Metric(
                    cpu=cpu,
                    ram=ram,
                    device=device.name,
                    timestamp=collected_at,
                )
            )
            results.append(
                {"device": device.name, "cpu": round(cpu, 2), "ram": round(ram, 2)}
            )

        db.commit()
        return results

    except Exception as exc:
        db.rollback()
        logger.exception("Error collecting metrics")
        return {"error": str(exc)}
    finally:
        db.close()
