"""Render the web deployment without a cluster or a working terraform.tfvars."""

import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
HELM = shutil.which("helm")
pytestmark = pytest.mark.skipif(not HELM, reason="Helm CLI unavailable")
CHART = Path(__file__).resolve().parents[1] / "mona-chart"


def render(*values, error=None):
    args = [HELM, "template", "mona", str(CHART), "--namespace", "mona"]
    for value in values:
        args.extend(["--set", value])
    result = subprocess.run(  # noqa: S603 - local chart and fixed options
        args, capture_output=True, text=True, encoding="utf8"
    )
    if error:
        assert result.returncode != 0
        assert error in result.stderr
        return None
    assert result.returncode == 0, result.stderr
    return {
        (obj["kind"], obj["metadata"]["name"]): obj["spec"]
        for obj in yaml.safe_load_all(result.stdout)
        if obj and "spec" in obj
    }


@pytest.mark.parametrize("mode", ["local", "lan", "internal"])
def test_web_ports_storage_and_probes(mode):
    bind = "127.0.0.1" if mode == "local" else "192.168.1.10"
    objects = render(
        f"web.mode={mode}",
        f"web.bind={bind}",
        "web.host=mona.home.arpa",
        "web.httpPort=31081",
        "web.httpsPort=9443",
    )
    deployment = objects["Deployment", "mona-react"]
    spec = deployment["template"]["spec"]
    container = spec["containers"][0]
    env = {item["name"]: item["value"] for item in container["env"]}
    ports = objects["Service", "mona-react"]["ports"]
    volume = next(v for v in spec["volumes"] if v["name"] == "caddy-data")
    assert env["APP_MODE"] == mode
    assert env["APP_BIND"] == bind
    assert env["APP_PORT"] == "31081"
    assert "SECURE_COOKIES" not in env
    assert ports[0]["nodePort"] == 30081
    assert ports[0]["targetPort"] == 8080
    if mode != "internal":
        assert len(ports) == 1
        assert "emptyDir" in volume
        assert "HTTPS_PORT" not in env
        assert ("PersistentVolumeClaim", "mona-caddy") not in objects
        assert container["readinessProbe"]["httpGet"]["port"] == 8080
        return

    assert env["APP_HOST"] == "mona.home.arpa"
    assert env["HTTPS_PORT"] == "9443"
    assert ports[1]["nodePort"] == 30443
    assert ports[1]["targetPort"] == 8443
    assert deployment["strategy"]["type"] == "Recreate"
    assert "exec" in container["livenessProbe"]
    assert container["readinessProbe"]["httpGet"]["scheme"] == "HTTPS"
    assert container["readinessProbe"]["httpGet"]["port"] == 8443
    claim = volume["persistentVolumeClaim"]["claimName"]
    pvc = objects["PersistentVolumeClaim", claim]
    pv = objects["PersistentVolume", pvc["volumeName"]]
    assert pv["persistentVolumeReclaimPolicy"] == "Retain"
    assert pv["local"]["path"] == "/var/local/mona-caddy"
    assert pv["claimRef"] == {"namespace": "mona", "name": claim}
    assert pvc["storageClassName"] == pv["storageClassName"] == ""


@pytest.mark.parametrize(
    "option, message",
    [
        ("web.secureCookies=false", "secureCookies"),
        ("web.httpsPort=30081", "httpsPort"),
        ("react.replicas=2", "replica"),
    ],
)
def test_internal_rejects_unsafe_options(option, message):
    render("web.mode=internal", "web.bind=192.168.1.10", option, error=message)
