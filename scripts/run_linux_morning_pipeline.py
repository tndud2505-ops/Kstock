"""Run the read-only REST -> static Pages pipeline on Linux.

This is deliberately separate from the Windows Scheduled Task pipeline.  It
does not import or start Kiwoom OpenAPI, account, order, cancel, or autotrade
code.  Its only broker interaction is the explicit Kiwoom REST market-data
allowlist used by the four refresh scripts.
"""

from __future__ import annotations

import argparse
try:
    import fcntl
except ImportError:  # Windows-side dry-run and unit-test fallback.
    fcntl = None  # type: ignore[assignment]
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
KST = ZoneInfo("Asia/Seoul")


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _load_env(path: Path, target: dict[str, str]) -> None:
    if not path.is_file():
        raise RuntimeError(f"environment file not found: {path}")
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if separator and key.strip():
            target[key.strip()] = value.strip().strip('"').strip("'")


def _write_status(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _fixed_ip_preflight(environment: dict[str, str]) -> str:
    expected = str(environment.get("KIWOM_REST_EXPECTED_OUTBOUND_IP") or "").strip()
    if not expected:
        raise RuntimeError("KIWOM_REST_EXPECTED_OUTBOUND_IP is required")
    check_url = str(environment.get("KIWOM_REST_OUTBOUND_IP_CHECK_URL") or "https://api.ipify.org").strip()
    with urllib.request.urlopen(check_url, timeout=15) as response:
        observed = response.read().decode("utf-8").strip()
    if observed != expected:
        raise RuntimeError(f"fixed outbound IP mismatch: expected={expected} observed={observed}")
    return observed


def _run_stage(name: str, command: list[str], *, cwd: Path, environment: dict[str, str], status: dict[str, object]) -> None:
    print(json.dumps({"stage": name, "command": command}, ensure_ascii=False), flush=True)
    started = datetime.now(timezone.utc).isoformat()
    try:
        subprocess.run(command, cwd=cwd, env=environment, check=True)
    except subprocess.CalledProcessError as exc:
        status["failed_stage"] = name
        status["error"] = f"stage failed: {name} exit_code={exc.returncode}"
        raise
    finally:
        status.setdefault("stages", {})[name] = {"started_at": started, "finished_at": datetime.now(timezone.utc).isoformat()}


def run_pipeline(args: argparse.Namespace) -> int:
    project_root = args.project_root.resolve()
    environment = dict(os.environ)
    _load_env(args.rest_env_file.resolve(), environment)
    _load_env(args.pipeline_env_file.resolve(), environment)
    if _truthy(environment.get("KIWOM_REST_LIVE_ORDERS")) or _truthy(environment.get("KIWOM_GATEWAY_ENABLE_LIVE_ORDERS")):
        raise RuntimeError("Linux public pipeline refuses live-order environment flags")
    environment.update(
        {
            "KIWOM_RESEARCH_ONLY_API": "1",
            "KIWOM_REST_LIVE_ORDERS": "0",
            "KIWOM_GATEWAY_ENABLE_LIVE_ORDERS": "0",
            "KIWOM_PUBLIC_API_BASE": args.public_api_base,
            "MPLBACKEND": "Agg",
            "TZ": "Asia/Seoul",
        }
    )

    status_path = args.status_path.resolve()
    status: dict[str, object] = {
        "ok": False,
        "status": "running",
        "started_at": datetime.now(KST).isoformat(),
        "project_root": str(project_root),
        "deployment_mode": args.deployment_mode,
        "skip_deploy": args.skip_deploy,
        "stages": {},
    }
    _write_status(status_path, status)
    if not args.dry_run:
        status["fixed_outbound_ip"] = _fixed_ip_preflight(environment)

    python = sys.executable
    script = lambda name: str(project_root / "scripts" / name)
    rest_env = str(args.rest_env_file.resolve())
    commands = [
        ("rest_daily_2000", [python, script("refresh_public_longterm_daily_via_rest.py"), "--env-file", rest_env]),
        ("rest_scan_948", [python, script("refresh_public_scan_via_rest.py"), "--env-file", rest_env, "--expected-count", "948", "--min-success-ratio", "1.0"]),
        ("longterm_research", [python, script("refresh_public_longterm_research.py"), "--expected-count", "2000", "--min-return-coverage", "1990"]),
        ("rest_anomaly", [python, script("refresh_public_anomaly_via_rest.py"), "--env-file", rest_env, "--expected-count", "2000", "--min-coverage-ratio", "0.90", "--output", str(project_root / "cache" / "public_anomaly_summary.json")]),
        ("public_static_export", [python, script("export_public_pages_static_snapshots.py"), "--project-root", str(project_root), "--api-base", args.public_api_base, "--deployment-mode", args.deployment_mode, "--stock-detail-limit", "2000", "--chart-period", "120", "--min-scan-rows", "900", "--expected-stock-count", "948"]),
    ]
    if args.dry_run:
        status["planned_stages"] = [name for name, _ in commands]
        status["ok"] = True
        status["status"] = "dry_run"
        status["finished_at"] = datetime.now(KST).isoformat()
        _write_status(status_path, status)
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    for name, command in commands:
        if args.reuse_current_cache and name == "rest_daily_2000":
            command.append("--reuse-current-cache")
        _run_stage(name, command, cwd=project_root, environment=environment, status=status)

    frontend_root = project_root / "public-web"
    build_environment = dict(environment)
    build_environment["VITE_API_BASE"] = ""
    _run_stage("public_web_build", ["npm", "run", "build"], cwd=frontend_root, environment=build_environment, status=status)

    if not args.skip_deploy:
        project_name = str(environment.get("KIWOM_PUBLIC_PAGES_PROJECT_NAME") or "kiwom-public-web")
        branch = str(environment.get("KIWOM_PUBLIC_PAGES_BRANCH") or "main")
        if args.deployment_mode == "production" and branch != "main":
            raise RuntimeError("production Pages deploy requires KIWOM_PUBLIC_PAGES_BRANCH=main")
        deploy_command = ["npx", "--yes", "wrangler@4", "pages", "deploy", "dist", "--project-name", project_name, "--branch", branch]
        _run_stage("public_deploy", deploy_command, cwd=frontend_root, environment=build_environment, status=status)

    status["ok"] = True
    status["status"] = "ok"
    status["finished_at"] = datetime.now(KST).isoformat()
    _write_status(status_path, status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--rest-env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--pipeline-env-file", type=Path, default=ROOT / "public_pipeline.env")
    parser.add_argument("--public-api-base", default=os.environ.get("KIWOM_PUBLIC_API_BASE", "http://127.0.0.1:8100"))
    parser.add_argument("--deployment-mode", choices=("preview", "production"), default="production")
    parser.add_argument("--status-path", type=Path, default=ROOT / "tmp" / "linux_morning_pipeline.last.json")
    parser.add_argument("--reuse-current-cache", action="store_true")
    parser.add_argument("--skip-deploy", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    lock_path = args.project_root.resolve() / "tmp" / "linux_morning_pipeline.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_handle = None
    fallback_lock = False
    try:
        if fcntl is not None:
            lock_handle = lock_path.open("w", encoding="utf-8")
            try:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(json.dumps({"ok": False, "error": "another Linux morning pipeline is already running"}, ensure_ascii=False))
                return 2
        else:
            lock_handle = lock_path.open("x", encoding="utf-8")
            fallback_lock = True
        try:
            return run_pipeline(args)
        except Exception as exc:
            status = {"ok": False, "status": "failed", "finished_at": datetime.now(KST).isoformat(), "error": str(exc)}
            _write_status(args.status_path.resolve(), status)
            print(json.dumps(status, ensure_ascii=False))
            return 1
    finally:
        if lock_handle is not None:
            if fcntl is not None and not fallback_lock:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
            lock_handle.close()
        if fallback_lock:
            lock_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
