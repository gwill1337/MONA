"""Convert the trusted Cycle 9 training artifact to numeric-only inference data."""

from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def main():
    # resource_synthesis.fit trained two global models. Only RAM ships.
    model = joblib.load(ROOT / "benchmarks/resource_cycle5.joblib")[1]
    nodes = np.zeros((model.n_iter_, 45, 5))
    for i, (tree,) in enumerate(model._predictors):
        a = tree.nodes
        if a["is_categorical"].any():
            raise ValueError("Only numeric feature splits are supported")
        idx = np.arange(len(a))
        leaf = a["is_leaf"] != 0
        nodes[i, : len(a)] = np.column_stack(
            [
                a["feature_idx"],
                a["num_threshold"],
                np.where(leaf, idx, a["left"]),
                np.where(leaf, idx, a["right"]),
                a["value"],
            ]
        )
    np.savez_compressed(
        ROOT / "mona_core/ram_trend.npz",
        nodes=nodes,
        bias=model._baseline_prediction.item(),
    )


if __name__ == "__main__":
    main()
