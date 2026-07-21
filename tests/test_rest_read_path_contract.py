from __future__ import annotations

from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


class RestReadPathContractTests(unittest.TestCase):
    def test_legacy_factory_wraps_gateway_and_inprocess_clients(self) -> None:
        from domains.market_data.provider_factory import ReadOnlyMarketDataAdapter, create_market_data_client

        class FakeGateway:
            def __init__(self, *, base_url: str) -> None:
                self.base_url = base_url

        class FakeInprocess:
            pass

        gateway_module = ModuleType("domains.execution.kiwoom_gateway_client")
        gateway_module.KiwoomGatewayClient = FakeGateway
        inprocess_module = ModuleType("kiwoom_client")
        inprocess_module.KiwoomClient = FakeInprocess
        with mock.patch.dict(
            sys.modules,
            {
                "domains.execution.kiwoom_gateway_client": gateway_module,
                "kiwoom_client": inprocess_module,
            },
        ):
            gateway = create_market_data_client(
                "openapi_gateway",
                environ={"KIWOOM_SESSION_GATEWAY_URL": "http://127.0.0.1:19999"},
            )
            inprocess = create_market_data_client("openapi_inprocess", environ={})

        self.assertIsInstance(gateway, ReadOnlyMarketDataAdapter)
        self.assertIsInstance(inprocess, ReadOnlyMarketDataAdapter)
        self.assertEqual(gateway._client.base_url, "http://127.0.0.1:19999")
        self.assertFalse(hasattr(gateway, "submit_stock_order"))
        self.assertFalse(hasattr(inprocess, "submit_stock_order"))

    def test_legacy_provider_adapter_does_not_expose_broker_order_methods(self) -> None:
        from domains.market_data.provider_factory import ReadOnlyMarketDataAdapter

        class FullBrokerClient:
            def ensure_login(self) -> None:
                return None

            def backend_status(self) -> dict[str, object]:
                return {
                    "connected": True,
                    "backend": "full_broker",
                    "server_mode": "real",
                    "live_orders_enabled": True,
                    "capabilities": {
                        "quotes": True,
                        "daily_bars": True,
                        "order_submit": True,
                        "order_cancel": True,
                    },
                }

            def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> list[dict[str, str]]:
                return [{"code": code, "date": str(end_yyyymmdd or "")}]

            def get_current_price(self, code: str) -> float:
                return 1.0

            def get_foreign_avg_prices(self, code: str, **_: object) -> dict[str, float]:
                return {"5": 1.0}

            def get_foreign_avg_price_source(self, code: str, **_: object) -> list[dict[str, str]]:
                return [{"code": code}]

            def submit_stock_order(self, *_: object, **__: object) -> str:
                return "unsafe"

        adapter = ReadOnlyMarketDataAdapter(FullBrokerClient(), source="test_read_only")
        status = adapter.backend_status()

        self.assertFalse(hasattr(adapter, "submit_stock_order"))
        self.assertFalse(hasattr(adapter, "get_account_numbers"))
        self.assertFalse(status["live_orders_enabled"])
        self.assertTrue(status["upstream_live_orders_enabled"])
        self.assertFalse(status["capabilities"]["order_submit"])
        self.assertFalse(status["capabilities"]["order_cancel"])

    def test_single_daily_refresh_defaults_to_rest_provider(self) -> None:
        content = (ROOT / "scripts" / "refresh_daily_cache.py").read_text(encoding="utf-8")

        self.assertIn("create_market_data_client", content)
        self.assertIn('default=os.environ.get("KIWOOM_MARKET_DATA_PROVIDER", "rest")', content)
        self.assertIn("force_refresh=True", content)
        self.assertNotIn("from kiwoom_client import KiwoomClient", content)

    def test_collector_classifies_rest_rate_limits_as_provider_overload(self) -> None:
        from domains.scan.market_data_collector_infra import MarketDataCollector

        collector = MarketDataCollector(object())

        self.assertEqual(
            collector._failure_kind("Kiwoom REST HTTP request failed (status=429, api_id=ka10081)"),
            "provider_overload",
        )
        self.assertEqual(collector._failure_kind("Kiwoom REST error (1700): 조회제한"), "provider_overload")

    def test_scan_service_aborts_after_three_consecutive_rest_rate_limits(self) -> None:
        from domains.scan.scan_service_application import ScanService

        service = ScanService(
            object(),
            abort_on_provider_overload=True,
            overload_failure_threshold=3,
        )
        collected = SimpleNamespace(
            code="005930",
            name="삼성전자",
            error="Kiwoom REST HTTP request failed (status=429, api_id=ka10081)",
        )
        result = SimpleNamespace(code="005930", name="삼성전자", error=collected.error)

        self.assertFalse(service._track_provider_overload(collected, result))
        self.assertFalse(service._track_provider_overload(collected, result))
        self.assertTrue(service._track_provider_overload(collected, result))
        self.assertEqual(service._provider_overload_failures, 3)
        self.assertIn("repeated provider overload", service.abort_reason or "")


if __name__ == "__main__":
    unittest.main()
