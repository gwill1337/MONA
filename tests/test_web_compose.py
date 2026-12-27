"""Check exposure using Compose's actual interpolation, without a daemon or user .env."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("mode", ["local", "lan", "internal"])
def test_published_ports(mode):
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("Docker CLI unavailable")
    env_file = ROOT / "env.example"
    env = os.environ.copy()
    for key in ("APP_MODE", "APP_BIND", "APP_PORT", "HTTPS_PORT", "WEB_SUBNET_PREFIX"):
        env.pop(key, None)
    bind = "127.0.0.1" if mode == "local" else "192.168.1.10"
    if mode != "local":
        env.update(APP_MODE=mode, APP_BIND=bind, HTTPS_PORT="9443")
    result = subprocess.run(  # noqa: S603 - fixed Compose config command
        [
            docker,
            "compose",
            "--env-file",
            str(env_file),
            "-f",
            "docker-compose.prod.yml",
            "config",
            "--format",
            "json",
        ],
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf8",
    )
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)["services"]
    ports = {
        (name, p["host_ip"], int(p["published"]), p["target"])
        for name, service in services.items()
        for p in service.get("ports", [])
    }
    expected = {
        ("api", "127.0.0.1", 30080, 8000),
        ("mcp", "127.0.0.1", 30082, 8000),
        ("prometheus", "127.0.0.1", 30391, 9090),
        ("react", bind, 30081, 8080),
    }
    if mode == "internal":
        expected.add(("react", bind, 9443, 8443))
    assert ports == expected
    assert services["api"]["environment"]["APP_MODE"] == mode
    assert services["react"]["environment"]["APP_MODE"] == mode
    proxy_ip = services["react"]["networks"]["web"]["ipv4_address"]
    assert services["api"]["networks"]["web"]["ipv4_address"] != proxy_ip
    assert services["api"]["environment"]["FORWARDED_ALLOW_IPS"] == proxy_ip
    assert set(services["react"]["networks"]) == {"web"}
