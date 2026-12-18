"""Per-device training and non-executable storage for MONA's two boosted models."""

from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.ndimage import maximum_filter1d
from sklearn.ensemble import GradientBoostingClassifier

DAY = 2880
WEEK = 7 * DAY
WINDOW = 120
MIN_WINDOWS = 60
MIN_POINTS = WINDOW + MIN_WINDOWS - 1
RAM_SHA256 = "dbb18491eb4fa222451c9b730384ffd1404708867371ef4b8915af9a87ad4e57"


def margin(nodes, features, bias=0.0):
    """Evaluate all trees in parallel. Leaves point to themselves."""
    if not len(features):
        return np.empty(0)
    tree = np.arange(len(nodes))
    row = np.arange(len(features))[:, None]
    idx = np.zeros((len(features), len(nodes)), dtype=int)
    for _ in range(nodes.shape[1]):
        current = nodes[tree, idx]
        left = features[row, current[:, :, 0].astype(int)] <= current[:, :, 1]
        nxt = np.where(left, current[:, :, 2], current[:, :, 3]).astype(int)
        if np.array_equal(idx, nxt):
            return bias + current[:, :, 4].sum(1)
        idx = nxt
    raise ValueError("Invalid tree cycle")


@cache
def ram_tree():
    root = Path(__file__).resolve().parents[1]
    payload = (root / "models" / "ram_trend" / "ram_trend.npz").read_bytes()
    if sha256(payload).hexdigest() != RAM_SHA256:
        raise ValueError("RAM trend model checksum mismatch")
    with np.load(BytesIO(payload), allow_pickle=False) as model:
        return model["nodes"], model["bias"].item()


def ram_margin(h):
    """MONA Trend classifier. Column order matches models/ram_trend/train.py."""
    y = h[:, :, 1]
    cols = []
    for w in (6, 12, 24, 40, 66, 100):
        v = y[:, -w:]
        d = np.diff(v)
        pre = y[:, -w - 8 : -w].mean(1)
        cols.extend(
            [
                v.mean(1),
                v.std(1),
                v.min(1),
                abs(d).mean(1),
                d.max(1),
                d.min(1),
                (d[:, 1:] * d[:, :-1]).mean(1),
                pre,
                v[:, -4:].mean(1) - v[:, :4].mean(1),
                (v >= 99.98).mean(1),
                (abs(d) < 0.08).mean(1),
                (d > 0.1).mean(1),
                (d > 2).mean(1),
                v.mean(1) - pre,
            ]
        )
    for channel in (0, 1):
        v = h[:, :-45, channel]
        d = np.diff(v)
        cols.extend(
            [
                v.std(1),
                abs(d).mean(1),
                (d[:, 1:] * d[:, :-1]).mean(1),
                (abs(d) < 0.08).mean(1),
            ]
        )
    nodes, bias = ram_tree()
    return margin(nodes, np.column_stack(cols).astype(np.float32), bias)


def features(y):
    cols = []
    for w in (10, 20, 40, 80):
        v = y[:, -w:]
        d = np.diff(v)
        cols.extend(
            [
                v.mean(1),
                v.std(1),
                v.min(1),
                v[:, -5:].mean(1) - v[:, :5].mean(1),
                d.max(1),
                d.min(1),
                abs(d).mean(1),
                (v >= 97).mean(1),
            ]
        )
    return np.column_stack(cols).astype(np.float32)


@dataclass
class Profile:
    trees: np.ndarray
    habitual: np.ndarray
    origin: float

    def __post_init__(self):
        trees, habitual, origin = self.trees, self.habitual, self.origin
        if (
            trees.shape != (2, 32, 7, 5)
            or habitual.shape != (2, DAY)
            or habitual.dtype != bool
            or trees.dtype != np.float64
            or not np.isfinite(trees).all()
            or not np.isfinite(origin)
        ):
            raise ValueError("Invalid adaptive profile")

        features = trees[..., 0]
        children = trees[..., 2:4]
        positions = np.arange(7)[:, None]
        # Scikit-learn numbers descendants after parents. Unused slots are zero.
        invalid_link = (children < positions) & np.any(trees != 0, axis=-1)[..., None]
        if (
            np.any(features != np.floor(features))
            or np.any((features < 0) | (features >= 32))
            or np.any(children != np.floor(children))
            or np.any(children >= 7)
            or np.any(invalid_link)
        ):
            raise ValueError("Invalid profile tree indices")

    def encode(self) -> bytes:
        buf = BytesIO()
        np.savez_compressed(
            buf, trees=self.trees, habitual=self.habitual, origin=self.origin
        )
        return buf.getvalue()

    @classmethod
    def decode(cls, data: bytes):
        with np.load(BytesIO(data), allow_pickle=False) as archive:
            trees = archive["trees"]
            habitual = archive["habitual"]
            origin = float(archive["origin"])
        return cls(trees, habitual, origin)


def dump_model(profiles: dict[str, Profile]) -> bytes:
    buf = BytesIO()
    np.savez_compressed(
        buf,
        devices=np.array(list(profiles)),
        trees=np.stack([p.trees for p in profiles.values()]),
        habitual=np.stack([p.habitual for p in profiles.values()]),
        origins=np.array([p.origin for p in profiles.values()]),
    )
    return buf.getvalue()


def load_model(data: bytes, devices: list[str]) -> dict[str, Profile]:
    with np.load(BytesIO(data), allow_pickle=False) as archive:
        if archive["devices"].tolist() != devices:
            raise ValueError("Profile device mismatch")
        return {
            device: Profile(trees, habitual, float(origin))
            for device, trees, habitual, origin in zip(
                devices,
                archive["trees"],
                archive["habitual"],
                archive["origins"],
                strict=True,
            )
        }


def _positives(r, windows, k, n):
    """Perturb copies of past windows with CPU plateaus, dips or RAM leaks."""
    a = windows[r.integers(0, len(windows), n)].copy()
    ticks = np.arange(-119, 1) + r.integers(
        13 if k == 0 else 9, 55 if k == 0 else 119, (n, 1)
    )
    start = np.argmax(ticks > 0, 1)
    y = a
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


def fit_profile(values: np.ndarray, valid: np.ndarray, origin: float) -> Profile | None:
    """Fit MONA Adaptive GB for both channels if the interval has enough data."""
    if len(valid) < MIN_POINTS or len(valid) > WEEK:
        return None
    eligible = np.flatnonzero(sliding_window_view(valid, WINDOW).sum(1) >= 108)
    if len(eligible) < MIN_WINDOWS or valid.sum() < MIN_POINTS:
        return None
    trees = np.zeros((2, 32, 7, 5))
    habitual = np.zeros((2, DAY), bool)
    for k, level in enumerate((93, 86)):
        y = values[:, k]
        rng = np.random.default_rng([811, len(y), k])
        history = sliding_window_view(y, WINDOW)
        order = eligible[np.argsort(y[eligible + WINDOW - 1])]
        idx = np.r_[rng.choice(eligible, 120), rng.choice(order[-240:], 120)]
        examples = np.vstack((history[idx], _positives(rng, history, k, 240)))
        examples = examples.round(int(np.any(y % 1)))
        model = GradientBoostingClassifier(
            n_estimators=32,
            max_depth=2,
            min_samples_leaf=12,
            learning_rate=0.12,
            random_state=85101,
        )
        model.fit(features(examples), np.arange(480) >= 240)
        # Balanced classes give a zero initial log-odds. Store only numeric splits.
        for i, estimator in enumerate(model.estimators_[:, 0]):
            tree = estimator.tree_
            ids = np.arange(tree.node_count)
            leaf = tree.children_left < 0
            trees[k, i, : tree.node_count] = np.column_stack(
                [
                    np.where(leaf, 0, tree.feature),
                    tree.threshold,
                    np.where(leaf, ids, tree.children_left),
                    np.where(leaf, ids, tree.children_right),
                    tree.value[:, 0, 0] * model.learning_rate,
                ]
            )
        cumulative = np.r_[0, np.cumsum((y >= level) & valid)]
        end = np.arange(1, len(cumulative))
        start = np.maximum(0, end - 14)
        frequent = (cumulative[end] - cumulative[start]) / (end - start) > 0.78
        daily = np.pad(frequent, (0, WEEK - len(y))).reshape(7, DAY)
        habitual[k] = maximum_filter1d(daily, size=181, axis=1, mode="wrap").sum(0) >= 3
    return Profile(trees, habitual, origin)
