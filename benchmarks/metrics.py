"""Aggregate paired incidents and full control exposures separately."""

import numpy as np

from benchmarks.scenarios import CASES, WORKLOADS
from mona_core.detectors.anomaly_core import TICK
from mona_core.detectors.boosting import WEEK


def detection(incidents):
    delays = [
        e["delay_ticks"] * TICK / 60 for e in incidents if e["delay_ticks"] is not None
    ]
    return {
        "incidents": len(incidents),
        "hits": len(delays),
        "misses": len(incidents) - len(delays),
        "control_overlaps": sum(e["control_opened"] for e in incidents),
        "no_observed_change": sum(e["changed_ticks"] == 0 for e in incidents),
        "recall": len(delays) / len(incidents) if incidents else None,
        "median_minutes": float(np.median(delays)) if delays else None,
        "p95_minutes": float(np.percentile(delays, 95)) if delays else None,
    }


def summarize(weeks):
    incidents = [event for week in weeks for event in week["incidents"]]
    fp = sum(len(week["false_openings"]) for week in weeks)
    observed = sum(week["observed_ticks"] for week in weeks)
    return {
        **detection(incidents),
        "device_weeks": len(weeks),
        "coverage": observed / (WEEK * len(weeks)),
        "false_openings": fp,
        "fp_per_device_week": fp / len(weeks),
        "resources": {
            name: detection([e for e in incidents if e["case"].startswith(name + "-")])
            for name in ("cpu", "ram")
        },
        "cases": {
            case: detection([e for e in incidents if e["case"] == case])
            for case in CASES
        },
    }


def report(weeks):
    return {
        "all": summarize(weeks),
        "weeks": {
            str(number): summarize([w for w in weeks if w["week"] == number])
            for number in (1, 2)
        },
        "workloads": {
            name: summarize([w for w in weeks if w["workload"] == name])
            for name in WORKLOADS
        },
    }


def print_report(summary):
    def minutes(value):
        return "-" if value is None else f"{value:.1f}"

    print(
        "Group          Hits/total   Recall     CPU     RAM    FP/weeks   FP/wk   Coverage  Overlap  p50/p95 min"
    )
    for group, row in [
        ("Overall", summary["all"]),
        ("Days 1-7", summary["weeks"]["1"]),
        ("Days 8-14", summary["weeks"]["2"]),
        *summary["workloads"].items(),
    ]:
        resources = row["resources"]
        print(
            f"{group:13} {row['hits']:5}/{row['incidents']:<5} {row['recall']:7.1%}"
            f" {resources['cpu']['recall']:7.1%} {resources['ram']['recall']:7.1%}"
            f" {row['false_openings']:5}/{row['device_weeks']:<4} {row['fp_per_device_week']:6.2f}"
            f" {row['coverage']:9.1%} {row['control_overlaps']:8}"
            f"  {minutes(row['median_minutes'])}/{minutes(row['p95_minutes'])}"
        )
    print(f"Incidents with no observed change: {summary['all']['no_observed_change']}")
    print("Case                 Hits/total    Recall   Days 1-7   Days 8-14")
    for name, case in summary["all"]["cases"].items():
        print(
            f"{name:19} {case['hits']:5}/{case['incidents']:<5} {case['recall']:8.1%}"
            f" {summary['weeks']['1']['cases'][name]['recall']:10.1%}"
            f" {summary['weeks']['2']['cases'][name]['recall']:11.1%}"
        )
