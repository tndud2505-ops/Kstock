from __future__ import annotations

import argparse
import ipaddress
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.universe.tradable_core import tradable_core_count as current_tradable_core_count

KST = timezone(timedelta(hours=9))
EXIT_ALREADY_RUNNING = 75
EXIT_CONFIGURATION_BLOCKED = 78


class PipelineError(RuntimeError):
    pass


class PipelineAlreadyRunning(PipelineError):
    pass


class PipelineConfigurationError(PipelineError):
    pass


class FixedIpPreflightError(PipelineConfigurationError):
    pass


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _now_iso() -> str:
    return datetime.now(KST).isoformat()


@dataclass(frozen=True)
class PipelineConfig:
    project_root: Path
    env_file: Path
    status_path: Path
    lock_path: Path
    pipeline_env_file: Path | None = None
    python_executable: str = sys.executable
    powershell_executable: str = "powershell.exe" if os.name == "nt" else "pwsh"
    public_api_base: str = "http://127.0.0.1:8100"
    pages_project_name: str = "kiwom-public-web"
    pages_origin: str = "https://kstockclock.com"
    expected_outbound_ip: str = ""
    outbound_ip_check_url: str = "https://api.ipify.org"
    allow_unverified_ip: bool = False
    dry_run: bool = False
    skip_deploy: bool = False
    stage_timeout_seconds: int = 10800
    smoke_timeout_seconds: int = 600
    lock_stale_seconds: int = 21600


@dataclass(frozen=True)
class PipelineStage:
    name: str
    command: tuple[str, ...]
    cwd: Path
    timeout_seconds: int


@dataclass(frozen=True)
class PipelineOutcome:
    exit_code: int
    payload: dict[str, Any]


class SingleRunLock:
    """Cross-platform fail-closed lock based on atomic file creation."""

    def __init__(self, path: Path, *, stale_after_seconds: int = 21600) -> None:
        self.path = Path(path)
        self.stale_after_seconds = max(60, int(stale_after_seconds))
        self.run_id = uuid.uuid4().hex
        self._acquired = False

    def __enter__(self) -> "SingleRunLock":
        self.acquire()
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.release()

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(2):
            try:
                descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                if attempt == 0 and self._existing_lock_is_reclaimable():
                    try:
                        self.path.unlink()
                    except FileNotFoundError:
                        pass
                    continue
                raise PipelineAlreadyRunning(f"REST morning pipeline is already running: {self.path}")
            payload = {
                "pid": os.getpid(),
                "run_id": self.run_id,
                "created_at": _now_iso(),
            }
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(payload, handle, ensure_ascii=True, separators=(",", ":"))
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            self._acquired = True
            return
        raise PipelineAlreadyRunning(f"REST morning pipeline lock could not be acquired: {self.path}")

    def release(self) -> None:
        if not self._acquired:
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            payload = {}
        if payload.get("run_id") == self.run_id:
            self.path.unlink(missing_ok=True)
        self._acquired = False

    def _existing_lock_is_reclaimable(self) -> bool:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            try:
                age_seconds = max(0.0, time.time() - self.path.stat().st_mtime)
            except OSError:
                return True
            return age_seconds >= self.stale_after_seconds
        try:
            pid = int(payload.get("pid"))
        except (TypeError, ValueError):
            return False
        return not _pid_is_running(pid)


def _pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            import ctypes

            process_query_limited_information = 0x1000
            still_active = 259
            handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong()
                if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return True
                return int(exit_code.value) == still_active
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def load_key_value_env(path: Path) -> dict[str, str]:
    target = Path(path)
    if not target.is_file():
        raise PipelineConfigurationError(f"Kiwoom REST env file was not found: {target}")
    values: dict[str, str] = {}
    for raw_line in target.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        normalized_name = name.strip()
        if not normalized_name or not normalized_name.replace("_", "").isalnum():
            raise PipelineConfigurationError(f"Invalid environment variable name in {target}")
        values[normalized_name] = value.strip()
    return values


def build_child_environment(
    config: PipelineConfig,
    file_values: Mapping[str, str],
    *,
    base_environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    environment = dict(os.environ if base_environ is None else base_environ)
    for name, value in file_values.items():
        environment.setdefault(name, value)
    environment.update(
        {
            "KIWOOM_MARKET_DATA_PROVIDER": "rest",
            "KIWOOM_REST_ENV_FILE": str(config.env_file),
            "KIWOOM_REST_LIVE_ORDERS": "0",
            "KIWOOM_GATEWAY_ENABLE_LIVE_ORDERS": "0",
            "KIWOOM_RESEARCH_ONLY_API": "1",
            "KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB": "0",
            "KIWOOM_PUBLIC_API_EXPECTED_PYTHON": str(config.python_executable),
            "PYTHONUNBUFFERED": "1",
        }
    )
    return environment


def prepare_runtime_environment(
    config: PipelineConfig,
    *,
    base_environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    file_values = load_key_value_env(config.env_file)
    merged = dict(file_values)
    if config.pipeline_env_file is not None:
        merged.update(load_key_value_env(config.pipeline_env_file))
    for name, value in dict(os.environ if base_environ is None else base_environ).items():
        merged[name] = value

    provider = str(merged.get("KIWOOM_MARKET_DATA_PROVIDER") or "rest").strip().lower()
    if provider != "rest":
        raise PipelineConfigurationError("REST morning pipeline requires KIWOM_MARKET_DATA_PROVIDER=rest")
    for flag in ("KIWOOM_REST_LIVE_ORDERS", "KIWOOM_GATEWAY_ENABLE_LIVE_ORDERS"):
        if _truthy(merged.get(flag)):
            raise PipelineConfigurationError(f"REST morning pipeline blocks live orders; {flag} must be 0")

    app_key = str(merged.get("KIWOOM_REST_APP_KEY") or "").strip()
    app_secret = str(merged.get("KIWOOM_REST_APP_SECRET") or "").strip()
    if not app_key or not app_secret or app_key.startswith("replace_with_") or app_secret.startswith("replace_with_"):
        raise PipelineConfigurationError("Kiwoom REST App Key and App Secret must be configured")
    base_url = str(merged.get("KIWOOM_REST_BASE_URL") or "https://api.kiwoom.com").strip()
    try:
        parsed_base_url = urlsplit(base_url)
        base_port = parsed_base_url.port
    except ValueError as exc:
        raise PipelineConfigurationError("KIWOOM_REST_BASE_URL is invalid") from exc
    if (
        parsed_base_url.scheme != "https"
        or parsed_base_url.hostname not in {"api.kiwoom.com", "mockapi.kiwoom.com"}
        or base_port not in (None, 443)
        or parsed_base_url.username is not None
        or parsed_base_url.password is not None
        or parsed_base_url.path not in {"", "/"}
        or parsed_base_url.query
        or parsed_base_url.fragment
    ):
        raise PipelineConfigurationError("KIWOOM_REST_BASE_URL must be an official Kiwoom HTTPS origin")
    skip_deploy = config.skip_deploy or _truthy(merged.get("KIWOOM_PIPELINE_SKIP_DEPLOY"))
    if not skip_deploy and not str(merged.get("CLOUDFLARE_API_TOKEN") or "").strip():
        raise PipelineConfigurationError("Unattended public deploy requires CLOUDFLARE_API_TOKEN")
    return build_child_environment(config, {}, base_environ=merged)


def resolve_runtime_config(config: PipelineConfig, environment: Mapping[str, str]) -> PipelineConfig:
    """Apply machine-local pipeline settings after the env files are loaded.

    Explicit CLI/config values win. Empty values and documented defaults may be
    supplied by ``public_pipeline.env``. The unverified-IP escape hatch is never
    enabled from that file; it requires an explicit process/CLI setting.
    """

    expected_outbound_ip = str(config.expected_outbound_ip or "").strip()
    if not expected_outbound_ip:
        expected_outbound_ip = str(environment.get("KIWOOM_REST_EXPECTED_OUTBOUND_IP") or "").strip()

    outbound_ip_check_url = str(config.outbound_ip_check_url or "").strip()
    if outbound_ip_check_url == "https://api.ipify.org":
        outbound_ip_check_url = str(
            environment.get("KIWOOM_REST_OUTBOUND_IP_CHECK_URL") or outbound_ip_check_url
        ).strip()

    public_api_base = str(config.public_api_base or "").strip()
    if public_api_base == "http://127.0.0.1:8100":
        public_api_base = str(environment.get("KIWOOM_PUBLIC_API_BASE") or public_api_base).strip()

    pages_project_name = str(config.pages_project_name or "").strip()
    if pages_project_name == "kiwom-public-web":
        pages_project_name = str(
            environment.get("KIWOOM_PUBLIC_PAGES_PROJECT_NAME") or pages_project_name
        ).strip()

    pages_origin = str(config.pages_origin or "").strip()
    if pages_origin == "https://kstockclock.com":
        pages_origin = str(environment.get("KIWOOM_PUBLIC_PAGES_ORIGIN") or pages_origin).strip()

    stage_timeout_seconds = int(config.stage_timeout_seconds)
    if stage_timeout_seconds == 10800 and str(environment.get("KIWOOM_PIPELINE_STAGE_TIMEOUT_SECONDS") or "").strip():
        try:
            stage_timeout_seconds = int(environment["KIWOOM_PIPELINE_STAGE_TIMEOUT_SECONDS"])
        except ValueError as exc:
            raise PipelineConfigurationError("KIWOOM_PIPELINE_STAGE_TIMEOUT_SECONDS must be an integer") from exc

    smoke_timeout_seconds = int(config.smoke_timeout_seconds)
    smoke_timeout_override = str(environment.get("KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS") or "").strip()
    if smoke_timeout_override:
        try:
            smoke_timeout_seconds = int(smoke_timeout_override)
        except ValueError as exc:
            raise PipelineConfigurationError(
                "KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS must be an integer"
            ) from exc
    if not 60 <= smoke_timeout_seconds <= 1200:
        raise PipelineConfigurationError(
            "KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS must be between 60 and 1200"
        )

    return replace(
        config,
        expected_outbound_ip=expected_outbound_ip,
        outbound_ip_check_url=outbound_ip_check_url,
        public_api_base=public_api_base,
        pages_project_name=pages_project_name,
        pages_origin=pages_origin,
        skip_deploy=config.skip_deploy or _truthy(environment.get("KIWOOM_PIPELINE_SKIP_DEPLOY")),
        stage_timeout_seconds=max(60, stage_timeout_seconds),
        smoke_timeout_seconds=smoke_timeout_seconds,
    )


def local_public_api_endpoint(base_url: str) -> tuple[str, int]:
    try:
        parsed = urlsplit(str(base_url or "").strip())
        port = parsed.port or 80
    except ValueError as exc:
        raise PipelineConfigurationError("KIWOOM_PUBLIC_API_BASE is invalid") from exc
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise PipelineConfigurationError("KIWOOM_PUBLIC_API_BASE must be a loopback HTTP origin")
    return str(parsed.hostname), int(port)


def build_stage_plan(config: PipelineConfig) -> list[PipelineStage]:
    root = Path(config.project_root)
    python = str(config.python_executable)
    powershell = str(config.powershell_executable)
    common_timeout = max(60, int(config.stage_timeout_seconds))
    public_api_host, public_api_port = local_public_api_endpoint(config.public_api_base)
    scan_snapshot_path = root / "public-web" / "public" / "data" / "scan-snapshot.json"
    if scan_snapshot_path.is_file():
        scan_payload = json.loads(scan_snapshot_path.read_text(encoding="utf-8-sig"))
        scan_rows = scan_payload.get("rows") if isinstance(scan_payload, dict) else None
        if not isinstance(scan_rows, list) or not scan_rows:
            raise PipelineConfigurationError("tradable-core scan snapshot is missing or empty")
        tradable_core_count = len(scan_rows)
    else:
        tradable_core_count = current_tradable_core_count()
    minimum_return_coverage = max(1, tradable_core_count - 10)
    minimum_public_stock_coverage = 1
    stages = [
        PipelineStage(
            "rest_daily_core",
            (
                python,
                str(root / "scripts" / "refresh_public_longterm_daily_via_rest.py"),
                "--env-file",
                str(config.env_file),
            ),
            root,
            common_timeout,
        ),
        PipelineStage(
            "rest_anomaly_core",
            (
                python,
                str(root / "scripts" / "refresh_public_anomaly_via_rest.py"),
                "--env-file",
                str(config.env_file),
                "--expected-count",
                str(tradable_core_count),
                "--min-coverage-ratio",
                "0.90",
                "--output",
                str(root / "cache" / "public_anomaly_summary.json"),
            ),
            root,
            common_timeout,
        ),
        PipelineStage(
            "rest_scan_core",
            (
                python,
                str(root / "scripts" / "refresh_public_scan_via_rest.py"),
                "--env-file",
                str(config.env_file),
                "--expected-count",
                str(tradable_core_count),
                "--min-success-ratio",
                "0.99",
            ),
            root,
            common_timeout,
        ),
        PipelineStage(
            "rs_lead_lag_analysis",
            (
                python,
                str(root / "scripts" / "build_rs_lead_lag_analysis.py"),
                "--snapshot",
                str(scan_snapshot_path),
                "--output",
                str(root / "cache" / "latest_rs_analysis.json"),
            ),
            root,
            common_timeout,
        ),
        PipelineStage(
            "longterm_research",
            (
                python,
                str(root / "scripts" / "refresh_public_longterm_research.py"),
                "--expected-count",
                str(tradable_core_count),
                "--min-return-coverage",
                str(minimum_return_coverage),
            ),
            root,
            common_timeout,
        ),
        PipelineStage(
            "public_api_ready",
            (
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(root / "scripts" / "ensure_public_api_server.ps1"),
                "-ProjectRoot",
                str(root),
                "-PythonPath",
                python,
                "-HostAddress",
                public_api_host,
                "-Port",
                str(public_api_port),
            ),
            root,
            common_timeout,
        ),
        PipelineStage(
            "public_bundle",
            (
                powershell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(root / "scripts" / "build_public_pages_bundle.ps1"),
                "-ProjectRoot",
                str(root),
                "-PublicApiBase",
                config.public_api_base,
                "-DeploymentMode",
                "production",
                "-StaticOnly",
                "-RefreshStaticSnapshots",
                "-StockDetailLimit",
                str(tradable_core_count),
                "-ChartPeriod",
                "120",
                "-MinScanRows",
                str(minimum_public_stock_coverage),
                "-MinimumCoverageRatio",
                "0",
                "-ValidationProfile",
                "full",
            ),
            root,
            common_timeout,
        ),
    ]
    if not config.skip_deploy:
        stages.append(
            PipelineStage(
                "public_smoke",
                (
                    powershell,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(root / "scripts" / "invoke_sealed_dist_browser_smoke.ps1"),
                    "-ProjectRoot",
                    str(root),
                ),
                root,
                config.smoke_timeout_seconds,
            )
        )
        stages.append(
            PipelineStage(
                "public_deploy",
                (
                    powershell,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(root / "scripts" / "deploy_public_pages_bundle.ps1"),
                    "-ProjectRoot",
                    str(root),
                    "-PublicApiBase",
                    config.public_api_base,
                    "-ProjectName",
                    config.pages_project_name,
                    "-PagesOrigin",
                    config.pages_origin,
                    "-Branch",
                    "main",
                    "-ProductionBranch",
                    "main",
                    "-DeploymentMode",
                    "production",
                    "-StaticOnly",
                    "-StockDetailLimit",
                    str(tradable_core_count),
                    "-ChartPeriod",
                    "120",
                    "-MinScanRows",
                    str(minimum_public_stock_coverage),
                    "-ValidationProfile",
                    "full",
                ),
                root,
                common_timeout,
            )
        )
    return stages


def default_stage_runner(stage: PipelineStage, environment: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(stage.command),
        cwd=str(stage.cwd),
        env=dict(environment),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=stage.timeout_seconds,
        check=False,
    )


_BROKER_SECRET_ENV_NAMES = {
    "KIWOOM_REST_APP_KEY",
    "KIWOOM_REST_APP_SECRET",
    "KIWOOM_REST_ACCESS_TOKEN",
    "KIWOOM_REST_ENV_FILE",
    "KIWOM_REST_APP_KEY",
    "KIWOM_REST_APP_SECRET",
    "KIWOM_REST_ACCESS_TOKEN",
}
_BROKER_COLLECTION_STAGES = {"rest_daily_core", "rest_anomaly_core", "rest_scan_core"}


def stage_environment(stage: PipelineStage, environment: Mapping[str, str]) -> dict[str, str]:
    scoped = dict(environment)
    if stage.name not in _BROKER_COLLECTION_STAGES:
        for name in _BROKER_SECRET_ENV_NAMES:
            scoped.pop(name, None)
    if stage.name != "public_deploy":
        scoped.pop("CLOUDFLARE_API_TOKEN", None)
    return scoped


def fetch_outbound_ip(url: str, timeout_seconds: float) -> str:
    request = urllib.request.Request(url, headers={"Accept": "text/plain, application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            text = response.read(4096).decode("utf-8-sig").strip()
    except (urllib.error.URLError, OSError) as exc:
        raise FixedIpPreflightError(f"Outbound IP check failed: {exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return text
    if isinstance(payload, dict):
        return str(payload.get("ip") or "").strip()
    return ""


def verify_fixed_outbound_ip(
    config: PipelineConfig,
    fetcher: Callable[[str, float], str] = fetch_outbound_ip,
) -> str | None:
    if config.allow_unverified_ip:
        return None
    expected_text = str(config.expected_outbound_ip or "").strip()
    if not expected_text:
        raise FixedIpPreflightError("KIWOOM_REST_EXPECTED_OUTBOUND_IP is required for unattended REST runs")
    try:
        expected = ipaddress.ip_address(expected_text)
    except ValueError as exc:
        raise FixedIpPreflightError("KIWOOM_REST_EXPECTED_OUTBOUND_IP is invalid") from exc
    if expected.version != 4:
        raise FixedIpPreflightError("Kiwoom REST unattended server requires a fixed outbound IPv4 address")
    observed_text = str(fetcher(config.outbound_ip_check_url, 10.0) or "").strip()
    try:
        observed = ipaddress.ip_address(observed_text)
    except ValueError as exc:
        raise FixedIpPreflightError("Outbound IP check returned an invalid address") from exc
    if observed != expected:
        raise FixedIpPreflightError(f"Fixed outbound IP mismatch: expected={expected} observed={observed}")
    return str(observed)


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _secret_values(environment: Mapping[str, str]) -> tuple[str, ...]:
    names = (
        "KIWOOM_REST_APP_KEY",
        "KIWOOM_REST_APP_SECRET",
        "CLOUDFLARE_API_TOKEN",
    )
    values = [str(environment.get(name) or "") for name in names]
    return tuple(value for value in values if len(value) >= 4)


def _redact(value: Any, secrets: Sequence[str]) -> str:
    text = str(value or "")
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    return text


def _tail(value: Any, secrets: Sequence[str], limit: int = 4000) -> str:
    text = _redact(value, secrets).strip()
    return text[-limit:]


def _stage_payload(stage: PipelineStage, status: str) -> dict[str, Any]:
    return {
        "name": stage.name,
        "status": status,
        "command": list(stage.command),
        "started_at": None,
        "finished_at": None,
        "exit_code": None,
        "stdout_tail": "",
        "stderr_tail": "",
    }


def execute_pipeline(
    config: PipelineConfig,
    *,
    runner: Callable[[PipelineStage, Mapping[str, str]], subprocess.CompletedProcess[str]] = default_stage_runner,
    ip_fetcher: Callable[[str, float], str] = fetch_outbound_ip,
    base_environ: Mapping[str, str] | None = None,
) -> PipelineOutcome:
    run_id = uuid.uuid4().hex
    started_at = _now_iso()

    with SingleRunLock(config.lock_path, stale_after_seconds=config.lock_stale_seconds):
        if config.dry_run:
            stages = build_stage_plan(config)
            payload: dict[str, Any] = {
                "schema_version": 1,
                "run_id": run_id,
                "ok": True,
                "status": "dry_run",
                "read_only": True,
                "live_orders_enabled": False,
                "deployment_requested": not config.skip_deploy,
                "dry_run": True,
                "project_root": str(config.project_root),
                "env_file": str(config.env_file),
                "pipeline_env_file": str(config.pipeline_env_file) if config.pipeline_env_file is not None else None,
                "expected_outbound_ip": str(config.expected_outbound_ip or "") or None,
                "observed_outbound_ip": None,
                "started_at": started_at,
                "finished_at": _now_iso(),
                "failed_stage": None,
                "exit_code": 0,
                "stages": [_stage_payload(stage, "planned") for stage in stages],
            }
            _atomic_write_json(config.status_path, payload)
            return PipelineOutcome(0, payload)

        environment: dict[str, str] = {}
        secrets: tuple[str, ...] = ()
        try:
            environment = prepare_runtime_environment(config, base_environ=base_environ)
            secrets = _secret_values(environment)
            effective_config = resolve_runtime_config(config, environment)
            stages = build_stage_plan(effective_config)
            payload = {
                "schema_version": 1,
                "run_id": run_id,
                "ok": False,
                "status": "running",
                "read_only": True,
                "live_orders_enabled": False,
                "deployment_requested": not effective_config.skip_deploy,
                "dry_run": False,
                "project_root": str(effective_config.project_root),
                "env_file": str(effective_config.env_file),
                "pipeline_env_file": str(effective_config.pipeline_env_file) if effective_config.pipeline_env_file is not None else None,
                "expected_outbound_ip": str(effective_config.expected_outbound_ip or "") or None,
                "observed_outbound_ip": None,
                "started_at": started_at,
                "finished_at": None,
                "failed_stage": None,
                "exit_code": None,
                "stages": [_stage_payload(stage, "pending") for stage in stages],
            }
            _atomic_write_json(config.status_path, payload)
            payload["observed_outbound_ip"] = verify_fixed_outbound_ip(effective_config, ip_fetcher)
            _atomic_write_json(config.status_path, payload)
        except PipelineConfigurationError as exc:
            if "payload" not in locals():
                payload = {
                    "schema_version": 1,
                    "run_id": run_id,
                    "ok": False,
                    "status": "running",
                    "read_only": True,
                    "live_orders_enabled": False,
                    "deployment_requested": not config.skip_deploy,
                    "dry_run": False,
                    "project_root": str(config.project_root),
                    "env_file": str(config.env_file),
                    "pipeline_env_file": str(config.pipeline_env_file) if config.pipeline_env_file is not None else None,
                    "expected_outbound_ip": str(config.expected_outbound_ip or "") or None,
                    "observed_outbound_ip": None,
                    "started_at": started_at,
                    "finished_at": None,
                    "failed_stage": None,
                    "exit_code": None,
                    "stages": [],
                }
            failed_stage = "fixed_ip_preflight" if isinstance(exc, FixedIpPreflightError) else "configuration_preflight"
            payload.update(
                {
                    "ok": False,
                    "status": "blocked",
                    "failed_stage": failed_stage,
                    "error": _redact(exc, secrets),
                    "finished_at": _now_iso(),
                    "exit_code": EXIT_CONFIGURATION_BLOCKED,
                }
            )
            _atomic_write_json(config.status_path, payload)
            return PipelineOutcome(EXIT_CONFIGURATION_BLOCKED, payload)

        for index, stage in enumerate(stages):
            stage_status = payload["stages"][index]
            stage_status["status"] = "running"
            stage_status["started_at"] = _now_iso()
            _atomic_write_json(config.status_path, payload)
            try:
                completed = runner(stage, stage_environment(stage, environment))
                exit_code = int(completed.returncode)
                stdout = completed.stdout
                stderr = completed.stderr
            except subprocess.TimeoutExpired as exc:
                exit_code = 124
                stdout = exc.stdout or ""
                stderr = f"stage timed out after {stage.timeout_seconds} seconds"
            except Exception as exc:
                exit_code = 1
                stdout = ""
                stderr = f"stage runner failed: {exc}"

            stage_status.update(
                {
                    "status": "ok" if exit_code == 0 else "failed",
                    "finished_at": _now_iso(),
                    "exit_code": exit_code,
                    "stdout_tail": _tail(stdout, secrets),
                    "stderr_tail": _tail(stderr, secrets),
                }
            )
            if exit_code != 0:
                normalized_exit_code = exit_code if exit_code > 0 else 1
                payload.update(
                    {
                        "ok": False,
                        "status": "failed",
                        "failed_stage": stage.name,
                        "finished_at": _now_iso(),
                        "exit_code": normalized_exit_code,
                    }
                )
                _atomic_write_json(config.status_path, payload)
                return PipelineOutcome(normalized_exit_code, payload)
            _atomic_write_json(config.status_path, payload)

        payload.update(
            {
                "ok": True,
                "status": "ok",
                "finished_at": _now_iso(),
                "exit_code": 0,
            }
        )
        _atomic_write_json(config.status_path, payload)
        return PipelineOutcome(0, payload)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    env = os.environ
    project_root = Path(env.get("KIWOOM_PIPELINE_PROJECT_ROOT") or ROOT)
    parser = argparse.ArgumentParser(
        description="Run the read-only Kiwoom REST collection, research engine, and public Pages morning pipeline."
    )
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(env.get("KIWOOM_REST_ENV_FILE") or project_root / "kiwoom.rest.env"),
    )
    parser.add_argument(
        "--pipeline-env-file",
        type=Path,
        default=Path(env["KIWOOM_PIPELINE_ENV_FILE"]) if env.get("KIWOOM_PIPELINE_ENV_FILE") else None,
    )
    parser.add_argument(
        "--status-path",
        type=Path,
        default=Path(env.get("KIWOOM_PIPELINE_STATUS_PATH") or project_root / "tmp" / "rest_morning_pipeline.last.json"),
    )
    parser.add_argument(
        "--lock-path",
        type=Path,
        default=Path(env.get("KIWOOM_PIPELINE_LOCK_PATH") or project_root / "tmp" / "rest_morning_pipeline.lock"),
    )
    parser.add_argument("--python-executable", default=env.get("KIWOOM_PIPELINE_PYTHON") or sys.executable)
    parser.add_argument(
        "--powershell-executable",
        default=env.get("KIWOOM_PIPELINE_POWERSHELL") or ("powershell.exe" if os.name == "nt" else "pwsh"),
    )
    parser.add_argument("--public-api-base", default=env.get("KIWOOM_PUBLIC_API_BASE") or "http://127.0.0.1:8100")
    parser.add_argument("--pages-project-name", default=env.get("KIWOOM_PUBLIC_PAGES_PROJECT_NAME") or "kiwom-public-web")
    parser.add_argument("--pages-origin", default=env.get("KIWOOM_PUBLIC_PAGES_ORIGIN") or "https://kstockclock.com")
    parser.add_argument("--expected-outbound-ip", default=env.get("KIWOOM_REST_EXPECTED_OUTBOUND_IP") or "")
    parser.add_argument(
        "--outbound-ip-check-url",
        default=env.get("KIWOOM_REST_OUTBOUND_IP_CHECK_URL") or "https://api.ipify.org",
    )
    parser.add_argument("--stage-timeout-seconds", type=int, default=int(env.get("KIWOOM_PIPELINE_STAGE_TIMEOUT_SECONDS") or "10800"))
    parser.add_argument("--lock-stale-seconds", type=int, default=int(env.get("KIWOOM_PIPELINE_LOCK_STALE_SECONDS") or "21600"))
    parser.add_argument("--dry-run", action="store_true", default=_truthy(env.get("KIWOOM_PIPELINE_DRY_RUN")))
    parser.add_argument("--skip-deploy", action="store_true", default=_truthy(env.get("KIWOOM_PIPELINE_SKIP_DEPLOY")))
    parser.add_argument(
        "--allow-unverified-ip",
        action="store_true",
        default=_truthy(env.get("KIWOOM_PIPELINE_ALLOW_UNVERIFIED_IP")),
        help="Explicit local-only escape hatch. Scheduled server templates do not enable it.",
    )
    return parser.parse_args(argv)


def config_from_args(args: argparse.Namespace) -> PipelineConfig:
    project_root = Path(args.project_root).resolve()
    return PipelineConfig(
        project_root=project_root,
        env_file=Path(args.env_file).resolve(),
        status_path=Path(args.status_path).resolve(),
        lock_path=Path(args.lock_path).resolve(),
        pipeline_env_file=Path(args.pipeline_env_file).resolve() if args.pipeline_env_file else None,
        python_executable=str(args.python_executable),
        powershell_executable=str(args.powershell_executable),
        public_api_base=str(args.public_api_base),
        pages_project_name=str(args.pages_project_name),
        pages_origin=str(args.pages_origin),
        expected_outbound_ip=str(args.expected_outbound_ip),
        outbound_ip_check_url=str(args.outbound_ip_check_url),
        allow_unverified_ip=bool(args.allow_unverified_ip),
        dry_run=bool(args.dry_run),
        skip_deploy=bool(args.skip_deploy),
        stage_timeout_seconds=max(60, int(args.stage_timeout_seconds)),
        lock_stale_seconds=max(60, int(args.lock_stale_seconds)),
    )


def main(argv: Sequence[str] | None = None) -> int:
    config = config_from_args(parse_args(argv))
    try:
        outcome = execute_pipeline(config)
    except PipelineAlreadyRunning as exc:
        print(json.dumps({"ok": False, "status": "already_running", "message": str(exc)}, ensure_ascii=False))
        return EXIT_ALREADY_RUNNING
    print(json.dumps(outcome.payload, ensure_ascii=False))
    return outcome.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
