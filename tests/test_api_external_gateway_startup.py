import os
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_external_gateway_startup", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
api_server = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(api_server)


class RaisingKiwoomClient:
    def __init__(self) -> None:
        raise AssertionError("KiwoomClient must not be constructed in external gateway mode")


class ApiExternalGatewayStartupTests(unittest.TestCase):
    def test_external_gateway_startup_does_not_construct_kiwoom_client(self) -> None:
        with mock.patch.dict(os.environ, {"KIWOM_SESSION_GATEWAY_URL": "http://127.0.0.1:18765"}):
            with mock.patch.object(api_server, "KiwoomClient", RaisingKiwoomClient):
                service = api_server.build_web_shell_service_for_test()

        payload = service.get_gateway_status()

        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertFalse(payload["connected"])
        self.assertFalse(payload["capabilities"]["order_submit"])

    def test_external_gateway_fallback_service_construction_does_not_construct_kiwoom_client(self) -> None:
        old_service = api_server._web_shell_service
        old_error = api_server._web_shell_service_error
        old_proxy = api_server._main_thread_kiwoom_proxy
        try:
            api_server._web_shell_service = None
            api_server._web_shell_service_error = None
            api_server._main_thread_kiwoom_proxy = None
            with mock.patch.dict(os.environ, {"KIWOM_SESSION_GATEWAY_URL": "http://127.0.0.1:18765"}):
                with mock.patch.object(api_server, "KiwoomClient", RaisingKiwoomClient):
                    service = api_server._get_web_shell_service()
        finally:
            api_server._web_shell_service = old_service
            api_server._web_shell_service_error = old_error
            api_server._main_thread_kiwoom_proxy = old_proxy

        self.assertEqual(service.get_gateway_status()["source"], "external_session_gateway")


if __name__ == "__main__":
    unittest.main()
