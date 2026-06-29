from __future__ import annotations

import json
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DESKTOP_DEVELOP = Path.home() / "OneDrive" / "Desktop" / "DEVELOP"


class GatewayLaunchScriptContractTests(unittest.TestCase):
    def _read(self, path: Path) -> str:
        self.assertTrue(path.exists(), f"missing file: {path}")
        return path.read_text(encoding="utf-8")

    def test_split_bat_entrypoints_launch_app_mode_wrappers(self):
        gateway = self._read(ROOT / "start_gateway_login_server.bat")
        trading = self._read(ROOT / "start_trading_server.bat")

        self.assertIn("launch_gateway_login_app.ps1", gateway)
        self.assertIn("launch_trading_center_app.ps1", trading)
        self.assertIn("-ShowErrorDialog", gateway)
        self.assertIn("-ShowErrorDialog", trading)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_QTY=10000", gateway)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_VALUE=1500000", gateway)
        self.assertIn("KIWOM_SESSION_GATEWAY_URL=http://127.0.0.1:18765", trading)

    def test_desktop_bat_copies_point_to_current_workspace(self):
        gateway = self._read(DESKTOP_DEVELOP / "Stock_Trading_Gateway_Login.bat")
        trading = self._read(DESKTOP_DEVELOP / "Stock_Trading_Trading_Server.bat")

        self.assertIn(r"PROJECT_ROOT=C:\DeVelop\Stock_Trading", gateway)
        self.assertIn(r"PROJECT_ROOT=C:\DeVelop\Stock_Trading", trading)
        self.assertIn("launch_gateway_login_app.ps1", gateway)
        self.assertIn("launch_trading_center_app.ps1", trading)

    def test_startup_fallback_cmd_points_to_current_workspace_bootstrap(self):
        startup_cmd = self._read(
            Path.home()
            / "AppData"
            / "Roaming"
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / "Startup"
            / "KIWOM_Auto_Prepare_Forever.cmd"
        )

        self.assertIn(r"C:\DeVelop\Stock_Trading\scripts\start_kiwoom_auto_prepare_session.ps1", startup_cmd)
        self.assertIn("powershell.exe", startup_cmd)
        self.assertNotIn("Disabled in favor of the elevated scheduled task", startup_cmd)

    def test_legacy_desktop_screener_entrypoint_and_module_docs_are_removed(self):
        self.assertFalse((ROOT / "app.py").exists())
        self.assertFalse((ROOT / "docs" / "process" / "modules" / "desktop-runtime").exists())

    def test_gateway_start_refuses_duplicate_or_unsafe_live_order_start(self):
        content = self._read(ROOT / "scripts" / "start_kiwoom_session_gateway.ps1")

        self.assertIn("FileShare]::None", content)
        self.assertIn("Refusing to start a duplicate Gateway", content)
        self.assertIn("already running without live order submit enabled", content)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_QTY", content)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_VALUE", content)
        self.assertIn("Refusing to arm Gateway live orders without hard caps", content)
        self.assertIn("--enable-live-orders", content)
        self.assertIn("--max-order-qty", content)
        self.assertIn("--max-order-value", content)

    def test_gateway_start_retries_existing_listener_health_before_duplicate_refusal(self):
        content = self._read(ROOT / "scripts" / "start_kiwoom_session_gateway.ps1")

        self.assertIn("Retry-GatewayHealthCheck", content)
        self.assertIn("gateway listener recovered before duplicate refusal", content)
        self.assertIn("health check failed after retries", content)
        self.assertIn("Acquire-GatewayStartLock", content)
        self.assertIn("Close-GatewayStartLock", content)
        self.assertLess(
            content.index("if (Test-GatewayHealth -TimeoutSec 2)"),
            content.index("\nAcquire-GatewayStartLock"),
        )

    def test_strategy_runtime_restart_wrapper_delegates_to_gateway_restart_proof(self):
        content = self._read(ROOT / "scripts" / "verify_strategy_runtime_restart.ps1")

        self.assertIn("verify_gateway_restart_preserves_session.ps1", content)
        self.assertIn("-MockGateway", content)

    def test_conditional_real_start_requires_buy_window_or_explicit_override(self):
        content = self._read(ROOT / "scripts" / "conditional_real_autotrade_start.ps1")

        self.assertIn("KIWOM_ALLOW_AFTER_HOURS_REAL_START", content)
        self.assertIn("buy_window_open", content)
        self.assertIn("Refusing after-hours real autotrade start", content)
        self.assertIn("conditional_real_start_blocked", content)
        self.assertIn("conditional_real_start_precheck_deferred_to_server", content)
        self.assertIn("server-side scan refresh/live sync readiness can recalculate", content)
        self.assertIn("morning_autostart.jsonl", content)
        self.assertIn('Write-Output ("blocked: {0}" -f $_.Exception.Message)', content)

    def test_morning_autostart_diagnose_captures_required_blockers_without_mutating_runtime(self):
        content = self._read(ROOT / "scripts" / "morning_autostart_diagnose.ps1")

        for token in [
            "Get-ScheduledTask",
            "KIWOM_Auto_Prepare_Forever.cmd",
            "/health",
            "/api/gateway/status",
            "/api/account/overview",
            "/api/autotrade/state",
            "scheduled_task_missing",
            "startup_fallback_disabled",
            "start_available_false",
            "buy_window_closed",
            "morning_autostart.jsonl",
        ]:
            self.assertIn(token, content)
        self.assertNotIn("/api/autotrade/start", content)
        self.assertNotIn("/api/gateway/live-orders/configure", content)

    def test_real_autostart_watchdog_writes_structured_review_events(self):
        content = self._read(ROOT / "scripts" / "run_real_autotrade_watchdog.ps1")

        for token in [
            "watchdog_started",
            "watchdog_state_snapshot",
            "watchdog_safe_start_result",
            "watchdog_blocked_pause_marker",
            "morning_autostart.jsonl",
        ]:
            self.assertIn(token, content)

    def test_review_evidence_rotation_only_targets_cache_evidence(self):
        content = self._read(ROOT / "scripts" / "rotate_trading_review_evidence.ps1")

        self.assertIn("cache\\debug\\*.jsonl", content)
        self.assertIn("cache\\*.corrupt.*.json", content)
        self.assertIn("RetentionDays", content)
        self.assertIn('-or $relative -like "docs/*"', content)

    def test_discord_remote_ready_safe_start_matches_buy_window_guard(self):
        content = self._read(ROOT / "scripts" / "discord_remote_ready_check.ps1")

        self.assertIn("buy_window_open", content)
        self.assertIn("kiwom_buy_window_open", content)
        self.assertIn("$safeStartAvailable -and $buyWindowOpen", content)
        self.assertIn('"arm-live-orders"', content)
        self.assertIn("$gatewayNeedsArm", content)
        self.assertIn("Run scripts\\discord_autotrade_ops.ps1 -Command arm-live-orders", content)
        self.assertIn("Resolve-DiscordAgentRoot", content)
        self.assertIn("Discord_Remote_Agent", content)
        self.assertIn("codex_channel_ready", content)

    def test_discord_ops_child_scripts_use_file_redirects_to_avoid_pipe_deadlock(self):
        content = self._read(ROOT / "scripts" / "discord_autotrade_ops.ps1")

        self.assertIn("discord_child_{0}.cmd", content)
        self.assertIn("exit /b %ERRORLEVEL%", content)
        self.assertIn("Read-ChildRedirect", content)
        self.assertIn("$proc.Refresh()", content)
        self.assertIn("$exitCode = [int]$proc.ExitCode", content)
        self.assertIn("$psi.FileName = $cmdPath", content)
        self.assertIn("$psi.RedirectStandardOutput = $false", content)
        self.assertIn("$psi.RedirectStandardError = $false", content)
        self.assertNotIn("ReadToEndAsync()", content)
        self.assertNotIn("StandardOutput.ReadToEnd()", content)
        self.assertNotIn("StandardError.ReadToEnd()", content)
        self.assertIn("restart-server phase ensure_api_server", content)
        self.assertIn('schtasks /Query /TN "KIWOM Auto Prepare Elevated" /V /FO LIST 2>&1', content)

    def test_discord_ops_supports_explicit_runtime_live_order_arming_without_gateway_restart(self):
        content = self._read(ROOT / "scripts" / "discord_autotrade_ops.ps1")

        self.assertIn('"arm-live-orders"', content)
        self.assertIn("/api/gateway/live-orders/configure", content)
        self.assertIn("confirm_live_orders", content)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_QTY", content)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_VALUE", content)
        self.assertIn("login server/session was not restarted", content)
        self.assertIn("External Kiwoom Gateway is not connected.", content)
        self.assertIn("External Gateway account/authentication is not ready.", content)

    def test_discord_ops_allows_live_order_arm_when_runtime_health_is_good_despite_false_ensure_failure(self):
        content = self._read(ROOT / "scripts" / "discord_autotrade_ops.ps1")

        self.assertIn("Get-ArmLiveOrderEnsureAssessment", content)
        self.assertIn("runtime API/gateway probes were already healthy", content)
        self.assertIn("$snapshot.health.ok", content)
        self.assertIn('$gatewayStatus.source -eq "external_session_gateway"', content)
        self.assertIn("$ensureAssessment.soft_failed", content)
        self.assertIn("$state.real_readiness.live_blockers", content)
        self.assertIn("$state.live_trading_reason", content)
        self.assertIn("$state.buy_window_open", content)
        self.assertIn("external gateway live order submission is not enabled", content)

    def test_runtime_ops_scripts_resolve_current_workspace_instead_of_legacy_kiwom_path(self):
        script_names = [
            "conditional_real_autotrade_start.ps1",
            "discord_autotrade_ops.ps1",
            "enable_kiwoom_auto_login.ps1",
            "market_close_shutdown.ps1",
            "prepare_kiwoom_account_session.ps1",
            "pre_market_readiness_check.ps1",
            "register_kiwoom_auto_prepare_task.ps1",
            "run_kiwoom_auto_prepare_forever.ps1",
            "register_longterm_issue_weekly_task.ps1",
            "run_real_autotrade_watchdog.ps1",
            "morning_autostart_diagnose.ps1",
            "rotate_trading_review_evidence.ps1",
            "scheduled_pre_market_prepare.ps1",
            "session_guard.ps1",
            "start_kiwoom_auto_prepare_session.ps1",
        ]
        for script_name in script_names:
            with self.subTest(script=script_name):
                content = self._read(ROOT / "scripts" / script_name)
                self.assertIn("$PSScriptRoot", content)
                self.assertNotIn(r"C:\DeVelop\KIWOM", content)

    def test_prepare_script_skips_unchanged_runtime_credentials_and_marks_backoff_exit_codes(self):
        content = self._read(ROOT / "scripts" / "prepare_kiwoom_account_session.ps1")

        self.assertIn("runtime credentials unchanged; skipping runtime-credentials post", content)
        self.assertIn("Get-PrepareBackoffExitCode", content)
        self.assertIn("OP_ERR_SISE_OVERFLOW", content)
        self.assertIn("gateway_disconnected", content)
        self.assertIn("exit $backoffExitCode", content)

    def test_prepare_script_is_powershell_parseable(self):
        script_path = ROOT / "scripts" / "prepare_kiwoom_account_session.ps1"
        command = (
            "$errors = $null; "
            "$tokens = $null; "
            f"[void][System.Management.Automation.Language.Parser]::ParseFile('{script_path}', [ref]$tokens, [ref]$errors); "
            "if ($errors.Count -gt 0) { "
            "$errors | ForEach-Object { $_.Message } | Out-String | Write-Output; "
            "exit 1 "
            "}"
        )

        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_autostart_review_scripts_are_powershell_parseable(self):
        for script_name in [
            "conditional_real_autotrade_start.ps1",
            "run_real_autotrade_watchdog.ps1",
            "morning_autostart_diagnose.ps1",
            "rotate_trading_review_evidence.ps1",
        ]:
            with self.subTest(script=script_name):
                script_path = ROOT / "scripts" / script_name
                command = (
                    "$errors = $null; "
                    "$tokens = $null; "
                    f"[void][System.Management.Automation.Language.Parser]::ParseFile('{script_path}', [ref]$tokens, [ref]$errors); "
                    "if ($errors.Count -gt 0) { "
                    "$errors | ForEach-Object { $_.Message } | Out-String | Write-Output; "
                    "exit 1 "
                    "}"
                )
                result = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-Command", command],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )

                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_auto_prepare_forever_skips_full_prepare_when_auth_status_is_already_ready(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("/api/account/auth-status", content)
        self.assertIn("prepare skipped because account already ready", content)
        self.assertIn("GatewayDisconnectedBackoffSec", content)
        self.assertIn("QueryLimitBackoffSec", content)
        self.assertIn("query-limit style failure detected", content)

    def test_auto_prepare_forever_owns_repo_local_morning_chain(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("scheduled_pre_market_prepare.ps1", content)
        self.assertIn("pre_market_readiness_check.ps1", content)
        self.assertIn("run_real_autotrade_watchdog.ps1", content)
        self.assertIn("run_autotrade_live_sync_keepalive.ps1", content)
        self.assertIn("opening_schedule_state", content)
        self.assertIn("08:40", content)
        self.assertIn("09:05", content)
        self.assertIn("09:12", content)
        self.assertIn("09:15", content)

    def test_auto_prepare_forever_passes_opening_step_named_arguments_via_splat_map(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("[hashtable]$ArgumentMap = @{}", content)
        self.assertIn("& $ScriptPath @ArgumentMap", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = -1 }", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = 0 }", content)
        self.assertIn('-ArgumentMap @{ LoopDelaySec = 60 }', content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "-1")', content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "0")', content)

    def test_scheduled_pre_market_prepare_uses_existing_session_scan_refresh_path(self):
        content = self._read(ROOT / "scripts" / "scheduled_pre_market_prepare.ps1")

        self.assertIn("run_autotrade_scan_refresh.ps1", content)
        self.assertNotIn("run_real_scan.py", content)

    def test_session_guard_allows_api_restart_when_external_gateway_preserves_live_session(self):
        result = _run_session_guard(_session_guard_payload(), mode="ApiRestart")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        decision = json.loads(result.stdout)
        self.assertTrue(decision["allowed"])
        self.assertTrue(decision["state"]["api_strategy_restart_safe"])

    def test_session_guard_blocks_api_restart_when_strategy_engine_is_active(self):
        payloads = _session_guard_payload(
            autotrade_overrides={
                "engine_state": "RUNNING",
                "working_live_orders_count": 0,
                "live_open_orders_count": 0,
            }
        )
        result = _run_session_guard(payloads, mode="ApiRestart")

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        decision = json.loads(result.stdout)
        self.assertFalse(decision["allowed"])
        self.assertIn("autotrade engine is RUNNING", decision["api_restart_protect_reasons"])

    def test_session_guard_blocks_api_restart_when_any_pending_order_exists(self):
        payloads = _session_guard_payload(
            autotrade_overrides={
                "pending_orders_count": 1,
                "working_live_orders_count": 0,
                "live_open_orders_count": 0,
            }
        )
        result = _run_session_guard(payloads, mode="ApiRestart")

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        decision = json.loads(result.stdout)
        self.assertFalse(decision["allowed"])
        self.assertIn("pending orders exist", decision["api_restart_protect_reasons"])

    def test_session_guard_blocks_gateway_restart_when_external_gateway_is_connected(self):
        result = _run_session_guard(_session_guard_payload(), mode="GatewayRestart")

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        decision = json.loads(result.stdout)
        self.assertFalse(decision["allowed"])
        self.assertIn("Gateway restart blocked", decision["message"])

    def test_register_longterm_issue_weekly_task_uses_weekly_trigger_and_sync_script(self):
        content = self._read(ROOT / "scripts" / "register_longterm_issue_weekly_task.ps1")

        self.assertIn("run_longterm_issue_weekly_sync.py", content)
        self.assertIn("New-ScheduledTaskTrigger -Weekly", content)
        self.assertIn("-DaysOfWeek Wednesday", content)
        self.assertIn("KIWOM Longterm Issue Weekly Sync", content)


def _session_guard_payload(autotrade_overrides: dict | None = None) -> dict[str, dict]:
    autotrade = {
        "engine_state": "STOPPED",
        "mode": "real",
        "buy_window_open": False,
        "live_trading_available": True,
        "real_readiness": {"live_ready": True},
        "pending_orders_count": 0,
        "working_live_orders_count": 0,
        "live_open_orders_count": 0,
        "live_positions_count": 5,
    }
    if autotrade_overrides:
        autotrade.update(autotrade_overrides)
    return {
        "/health": {"ok": True},
        "/api/account/auth-status": {
            "data": {
                "connected": True,
                "server_mode": "real",
                "auth_status": "ready",
                "primary_connected": True,
                "primary_connection_required": False,
                "financial_snapshot_ready": True,
                "resolved_account_no": "1234567890",
            }
        },
        "/api/autotrade/state": {"data": autotrade},
        "/api/gateway/status": {
            "data": {
                "source": "external_session_gateway",
                "connected": True,
            }
        },
    }


def _run_session_guard(payloads: dict[str, dict], mode: str) -> subprocess.CompletedProcess[str]:
    server = _JsonHttpServer(payloads)
    try:
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "scripts" / "session_guard.ps1"),
                "-Mode",
                mode,
                "-RootUrl",
                server.url,
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=20,
        )
    finally:
        server.close()


class _JsonHttpServer:
    def __init__(self, payloads: dict[str, dict]):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                payload = payloads.get(self.path)
                if payload is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):  # noqa: A002
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


if __name__ == "__main__":
    unittest.main()
