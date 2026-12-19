"""Keep direct infrastructure imports out of anomaly calculations."""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[2] / "mona_core" / "detectors"
MODULES = ("anomaly_core", "boosting", "detection", "context", "context_windows")
INFRASTRUCTURE = {
    "benchmarks",
    "models",
    "celery",
    "fastapi",
    "redis",
    "sqlalchemy",
    "mona_core.celery_conf",
    "mona_core.config",
    "mona_core.db",
    "mona_core.main",
    "mona_core.detectors.ml",
    "mona_core.detectors.training",
    "mona_core.detectors.context_store",
    "mona_core.detectors.model_registry",
    "mona_core.security",
    "mona_core.routers",
    "mona_core.tasks",
}


def imports(tree: ast.Module) -> Iterator[tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level == 1:
                base = f"mona_core.detectors.{base}".rstrip(".")
            for alias in node.names:
                yield node.lineno, f"{base}.{alias.name}"


@pytest.mark.parametrize("module", MODULES)
def test_computation_has_no_infrastructure_imports(module: str) -> None:
    path = CORE / f"{module}.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    violations = [
        f"{path.name}:{line} imports {name}"
        for line, name in imports(tree)
        if any(name == dep or name.startswith(dep + ".") for dep in INFRASTRUCTURE)
    ]
    assert not violations, "\n".join(
        [*violations, "Move infrastructure access to the caller and pass data in."]
    )
