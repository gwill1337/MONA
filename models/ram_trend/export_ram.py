"""Export a fitted sklearn model to the numeric MONA tree format."""

from pathlib import Path

import numpy as np


def export(model, destination: Path):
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
    with destination.open("xb") as stream:
        np.savez_compressed(stream, nodes=nodes, bias=model._baseline_prediction.item())
