"""Metric collection and user-model training Celery tasks."""

import logging
import math
import os
from datetime import UTC, datetime, timedelta
from itertools import groupby

import httpx2
import numpy as np
from sqlalchemy import select

from mona_core import model_registry
from mona_core.anomaly_core import TICK, as_utc, fill, grid, known_anomaly_mask
from mona_core.boosting import MIN_POINTS as MIN_TRAINING_POINTS
from mona_core.boosting import WEEK, dump_model, fit_profile
from mona_core.celery_conf import app
from mona_core.db import Anomaly, Device, Metric, SessionLocal, TrainedModel

logger = logging.getLogger(__name__)

PROMETHEUS_URL = os.getenv(
    "PROMETHEUS_URL",
    "http://prometheus-main-metrics.mona.svc:9090",
).rstrip("/")

MAX_STORED_MODELS = 10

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
            if job and math.isfinite(value):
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


@app.task(name="tasks.train_model_task", soft_time_limit=900, time_limit=960)
def train_model_task(hours: float, note: str = "", activate: bool = True):
    """Train a pair of boosted detectors per device for a selected reference period."""
    if not 1.5 <= hours <= 168:
        return {
            "status": "error",
            "message": "Choose between 1.5 and 168 reference hours.",
        }
    db = SessionLocal()
    try:
        end = datetime.now(UTC)
        since = end - timedelta(hours=hours)
        rows = db.execute(
            select(
                Metric.device,
                Metric.timestamp,
                Metric.cpu,
                Metric.ram,
            )
            .where(
                Metric.timestamp >= since,
                Metric.timestamp < end,
                Metric.device.is_not(None),
            )
            .order_by(Metric.device, Metric.timestamp, Metric.id)
            .execution_options(yield_per=2048)
        )

        profiles = {}
        period_bounds: list[tuple[datetime, datetime]] = []
        excluded_points = largest_device_sample = n_points = 0
        for device_name, group in groupby(rows, key=lambda r: r.device):
            device_rows = list(group)
            origin = as_utc(device_rows[0].timestamp).timestamp()
            size = min(
                WEEK,
                round((as_utc(device_rows[-1].timestamp).timestamp() - origin) / TICK)
                + 1,
            )
            data, valid, sources = grid(device_rows, origin, size)
            anomaly_times = db.scalars(
                select(Anomaly.timestamp).where(
                    Anomaly.device == device_name,
                    Anomaly.timestamp >= since - timedelta(minutes=5),
                )
            ).all()
            excluded = known_anomaly_mask(
                origin + np.arange(size) * TICK, data[:, 0], data[:, 1], anomaly_times
            )
            excluded_points += int((valid & excluded).sum())
            valid &= ~excluded
            used = np.flatnonzero(valid)
            largest_device_sample = max(largest_device_sample, len(used))
            if len(used) < MIN_TRAINING_POINTS:
                continue
            profile = fit_profile(fill(data, valid), valid, origin)
            if profile is None:
                continue
            profiles[device_name] = profile
            period_bounds.append(
                (sources[used[0]].timestamp, sources[used[-1]].timestamp)
            )
            n_points += len(used)
        if not profiles:
            if largest_device_sample < MIN_TRAINING_POINTS:
                message = (
                    "Not enough clean data for training. "
                    f"Found {largest_device_sample} points on a single device, "
                    f"but at least {MIN_TRAINING_POINTS} are required."
                )
            else:
                message = "Too many gaps in the training data. Choose a longer period."
            return {"status": "error", "message": message}

        record = TrainedModel(
            model_data=dump_model(profiles),
            trained_devices=list(profiles),
            trained_by=model_registry.USER,
            points_count=n_points,
            period_from=min(start for start, _ in period_bounds),
            period_to=max(end for _, end in period_bounds),
            note=(note or "").strip() or None,
            is_active=False,
        )
        db.add(record)
        db.flush()

        if activate:
            model_registry.activate(db, record.id)

        model_registry.prune(db, keep=MAX_STORED_MODELS)
        db.commit()

        return {
            "status": "success",
            "message": (
                f"Model trained on {n_points} clean points over the last {hours} h "
                f"({len(profiles)} device(s)); excluded {excluded_points} points "
                "around known anomalies."
                + ("" if activate else " Saved, not activated.")
            ),
        }

    except Exception:
        db.rollback()
        logger.exception("Server error during training model")
        return {"status": "error", "message": "Server error"}
    finally:
        db.close()
