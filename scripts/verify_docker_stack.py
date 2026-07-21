"""Build and smoke-test the Linux Docker stack.

This command is deliberately fail-closed: a workstation without Docker returns
status 2 instead of pretending that an image or API was tested.  It never
starts the morning collector unless ``--run-pipeline`` is explicitly supplied.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


def _run(command: list[str], cwd: Path, *, timeout: int = 900) -> subprocess.CompletedProcess[str]:
    print("$", " ".join(command))
    return subprocess.run(command, cwd=cwd, text=True, capture_output=True, timeout=timeout, check=False)


def _tail(output: str, limit: int = 2000) -> str:
    return output[-limit:].strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--tag", default="kiwom-public-linux:smoke")
    parser.add_argument("--keep-up", action="store_true", help="Leave public-api running after the smoke test.")
    parser.add_argument("--run-pipeline", action="store_true", help="Also run the read-only morning pipeline inside the stack.")
    parser.add_argument("--build-no-cache", action="store_true")
    args = parser.parse_args()
    root = args.project_root.resolve()
    docker = shutil.which("docker")
    if not docker:
        print(json.dumps({"ok": False, "status": "blocked", "reason": "docker_not_installed", "project_root": str(root)}))
        return 2

    compose = [docker, "compose", "--profile", "private-execution", "--profile", "data-pipeline"]
    config = _run([*compose, "config", "--quiet"], root, timeout=60)
    if config.returncode:
        print(json.dumps({"ok": False, "status": "failed", "stage": "compose_config", "stderr": _tail(config.stderr)}))
        return 1
    build_command = [docker, "build"]
    if args.build_no_cache:
        build_command.append("--no-cache")
    build_command.extend(["-t", args.tag, "."])
    build = _run(build_command, root)
    if build.returncode:
        print(json.dumps({"ok": False, "status": "failed", "stage": "docker_build", "stderr": _tail(build.stderr), "stdout": _tail(build.stdout)}))
        return 1

    up = _run([*compose, "up", "-d", "public-api", "trading-api"], root, timeout=180)
    if up.returncode:
        print(json.dumps({"ok": False, "status": "failed", "stage": "compose_up", "stderr": _tail(up.stderr)}))
        return 1
    try:
        deadline = time.monotonic() + 180
        health = None
        healthy_services: set[str] = set()
        while time.monotonic() < deadline:
            for service in ("public-api", "trading-api"):
                if service in healthy_services:
                    continue
                probe = _run([*compose, "ps", "--format", "json", service], root, timeout=30)
                if probe.returncode == 0 and '"Health":"healthy"' in probe.stdout:
                    healthy_services.add(service)
                    health = probe
            if healthy_services == {"public-api", "trading-api"}:
                break
            time.sleep(5)
        else:
            print(json.dumps({"ok": False, "status": "failed", "stage": "docker_service_health", "healthy_services": sorted(healthy_services), "ps": _tail(health.stdout if health else "")}))
            return 1

        pipeline_result = None
        if args.run_pipeline:
            pipeline_result = _run(
                [*compose, "run", "--rm", "--no-deps", "morning-pipeline", "python", "-m", "scripts.run_linux_morning_pipeline", "--project-root", "/app", "--skip-deploy"],
                root,
                timeout=1800,
            )
            if pipeline_result.returncode:
                print(json.dumps({"ok": False, "status": "failed", "stage": "morning_pipeline", "stderr": _tail(pipeline_result.stderr), "stdout": _tail(pipeline_result.stdout)}))
                return 1
        print(json.dumps({"ok": True, "status": "passed", "stages": ["compose_config", "docker_build", "public_api_health", "trading_api_health"] + (["morning_pipeline"] if args.run_pipeline else [])}))
        return 0
    finally:
        if not args.keep_up:
            down = _run([*compose, "down", "--remove-orphans"], root, timeout=120)
            if down.returncode:
                print("warning: compose down failed:", _tail(down.stderr), file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
