"""Validated Context checkpoints. Callers own the history lock and transaction."""

from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal

import numpy as np

from mona_core.db import DetectionState
from mona_core.detectors.anomaly_core import TICK, as_utc
from mona_core.detectors.context import Context, Record, State
from mona_core.detectors.context_windows import KEEP

# A separate large column lets PostgreSQL reuse its TOAST value for 119 updates.
COMPACT = 120
SAMPLE = np.dtype([("values", "<f8", (2,)), ("valid", "u1")])


class Snapshot(Record):
    version: Literal[1] = 1
    device: str
    first_id: int
    origin: float
    cadence: int
    source_id: int
    profile: str
    switch: float | None
    state: State


def digest(header: bytes, base: bytes, delta: bytes) -> bytes:
    checksum = sha256(header)
    checksum.update(base)
    checksum.update(delta)
    return checksum.digest()


def save(
    row: DetectionState, snapshot: Snapshot, model: Context, advanced: int
) -> None:
    size = len(model.v)
    append = advanced + len(row.delta or b"") // SAMPLE.itemsize
    compact = not row.base or append >= COMPACT or advanced >= size
    count = size if compact else advanced
    block = np.empty(count, SAMPLE)
    block["values"] = model.x[-count:]
    block["valid"] = model.v[-count:]
    if compact:
        row.base = block.tobytes()
        row.delta = b""
    else:
        row.delta += block.tobytes()
    row.boundary = datetime.fromtimestamp(
        snapshot.origin + (snapshot.state.tick - 0.5) * TICK, UTC
    )
    row.metadata_bytes = snapshot.model_dump_json().encode()
    row.checksum = digest(row.metadata_bytes, row.base, row.delta)


def restore(row: DetectionState, origin: float) -> tuple[Snapshot, Context]:
    if (
        len(row.metadata_bytes) > 2_000_000
        or len(row.base) > KEEP * SAMPLE.itemsize
        or len(row.delta) >= COMPACT * SAMPLE.itemsize
        or row.checksum != digest(row.metadata_bytes, row.base, row.delta)
    ):
        raise ValueError("Invalid Context payload")
    snap = Snapshot.model_validate_json(row.metadata_bytes)
    if (snap.device, snap.first_id, snap.origin, snap.cadence) != (
        row.device,
        row.first_metric_id,
        origin,
        TICK,
    ):
        raise ValueError("Incompatible Context history")
    if (
        abs(
            as_utc(row.boundary).timestamp() - (origin + (snap.state.tick - 0.5) * TICK)
        )
        > 0.000002
    ):
        raise ValueError("Inconsistent Context boundary")
    snap.state.check()
    history = np.frombuffer(row.base + row.delta, SAMPLE)[-KEEP:]
    if (
        len(history) != min(KEEP, snap.state.tick)
        or (history["valid"] > 1).any()
        or not np.isfinite(history["values"]).all()
    ):
        raise ValueError("Invalid Context tail")
    model = Context()
    model.state = snap.state
    model.x = history["values"].copy()
    model.v = history["valid"].astype(bool)
    return snap, model
