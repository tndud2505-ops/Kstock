import os
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_SPEC = spec_from_file_location("kiwom_api_server_rest_execution_startup", _API_SERVER_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
api_server = module_from_spec(_SPEC)
_SPEC.loader.exec_module(api_server)


class ApiRestExecutionStartupTests(unittest.TestCase):
    def test_linux_trading_api_does_not_run_windows_public_refresh_helper(self) -> None:
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        trading_block = compose.split("  trading-api:", 1)[1].split("  morning-pipeline:", 1)[0]
        self.assertIn('KIWOM_SCAN_AUTO_REFRESH_PUBLIC_WEB: "0"', trading_block)

    def test_private_services_require_external_host_credential_path(self) -> None:
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        trading_block = compose.split("  trading-api:", 1)[1].split("  morning-pipeline:", 1)[0]
        morning_block = compose.split("  morning-pipeline:", 1)[1].split("  trading-scheduler:", 1)[0]
        required_path = "${KSTOCK_KIWOOM_REST_ENV_FILE:?Install external Kiwoom credentials first}"
        self.assertIn(required_path, trading_block)
        self.assertIn(required_path, morning_block)
        self.assertNotIn("./kiwoom.rest.env:/app/kiwoom.rest.env", trading_block)
        self.assertNotIn("path: ./kiwoom.rest.env", morning_block)

    def test_private_scheduler_health_owns_authenticated_autotrade_probe(self) -> None:
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        morning_block = compose.split("  morning-pipeline:", 1)[1].split("  trading-scheduler:", 1)[0]
        scheduler_block = compose.split("  trading-scheduler:", 1)[1]

        self.assertIn("/app/tmp/linux_orchestrator.last.json", morning_block)
        self.assertIn('KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED: "0"', morning_block)
        self.assertIn('KIWOM_LINUX_PIPELINE_RUN_ON_START: "0"', morning_block)
        self.assertIn('KIWOM_LINUX_AUTOTRADE_RUN_ON_START: "0"', morning_block)
        self.assertIn('KIWOM_LINUX_PIPELINE_RECOVER_ON_START: "0"', morning_block)
        self.assertNotIn('KIWOM_PIPELINE_RUN_ON_START:', morning_block)
        self.assertIn("scripts/check_linux_pipeline_health.py", scheduler_block)
        self.assertIn("/app/tmp/linux_trading_orchestrator.last.json", scheduler_block)
        self.assertIn("--trading-api-base", scheduler_block)
        self.assertIn("http://trading-api:8200", scheduler_block)
        self.assertIn("--scheduler-pause-path", scheduler_block)
        self.assertIn("/app/tmp/linux_autotrade.paused", scheduler_block)
        self.assertIn("--durable-buy-brake-path", scheduler_block)
        self.assertIn("/app/tmp/live_new_buys.paused", scheduler_block)
        self.assertIn("timeout: 20s", scheduler_block)

    def test_rest_execution_factory_receives_read_only_market_data_delegate(self) -> None:
        market_data_client = object()
        execution_client = object()
        with mock.patch(
            "domains.market_data.provider_factory.create_market_data_client",
            return_value=market_data_client,
        ) as market_builder, mock.patch(
            "domains.execution.kiwoom_rest_execution_factory.build_kiwoom_rest_execution_client",
            return_value=execution_client,
        ) as execution_builder:
            result = api_server._build_kiwoom_rest_execution_client()

        self.assertIs(result, execution_client)
        market_builder.assert_called_once_with()
        execution_builder.assert_called_once_with(market_data_client=market_data_client)

    def test_explicit_rest_provider_uses_only_rest_factory(self) -> None:
        sentinel = object()
        with mock.patch.dict(
            os.environ,
            {"KIWOM_EXECUTION_PROVIDER": "kiwoom_rest_live_pilot"},
            clear=True,
        ):
            with (
                mock.patch.object(api_server, "_build_kiwoom_rest_execution_client", return_value=sentinel) as builder,
                mock.patch.object(api_server, "KiwoomClient", side_effect=AssertionError("OpenAPI must not start")),
                mock.patch.object(api_server, "KiwoomGatewayClient", side_effect=AssertionError("Gateway must not start")),
            ):
                result = api_server._build_session_client_for_web_shell(loop=None)

        self.assertIs(result, sentinel)
        builder.assert_called_once_with()

    def test_rest_provider_rejects_ambiguous_gateway_url(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "KIWOM_EXECUTION_PROVIDER": "kiwoom_rest_live_pilot",
                "KIWOM_SESSION_GATEWAY_URL": "http://127.0.0.1:18765",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "cannot be combined"):
                api_server._build_session_client_for_web_shell(loop=None)

    def test_explicit_gateway_requires_url_and_unknown_provider_fails(self) -> None:
        with mock.patch.dict(os.environ, {"KIWOM_EXECUTION_PROVIDER": "openapi_gateway"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "requires KIWOM_SESSION_GATEWAY_URL"):
                api_server._build_session_client_for_web_shell(loop=None)
        with mock.patch.dict(os.environ, {"KIWOM_EXECUTION_PROVIDER": "mystery"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Unsupported KIWOM_EXECUTION_PROVIDER"):
                api_server._build_session_client_for_web_shell(loop=None)

    def test_auto_mode_preserves_existing_gateway_selection(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"KIWOM_SESSION_GATEWAY_URL": "http://127.0.0.1:18765"},
            clear=True,
        ):
            client = api_server._build_session_client_for_web_shell(loop=None)

        self.assertTrue(client.external_session_gateway)


if __name__ == "__main__":
    unittest.main()
