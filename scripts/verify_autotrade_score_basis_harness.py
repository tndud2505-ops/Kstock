"""Verify the automatic premarket profile and anomaly-control UI contract.

This harness is intentionally read-only. It may start the local operator API
and KIWOMWEB dev server when requested, but it does not start autotrade, enable
live orders, submit orders, or mutate broker/risk state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_API_URL = "http://127.0.0.1:8000"
DEFAULT_UI_URL = "http://127.0.0.1:5173/autotrade"
OUTPUT_PATH = ROOT / "tmp" / "autotrade_score_basis_harness.json"


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: Any = None


@dataclass
class HarnessResult:
    passed: bool = True
    checks: list[CheckResult] = field(default_factory=list)
    started_processes: list[str] = field(default_factory=list)
    browser_mode: str = "not_run"

    def add(self, name: str, passed: bool, detail: Any = None) -> None:
        self.checks.append(CheckResult(name=name, passed=passed, detail=detail))
        if not passed:
            self.passed = False

    def to_json(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "browser_mode": self.browser_mode,
            "started_processes": self.started_processes,
            "checks": [check.__dict__ for check in self.checks],
        }


def fetch_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None, timeout: int = 10) -> dict[str, Any]:
    data = None
    headers: dict[str, str] = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method=method)
    with urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8")
    return json.loads(raw)


def fetch_text(url: str, *, timeout: int = 10) -> str:
    with urlopen(url, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _read_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON object required: {path}")
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _unwrap_api_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else payload


def verify_profile_parity(
    *,
    api_state: dict[str, Any],
    active_profile_path: Path,
    public_data_root: Path,
) -> dict[str, Any]:
    profile = _read_json_object(active_profile_path)
    defaults_path = public_data_root / "parameter-defaults.json"
    manifest_path = public_data_root / "manifest.json"
    defaults = _read_json_object(defaults_path)
    manifest = _read_json_object(manifest_path)
    state = _unwrap_api_data(api_state)

    runtime_fingerprint = str(profile.get("profile_fingerprint") or "")
    shortterm_lane = ((profile.get("lanes") or {}).get("shortterm") or {})
    shortterm_profile_fingerprint = str(
        shortterm_lane.get("profile_fingerprint") or ""
    )
    expected_weights = ((shortterm_lane.get("profile") or {}).get("outer_weights") or {})
    premarket_policy = state.get("premarket_parameter_policy") or {}
    premarket_effective = (
        premarket_policy.get("effective")
        if isinstance(premarket_policy, dict)
        and isinstance(premarket_policy.get("effective"), dict)
        else {}
    )
    consumer_fingerprint = str(
        state.get("runtime_parameter_profile_fingerprint")
        or premarket_effective.get("runtime_profile_fingerprint")
        or ""
    )
    consumer_weights = state.get("candidate_score_weights") or {}
    selection = defaults.get("selection") or {}
    public_weights = ((defaults.get("shortterm") or {}).get("score") or {}).get("outer") or {}
    parameter_profile = ((manifest.get("deployment_contract") or {}).get("parameter_profile") or {})
    artifact_hash = _sha256(defaults_path)

    fingerprints = {
        "runtime": runtime_fingerprint,
        "consumer": consumer_fingerprint,
        "site": str(selection.get("effective_profile_id") or ""),
        "manifest": str(parameter_profile.get("effective_profile_id") or ""),
    }
    if not runtime_fingerprint or len(set(fingerprints.values())) != 1:
        raise ValueError(f"runtime/consumer/site profile fingerprint mismatch: {fingerprints}")
    lane_fingerprints = {
        "runtime": shortterm_profile_fingerprint,
        "site": str(selection.get("shortterm_profile_fingerprint") or ""),
        "manifest": str(parameter_profile.get("shortterm_profile_fingerprint") or ""),
    }
    if not shortterm_profile_fingerprint or len(set(lane_fingerprints.values())) != 1:
        raise ValueError(f"shortterm profile fingerprint mismatch: {lane_fingerprints}")
    normalized_expected = {
        key: float(expected_weights.get(key) or 0.0)
        for key in ("rs", "pattern", "quality")
    }
    normalized_consumer = {
        key: float(consumer_weights.get(key) or 0.0)
        for key in ("rs", "pattern", "quality")
    }
    normalized_public = {
        key: float(public_weights.get(key) or 0.0)
        for key in ("rs", "pattern", "quality")
    }
    if normalized_expected != normalized_consumer or normalized_expected != normalized_public:
        raise ValueError(
            "runtime/consumer/site outer weights mismatch: "
            f"runtime={normalized_expected} consumer={normalized_consumer} site={normalized_public}"
        )
    if str(parameter_profile.get("public_artifact_sha256") or "") != artifact_hash:
        raise ValueError("manifest parameter-defaults hash mismatch")
    return {
        "profile_fingerprint": runtime_fingerprint,
        "shortterm_profile_fingerprint": shortterm_profile_fingerprint,
        "weights": normalized_expected,
        "parameter_artifact_sha256": artifact_hash,
        "orders_authorized": False,
        "orders_submitted": 0,
    }


def wait_until(name: str, probe, *, timeout_sec: int, interval_sec: float = 1.0) -> tuple[bool, Any]:
    deadline = time.time() + timeout_sec
    last_error: Any = None
    while time.time() < deadline:
        try:
            return True, probe()
        except Exception as exc:  # noqa: BLE001 - report last readiness error.
            last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(interval_sec)
    return False, {"name": name, "last_error": last_error}


def ensure_api(api_url: str, *, start_api: bool, result: HarnessResult) -> None:
    def health() -> dict[str, Any]:
        return fetch_json(f"{api_url.rstrip('/')}/health")

    ready, payload = wait_until("api_health", health, timeout_sec=3)
    if not ready and start_api:
        script = ROOT / "scripts" / "ensure_api_server.ps1"
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-ProjectRoot",
                str(ROOT),
            ],
            cwd=str(ROOT),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=90,
        )
        result.add(
            "start_api",
            completed.returncode == 0,
            {"returncode": completed.returncode, "stderr": completed.stderr[-1200:]},
        )
        ready, payload = wait_until("api_health", health, timeout_sec=30)
    result.add("api_health", ready and payload.get("ok") is True, payload)


def ensure_ui(ui_url: str, *, start_web: bool, result: HarnessResult) -> subprocess.Popen[str] | None:
    def ui_root() -> str:
        return fetch_text(ui_url)

    ready, payload = wait_until("ui_root", ui_root, timeout_sec=3)
    if ready:
        result.add("ui_reachable", True, {"url": ui_url})
        return None
    if not start_web:
        result.add("ui_reachable", False, payload)
        return None

    tmp = ROOT / "tmp"
    tmp.mkdir(exist_ok=True)
    stdout = (tmp / "autotrade_score_basis_vite.out.log").open("w", encoding="utf-8")
    stderr = (tmp / "autotrade_score_basis_vite.err.log").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        ["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
        cwd=str(ROOT / "KIWOMWEB"),
        text=True,
        stdout=stdout,
        stderr=stderr,
    )
    result.started_processes.append(f"vite:{proc.pid}")
    ready, payload = wait_until("ui_root", ui_root, timeout_sec=45)
    result.add("ui_reachable", ready, payload if not ready else {"url": ui_url})
    return proc


def get_browser(playwright):
    chromium = playwright.chromium
    launch_errors: list[str] = []
    for kwargs in (
        {"headless": True, "channel": "msedge"},
        {"headless": True, "channel": "chrome"},
        {"headless": True},
    ):
        try:
            return chromium.launch(**kwargs)
        except Exception as exc:  # noqa: BLE001 - preserve fallback error.
            launch_errors.append(f"{kwargs}: {type(exc).__name__}: {exc}")
    raise RuntimeError("; ".join(launch_errors))


def run_browser_checks(ui_url: str, result: HarnessResult) -> None:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError:
        result.browser_mode = "missing_playwright"
        result.add(
            "browser_dependency",
            False,
            {
                "install": [
                    r".\.venv\Scripts\python.exe -m pip install playwright",
                    r".\.venv\Scripts\python.exe -m playwright install chromium",
                ]
            },
        )
        return

    result.browser_mode = "playwright"
    with sync_playwright() as playwright:
        browser = get_browser(playwright)
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        console_issues: list[dict[str, str]] = []
        page.on(
            "console",
            lambda msg: console_issues.append({"type": msg.type, "text": msg.text})
            if msg.type in {"error", "warning"}
            else None,
        )
        try:
            page.goto(ui_url, wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_selector(".autotrade-score-basis-panel", timeout=15_000)
            page.wait_for_timeout(1_000)

            panel_visible = page.locator(".autotrade-score-basis-panel").is_visible()
            result.add("score_basis_panel_visible", panel_visible)

            inputs = page.locator(".autotrade-score-weight-control input")
            input_count = inputs.count()
            result.add(
                "anomaly_max_penalty_input_count",
                input_count == 1,
                {"count": input_count},
            )

            apply_button = page.locator(
                "button.primary-button",
                has_text="최대 감점 저장",
            ).first
            result.add("max_penalty_save_button_present", apply_button.count() == 1)

            body_text = page.locator("body").inner_text()
            result.add("selected_profile_present", "선택 프로필" in body_text)
            result.add(
                "weekly_search_premarket_apply_present",
                "주간 탐색·장전 적용" in body_text,
            )
            result.add(
                "integrated_short_loan_risk_present",
                "공매도·대차 감점 한도" in body_text,
            )
            result.add("no_json_parse_toast", "Unexpected end of JSON input" not in body_text)

            disabled_values = [inputs.nth(i).is_disabled() for i in range(input_count)]
            if any(disabled_values):
                result.add(
                    "engine_active_locks_anomaly_penalty",
                    all(disabled_values) and apply_button.is_disabled(),
                    {"inputs_disabled": disabled_values, "apply_disabled": apply_button.is_disabled()},
                )
            else:
                inputs.nth(0).fill("11")
                page.wait_for_timeout(250)
                result.add(
                    "invalid_max_penalty_11_blocks_save",
                    apply_button.is_disabled(),
                    {"title": apply_button.get_attribute("title")},
                )
                inputs.nth(0).fill("8")
                page.wait_for_timeout(250)
                result.add(
                    "valid_max_penalty_8_enables_save",
                    not apply_button.is_disabled(),
                    {"title": apply_button.get_attribute("title")},
                )

            severe = [
                issue
                for issue in console_issues
                if "Download the React DevTools" not in issue["text"] and "vite" not in issue["text"].lower()
            ]
            result.add("browser_console_clean", not severe, severe)
        except PlaywrightTimeoutError as exc:
            result.add("browser_render", False, f"TimeoutError: {exc}")
        finally:
            browser.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify the automatic premarket profile UI harness."
    )
    parser.add_argument("--api-url", default=DEFAULT_API_URL)
    parser.add_argument("--ui-url", default=DEFAULT_UI_URL)
    parser.add_argument("--start-api", action="store_true", help="Start the local API with ensure_api_server.ps1 if needed.")
    parser.add_argument("--start-web", action="store_true", help="Start the KIWOMWEB Vite dev server if needed.")
    parser.add_argument("--skip-browser", action="store_true", help="Only verify API/UI reachability.")
    parser.add_argument("--active-profile-path", type=Path)
    parser.add_argument("--public-data-root", type=Path)
    parser.add_argument("--require-profile-parity", action="store_true")
    parser.add_argument("--output", default=str(OUTPUT_PATH))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = HarnessResult()
    spawned: list[subprocess.Popen[str]] = []
    try:
        ensure_api(args.api_url, start_api=args.start_api, result=result)
        if args.require_profile_parity:
            try:
                if args.active_profile_path is None or args.public_data_root is None:
                    raise ValueError(
                        "--require-profile-parity needs --active-profile-path and --public-data-root"
                    )
                parity = verify_profile_parity(
                    api_state=fetch_json(
                        f"{args.api_url.rstrip('/')}/api/autotrade/state",
                        timeout=15,
                    ),
                    active_profile_path=args.active_profile_path.resolve(),
                    public_data_root=args.public_data_root.resolve(),
                )
                result.add("site_trading_profile_parity", True, parity)
            except Exception as exc:  # noqa: BLE001 - preserve exact parity failure.
                result.add(
                    "site_trading_profile_parity",
                    False,
                    f"{type(exc).__name__}: {exc}",
                )
        web_proc = ensure_ui(args.ui_url, start_web=args.start_web, result=result)
        if web_proc is not None:
            spawned.append(web_proc)
        if not args.skip_browser:
            run_browser_checks(args.ui_url, result)
    finally:
        for proc in spawned:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result.to_json(), ensure_ascii=False, indent=2))
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
