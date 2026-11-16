"""Keep the public smoke browser outside the trading memory pool.

Host-only and idempotent; run as root by kstock-public-browser.timer. One
Playwright server container shares the public-api network namespace, so the
sealed preview served by morning-pipeline stays on 127.0.0.1 and remains a
secure context, while Chromium uses its own memory ceiling outside
kstock.slice. It uses the morning-pipeline image so the Playwright client and
server versions always match. It never touches the four KSTOCK services.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

if __package__:
    from .prune_kstock_docker_artifacts import require_storage_capacity
else:
    from prune_kstock_docker_artifacts import require_storage_capacity

NAME = "kstock-public-browser"
PORT = 3311
ENDPOINT = f"ws://127.0.0.1:{PORT}/"
LABEL = "kstock.public-browser"
PROJECT = "kstock"
DEFAULT_MARKER = Path("/home/ubuntu/Kstock/tmp/public_browser_sidecar.json")
LOCK_PATH = Path("/run/kstock-public-browser.lock")
# November 9: approved 1.5GiB browser ceiling alongside the 5GiB KSTOCK pool.
# The observed browser peak was 1.13GiB; this is a bounded rebalance on the
# 7.63GiB host, not a guarantee against simultaneous peak loads. OOM score
# 1000 keeps Chromium the first host-level victim before any KSTOCK service.
MEMORY = "1536m"

Docker = Callable[..., subprocess.CompletedProcess]


def _docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120, check=False)


def _service(docker: Docker, service: str) -> dict[str, Any] | None:
    ids = docker("ps", "--filter", f"label=com.docker.compose.project={PROJECT}",
                 "--filter", f"label=com.docker.compose.service={service}",
                 "--filter", "label=com.docker.compose.oneoff=False", "--format", "{{.ID}}").stdout.split()
    if len(ids) != 1:
        return None
    item = json.loads(docker("inspect", ids[0]).stdout)[0]
    if not item["State"]["Running"]:
        return None
    return {"id": item["Id"], "image": item["Image"]}


def _sidecar(docker: Docker) -> dict[str, Any] | None:
    result = docker("inspect", NAME)
    if result.returncode:
        return None
    item = json.loads(result.stdout)[0]
    labels = item["Config"].get("Labels") or {}
    return {"running": bool(item["State"]["Running"]), "network": labels.get(f"{LABEL}.network"),
            "image": labels.get(f"{LABEL}.image"), "memory": labels.get(f"{LABEL}.memory")}


def plan(api: dict | None, pipeline: dict | None, sidecar: dict | None) -> str:
    if not api or not pipeline:
        return "remove" if sidecar else "idle"
    if (sidecar and sidecar["running"] and sidecar["network"] == api["id"]
            and sidecar["image"] == pipeline["image"] and sidecar.get("memory") == MEMORY):
        return "keep"
    return "replace"


def run_arguments(api_id: str, image: str) -> list[str]:
    return ["run", "-d", "--name", NAME,
            "--label", f"{LABEL}=1", "--label", f"{LABEL}.network={api_id}", "--label", f"{LABEL}.image={image}",
            "--label", f"{LABEL}.memory={MEMORY}",
            "--network", f"container:{api_id}",
            "--memory", MEMORY, "--memory-swap", MEMORY, "--oom-score-adj", "1000",
            "--pids-limit", "512", "--cpus", "1", "--shm-size", "256m", "--restart", "no",
            "--entrypoint", "/opt/kiwom-venv/bin/python", image,
            "-m", "playwright", "run-server", "--port", str(PORT), "--host", "127.0.0.1"]


def _write_marker(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=f".{path.name}.", delete=False,
                                     encoding="utf-8") as stream:
        json.dump(payload, stream)
        stream.write("\n")
        temporary = Path(stream.name)
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)


def maintain_host_capacity(project_root: Path) -> dict[str, Any]:
    """Reuse this host tick; a healthy disk requires only one statvfs read.

    The browser stays available if another deployment owns the maintenance
    locks. No scheduler, container, or data file is restarted or removed here.
    """
    try:
        return require_storage_capacity(project_root)
    except RuntimeError:
        pass
    helper = Path(__file__).with_name("prune_kstock_docker_artifacts.py")
    command = ["/usr/bin/python3", str(helper), "--project-root", str(project_root),
               "--mode", "storage", "--execute"]
    if os.geteuid() == 0:
        import pwd
        # Project-owned locks and recovery metadata must keep their normal owner.
        owner = pwd.getpwuid(project_root.stat().st_uid).pw_name
        command = ["/usr/sbin/runuser", "-u", owner, "--", *command]
    try:
        process = subprocess.run(command, capture_output=True, text=True, timeout=480, check=False)
        receipt = json.loads(process.stdout)
        return {"ok": process.returncode == 0 and receipt.get("ok") is True,
                "maintenance_attempted": True,
                "free_bytes": receipt.get("disk_free_bytes_after"),
                "reclaimed_bytes": receipt.get("disk_reclaimed_bytes"),
                "error": receipt.get("error") or receipt.get("errors")}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {"ok": False, "maintenance_attempted": True,
                "error": f"Host storage maintenance could not complete ({type(exc).__name__})"}


def reconcile(*, docker: Docker = _docker, marker: Path = DEFAULT_MARKER,
              sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    api, pipeline, sidecar = _service(docker, "public-api"), _service(docker, "morning-pipeline"), _sidecar(docker)
    action = plan(api, pipeline, sidecar)
    if action in {"remove", "replace"} and sidecar:
        marker.unlink(missing_ok=True)
        docker("rm", "-f", NAME)
    if action == "remove":
        return {"action": action}
    if action == "idle":
        marker.unlink(missing_ok=True)
        return {"action": action}
    assert api and pipeline
    if action == "replace":
        started = docker(*run_arguments(api["id"], pipeline["image"]))
        if started.returncode:
            return {"action": "failed", "error": (started.stderr or started.stdout)[-400:]}
        for _ in range(20):
            if "Listening on" in docker("logs", "--tail", "5", NAME).stdout:
                break
            sleep(1)
        else:
            docker("rm", "-f", NAME)
            return {"action": "failed", "error": "browser server did not start listening"}
    if action == "replace" or not marker.is_file():
        _write_marker(marker, {"schema_version": 1, "endpoint": ENDPOINT, "container": NAME,
                               "public_api_id": api["id"], "image": pipeline["image"], "memory": MEMORY,
                               "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    return {"action": action, "public_api_id": api["id"][:12], "image": pipeline["image"][:19]}


def main() -> int:
    import fcntl  # Host-only (Linux); tests import the planner on any platform.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--marker", type=Path, default=DEFAULT_MARKER)
    args = parser.parse_args()
    with LOCK_PATH.open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"action": "busy"}))
            return 0
        storage = maintain_host_capacity(args.marker.parent.parent.resolve())
        result = reconcile(marker=args.marker)
        result["storage"] = storage
    print(json.dumps(result))
    return 1 if result["action"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
