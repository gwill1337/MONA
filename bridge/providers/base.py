import re
from dataclasses import dataclass, field
from pathlib import Path

CODEX_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,199}")

MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/+#@,\[\]=-]{0,199}")


SERVER_NAME = re.compile(r"[a-zA-Z0-9_-]{1,100}")


class ProfileError(ValueError):
    """Only fixed, safe-to-display reasons. Never include CLI output."""


@dataclass(frozen=True)
class Profile:
    mode: str
    cwd: Path | None
    servers: tuple[str, ...]
    server: str
    blocked: tuple[str, ...] = ()
    identity: str = ""
    # Snapshot only the selected local transports, never serialize them to MONA or logs.
    transports: str = field(default="{}", repr=False)
