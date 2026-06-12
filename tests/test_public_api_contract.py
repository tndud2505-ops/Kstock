from __future__ import annotations

import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"


class PublicApiContractTest(unittest.TestCase):
    def test_public_api_module_exists(self) -> None:
        self.assertTrue(PUBLIC_API_PATH.is_file(), f"missing public API module: {PUBLIC_API_PATH}")

    def test_public_api_routes_are_read_only_whitelist(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        app = module.app
        routes = {getattr(route, "path", "") for route in app.routes}
        expected = {
            "/health",
            "/api/meta/snapshot",
            "/api/meta/filters",
            "/api/scan/snapshot",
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
        for route in expected:
            self.assertIn(route, routes, f"missing expected public route {route}")

        forbidden_prefixes = (
            "/api/account",
            "/api/autotrade",
            "/api/gateway",
            "/api/strategy",
            "/api/watchlist",
            "/api/research-lab",
        )
        forbidden_exact = {
            "/",
            "/index.html",
            "/manifest.webmanifest",
            "/sw.js",
            "/{frontend_path:path}",
            "/api/dashboard",
            "/api/longterm/groups",
            "/api/longterm/issues",
            "/api/longterm/reviews",
            "/api/longterm/universe-audit",
        }
        for route in routes:
            self.assertFalse(route in forbidden_exact, f"forbidden public route leaked: {route}")
            self.assertFalse(route.startswith(forbidden_prefixes), f"forbidden public route leaked: {route}")

    def test_public_longterm_summary_is_sanitized(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_longterm_summary", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        fake_board = {
            "strategy_scope": "longterm_research_only",
            "freshness_status": "fresh",
            "snapshot_scanned_at": "2026-06-11T09:00:00+09:00",
            "research_updated_at": "2026-06-11T09:05:00+09:00",
            "refresh_policy": {"manual_refresh_enabled": True},
            "score_policy": {"primary_strategy": "industry_cycle_turnaround"},
            "candidates": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "rank": 1,
                    "longterm_score": 81.2,
                    "review_bucket": "core_review",
                    "score_state": "score_input_ready",
                    "watch_reason": "watch",
                    "research_note": "note",
                    "industry": "technology_hardware",
                    "sub_industry": "semiconductor",
                    "linked_themes": ["memory", "ai"],
                    "close": 100000,
                    "classification": {"sector": "semiconductor"},
                }
            ],
            "themes": [
                {
                    "theme_id": "memory",
                    "theme_name": "Memory",
                    "candidate_count": 1,
                    "status": "score_input_ready",
                    "reason": "official",
                    "watch_only": False,
                    "last_updated_at": "2026-06-11T09:00:00+09:00",
                    "operator_note": "internal only",
                }
            ],
        }

        module._delegate = lambda handler_name, *args, **kwargs: {"ok": True, "data": fake_board}
        response = module.longterm_summary()

        self.assertTrue(response["ok"])
        data = response["data"]
        self.assertEqual(
            set(data.keys()),
            {"snapshot_scanned_at", "updated_at", "freshness_status", "strategy_scope", "research_only", "autotrade_eligible", "candidates", "themes"},
        )
        self.assertEqual(
            set(data["candidates"][0].keys()),
            {"code", "name", "rank", "longterm_score", "review_bucket", "score_state", "watch_reason", "research_note", "industry", "sub_industry", "linked_themes"},
        )
        self.assertEqual(
            set(data["themes"][0].keys()),
            {"theme_id", "theme_name", "candidate_count", "status", "reason", "watch_only", "last_updated_at"},
        )
        self.assertFalse(data["autotrade_eligible"])
        self.assertNotIn("refresh_policy", data)
        self.assertNotIn("score_policy", data)

    def test_public_longterm_theme_map_is_built_from_summary_projection(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_longterm_theme_map", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        fake_board = {
            "strategy_scope": "longterm_research_only",
            "snapshot_scanned_at": "2026-06-11T09:00:00+09:00",
            "research_updated_at": "2026-06-11T09:05:00+09:00",
            "candidates": [
                {"code": "005930", "name": "Samsung Electronics", "linked_themes": ["memory", "ai"]},
                {"code": "000660", "name": "SK Hynix", "linked_themes": ["memory"]},
            ],
            "themes": [
                {"theme_id": "memory", "theme_name": "Memory", "candidate_count": 2, "status": "score_input_ready", "watch_only": False},
                {"theme_id": "ai", "theme_name": "AI", "candidate_count": 1, "status": "watch_only", "watch_only": True},
            ],
        }

        module._delegate = lambda handler_name, *args, **kwargs: {"ok": True, "data": fake_board}
        response = module.longterm_theme_map()

        self.assertTrue(response["ok"])
        data = response["data"]
        self.assertIn("themes", data)
        memory_theme = next(theme for theme in data["themes"] if theme["theme_id"] == "memory")
        self.assertEqual(memory_theme["linked_candidate_count"], 2)
        self.assertEqual(len(memory_theme["sample_candidates"]), 2)
        self.assertEqual(memory_theme["sample_candidates"][0]["code"], "005930")

    def test_public_longterm_summary_falls_back_to_empty_board_when_operator_handler_is_missing(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_longterm_fallback", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        def _missing_handler(*_args, **_kwargs):
            raise AttributeError("longterm_summary")

        module._delegate = _missing_handler
        module._cached_longterm_board = lambda: None
        response = module.longterm_summary()

        self.assertTrue(response["ok"])
        data = response["data"]
        self.assertEqual(data["strategy_scope"], "longterm_research_only")
        self.assertTrue(data["research_only"])
        self.assertFalse(data["autotrade_eligible"])
        self.assertEqual(data["candidates"], [])
        self.assertEqual(data["themes"], [])

    def test_public_longterm_summary_uses_cached_research_board_when_operator_handler_is_missing(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_longterm_cached_fallback", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        fake_board = {
            "strategy_scope": "longterm_research_only",
            "snapshot_scanned_at": "2026-06-12T00:00:00+09:00",
            "research_updated_at": "2026-06-12T00:01:00+09:00",
            "freshness_status": "cached_snapshot",
            "candidates": [
                {
                    "code": "039010",
                    "name": "Sample Telecom",
                    "rank": 1,
                    "longterm_score": 75.08,
                    "review_bucket": "core_review",
                    "score_state": "watch_only",
                    "industry": "communication_services",
                    "sub_industry": "",
                    "linked_themes": ["5g"],
                }
            ],
            "themes": [
                {
                    "theme_id": "5g",
                    "theme_name": "5G",
                    "candidate_count": 1,
                    "status": "watch_only",
                    "reason": "cached theme",
                    "watch_only": True,
                    "last_updated_at": "2026-06-12T00:01:00+09:00",
                }
            ],
        }

        def _missing_handler(*_args, **_kwargs):
            raise AttributeError("longterm_summary")

        module._delegate = _missing_handler
        module._cached_longterm_board = lambda: fake_board
        response = module.longterm_summary()

        self.assertTrue(response["ok"])
        data = response["data"]
        self.assertEqual(data["freshness_status"], "cached_snapshot")
        self.assertEqual(len(data["candidates"]), 1)
        self.assertEqual(data["candidates"][0]["code"], "039010")
        self.assertEqual(len(data["themes"]), 1)
        self.assertEqual(data["themes"][0]["theme_id"], "5g")


if __name__ == "__main__":
    unittest.main()
