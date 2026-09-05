import os
import json
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_strategy_restart_contract", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
api_server = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(api_server)

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_strategy_runtime_contract", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class _StateStore:
    def __init__(self, payload):
        self.payload = dict(payload)

    def load(self):
        return dict(self.payload)

    def save(self, payload):
        self.payload = dict(payload)


class _RiskService:
    def buy_window_status(self, now=None):
        return True, None


class _FakeExternalGatewayApiHandler(BaseHTTPRequestHandler):
    live_positions_count = 0

    def log_message(self, format, *args):  # noqa: A002
        return

    def do_GET(self):  # noqa: N802
        live_positions_count = type(self).live_positions_count
        payloads = {
            "/health": {"ok": True},
            "/api/account/auth-status": {
                "data": {
                    "connected": True,
                    "server_mode": "real",
                    "auth_status": "ready",
                    "primary_connected": True,
                    "primary_connection_required": False,
                    "financial_snapshot_ready": True,
                    "resolved_account_no": "0000009999",
                }
            },
            "/api/autotrade/state": {
                "data": {
                    "engine_state": "STOPPED",
                    "mode": "real",
                    "buy_window_open": False,
                    "live_trading_available": False,
                    "real_readiness": {"live_ready": False},
                    "working_live_orders_count": 0,
                    "live_open_orders_count": 0,
                    "live_positions_count": live_positions_count,
                }
            },
            "/api/gateway/status": {
                "data": {
                    "connected": True,
                    "source": "external_session_gateway",
                    "session_id": "abc123",
                    "gateway_owner": "external",
                    "api_strategy_restart_safe": True,
                    "gateway_restart_safe": False,
                }
            },
        }
        payload = payloads.get(self.path, {"ok": False, "error": "not_found"})
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _start_fake_external_gateway_api() -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeExternalGatewayApiHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


class FakeGatewayClient:
    external_session_gateway = True
    kiwoom_session_port = True

    def __init__(self, *, base_url: str) -> None:
        self.base_url = base_url
        self.actions: list[str] = []

    @property
    def raw_client(self):
        return None

    def backend_status(self):
        self.actions.append("status")
        return {
            "ok": True,
            "session_id": "abc123",
            "connected": True,
            "primary_connected": True,
            "backend": "external_gateway",
            "server_mode": "real",
            "accounts": ["0000009999"],
            "capabilities": {
                "quotes": True,
                "account_snapshot": True,
                "order_submit": False,
            },
        }

    def is_connected(self):
        return True

    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot")
        return {
            "ok": True,
            "generated_at": "2026-05-21T09:10:00+09:00",
            "snapshot": {
                "account_no": "0000009999",
                "resolved_account_no": "0000009999",
                "deposit": 1000,
                "financial_snapshot_ready": True,
                "password_configured": True,
            },
            "holdings": [],
            "open_orders": [],
        }


class StrategyRuntimeRestartContractTests(unittest.TestCase):
    def test_external_gateway_service_rebuild_preserves_session_id_without_login_or_connect(self) -> None:
        clients: list[FakeGatewayClient] = []

        def build_client(*, base_url: str):
            client = FakeGatewayClient(base_url=base_url)
            clients.append(client)
            return client

        with mock.patch.dict(os.environ, {"KIWOM_SESSION_GATEWAY_URL": "http://127.0.0.1:18765"}):
            with mock.patch.object(api_server, "KiwoomGatewayClient", build_client):
                first_service = api_server.build_web_shell_service_for_test()
                first_status = first_service.get_gateway_status()
                second_service = api_server.build_web_shell_service_for_test()
                second_status = second_service.get_gateway_status()

        self.assertEqual(first_status["session_id"], "abc123")
        self.assertEqual(second_status["session_id"], "abc123")
        self.assertEqual([action for client in clients for action in client.actions], ["status", "status"])
        self.assertTrue(all("connect" not in client.actions and "login" not in client.actions for client in clients))

    def test_restart_verification_script_exists_and_supports_mock_gateway(self) -> None:
        script = ROOT / "scripts" / "verify_gateway_restart_preserves_session.ps1"
        content = script.read_text(encoding="utf-8")

        self.assertTrue(script.exists())
        self.assertIn("MockGateway", content)
        self.assertIn("Assert-TransactionalRestartState", content)
        self.assertIn("api_restart_requires_quiesced_engine", content)
        self.assertIn("api_restart_requires_new_buy_pause", content)
        self.assertIn("api_restart_requires_reconciled_pending_orders", content)
        self.assertIn("api_restart_malformed_count", content)
        self.assertIn("api_restart_requires_durable_buy_brake", content)
        self.assertIn("api_restart_requires_ready_real_account", content)
        self.assertNotIn('Name "live_open_orders_count"', content)
        self.assertIn("[int]::TryParse", content)
        self.assertNotIn("safe maintenance window", content)

    def test_session_guard_has_api_and_gateway_restart_modes(self) -> None:
        script = ROOT / "scripts" / "session_guard.ps1"
        content = script.read_text(encoding="utf-8")

        self.assertIn("ApiRestart", content)
        self.assertIn("GatewayRestart", content)
        self.assertIn("api_owns_kiwoom_session", content)

    def test_web_app_launcher_starts_gateway_before_api_and_passes_gateway_url(self) -> None:
        script = ROOT / "scripts" / "launch_kiwoom_web_app.ps1"
        content = script.read_text(encoding="utf-8")

        self.assertIn("start_kiwoom_session_gateway.ps1", content)
        self.assertLess(content.index("start_kiwoom_session_gateway.ps1"), content.index("ensure_api_server.ps1"))
        self.assertIn("-GatewayUrl $GatewayUrl", content)
        self.assertIn("-RequireExternalGateway", content)
        self.assertIn('[string]$AppUrl = "http://127.0.0.1:8000/autotrade"', content)
        self.assertIn('"dist\\index.html"', content)
        self.assertIn("npm.cmd", content)
        self.assertIn("run build", content)

    def test_ensure_api_server_starts_api_with_external_gateway_environment(self) -> None:
        script = ROOT / "scripts" / "ensure_api_server.ps1"
        content = script.read_text(encoding="utf-8")

        self.assertIn("KIWOM_SESSION_GATEWAY_URL", content)
        self.assertIn("session_guard.ps1", content)
        self.assertIn("Test-KiwomSessionRestartAllowed", content)
        self.assertIn("ensure_api_server_incompatible_runtime", content)
        self.assertIn("web_shell_service_sha256", content)
        self.assertIn("KIWOM_RESEARCH_ONLY_API", content)
        self.assertIn("start_kiwoom_session_gateway.ps1", content)
        self.assertIn("Get-ApiCompatibilityIssue", content)
        self.assertIn("WEB_SHELL_DISABLED_RESEARCH_ONLY_MODE", content)
        self.assertIn("Stop-IncompatibleApiRuntime", content)
        self.assertIn("Try-ReplaceIncompatibleApiRuntime", content)
        self.assertIn("/api/gateway/status", content)
        self.assertIn("[switch]$RequireExternalGateway", content)
        self.assertIn("$previousGatewayUrl = $env:KIWOM_SESSION_GATEWAY_URL", content)
        self.assertIn("$hadResearchOnlyApi = Test-Path Env:\\KIWOM_RESEARCH_ONLY_API", content)
        self.assertLess(content.index("start_kiwoom_session_gateway.ps1"), content.index("Start-Process"))
        self.assertLess(content.index("$env:KIWOM_SESSION_GATEWAY_URL = $GatewayUrl"), content.index("Start-Process"))
        self.assertLess(content.index("Remove-Item Env:\\KIWOM_RESEARCH_ONLY_API"), content.index("Start-Process"))
        self.assertLess(content.index("Test-SafeApiRuntimeReplacementAllowed"), content.index("Stop-IncompatibleApiRuntime"))

    def test_session_guard_allows_api_restart_but_blocks_gateway_restart_with_external_gateway(self) -> None:
        _FakeExternalGatewayApiHandler.live_positions_count = 0
        server = _start_fake_external_gateway_api()
        root_url = f"http://127.0.0.1:{server.server_address[1]}"
        script = ROOT / "scripts" / "session_guard.ps1"
        try:
            api_restart = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Mode",
                    "ApiRestart",
                    "-RootUrl",
                    root_url,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
            gateway_restart = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Mode",
                    "GatewayRestart",
                    "-RootUrl",
                    root_url,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        finally:
            server.shutdown()
            server.server_close()

        self.assertEqual(api_restart.returncode, 0, api_restart.stderr)
        api_payload = json.loads(api_restart.stdout)
        self.assertTrue(api_payload["allowed"])
        self.assertFalse(api_payload["state"]["api_owns_kiwoom_session"])
        self.assertTrue(api_payload["state"]["api_strategy_restart_safe"])

        self.assertNotEqual(gateway_restart.returncode, 0)
        gateway_payload = json.loads(gateway_restart.stdout)
        self.assertFalse(gateway_payload["allowed"])
        self.assertEqual(gateway_payload["restart_mode"], "GatewayRestart")
        self.assertIn("Gateway restart blocked", gateway_payload["message"])

    def test_session_guard_allows_api_restart_when_external_gateway_has_live_positions_but_engine_is_stopped(self) -> None:
        _FakeExternalGatewayApiHandler.live_positions_count = 5
        server = _start_fake_external_gateway_api()
        root_url = f"http://127.0.0.1:{server.server_address[1]}"
        script = ROOT / "scripts" / "session_guard.ps1"
        try:
            api_restart = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Mode",
                    "ApiRestart",
                    "-RootUrl",
                    root_url,
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        finally:
            server.shutdown()
            server.server_close()
            _FakeExternalGatewayApiHandler.live_positions_count = 0

        self.assertEqual(api_restart.returncode, 0, api_restart.stderr)
        payload = json.loads(api_restart.stdout)
        self.assertTrue(payload["allowed"])
        self.assertFalse(payload["api_restart_protected"])
        self.assertTrue(payload["state"]["api_strategy_restart_safe"])
        self.assertIn("live positions exist", payload["state"]["protect_reasons"])

    def test_session_guard_blocks_restart_when_state_cannot_be_verified(self) -> None:
        script = ROOT / "scripts" / "session_guard.ps1"

        api_restart = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Mode",
                "ApiRestart",
                "-RootUrl",
                "http://127.0.0.1:9",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )

        self.assertNotEqual(api_restart.returncode, 0)
        payload = json.loads(api_restart.stdout)
        self.assertFalse(payload["allowed"])
        self.assertFalse(payload["state"]["ok"])

    def test_strategy_health_exposes_runtime_generation_and_code_version(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "STOPPED", "mode": "paper"})
        service.risk_service = _RiskService()

        payload = WebShellService.get_strategy_health(service)

        self.assertGreaterEqual(payload["runtime_generation"], 1)
        self.assertTrue(payload["strategy_code_version"])
        self.assertIn("reload_allowed", payload)

    def test_runtime_reload_is_blocked_while_real_engine_is_running(self) -> None:
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "RUNNING", "mode": "real"})

        with self.assertRaises(RuntimeError):
            WebShellService.reload_strategy_runtime(service, confirm_reload=True)


if __name__ == "__main__":
    unittest.main()
