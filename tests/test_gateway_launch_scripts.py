from __future__ import annotations

import json
import os
import subprocess
import tempfile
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

        self.assertIn("KIWOM auto-prepare autostart disabled", startup_cmd)
        self.assertIn("exit /b 0", startup_cmd)
        self.assertNotIn("start \"\" powershell.exe", startup_cmd)

    def test_auto_prepare_bootstrap_checks_pause_before_starting_api(self):
        content = self._read(ROOT / "scripts" / "start_kiwoom_auto_prepare_session.ps1")

        pause_check = content.index("if (Test-Path $pausePath)")
        ensure_api = content.index("& (Join-Path $projectRoot \"scripts\\ensure_api_server.ps1\")")
        self.assertLess(pause_check, ensure_api)

    def test_auto_prepare_registration_keeps_login_fallbacks_disabled_by_default(self):
        content = self._read(ROOT / "scripts" / "register_kiwoom_auto_prepare_task.ps1")

        self.assertIn("[switch]$EnableAutoPrepare", content)
        self.assertIn("[switch]$EnableLoginFallbacks", content)
        self.assertIn("$autoPrepareEnabled = $EnableAutoPrepare.IsPresent", content)
        self.assertIn("$loginFallbacksEnabled = $EnableLoginFallbacks.IsPresent -and $autoPrepareEnabled", content)
        self.assertIn("Write-StartupLauncher -Disabled:(-not $loginFallbacksEnabled)", content)
        self.assertIn("Write-RunRegistryLauncher -Disabled:(-not $loginFallbacksEnabled)", content)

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
        self.assertIn("/api/gateway/live-orders/configure", content)
        self.assertIn("positions_count", content)
        self.assertIn("pending_orders_count", content)
        self.assertIn("$hasActiveWork", content)
        self.assertIn("Orderable cash is missing or zero for a fresh buy start.", content)
        self.assertIn("conditional_real_start_auto_arm_attempt", content)
        self.assertIn("conditional_real_start_auto_arm_done", content)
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

    def test_real_autostart_watchdog_does_not_treat_paused_engine_as_done_during_buy_window(self):
        content = self._read(ROOT / "scripts" / "run_real_autotrade_watchdog.ps1")

        self.assertIn("buy_window_open", content)
        self.assertIn("engine_state", content)
        self.assertIn("watchdog_engine_needs_recovery", content)
        self.assertNotIn("if ($null -ne $state -and [bool]$state.is_engine_active) {", content)

    def test_review_evidence_rotation_only_targets_cache_evidence(self):
        content = self._read(ROOT / "scripts" / "rotate_trading_review_evidence.ps1")

        self.assertIn('"autotrade_decision.jsonl"', content)
        self.assertIn('"runtime-events"', content)
        self.assertIn("RetentionDays", content)
        self.assertNotIn("cache\\debug\\*.jsonl", content)
        self.assertIn("Refusing cleanup outside runtime evidence roots", content)

    def test_discord_remote_ready_safe_start_matches_buy_window_guard(self):
        content = self._read(ROOT / "scripts" / "discord_remote_ready_check.ps1")

        self.assertIn("buy_window_open", content)
        self.assertIn("kiwom_buy_window_open", content)
        self.assertIn("$safeStartAvailable -and $buyWindowOpen", content)
        self.assertIn('"arm-live-orders"', content)
        self.assertIn("$gatewayNeedsArm", content)
        self.assertIn("safe-start will auto-arm live orders", content)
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

    def test_conditional_real_start_can_recover_live_order_arming_even_when_engine_is_already_active(self):
        content = self._read(ROOT / "scripts" / "conditional_real_autotrade_start.ps1")

        self.assertIn("conditional_real_start_engine_already_active_recovered", content)
        self.assertIn("External Kiwoom Gateway live order submission is not enabled.", content)
        self.assertNotIn("if ((-not [bool]$stateBefore.is_engine_active) -and (Test-LiveOrderBlocked $stateBefore))", content)

    def test_runtime_ops_scripts_resolve_current_workspace_instead_of_legacy_kiwom_path(self):
        script_names = [
            "conditional_real_autotrade_start.ps1",
            "discord_autotrade_ops.ps1",
            "enable_kiwoom_auto_login.ps1",
            "market_close_shutdown.ps1",
            "prepare_kiwoom_account_session.ps1",
            "pre_market_readiness_check.ps1",
            "register_kiwoom_auto_prepare_task.ps1",
            "restart_auto_prepare_loop.ps1",
            "run_pre_live_full_verification.ps1",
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
        self.assertIn("gateway_request_queue_full", content)
        self.assertIn("exit $backoffExitCode", content)
        self.assertIn("connected-but-not-ready", content)

    def test_price_collection_source_disables_live_quote_polling_outside_regular_market_session(self):
        content = self._read(ROOT / "platform" / "api" / "web_shell_service.py")

        self.assertIn("def _live_quote_session_open", content)
        self.assertIn("effective_allow_live_prices = bool(allow_live_prices) and _live_quote_session_open(now=_now_kst())", content)
        self.assertIn("if effective_allow_live_prices and mode == \"real\" and self.client.is_connected():", content)

    def test_live_quote_session_helper_contract(self):
        source = self._read(ROOT / "platform" / "api" / "web_shell_service.py")
        start = source.index("def _live_quote_session_open")
        end = source.index("def _reference_snapshot_start_reason", start)
        helper_source = source[start:end]
        command = (
            "from datetime import datetime, timedelta, timezone\n"
            "_KST = timezone(timedelta(hours=9))\n"
            + helper_source
            + "\n"
            + "cases = {\n"
            + "  'pre_open': _live_quote_session_open(now=datetime(2026, 6, 30, 8, 59, tzinfo=_KST)),\n"
            + "  'open': _live_quote_session_open(now=datetime(2026, 6, 30, 9, 0, tzinfo=_KST)),\n"
            + "  'late': _live_quote_session_open(now=datetime(2026, 6, 30, 15, 29, tzinfo=_KST)),\n"
            + "  'closed': _live_quote_session_open(now=datetime(2026, 6, 30, 15, 30, tzinfo=_KST)),\n"
            + "  'weekend': _live_quote_session_open(now=datetime(2026, 7, 4, 10, 0, tzinfo=_KST)),\n"
            + "}\n"
            + "import json\n"
            + "print(json.dumps(cases))\n"
        )
        result = subprocess.run(
            ["python", "-c", command],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["pre_open"])
        self.assertTrue(payload["open"])
        self.assertTrue(payload["late"])
        self.assertFalse(payload["closed"])
        self.assertFalse(payload["weekend"])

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

    def test_pre_market_readiness_check_validates_runtime_signature_against_local_source(self):
        content = self._read(ROOT / "scripts" / "pre_market_readiness_check.ps1")

        self.assertIn("Get-ExpectedWorkspaceSignatureMetadata", content)
        self.assertIn("runtime signature_version mismatch", content)
        self.assertIn("runtime api_server.py source hash mismatch", content)
        self.assertIn("runtime platform/api/api_server.py source hash mismatch", content)
        self.assertIn("runtime platform/api/web_shell_service.py source hash mismatch", content)

    def test_autostart_review_scripts_are_powershell_parseable(self):
        for script_name in [
            "conditional_real_autotrade_start.ps1",
            "run_real_autotrade_watchdog.ps1",
            "morning_autostart_diagnose.ps1",
            "rotate_trading_review_evidence.ps1",
            "run_autotrade_live_sync_keepalive.ps1",
            "restart_auto_prepare_loop.ps1",
            "run_pre_live_full_verification.ps1",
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
        self.assertIn("ConnectedWarmupBackoffSec", content)
        self.assertIn("GatewayDisconnectedBackoffSec", content)
        self.assertIn("QueryLimitBackoffSec", content)
        self.assertIn("query-limit style failure detected", content)
        self.assertIn("connected-but-not-ready or gateway queue saturation detected", content)

    def test_auto_prepare_forever_owns_repo_local_morning_chain(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("scheduled_pre_market_prepare.ps1", content)
        self.assertIn("pre_market_readiness_check.ps1", content)
        self.assertIn("run_real_autotrade_watchdog.ps1", content)
        self.assertIn("morning_autostart_diagnose.ps1", content)
        self.assertIn("run_autotrade_live_sync_keepalive.ps1", content)
        self.assertIn("opening_schedule_state", content)
        self.assertIn("08:40", content)
        self.assertIn("09:05", content)
        self.assertIn("09:12", content)
        self.assertIn("09:15", content)
        self.assertIn("09:18", content)

    def test_auto_prepare_forever_passes_opening_step_named_arguments_via_splat_map(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("[hashtable]$ArgumentMap = @{}", content)
        self.assertIn("& $ScriptPath @ArgumentMap", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = -1 }", content)
        self.assertIn("-ArgumentMap @{ ScanLimit = 0 }", content)
        self.assertIn('-ArgumentMap @{ RootUrl = $RootUrl; LoopDelaySec = 60 }', content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "-1")', content)
        self.assertNotIn('-ArgumentList @("-ScanLimit", "0")', content)

    def test_scheduled_pre_market_prepare_uses_existing_session_scan_refresh_path(self):
        content = self._read(ROOT / "scripts" / "scheduled_pre_market_prepare.ps1")

        self.assertIn("run_autotrade_scan_refresh.ps1", content)
        self.assertNotIn("run_real_scan.py", content)

    def test_live_sync_keepalive_verifies_runtime_sync_result_before_logging_success(self):
        content = self._read(ROOT / "scripts" / "run_autotrade_live_sync_keepalive.ps1")

        self.assertIn("live_sync_result", content)
        self.assertIn("/api/autotrade/state", content)
        self.assertIn("sync_in_progress_but_fresh", content)
        self.assertIn("no fresh sync timestamp is visible yet", content)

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

    def test_register_longterm_close_refresh_task_uses_weekday_trigger_and_refresh_script(self):
        content = self._read(ROOT / "scripts" / "register_longterm_close_refresh_task.ps1")

        self.assertIn("run_longterm_close_refresh.py", content)
        self.assertIn("New-ScheduledTaskTrigger -Weekly", content)
        self.assertIn("Monday", content)
        self.assertIn("Tuesday", content)
        self.assertIn("Wednesday", content)
        self.assertIn("Thursday", content)
        self.assertIn("Friday", content)
        self.assertIn("KIWOM Longterm Close Refresh 1805", content)

    def test_owner_loop_references_longterm_open_orders_script(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("run_longterm_next_session_orders.ps1", content)
        self.assertIn("longterm_next_session_orders_0901", content)

    def test_owner_loop_ensures_longterm_engine_before_next_session_orders(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("ensure_longterm_engine.ps1", content)
        self.assertIn("longterm_engine_ensure_0855", content)

    def test_register_auto_prepare_task_retries_with_limited_run_level_when_highest_is_denied(self):
        content = self._read(ROOT / "scripts" / "register_kiwoom_auto_prepare_task.ps1")

        self.assertIn("RunLevel Highest", content)
        self.assertIn("RunLevel Limited", content)
        self.assertIn("highest_failed_access_denied_retrying_limited", content)
        self.assertIn('run_level=limited', content)

    def test_register_auto_prepare_task_disables_hkcu_run_fallback_by_default(self):
        content = self._read(ROOT / "scripts" / "register_kiwoom_auto_prepare_task.ps1")

        self.assertIn(r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Run", content)
        self.assertIn("run registry launcher", content)
        self.assertIn("auto_prepare_autostart_disabled_by_default", content)
        self.assertIn("Remove-ItemProperty", content)
        self.assertNotIn("scheduled_task_unavailable_keep_login_fallbacks", content)

    def test_bootstrap_script_includes_late_longterm_order_catchup_contract(self):
        content = self._read(ROOT / "scripts" / "start_kiwoom_auto_prepare_session.ps1")

        self.assertIn("late long-term next-session order catch-up", content)
        self.assertIn("longterm_next_session_orders_0901", content)
        self.assertIn("late_catchup", content)
        self.assertIn("09:30", content)

    def test_owner_loop_writes_sleep_heartbeat_contract(self):
        content = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")

        self.assertIn("auto_prepare_heartbeat.json", content)
        self.assertIn("Wait-WithHeartbeat", content)
        self.assertIn("heartbeat phase=sleep", content)

    def test_conditional_real_start_recovers_active_engine_by_arming_live_orders_without_duplicate_start(self):
        server = _JsonHttpServer(
            {
                "/health": {"ok": True},
                "/api/account/overview": {
                    "data": {
                        "connected": True,
                        "auth_status": "ready",
                        "server_mode": "real",
                        "resolved_account_no": "1234567890",
                        "deposit": 10000000,
                        "orderable_cash": 10000000,
                    }
                },
                "/api/account/refresh": {"ok": True},
                "/api/gateway/status": {"data": {"connected": True}},
            },
            dynamic_handler=_conditional_real_start_dynamic_handler,
        )
        try:
            env = os.environ.copy()
            env["KIWOM_SKIP_ENSURE_API_SERVER"] = "1"
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_path = Path(tmpdir)
                env["KIWOM_CONDITIONAL_REAL_START_LOG_PATH"] = str(tmp_path / "conditional_real_autotrade_start.log")
                env["KIWOM_AUTOSTART_DEBUG_PATH"] = str(tmp_path / "morning_autostart.jsonl")
                result = subprocess.run(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ROOT / "scripts" / "conditional_real_autotrade_start.ps1"),
                        "-RootUrl",
                        server.url,
                    ],
                    cwd=ROOT,
                    text=True,
                    capture_output=True,
                    timeout=20,
                    env=env,
                )
        finally:
            requests = list(server.requests)
            server.close()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        request_paths = [item["path"] for item in requests]
        self.assertIn("/api/gateway/live-orders/configure", request_paths)
        self.assertNotIn("/api/autotrade/start", request_paths)

    def test_restart_auto_prepare_loop_script_restarts_through_bootstrap(self):
        content = self._read(ROOT / "scripts" / "restart_auto_prepare_loop.ps1")

        self.assertIn("start_kiwoom_auto_prepare_session.ps1", content)
        self.assertIn("run_kiwoom_auto_prepare_forever.ps1", content)
        self.assertIn("Get-CimInstance Win32_Process", content)
        self.assertIn("Stop-Process", content)
        self.assertIn("restart complete active_loop_pids", content)

    def test_watchdog_keeps_monitoring_after_initial_recovery_and_rearms_when_live_sync_turns_stale(self):
        payloads: dict[str, object] = {}
        server = _JsonHttpServer(
            {},
            dynamic_handler=lambda method, path, body, _: _watchdog_live_sync_stale_dynamic_handler(
                method, path, body, payloads
            ),
        )
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_path = Path(tmpdir)
                enable_script = tmp_path / "enable.ps1"
                start_script = tmp_path / "start.ps1"
                pause_path = tmp_path / "watchdog.pause"
                enable_script.write_text("param([switch]$StartNow)\nexit 0\n", encoding="utf-8")
                start_script.write_text(
                    "\n".join(
                        [
                            "param()",
                            f'Invoke-RestMethod -UseBasicParsing -Method Post -Uri "{server.url}/mock/recover" -TimeoutSec 10 | Out-Null',
                            "exit 0",
                            "",
                        ]
                    ),
                    encoding="utf-8",
                )
                env = os.environ.copy()
                env["KIWOM_TEST_ENABLE_SCRIPT"] = str(enable_script)
                env["KIWOM_TEST_START_SCRIPT"] = str(start_script)
                env["KIWOM_REAL_AUTOSTART_WATCHDOG_LOG_PATH"] = str(tmp_path / "watchdog.log")
                env["KIWOM_AUTOSTART_DEBUG_PATH"] = str(tmp_path / "morning_autostart.jsonl")
                mutex_name = f"Local\\watchdog-test-{next(tempfile._get_candidate_names())}"
                process = subprocess.Popen(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ROOT / "scripts" / "run_real_autotrade_watchdog.ps1"),
                        "-RootUrl",
                        server.url,
                        "-LoopDelaySec",
                        "1",
                        "-PausePath",
                        str(pause_path),
                        "-Until",
                        "2099-01-01T00:00:00",
                        "-MutexName",
                        mutex_name,
                    ],
                    cwd=ROOT,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                )
                try:
                    for _ in range(50):
                        if int(payloads.get("recover_calls", 0)) >= 2 and int(payloads.get("recovered_state_gets", 0)) >= 2:
                            pause_path.write_text("pause", encoding="utf-8")
                            break
                        if process.poll() is not None:
                            break
                        threading.Event().wait(0.2)
                    stdout, stderr = process.communicate(timeout=15)
                finally:
                    if process.poll() is None:
                        process.kill()
                        stdout, stderr = process.communicate()
                requests = list(server.requests)
        finally:
            server.close()

        self.assertEqual(process.returncode, 0, stdout + stderr)
        self.assertGreaterEqual(int(payloads.get("recover_calls", 0)), 2, requests)
        self.assertGreaterEqual(int(payloads.get("recovered_state_gets", 0)), 2, requests)
        request_paths = [item["path"] for item in requests]
        self.assertGreaterEqual(request_paths.count("/mock/recover"), 2, request_paths)

    def test_watchdog_stops_stalled_price_warmup_before_restart_attempt(self):
        payloads: dict[str, object] = {}
        server = _JsonHttpServer(
            {},
            dynamic_handler=lambda method, path, body, _: _watchdog_stalled_price_warmup_dynamic_handler(
                method, path, body, payloads
            ),
        )
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_path = Path(tmpdir)
                enable_script = tmp_path / "enable.ps1"
                start_script = tmp_path / "start.ps1"
                pause_path = tmp_path / "watchdog.pause"
                enable_script.write_text("param([switch]$StartNow)\nexit 0\n", encoding="utf-8")
                start_script.write_text(
                    "\n".join(
                        [
                            "param()",
                            f'Invoke-RestMethod -UseBasicParsing -Method Post -Uri "{server.url}/mock/recover" -TimeoutSec 10 | Out-Null',
                            "exit 0",
                            "",
                        ]
                    ),
                    encoding="utf-8",
                )
                env = os.environ.copy()
                env["KIWOM_TEST_ENABLE_SCRIPT"] = str(enable_script)
                env["KIWOM_TEST_START_SCRIPT"] = str(start_script)
                env["KIWOM_REAL_AUTOSTART_WATCHDOG_LOG_PATH"] = str(tmp_path / "watchdog.log")
                env["KIWOM_AUTOSTART_DEBUG_PATH"] = str(tmp_path / "morning_autostart.jsonl")
                mutex_name = f"Local\\watchdog-test-{next(tempfile._get_candidate_names())}"
                process = subprocess.Popen(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ROOT / "scripts" / "run_real_autotrade_watchdog.ps1"),
                        "-RootUrl",
                        server.url,
                        "-LoopDelaySec",
                        "1",
                        "-PausePath",
                        str(pause_path),
                        "-Until",
                        "2099-01-01T00:00:00",
                        "-MutexName",
                        mutex_name,
                    ],
                    cwd=ROOT,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                )
                try:
                    for _ in range(40):
                        if bool(payloads.get("recovered", False)):
                            pause_path.write_text("pause", encoding="utf-8")
                            break
                        if process.poll() is not None:
                            break
                        threading.Event().wait(0.2)
                    stdout, stderr = process.communicate(timeout=15)
                finally:
                    if process.poll() is None:
                        process.kill()
                        stdout, stderr = process.communicate()
                requests = list(server.requests)
        finally:
            server.close()

        self.assertEqual(process.returncode, 0, stdout + stderr)
        request_paths = [item["path"] for item in requests]
        self.assertIn("/api/autotrade/stop", request_paths)
        self.assertIn("/mock/recover", request_paths)
        self.assertLess(request_paths.index("/api/autotrade/stop"), request_paths.index("/mock/recover"))

    def test_watchdog_clears_stalled_price_warmup_after_buy_window_without_restart_attempt(self):
        payloads: dict[str, object] = {}
        server = _JsonHttpServer(
            {},
            dynamic_handler=lambda method, path, body, _: _watchdog_stalled_price_warmup_closed_window_dynamic_handler(
                method, path, body, payloads
            ),
        )
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_path = Path(tmpdir)
                enable_script = tmp_path / "enable.ps1"
                start_script = tmp_path / "start.ps1"
                pause_path = tmp_path / "watchdog.pause"
                enable_script.write_text("param([switch]$StartNow)\nexit 0\n", encoding="utf-8")
                start_script.write_text(
                    "\n".join(
                        [
                            "param()",
                            f'Invoke-RestMethod -UseBasicParsing -Method Post -Uri "{server.url}/mock/recover" -TimeoutSec 10 | Out-Null',
                            "exit 0",
                            "",
                        ]
                    ),
                    encoding="utf-8",
                )
                env = os.environ.copy()
                env["KIWOM_TEST_ENABLE_SCRIPT"] = str(enable_script)
                env["KIWOM_TEST_START_SCRIPT"] = str(start_script)
                env["KIWOM_REAL_AUTOSTART_WATCHDOG_LOG_PATH"] = str(tmp_path / "watchdog.log")
                env["KIWOM_AUTOSTART_DEBUG_PATH"] = str(tmp_path / "morning_autostart.jsonl")
                mutex_name = f"Local\\watchdog-test-{next(tempfile._get_candidate_names())}"
                process = subprocess.Popen(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ROOT / "scripts" / "run_real_autotrade_watchdog.ps1"),
                        "-RootUrl",
                        server.url,
                        "-LoopDelaySec",
                        "1",
                        "-PausePath",
                        str(pause_path),
                        "-Until",
                        "2099-01-01T00:00:00",
                        "-MutexName",
                        mutex_name,
                    ],
                    cwd=ROOT,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                )
                try:
                    for _ in range(40):
                        if bool(payloads.get("stopped", False)):
                            pause_path.write_text("pause", encoding="utf-8")
                            break
                        if process.poll() is not None:
                            break
                        threading.Event().wait(0.2)
                    stdout, stderr = process.communicate(timeout=15)
                finally:
                    if process.poll() is None:
                        process.kill()
                        stdout, stderr = process.communicate()
                requests = list(server.requests)
        finally:
            server.close()

        self.assertEqual(process.returncode, 0, stdout + stderr)
        request_paths = [item["path"] for item in requests]
        self.assertIn("/api/autotrade/stop", request_paths)
        self.assertNotIn("/mock/recover", request_paths)

    def test_prepare_script_helper_functions_classify_connected_not_ready_as_retryable(self):
        source = self._read(ROOT / "scripts" / "prepare_kiwoom_account_session.ps1")
        helper_source, _, _ = source.partition("$prepareMutex = $null")
        self.assertTrue(helper_source.strip())

        with tempfile.TemporaryDirectory() as tmpdir:
            helper_path = Path(tmpdir) / "prepare_helpers.ps1"
            helper_path.write_text(helper_source, encoding="utf-8")
            command = (
                f". '{helper_path}'; "
                "$payload = [pscustomobject]@{ "
                "connected = $true; "
                "primary_connected = $true; "
                "primary_connection_required = $false; "
                "server_mode = 'real'; "
                "auth_status = 'connected'; "
                "resolved_account_no = '1234567890'; "
                "account_no = '1234567890'; "
                "password_configured = $true; "
                "financial_snapshot_ready = $false "
                "}; "
                "$result = [pscustomobject]@{ "
                "live_ready = (Test-LiveReadyPayload $payload); "
                "live_connected = (Test-LiveConnectedPayload $payload); "
                "queue_backoff = (Get-PrepareBackoffExitCode 'gateway_request_queue_full'); "
                "}; "
                "$result | ConvertTo-Json -Compress"
            )
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", command],
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=20,
            )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["live_ready"])
        self.assertTrue(payload["live_connected"])
        self.assertEqual(payload["queue_backoff"], 5)

    def test_opening_step_can_record_failed_one_shot_marker_to_avoid_repeat_retry_storm(self):
        source = self._read(ROOT / "scripts" / "run_kiwoom_auto_prepare_forever.ps1")
        helper_source, _, _ = source.partition("$loopMutex = $null")
        self.assertTrue(helper_source.strip())

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            (tmp_path / "tmp").mkdir()
            helper_path = tmp_path / "opening_helpers.ps1"
            fail_script = tmp_path / "fail_step.ps1"
            helper_path.write_text(helper_source, encoding="utf-8")
            fail_script.write_text("param()\nexit 1\n", encoding="utf-8")
            command = (
                f". '{helper_path}'; "
                f"$projectRoot = '{tmp_path}'; "
                "$now = [datetime]'2026-06-30T09:12:30'; "
                f"Invoke-OpeningStepIfDue -Now $now -StepId 'readiness_check_0912' -Earliest ([datetime]'2026-06-30T09:12:00') -Latest ([datetime]'2026-06-30T09:25:00') -ScriptPath '{fail_script}' -MarkFailureDone; "
                "$marker = Get-OpeningStepMarkerPath -Now $now -StepId 'readiness_check_0912'; "
                "$result = [pscustomobject]@{ exists = (Test-Path -LiteralPath $marker); text = $(if (Test-Path -LiteralPath $marker) { Get-Content -LiteralPath $marker -Raw } else { '' }) }; "
                "$result | ConvertTo-Json -Compress"
            )
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", command],
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=20,
            )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["exists"])
        marker_text = payload["text"]
        if isinstance(marker_text, dict):
            marker_text = marker_text.get("value", "")
        self.assertIn("failed", marker_text)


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
    def __init__(self, payloads: dict[str, dict], dynamic_handler=None):
        self.requests: list[dict[str, str]] = []

        class Handler(BaseHTTPRequestHandler):
            def _read_body(self):
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return ""
                return self.rfile.read(length).decode("utf-8", errors="replace")

            def do_GET(self):  # noqa: N802
                self.server.owner.requests.append({"method": "GET", "path": self.path, "body": ""})
                if dynamic_handler is not None:
                    status_code, payload = dynamic_handler("GET", self.path, "", payloads)
                    if status_code is not None:
                        body = json.dumps(payload).encode("utf-8")
                        self.send_response(status_code)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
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

            def do_POST(self):  # noqa: N802
                body_text = self._read_body()
                self.server.owner.requests.append({"method": "POST", "path": self.path, "body": body_text})
                if dynamic_handler is not None:
                    status_code, payload = dynamic_handler("POST", self.path, body_text, payloads)
                    if status_code is not None:
                        body = json.dumps(payload).encode("utf-8")
                        self.send_response(status_code)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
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
        self._server.owner = self
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


def _conditional_real_start_dynamic_handler(method: str, path: str, body: str, payloads: dict[str, dict]):
    state_active_blocked = {
        "data": {
            "engine_state": "PAUSED",
            "is_engine_active": True,
            "mode": "real",
            "buy_window_open": True,
            "start_available": False,
            "start_reason": "Engine is already active.",
            "buy_gate_reason": None,
            "live_trading_available": False,
            "live_trading_reason": "External Kiwoom Gateway live order submission is not enabled.",
            "real_scan_fresh": True,
            "snapshot_scanned_at": "2026-06-30T09:10:00+09:00",
            "snapshot_age_minutes": 5.0,
            "last_live_sync_status": "HOLDINGS_SYNCED",
            "last_live_sync_at": "2026-06-30T09:10:30+09:00",
            "last_live_sync_error": None,
            "last_start_scan_refresh_status": "ok",
            "last_start_scan_refresh_attempt_at": "2026-06-30T09:10:15+09:00",
            "last_start_scan_refresh_error": None,
            "positions": [{"code": "005930"}],
            "pending_orders": [],
            "real_readiness": {
                "live_blockers": [
                    "External Kiwoom Gateway live order submission is not enabled.",
                ]
            },
        }
    }
    state_recovered = {
        "data": {
            **state_active_blocked["data"],
            "live_trading_available": True,
            "live_trading_reason": None,
            "start_available": False,
        }
    }
    if path == "/api/autotrade/state":
        if payloads.get("__armed__"):
            return 200, state_recovered
        return 200, state_active_blocked
    if path == "/api/gateway/live-orders/configure" and method == "POST":
        payloads["__armed__"] = True
        return 200, {"data": {"status": "LIVE_ORDERS_ENABLED", "live_orders_enabled": True}}
    if path == "/api/gateway/account-snapshot/refresh" and method == "POST":
        return 200, {"data": {"last_live_sync_at": "2026-06-30T09:11:00+09:00"}}
    return None, None


def _watchdog_recovery_dynamic_handler(method: str, path: str, body: str, payloads: dict[str, dict]):
    active_blocked = {
        "data": {
            "engine_state": "PAUSED",
            "is_engine_active": True,
            "mode": "real",
            "buy_window_open": True,
            "start_available": False,
            "start_reason": "Engine is already active.",
            "buy_gate_reason": None,
            "live_trading_available": False,
            "live_trading_reason": "External Kiwoom Gateway live order submission is not enabled.",
            "last_live_sync_status": "HOLDINGS_SYNCED",
            "last_live_sync_at": "2026-06-30T09:14:30+09:00",
            "last_live_sync_error": None,
            "snapshot_scanned_at": "2026-06-30T09:14:00+09:00",
            "snapshot_age_minutes": 1.0,
        }
    }
    active_ready = {
        "data": {
            **active_blocked["data"],
            "engine_state": "RUNNING",
            "live_trading_available": True,
            "live_trading_reason": None,
        }
    }
    if path == "/api/autotrade/state":
        if payloads.get("__recovered__"):
            return 200, active_ready
        return 200, active_blocked
    if path == "/mock/recover" and method == "POST":
        payloads["__recovered__"] = True
        return 200, {"ok": True}
    return None, None


def _watchdog_live_sync_stale_dynamic_handler(
    method: str, path: str, body: str, payloads: dict[str, object]
):
    active_blocked = {
        "data": {
            "engine_state": "PAUSED",
            "is_engine_active": True,
            "mode": "real",
            "buy_window_open": True,
            "start_available": False,
            "start_reason": "Engine is already active.",
            "buy_gate_reason": None,
            "live_trading_available": False,
            "live_trading_reason": "External Kiwoom Gateway live order submission is not enabled.",
            "last_live_sync_status": "HOLDINGS_SYNCED",
            "last_live_sync_at": "2026-06-30T09:14:30+09:00",
            "last_live_sync_error": None,
            "snapshot_scanned_at": "2026-06-30T09:14:00+09:00",
            "snapshot_age_minutes": 1.0,
        }
    }
    active_ready = {
        "data": {
            **active_blocked["data"],
            "engine_state": "RUNNING",
            "live_trading_available": True,
            "live_trading_reason": None,
        }
    }
    active_stale_again = {
        "data": {
            **active_ready["data"],
            "live_trading_available": False,
            "live_trading_reason": "A fresh live account sync is required before real trading.",
            "last_live_sync_status": "ERROR",
            "last_live_sync_error": "stale sync",
        }
    }
    if path == "/api/autotrade/state":
        if int(payloads.get("recover_calls", 0)) == 0:
            return 200, active_blocked
        payloads["recovered_state_gets"] = int(payloads.get("recovered_state_gets", 0)) + 1
        if int(payloads.get("recovered_state_gets", 0)) == 1:
            return 200, active_ready
        if int(payloads.get("recover_calls", 0)) == 1:
            return 200, active_stale_again
        return 200, active_ready
    if path == "/mock/recover" and method == "POST":
        payloads["recover_calls"] = int(payloads.get("recover_calls", 0)) + 1
        return 200, {"ok": True}
    return None, None


def _watchdog_stalled_price_warmup_dynamic_handler(
    method: str, path: str, body: str, payloads: dict[str, object]
):
    stalled_state = {
        "data": {
            "engine_state": "PRICE_WARMUP",
            "is_engine_active": True,
            "mode": "real",
            "buy_window_open": True,
            "start_available": False,
            "start_reason": "Autotrade cycle appears stalled in PRICE_WARMUP for 1229 seconds.",
            "buy_gate_reason": None,
            "live_trading_available": False,
            "live_trading_reason": "A fresh live account sync is required before real trading.",
            "cycle_started_at": "2026-07-01T14:46:00+09:00",
            "cycle_stalled": True,
            "cycle_stalled_reason": "Autotrade cycle appears stalled in PRICE_WARMUP for 1229 seconds.",
            "cycle_stalled_for_seconds": 1229,
            "stop_available": True,
            "pending_orders_count": 0,
            "working_live_orders_count": 0,
            "live_open_orders_count": 0,
            "last_live_sync_status": "ERROR",
            "last_live_sync_at": "2026-07-01T14:40:00+09:00",
            "last_live_sync_error": "stale sync",
            "snapshot_scanned_at": "2026-07-01T14:46:00+09:00",
            "snapshot_age_minutes": 21.0,
        }
    }
    recovered_state = {
        "data": {
            **stalled_state["data"],
            "engine_state": "RUNNING",
            "live_trading_available": True,
            "live_trading_reason": None,
            "cycle_stalled": False,
            "cycle_stalled_reason": None,
            "cycle_stalled_for_seconds": None,
            "stop_available": False,
        }
    }
    if path == "/api/autotrade/state":
        if bool(payloads.get("recovered", False)):
            return 200, recovered_state
        return 200, stalled_state
    if path == "/api/autotrade/stop" and method == "POST":
        payloads["stopped"] = True
        return 200, {"data": {"stopped": True}}
    if path == "/mock/recover" and method == "POST":
        payloads["recovered"] = True
        return 200, {"ok": True}
    return None, None


def _watchdog_stalled_price_warmup_closed_window_dynamic_handler(
    method: str, path: str, body: str, payloads: dict[str, object]
):
    stalled_state = {
        "data": {
            "engine_state": "PRICE_WARMUP",
            "is_engine_active": True,
            "mode": "real",
            "buy_window_open": False,
            "start_available": False,
            "start_reason": "Autotrade cycle appears stalled in PRICE_WARMUP for 2253 seconds.",
            "buy_gate_reason": "Buy window is closed.",
            "live_trading_available": False,
            "live_trading_reason": "A fresh live account sync is required before real trading.",
            "cycle_started_at": "2026-07-01T14:47:10+09:00",
            "cycle_stalled": True,
            "cycle_stalled_reason": "Autotrade cycle appears stalled in PRICE_WARMUP for 2253 seconds.",
            "cycle_stalled_for_seconds": 2253,
            "stop_available": True,
            "pending_orders_count": 0,
            "working_live_orders_count": 0,
            "live_open_orders_count": 0,
            "last_live_sync_status": "OK",
            "last_live_sync_at": "2026-07-01T14:47:11+09:00",
            "last_live_sync_error": None,
            "snapshot_scanned_at": "2026-07-01T14:38:49+09:00",
            "snapshot_age_minutes": 9.5,
        }
    }
    stopped_state = {
        "data": {
            **stalled_state["data"],
            "engine_state": "STOPPED",
            "is_engine_active": False,
            "cycle_stalled": False,
            "cycle_stalled_reason": None,
            "cycle_stalled_for_seconds": None,
            "stop_available": False,
        }
    }
    if path == "/api/autotrade/state":
        if bool(payloads.get("stopped", False)):
            return 200, stopped_state
        return 200, stalled_state
    if path == "/api/autotrade/stop" and method == "POST":
        payloads["stopped"] = True
        return 200, {"data": {"stopped": True}}
    if path == "/mock/recover" and method == "POST":
        payloads["recovered"] = True
        return 200, {"ok": True}
    return None, None


if __name__ == "__main__":
    unittest.main()
