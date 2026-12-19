"""Production services must run with the runtime model alone."""

import ast
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from mona_core.detectors import boosting

ROOT = Path(__file__).resolve().parents[2]


def test_runtime_has_no_offline_imports():
    problems = []
    for directory in ("mona_core", "mcp"):
        for path in (ROOT / directory).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    names = [node.module or ""]
                else:
                    continue
                for name in names:
                    if name.split(".")[0] in {"benchmarks", "models", "joblib"}:
                        problems.append(
                            f"{path.relative_to(ROOT)}:{node.lineno} imports {name}"
                        )
    assert not problems, "\n".join(problems)


def test_runtime_model_is_numeric_and_pinned():
    model = ROOT / "models" / "ram_trend" / "ram_trend.npz"
    assert sha256(model.read_bytes()).hexdigest() == boosting.RAM_SHA256
    with np.load(model, allow_pickle=False) as data:
        assert set(data.files) == {"nodes", "bias"}
        nodes = data["nodes"]
        assert nodes.ndim == 3 and nodes.shape[-1] == 5
        assert np.isfinite(nodes).all()
        assert np.isfinite(data["bias"].item())


def test_loader_rejects_modified_model(tmp_path, monkeypatch):
    model = tmp_path / "models" / "ram_trend" / "ram_trend.npz"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"invalid")
    monkeypatch.setattr(
        boosting, "__file__", str(tmp_path / "mona_core" / "detectors" / "boosting.py")
    )
    boosting.ram_tree.cache_clear()
    try:
        with pytest.raises(ValueError, match="checksum mismatch"):
            boosting.ram_tree()
    finally:
        boosting.ram_tree.cache_clear()
