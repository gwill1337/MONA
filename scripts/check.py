"""Run MONA's Python CI checks in the active environment."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    ("mypy", "mona_core/"),
    ("ruff", "check", "mona_core/"),
    ("ruff", "format", "--check", "mona_core/"),
    ("pytest", "tests/"),
)


def main() -> int:
    for args in CHECKS:
        print("+ python -m", *args, flush=True)
        result = subprocess.run(  # noqa: S603 - fixed commands, no shell
            [sys.executable, "-m", *args], cwd=ROOT, check=False
        )
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
