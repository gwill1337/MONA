"""Time the public detector on fixed inputs without starting a worker or a DB."""

from datetime import UTC, datetime
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace

from mona_core.anomaly_core import TICK
from mona_core.detection import detect

ORIGIN = 1_700_000_000
REPEATS = 25


def series(cpu=30.0, ram=30.0, stride=1):
    return [
        SimpleNamespace(
            id=i,
            device="synthetic",
            timestamp=datetime.fromtimestamp(ORIGIN + i * TICK, UTC),
            cpu=cpu if i >= 105 else 30.0,
            ram=ram if i >= 119 else 30.0,
        )
        for i in range(130)
        if i % stride == 0
    ]


def main():
    cases = [
        ("steady", series(), None),
        ("cpu-plateau", series(cpu=98.5), "CPU"),
        ("ram-below", series(ram=95.4), None),
        ("ram-threshold", series(ram=95.5), "RAM"),
        ("sparse", series(cpu=98.5, ram=98.0, stride=4), None),
    ]
    print(f"Median detector time across {REPEATS} warm calls per case")
    for name, rows, expected in cases:
        times = []
        for iteration in range(REPEATS + 1):
            start = perf_counter_ns()
            events = detect(rows, ORIGIN, ORIGIN + 119 * TICK)
            elapsed = perf_counter_ns() - start
            if len(events) != int(expected is not None) or (
                expected is not None and expected not in events[0]["reason"]
            ):
                raise SystemExit(
                    f"{name}: expected {expected or 'no opening'}, got {events}"
                )
            if iteration:
                times.append(elapsed / 1_000_000)
        print(f"{name:16} {median(times):7.3f} ms   openings={len(events)}")


if __name__ == "__main__":
    main()
