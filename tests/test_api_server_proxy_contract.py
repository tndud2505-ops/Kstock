import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_proxy_contract", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
_API_SERVER_MODULE = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(_API_SERVER_MODULE)
_MainThreadKiwoomProxy = _API_SERVER_MODULE._MainThreadKiwoomProxy


class _DummyClient:
    def __init__(self) -> None:
        self._daily_cache_dir = ROOT / "cache" / "daily"
        self._value = 7

    def ping(self) -> str:
        return "pong"


class MainThreadKiwoomProxyContractTests(unittest.TestCase):
    def test_non_callable_attributes_are_exposed_without_wrapping(self) -> None:
        client = _DummyClient()
        proxy = _MainThreadKiwoomProxy(client=client, loop=None)

        self.assertEqual(proxy._daily_cache_dir, client._daily_cache_dir)
        self.assertEqual(proxy._value, 7)

    def test_callable_attributes_still_proxy_to_client(self) -> None:
        client = _DummyClient()
        proxy = _MainThreadKiwoomProxy(client=client, loop=None)

        self.assertEqual(proxy.ping(), "pong")


if __name__ == "__main__":
    unittest.main()
