from __future__ import annotations

import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"


def _load_module(module_name: str, path: Path):
    spec = spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"failed to load module spec for {path}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OperatorApiBoundaryContractTest(unittest.TestCase):
    def test_operator_api_keeps_operator_only_routes(self) -> None:
        module = _load_module("kiwom_operator_api_contract", API_SERVER_PATH)
        routes = {getattr(route, "path", "") for route in module.app.routes}

        expected_operator_routes = {
            "/",
            "/index.html",
            "/manifest.webmanifest",
            "/sw.js",
            "/{frontend_path:path}",
            "/api/dashboard",
            "/api/account/auth-status",
            "/api/watchlist/{user_id}",
            "/api/watchlist/{user_id}/signals",
            "/api/longterm/groups",
            "/api/longterm/issues",
            "/api/longterm/reviews",
            "/api/longterm/universe-audit",
            "/api/gateway/status",
            "/api/account/overview",
            "/api/autotrade/status",
            "/api/strategy/config",
        }
        for route in expected_operator_routes:
            self.assertIn(route, routes, f"operator API must retain route {route}")

    def test_operator_api_removes_ai_lab_route(self) -> None:
        module = _load_module("kiwom_operator_api_contract_no_ai_lab", API_SERVER_PATH)
        routes = {getattr(route, "path", "") for route in module.app.routes}

        self.assertNotIn("/api/research-lab/summary", routes)

    def test_operator_api_still_supersets_public_read_only_routes(self) -> None:
        operator_module = _load_module("kiwom_operator_api_contract_public_subset", API_SERVER_PATH)
        public_module = _load_module("kiwom_public_api_contract_public_subset", PUBLIC_API_PATH)

        operator_routes = {getattr(route, "path", "") for route in operator_module.app.routes}
        public_routes = {getattr(route, "path", "") for route in public_module.app.routes}

        public_whitelist = {
            "/health",
            "/api/meta/snapshot",
            "/api/meta/filters",
            "/api/simulation/shortterm/summary",
            "/api/signals/bullish",
            "/api/signals/bearish",
            "/api/signals/breakdown",
            "/api/signals/search",
            "/api/scan/results",
            "/api/stocks/{code}",
            "/api/stocks/{code}/chart",
            "/api/longterm/summary",
            "/api/longterm/taxonomy",
            "/api/longterm/themes",
            "/api/longterm/theme-map",
            "/api/longterm/evidence",
        }
        self.assertTrue(public_whitelist.issubset(public_routes), "public API whitelist drifted")
        self.assertTrue(public_whitelist.issubset(operator_routes), "operator API must still serve the public-safe subset")

    def test_operator_simulation_route_forwards_public_query_params(self) -> None:
        module = _load_module("kiwom_operator_api_contract_simulation_params", API_SERVER_PATH)
        captured: dict[str, object] = {}

        class FakePublicApiModule:
            @staticmethod
            def _public_shortterm_simulation_payload(**kwargs):
                captured.update(kwargs)
                return {"filters": dict(kwargs)}

        module._load_public_api_module = lambda: FakePublicApiModule()

        response = module.shortterm_simulation_summary(
            window="6m",
            industry="semiconductor",
            top_n=7,
            min_total_score=55.0,
            start_date="20250103",
            end_date="20250630",
            score_preset="custom",
            rs_weight=70,
            chart_weight=20,
            quality_weight=10,
            quality_atr_weight=40,
            quality_gap20_weight=20,
            quality_gap60_weight=20,
            quality_vol_ratio_weight=20,
            anomaly_max_penalty=None,
        )

        self.assertTrue(response["ok"])
        self.assertEqual(
            captured,
            {
                "window": "6m",
                "industry": "semiconductor",
                "top_n": 7,
                "min_total_score": 55.0,
                "start_date": "20250103",
                "end_date": "20250630",
                "score_preset": "custom",
                "score_weights": {"rs": 70, "chart": 20, "quality": 10},
                "quality_weights": {"atr": 40, "gap20": 20, "gap60": 20, "vol_ratio": 20},
                "anomaly_risk_weights": {},
            },
        )
        self.assertEqual(response["data"]["filters"]["top_n"], 7)

    def test_public_api_source_does_not_delegate_to_operator_only_handlers(self) -> None:
        content = PUBLIC_API_PATH.read_text(encoding="utf-8")
        forbidden_handler_tokens = (
            '_delegate("dashboard"',
            '_delegate("account_auth_status"',
            '_delegate("fetchWatchlist"',
            '_delegate("research_lab_summary"',
            '_delegate("longterm_shared_groups"',
            '_delegate("longterm_reviews"',
            '_delegate("longterm_issue_queue"',
            '_delegate("longterm_universe_audit"',
            '_delegate("gateway_status"',
            '_delegate("account_overview"',
            '_delegate("fetchAutoTradeStatus"',
            '_delegate("strategy_health"',
            '_delegate("fetchLongTermSharedGroups"',
        )
        for token in forbidden_handler_tokens:
            self.assertNotIn(token, content, f"public API must not delegate operator-only handler token {token}")


if __name__ == "__main__":
    unittest.main()
