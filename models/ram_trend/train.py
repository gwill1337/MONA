"""Rebuild the MONA Trend classifier from synthetic inputs only."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from export_ram import export
from fleets import FLEETS, candidates, replay, views
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits


def make_examples(r, x, k, n):
    a = views(x)[r.integers(0, len(x) - 119, n)].copy()
    ticks = np.arange(-119, 1) + r.integers(
        13 if k == 0 else 9, 55 if k == 0 else 119, (n, 1)
    )
    start = np.argmax(ticks > 0, 1)
    y = a[:, :, k]
    before = y[np.arange(n), start - 1, None]
    if not k:
        duration = r.choice([1, 1, 1, 2, 3, 4, 5, 7, 11, 15, 20], (n, 1))
        p = np.clip(ticks / duration, 0, 1)
        power = r.uniform(0.65, 2.2, (n, 1))
        p = np.where(r.random((n, 1)) < 0.5, p**power, (1 - np.cos(np.pi * p)) * 0.5)
        delta = r.standard_normal(y.shape)
        corr = r.uniform(-0.15, 0.84, (n, 1))
        for j in range(1, 120):
            delta[:, j] = (
                corr[:, 0] * delta[:, j - 1]
                + np.sqrt(1 - corr[:, 0] ** 2) * delta[:, j]
            )
        wobble = r.uniform(0, 1.5, (n, 1)) * np.sin(ticks / r.uniform(0.8, 6, (n, 1)))
        noise = r.uniform(0.16, 2.45, (n, 1)) * delta + wobble
        breaks = (r.random(y.shape) < r.uniform(0.02, 0.34, (n, 1))) * r.choice(
            [0, 0, 0, 4, 7, 11], (n, 1)
        )
        target = r.uniform(96.6, 100.7, (n, 1)) + noise - breaks
        z = before + p * (target - before)
    else:
        p = np.maximum(ticks, 0) / ticks[:, -1:]
        rate = r.lognormal(0, 0.85, y.shape) * np.where(ticks > 0, 1.0, 0.0)
        gain = np.cumsum(rate, 1)
        p = np.where(
            r.random((n, 1)) < 0.55,
            gain / gain[:, -1:],
            p ** r.uniform(0.5, 1.9, (n, 1)),
        )
        fast = r.random((n, 1)) < 0.38
        p = np.where(fast, np.clip(ticks / r.uniform(0.8, 7, (n, 1)), 0, 1), p)
        goal = r.uniform(86, 102, (n, 1))
        z = y + p * (goal - before)
        z = np.where(fast & (r.random((n, 1)) < 0.25), before + p * (goal - before), z)
    y[:] = np.where(ticks > 0, np.maximum(y, z), y).clip(0, 100)
    rounded = r.random(n) < 0.3
    a[rounded] = a[rounded].round(1)
    return a


def feature(a, k):
    y = a[:, :, k]
    other = a[:, :, 1 - k]
    fs = []
    for w in [9, 14, 19, 22, 28, 38] if not k else [6, 12, 24, 40, 66, 100]:
        h = y[:, -w:]
        d = np.diff(h, axis=1)
        pre = y[:, -w - 8 : -w]
        fs.extend(
            [
                h.mean(1),
                h.std(1),
                h.min(1),
                np.abs(d).mean(1),
                d.max(1),
                d.min(1),
                np.mean(d[:, 1:] * d[:, :-1], 1),
                pre.mean(1),
                h[:, -4:].mean(1) - h[:, :4].mean(1),
                (h >= 99.98).mean(1),
                np.mean(abs(d) < 0.08, 1),
            ]
        )
        if not k:
            fs.extend(
                [(h < 95).mean(1), (np.abs(d) > 3).mean(1), np.mean((d > 1.6), 1)]
            )
        else:
            fs.extend([(d > 0.1).mean(1), np.mean(d > 2, 1), h.mean(1) - pre.mean(1)])
    if not k:
        d = np.diff(y[:, -48:], axis=1)
        for w in (3, 6, 10):
            rises = np.lib.stride_tricks.sliding_window_view(d, w, axis=1)
            fs.extend([rises.min(2).max(1), np.max(rises.mean(2) - rises.std(2), 1)])
    # Short local noise statistics. No host ID, clock, event location or family field.
    for v in (other, y):
        h = v[:, :-45]
        d = np.diff(h, axis=1)
        fs.extend(
            [
                h.std(1),
                abs(d).mean(1),
                np.mean(d[:, 1:] * d[:, :-1], 1),
                np.mean(abs(d) < 0.08, 1),
            ]
        )
    return np.column_stack(fs).astype("f")


def examples(job):
    seed, family = job
    rng = np.random.default_rng([seed, 133])
    x, observed, active = replay(seed, family)
    # Preserve the CPU draws that preceded RAM synthesis in the original run.
    for channel in (0, 1):
        indices = candidates(x, observed, active, channel)
        selected = rng.choice(indices, min(620, len(indices)), replace=False)
        positive = make_examples(rng, x[120:], channel, 200)
    normal = views(x)[selected - 119]
    samples = np.vstack([normal, positive])
    return feature(samples, 1), np.arange(len(samples)) >= len(normal)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Fit one device per family for a quick pipeline check.",
    )
    args = parser.parse_args()
    output = Path(__file__).resolve().parent / "local"
    output.mkdir(exist_ok=True)
    path = output / ("smoke.npz" if args.smoke else "candidate.npz")
    if path.exists():
        parser.error(f"Move the previous result before retrying: {path}")
    jobs = [
        (7100000 + 10000 * i + j, family)
        for i, family in enumerate(FLEETS)
        for j in range(1 if args.smoke else 90)
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        data = list(pool.map(examples, jobs, chunksize=3))
    x, y = map(np.concatenate, zip(*data))
    print(f"Training on {len(jobs)} devices and {len(y)} samples", flush=True)
    model = HistGradientBoostingClassifier(
        max_iter=145,
        max_leaf_nodes=23,
        max_bins=150,
        l2_regularization=1.5,
        min_samples_leaf=25,
        early_stopping=False,
        random_state=11,
    )
    with threadpool_limits(limits=1):
        export(model.fit(x, y), path)
    print(path)
    if not args.smoke:
        with (
            np.load(path, allow_pickle=False) as actual,
            np.load(output.parent / "ram_trend.npz", allow_pickle=False) as expected,
        ):
            for key in ("nodes", "bias"):
                np.testing.assert_array_equal(actual[key], expected[key])
        print("All tree nodes and the bias match the shipped model.")


if __name__ == "__main__":
    main()
