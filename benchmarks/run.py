"""Run detector smoke checks or a paired synthetic quality evaluation."""

import argparse
import json
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace

from benchmarks.metrics import print_report, report
from benchmarks.replay import replay_device
from benchmarks.scenarios import SPLITS
from mona_core.detectors.anomaly_core import TICK
from mona_core.detectors.boosting import RAM_SHA256
from mona_core.detectors.detection import detect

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


def smoke():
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=("smoke", "quality", "full"),
        default="smoke",
        help="Run five smoke checks (default) or replay 8 (quality) or 112 (full) devices",
    )
    parser.add_argument(
        "--split", choices=SPLITS, help="Use validation (default) for development"
    )
    parser.add_argument("--seed", type=int, help="Replay seed (default 42)")
    parser.add_argument(
        "--detector",
        choices=("hybrid", "initial", "both"),
        help="Use automatic profiles, keep initial models for both weeks, or run both policies",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        help="Print tables (default) or JSON including individual trials",
    )
    args = parser.parse_args(argv)
    if args.suite == "smoke":
        if any(
            x is not None for x in (args.split, args.seed, args.detector, args.format)
        ):
            parser.error("Replay options require --suite quality or --suite full")
        return smoke()

    seed = 42 if args.seed is None else args.seed
    if not 0 <= seed < 2**32:
        parser.error("--seed must be an unsigned 32-bit integer")
    split = args.split or "validation"
    devices = 8 if args.suite == "quality" else 112
    detectors = (
        ("hybrid", "initial")
        if args.detector == "both"
        else (args.detector or "hybrid",)
    )
    output = {
        "suite": args.suite,
        "split": split,
        "seed": seed,
        "devices": devices,
        "tick_seconds": TICK,
        "python": platform.python_version(),
        "versions": {p: version(p) for p in ("numpy", "scipy", "scikit-learn")},
        "ram_sha256": RAM_SHA256,
        "results": {},
    }
    for detector in detectors:
        weeks = [
            week
            for i in range(devices)
            for week in replay_device(seed, split, i, detector)
        ]
        summary = report(weeks)
        output["results"][detector] = {"summary": summary, "device_weeks": weeks}
        if args.format != "json":
            print(
                f"Synthetic {args.suite} | {detector} | {devices} devices | {split} | seed {seed}"
            )
            print_report(summary)
    if args.format == "json":
        print(json.dumps(output, allow_nan=False))


if __name__ == "__main__":
    main()
