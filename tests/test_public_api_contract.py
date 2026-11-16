from __future__ import annotations

import json
import sys
import tempfile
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
            "/api/simulation",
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
            "/api/simulation/shortterm/replay-base",
        }
        for route in routes:
            self.assertFalse(route in forbidden_exact, f"forbidden public route leaked: {route}")
            self.assertFalse(route.startswith(forbidden_prefixes), f"forbidden public route leaked: {route}")

    def test_public_common_equity_filter_excludes_exchange_traded_products(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_simulation_filter", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        rows = [
            {"code": "005930", "name": "Samsung Electronics", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "152870", "name": "POWER 200", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "069660", "name": "KIWOOM 200", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "159800", "name": "마이티 코스피100", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "005935", "name": "Samsung Electronics우", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "045300", "name": "성우테크론", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "046940", "name": "우원개발", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "047310", "name": "파워로직스", "signal_state": "BULLISH_CANDIDATE"},
            {"code": "000660", "name": "SK hynix", "signal_state": "BEARISH_WATCH"},
        ]
        filtered_rows = [row for row in rows if module._is_public_simulation_common_equity(row)]

        self.assertEqual(["005930", "045300", "046940", "047310", "000660"], [row["code"] for row in filtered_rows])

    def test_public_scan_snapshot_meta_uses_the_effective_common_row_count(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_scan_meta", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        rows = [{"code": f"{index:06d}"} for index in range(937)]
        meta = module._effective_public_scan_snapshot_meta(
            rows,
            {
                "total_scanned": 937,
                "universe_total": 949,
            },
        )

        self.assertEqual(meta["total_scanned"], 937)
        self.assertEqual(meta["universe_total"], 937)

    def test_public_signal_row_keeps_explicit_rs_leader_contract(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_rs_leader", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        row = module._public_signal_row(
            {
                "code": "042700",
                "name": "Hanmi Semiconductor",
                "leader_code": "000660",
                "leader_name": "SK hynix",
                "leader_rs_value": 30.75,
                "box_status": "not_formed",
                "short_trade_qty": 123456,
                "short_trade_qty_5d": 543210,
                "short_trade_qty_20d": 987654,
                "short_trade_value_krw": 1234567890,
                "short_trade_value_ratio": 18.4,
                "short_trade_value_40d_avg_krw": 800000000,
                "short_trade_value_40d_multiple": 1.54,
                "short_avg_price_krw": 142300,
                "loan_balance": 7654321,
                "atr": 4.9788,
                "atr_definition": "wilder_true_range_14_v1",
                "lead_lag_score": 80.0,
                "lead_lag_correlation": 0.423456,
                "chart_type_score": 85.0,
                "trend_structure_score": 91.25,
                "score_model_version": "candidate-four-factor-v1",
                "account_id": "must-not-leak",
                "chart_factor_evidence": {"status": "ok", "asOf": "20261006", "chartScore": 50,
                                          "broker_debug": {"credential": "must-not-leak"}},
            }
        )

        self.assertEqual(row["leader_code"], "000660")
        self.assertEqual(row["leader_name"], "SK hynix")
        self.assertEqual(row["leader_rs_value"], 30.75)
        self.assertEqual(row["box_status"], "not_formed")
        self.assertEqual(row["short_trade_qty"], 123456)
        self.assertEqual(row["short_trade_qty_5d"], 543210)
        self.assertEqual(row["short_trade_qty_20d"], 987654)
        self.assertEqual(row["short_trade_value_krw"], 1234567890)
        self.assertEqual(row["short_trade_value_ratio"], 18.4)
        self.assertEqual(row["short_trade_value_40d_avg_krw"], 800000000)
        self.assertEqual(row["short_trade_value_40d_multiple"], 1.54)
        self.assertEqual(row["short_avg_price_krw"], 142300)
        self.assertEqual(row["loan_balance"], 7654321)
        self.assertEqual(row["atr"], 4.9788)
        self.assertEqual(row["atr_definition"], "wilder_true_range_14_v1")
        self.assertEqual(row["lead_lag_score"], 80.0)
        self.assertEqual(row["lead_lag_correlation"], 0.4235)
        self.assertEqual(row["chart_type_score"], 85.0)
        self.assertEqual(row["trend_structure_score"], 91.25)
        self.assertEqual(row["score_model_version"], "candidate-four-factor-v1")
        self.assertNotIn("account_id", row)
        self.assertEqual(row["chart_factor_evidence"], {"status": "ok", "asOf": "20261006", "chartScore": 50})

        legacy = {key: value for key, value in row.items() if key != "lead_lag_correlation"}
        self.assertIsNone(module._public_signal_row(legacy).get("lead_lag_correlation"))
        malformed = {**row, "lead_lag_correlation": {"credential": "must-not-leak"}}
        self.assertIsNone(module._public_signal_row(malformed)["lead_lag_correlation"])
        self.assertIsNone(module._public_signal_row({**row, "lead_lag_correlation": float("nan")})["lead_lag_correlation"])
        module._delegate = lambda *_args, **_kwargs: {"ok": True, "data": malformed}
        self.assertIsNone(module.get_stock(row["code"])["data"].get("lead_lag_correlation"))

    def test_public_direct_signal_routes_keep_daily_rows_and_quarantine_non_daily_rows(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_daily_signal_payload", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        daily_version = "industry-lead-lag-daily-role-max-v1"
        raw_rows = [
            {
                "code": "000001",
                "name": "Daily",
                "rs_scoring_version": daily_version,
                "rs_gap": None,
                "similarity": None,
                "rs_value": None,
                "leader_rs_value": None,
                "account_id": "must-not-leak",
            },
            {
                "code": "000002",
                "name": "Legacy",
                "rs_scoring_version": "legacy",
                "rs_gap": 1.2,
                "similarity": 0.5,
                "rs_value": 4.0,
                "leader_rs_value": 5.0,
            },
            {"code": "000003", "name": "Missing model"},
            {
                "code": "000004",
                "name": "Non-null daily raw fields",
                "rs_scoring_version": daily_version,
                "rs_gap": 0.1,
                "similarity": None,
                "rs_value": None,
                "leader_rs_value": None,
            },
        ]

        def fake_delegate(*_args, **_kwargs):
            return {"ok": True, "data": [dict(row) for row in raw_rows], "total": len(raw_rows)}

        module._delegate = fake_delegate
        routes = (
            module.get_bullish_signals,
            module.get_bearish_signals,
            module.get_breakdown_signals,
            module.search_signals,
            module.get_scan_results,
        )
        for route in routes:
            with self.subTest(route=getattr(route, "__name__", "route")):
                payload = route()
                self.assertTrue(payload["ok"])
                self.assertEqual(payload["total"], 1)
                self.assertEqual([row["code"] for row in payload["data"]], ["000001"])
                self.assertNotIn("account_id", payload["data"][0])
                self.assertEqual(
                    payload["score_quarantine"],
                    {
                        "reason": "incompatible_daily_score",
                        "codes": ["000002", "000003", "000004"],
                    },
                )

    def test_public_direct_signal_routes_reject_all_non_daily_rows(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_daily_signal_reject", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        def fake_delegate(*_args, **_kwargs):
            return {
                "ok": True,
                "data": [
                    {"code": "000002", "name": "Legacy", "rs_scoring_version": "legacy"},
                    {"code": "000003", "name": "Missing model"},
                ],
                "total": 2,
            }

        module._delegate = fake_delegate
        routes = (
            module.get_bullish_signals,
            module.get_bearish_signals,
            module.get_breakdown_signals,
            module.search_signals,
            module.get_scan_results,
        )
        for route in routes:
            with self.subTest(route=getattr(route, "__name__", "route")):
                with self.assertRaises(module.ApiError) as context:
                    route()
                self.assertEqual(context.exception.status_code, 503)
                self.assertEqual(context.exception.error, "daily_lead_lag_data_not_ready")

    def test_public_direct_signal_routes_keep_empty_valid_query_empty(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_daily_signal_empty", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        module._delegate = lambda *_args, **_kwargs: {"ok": True, "data": [], "total": 0}

        routes = (
            module.get_bullish_signals,
            module.get_bearish_signals,
            module.get_breakdown_signals,
            module.search_signals,
            module.get_scan_results,
        )
        for route in routes:
            with self.subTest(route=getattr(route, "__name__", "route")):
                self.assertEqual(route(), {"ok": True, "data": [], "total": 0})

    def test_public_scan_snapshot_quarantines_non_daily_rows(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_scan_daily_quarantine", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, daily: bool) -> None:
                self.code = code
                self.name = f"Name-{code}"
                self.ma120 = 1.0
                self.daily = daily

        class FakeSnapshot:
            def __init__(self, items) -> None:
                self.items = items
                self.scanned_at = "2026-08-26T14:08:00+09:00"

        snapshot = FakeSnapshot([FakeItem("000001", True), FakeItem("000002", False)])
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"
        module._active_universe_codes = lambda: {"000001", "000002"}
        module._operator_chart_cache_codes = lambda _operator_api: set()
        module._public_stock_static_codes = lambda: set()
        module.verify_public_scan_snapshot_release = lambda **_kwargs: (_ for _ in ()).throw(OSError("no release"))

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(_path):
                return snapshot

            @staticmethod
            def _row_to_dict(item):
                row = {
                    "code": item.code,
                    "name": item.name,
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "ma120": item.ma120,
                    "scanned_at": snapshot.scanned_at,
                }
                if item.daily:
                    row.update(
                        {
                            "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
                            "rs_gap": None,
                            "similarity": None,
                            "rs_value": None,
                            "leader_rs_value": None,
                        }
                    )
                else:
                    row.update({"rs_scoring_version": "legacy", "rs_gap": 1.0})
                return row

        def fake_delegate(handler_name, *args, **kwargs):
            if handler_name == "meta_filters":
                return {"ok": True, "data": {"group_keys": []}}
            if handler_name == "meta_snapshot":
                return {"ok": True, "data": {"total_scanned": 2, "scanned_at": snapshot.scanned_at}}
            return {"ok": True, "data": {}}

        module._load_operator_api = lambda: FakeOperatorApi()
        module._delegate = fake_delegate
        module._operator_longterm_board = lambda: {}

        response = module.scan_snapshot()

        self.assertTrue(response["ok"])
        self.assertEqual([row["code"] for row in response["data"]["rows"]], ["000001"])
        self.assertEqual(
            response["data"]["score_quarantine"],
            {"reason": "incompatible_daily_score", "codes": ["000002"]},
        )

    def test_public_scan_snapshot_meta_uses_one_sealed_row_timestamp(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_scan_meta_time", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        scanned_at = "2026-08-19T10:04:58+09:00"

        meta = module._effective_public_scan_snapshot_meta(
            [
                {"code": "000001", "scanned_at": scanned_at},
                {"code": "000002", "scanned_at": scanned_at},
            ],
            {"total_scanned": 2, "scanned_at": "2026-08-19T13:06:24+09:00"},
        )

        self.assertEqual(meta["scanned_at"], scanned_at)

    def test_public_shortterm_simulation_endpoint_is_removed(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_simulation_query_params", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        self.assertFalse(hasattr(module, "shortterm_simulation_summary"))
        self.assertNotIn(
            "/api/simulation/shortterm/summary",
            {getattr(route, "path", "") for route in module.app.routes},
        )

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
                    "group_key": "semiconductor",
                    "sector": "semiconductor",
                    "industry": "technology_hardware",
                    "sub_industry": "semiconductor",
                "linked_themes": ["memory", "ai"],
                "return_5d_pct": 3.4,
                "return_1m_pct": 7.8,
                "return_3m_pct": 12.4,
                "return_6m_pct": 18.5,
                "return_12m_pct": 9.1,
                    "data_quality": "daily_cache",
                    "risk_flags": ["high_atr"],
                    "score_entry_blockers": [],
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
            {
                "code",
                "name",
                "group_key",
                "rank",
                "longterm_score",
                "review_bucket",
                "score_state",
                "watch_reason",
                "research_note",
                "recommendation_group",
                "industry",
                "sub_industry",
                "linked_themes",
                "return_5d_pct",
                "return_1m_pct",
                "return_3m_pct",
                "return_6m_pct",
                "return_12m_pct",
                "industry_turnaround_score",
                "stock_recovery_score",
                "liquidity_risk_score",
                "short_sale_risk_score",
                "loan_risk_score",
                "anomaly_risk_penalty",
                "anomaly_risk_flags",
                "short_trade_ratio",
                "short_trade_ratio_5d",
                "short_trade_ratio_20d",
                "short_trade_qty",
                "short_trade_qty_5d",
                "short_trade_qty_20d",
                "short_trade_value_krw",
                "short_trade_value_ratio",
                "short_trade_value_40d_avg_krw",
                "short_trade_value_40d_multiple",
                "short_avg_price_krw",
                "net_short_balance_ratio",
                "net_short_balance_change_5d_pct",
                "net_short_as_of_date",
                "loan_balance",
                "loan_change_5d_pct",
                "anomaly_as_of_date",
                "anomaly_risk_scoring_version",
                "anomaly_risk_score",
                "anomaly_risk_coverage_ratio",
                "anomaly_risk_confidence",
                "short_component_status",
                "net_short_component_status",
                "loan_component_status",
                "atr",
                "vol_ratio",
                "avg_volume_20",
                "avg_trading_value_20",
                "above_ma120",
                "volatility_60d_pct",
                "max_drawdown_6m_pct",
                "data_quality",
                "risk_flags",
                "score_entry_blockers",
                "industry_excess_return_5d_pct",
                "industry_excess_return_1m_pct",
                "industry_excess_return_3m_pct",
                "industry_excess_return_6m_pct",
                "industry_excess_return_12m_pct",
                "industry_relative_rank",
                "industry_relative_percentile",
                "industry_persistence_3m_score",
                "industry_persistence_3m_label",
            },
        )
        self.assertEqual(data["candidates"][0]["group_key"], "semiconductor")
        self.assertEqual(data["candidates"][0]["recommendation_group"], "semiconductor")
        self.assertEqual(data["candidates"][0]["industry"], "semiconductor")
        self.assertEqual(data["candidates"][0]["return_3m_pct"], 12.4)
        self.assertIsNone(data["candidates"][0]["industry_turnaround_score"])
        self.assertIsNone(data["candidates"][0]["stock_recovery_score"])
        self.assertIsNone(data["candidates"][0]["liquidity_risk_score"])
        self.assertEqual(data["candidates"][0]["data_quality"], "daily_cache")
        self.assertEqual(
            set(data["themes"][0].keys()),
            {"theme_id", "theme_name", "candidate_count", "status", "reason", "watch_only", "last_updated_at"},
        )
        self.assertFalse(data["autotrade_eligible"])
        self.assertNotIn("refresh_policy", data)
        self.assertNotIn("score_policy", data)

    def test_public_longterm_projection_derives_industry_relative_metrics(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_longterm_relative_metrics", PUBLIC_API_PATH)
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
            "candidates": [
                {
                    "code": "A001",
                    "name": "Alpha",
                    "rank": 1,
                    "longterm_score": 73.0,
                    "review_bucket": "core_review",
                    "score_state": "watch_only",
                    "group_key": "telecom",
                    "sector": "telecom",
                    "industry": "communication_services",
                    "return_5d_pct": 9.0,
                    "return_1m_pct": 15.0,
                    "return_3m_pct": 30.0,
                    "return_6m_pct": 18.0,
                    "return_12m_pct": 12.0,
                },
                {
                    "code": "A002",
                    "name": "Beta",
                    "rank": 2,
                    "longterm_score": 68.0,
                    "review_bucket": "watch_review",
                    "score_state": "watch_only",
                    "group_key": "telecom",
                    "sector": "telecom",
                    "industry": "communication_services",
                    "return_5d_pct": 3.0,
                    "return_1m_pct": 6.0,
                    "return_3m_pct": 10.0,
                    "return_6m_pct": 9.0,
                    "return_12m_pct": 12.0,
                },
                {
                    "code": "A003",
                    "name": "Gamma",
                    "rank": 3,
                    "longterm_score": 55.0,
                    "review_bucket": "watch_review",
                    "score_state": "watch_only",
                    "group_key": "telecom",
                    "sector": "telecom",
                    "industry": "communication_services",
                    "return_5d_pct": -3.0,
                    "return_1m_pct": 0.0,
                    "return_3m_pct": -5.0,
                    "return_6m_pct": -3.0,
                    "return_12m_pct": 6.0,
                },
                {
                    "code": "B001",
                    "name": "Delta",
                    "rank": 4,
                    "longterm_score": 64.0,
                    "review_bucket": "watch_review",
                    "score_state": "watch_only",
                    "group_key": "financials",
                    "sector": "financials",
                    "industry": "financials",
                    "return_5d_pct": 1.0,
                    "return_1m_pct": 3.0,
                    "return_3m_pct": 5.0,
                    "return_6m_pct": 9.0,
                    "return_12m_pct": 12.0,
                },
            ],
            "themes": [],
        }

        summary = module._public_longterm_summary_payload(fake_board)
        taxonomy = module._public_longterm_taxonomy_payload(fake_board)

        alpha = next(item for item in summary["candidates"] if item["code"] == "A001")
        beta = next(item for item in summary["candidates"] if item["code"] == "A002")
        gamma = next(item for item in summary["candidates"] if item["code"] == "A003")
        comms = next(item for item in taxonomy["industries"] if item["group_key"] == "telecom")

        self.assertAlmostEqual(alpha["industry_excess_return_5d_pct"], 6.0, places=2)
        self.assertAlmostEqual(beta["industry_excess_return_5d_pct"], 0.0, places=2)
        self.assertAlmostEqual(gamma["industry_excess_return_5d_pct"], -6.0, places=2)
        self.assertEqual(alpha["group_key"], "telecom")
        self.assertAlmostEqual(alpha["industry_excess_return_1m_pct"], 8.0, places=2)
        self.assertAlmostEqual(beta["industry_excess_return_1m_pct"], -1.0, places=2)
        self.assertAlmostEqual(gamma["industry_excess_return_1m_pct"], -7.0, places=2)
        self.assertAlmostEqual(alpha["industry_excess_return_3m_pct"], 18.33, places=2)
        self.assertAlmostEqual(beta["industry_excess_return_3m_pct"], -1.67, places=2)
        self.assertAlmostEqual(gamma["industry_excess_return_3m_pct"], -16.67, places=2)
        self.assertEqual(alpha["industry_relative_rank"], 1)
        self.assertEqual(beta["industry_relative_rank"], 2)
        self.assertEqual(gamma["industry_relative_rank"], 3)
        self.assertAlmostEqual(alpha["industry_relative_percentile"], 33.3, places=1)
        self.assertEqual(alpha["industry_persistence_3m_score"], 3)
        self.assertEqual(beta["industry_persistence_3m_score"], 2)
        self.assertEqual(gamma["industry_persistence_3m_score"], 0)
        self.assertEqual(alpha["industry_persistence_3m_label"], "3/3 유지")
        self.assertEqual(beta["industry_persistence_3m_label"], "2/3 유지")
        self.assertEqual(gamma["industry_persistence_3m_label"], "끊김")

        self.assertAlmostEqual(comms["excess_return_5d_pct"], 0.5, places=2)
        self.assertAlmostEqual(comms["excess_return_1m_pct"], 1.0, places=2)
        self.assertAlmostEqual(comms["excess_return_3m_pct"], 1.67, places=2)
        self.assertAlmostEqual(comms["excess_return_6m_pct"], -0.25, places=2)
        self.assertAlmostEqual(comms["excess_return_12m_pct"], -0.5, places=2)
        self.assertAlmostEqual(comms["avg_return_5d_pct"], 3.0, places=2)
        self.assertAlmostEqual(comms["avg_return_1m_pct"], 7.0, places=2)
        self.assertAlmostEqual(comms["avg_return_3m_pct"], 11.67, places=2)
        self.assertAlmostEqual(comms["avg_return_6m_pct"], 8.0, places=2)
        self.assertAlmostEqual(comms["avg_return_12m_pct"], 10.0, places=2)
        self.assertAlmostEqual(comms["baseline_return_5d_pct"], 2.5, places=2)
        self.assertAlmostEqual(comms["baseline_return_1m_pct"], 6.0, places=2)
        self.assertAlmostEqual(comms["baseline_return_3m_pct"], 10.0, places=2)
        self.assertAlmostEqual(comms["baseline_return_6m_pct"], 8.25, places=2)
        self.assertAlmostEqual(comms["baseline_return_12m_pct"], 10.5, places=2)
        self.assertEqual(comms["persistence_3m_score"], 3)
        self.assertEqual(comms["persistence_3m_label"], "3/3 유지")
        self.assertEqual(comms["leader_count"], 1)
        self.assertAlmostEqual(comms["leader_ratio"], 33.3, places=1)
        self.assertEqual(comms["raw_industries"], ["telecom"])
        self.assertEqual(comms["raw_sub_industries"], [])

    def test_public_longterm_projection_keeps_primary_group_labels_consistent(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_longterm_group_key_projection", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        fake_board = {
            "candidates": [
                {
                    "code": "A001",
                    "name": "Alpha",
                    "group_key": "power_equipment",
                    "sector": "power_equipment",
                    "industry": "AI infrastructure",
                    "sub_industry": "server_power",
                    "return_3m_pct": 12.0,
                    "return_6m_pct": 18.0,
                    "return_12m_pct": 10.0,
                },
                {
                    "code": "A002",
                    "name": "Beta",
                    "group_key": "power_equipment",
                    "sector": "power_equipment",
                    "industry": "ai_infrastructure",
                    "sub_industry": "gpu_cluster",
                    "return_3m_pct": 6.0,
                    "return_6m_pct": 9.0,
                    "return_12m_pct": 7.0,
                },
                {
                    "code": "B001",
                    "name": "Gamma",
                    "group_key": "defense",
                    "sector": "defense",
                    "industry": "defense",
                    "sub_industry": "guided_weapon",
                    "return_3m_pct": 4.0,
                    "return_6m_pct": 5.0,
                    "return_12m_pct": 6.0,
                },
            ]
        }

        summary = module._public_longterm_summary_payload(fake_board)
        taxonomy = module._public_longterm_taxonomy_payload(fake_board)

        ai_candidate = next(item for item in summary["candidates"] if item["code"] == "A001")
        ai_group = next(item for item in taxonomy["industries"] if item["group_key"] == "power_equipment")
        defense_group = next(item for item in taxonomy["industries"] if item["group_key"] == "defense")

        self.assertEqual(ai_candidate["group_key"], "power_equipment")
        self.assertEqual(ai_candidate["industry"], "power_equipment")
        self.assertEqual(ai_candidate["recommendation_group"], "power_equipment")
        self.assertEqual(ai_group["candidate_count"], 2)
        self.assertEqual(ai_group["raw_industries"], ["power_equipment"])
        self.assertEqual(ai_group["raw_sub_industries"], ["gpu_cluster", "server_power"])
        self.assertEqual(defense_group["candidate_count"], 1)
        self.assertEqual(defense_group["raw_industries"], ["defense"])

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

    def test_public_scan_projection_repairs_mojibake_text(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_scan_text", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        row = {
            "code": "073110",
            "name": "ìì ìì¤",
            "group_key": "other",
            "reason": "RS ì ì 62",
            "signal_reasons": ["RS ì ì 62", "BREAKOUT_READY"],
        }

        repaired = module._repair_public_payload(row)

        self.assertEqual(repaired["name"], "엘엠에스")
        self.assertEqual(repaired["reason"], "RS 점수 62")
        self.assertEqual(repaired["signal_reasons"][0], "RS 점수 62")
        self.assertEqual(repaired["signal_reasons"][1], "BREAKOUT_READY")


    def test_public_scan_row_projection_excludes_operator_trade_fields(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_scan_safe_fields", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        row = module._public_signal_row(
            {
                "code": "005930",
                "name": "\uc0bc\uc131\uc804\uc790",
                "signal_state": "BULLISH_CANDIDATE",
                "pattern_name": "BREAKOUT_READY",
                "primary_chart_state": "BREAKOUT_READY",
                "chart_conditions": ["BREAKOUT_READY", "EXTENDED"],
                "rs_score": 71.5,
                "total_score": 68.0,
                "ma5": 71000.0,
                "ma20": 70000.0,
                "ma60": 68000.0,
                "ma120": 120000.0,
                "gap5": 1.2,
                "gap20": 2.0,
                "slope20": 0.8,
                "slope60": 0.3,
                "breakout_proximity_pct": 1.5,
                "days_since_ma20_cross_ma60": 4,
                "trade_plan": {"entry_min": 70000, "stop_loss": 65000},
                "risk_reasons": ["operator-only"],
                "preclose_entry_score": 91.0,
                "context_weakening_score": 20.0,
                "group": "semiconductor",
                "pattern": "operator-pattern",
            }
        )

        self.assertEqual(row["code"], "005930")
        self.assertEqual(row["name"], "\uc0bc\uc131\uc804\uc790")
        self.assertEqual(row["rs_score"], 71.5)
        self.assertEqual(row["ma120"], 120000.0)
        self.assertEqual(row["ma20"], 70000.0)
        self.assertEqual(row["current_price"], 71400.0)
        self.assertEqual(row["slope20"], 0.8)
        self.assertEqual(row["breakout_proximity_pct"], 1.5)
        self.assertEqual(row["days_since_ma20_cross_ma60"], 4)
        self.assertEqual(row["primary_chart_state"], "BREAKOUT_READY")
        self.assertEqual(row["chart_conditions"], ["EXTENDED"])
        for forbidden in (
            "trade_plan",
            "risk_reasons",
            "preclose_entry_score",
            "context_weakening_score",
            "group",
            "pattern",
        ):
            self.assertNotIn(forbidden, row)

    def test_public_snapshot_projection_keeps_snapshot_ma120_without_daily_backfill(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_ma120", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            code = "005930"

        class FakeSnapshot:
            items = [FakeItem()]

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "ignored.json"

            @staticmethod
            def load_snapshot_json(_path):
                return FakeSnapshot()

            @staticmethod
            def _row_to_dict(_item):
                return {
                    "code": "005930",
                    "name": "삼성전자",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "gap20": 2.5,
                    "ma120": 120000.0,
                }

            @staticmethod
            def _snapshot_row_to_main_row(_item, use_daily_cache=False):
                backfill_calls.append(bool(use_daily_cache))
                return object()

            @staticmethod
            def _main_row_to_dict(_main_row, _item):
                return {
                    "code": "005930",
                    "name": "삼성전자",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "gap20": 2.5,
                    "ma120": 120000.0,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        module._public_stock_static_codes = lambda: set()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual(len(rows), 1)
        self.assertNotIn("_project_public_snapshot_row", module.__dict__)
        self.assertEqual(rows[0]["ma120"], 120000.0)

    def test_public_snapshot_projection_skips_rows_missing_name(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_missing_name", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, name: str) -> None:
                self.code = code
                self.name = name
                self.ma120 = 1

        class FakeSnapshot:
            items = [FakeItem("449770", ""), FakeItem("005930", "삼성전자")]

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "ignored.json"

            @staticmethod
            def load_snapshot_json(_path):
                return FakeSnapshot()

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": item.name,
                    "signal_state": "NEUTRAL",
                    "pattern_name": "NONE",
                    "group_key": "semiconductor",
                    "total_score": 10.0,
                    "ma120": 1000.0,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        module._public_stock_static_codes = lambda: set()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "005930")
        self.assertEqual(rows[0]["name"], "삼성전자")

    def test_public_snapshot_projection_uses_public_fallback_snapshot_when_default_lacks_ma120(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_fallback", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, ma120):
                self.code = code
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, item):
                self.items = [item]

        default_snapshot = FakeSnapshot(FakeItem("005930", None))
        public_snapshot = FakeSnapshot(FakeItem("005930", 120000.0))
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                if str(path) == "public-scan.json":
                    return public_snapshot
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                data = {
                    "code": "005930",
                    "name": "?쇱꽦?꾩옄",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "gap20": 2.5,
                }
                if item.ma120 is not None:
                    data["ma120"] = item.ma120
                return data

        module._load_operator_api = lambda: FakeOperatorApi()
        module._public_stock_static_codes = lambda: set()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ma120"], 120000.0)

    def test_public_snapshot_projection_prefers_larger_public_snapshot_over_smaller_default_snapshot(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_prefers_larger_public", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, ma120: float) -> None:
                self.code = code
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, items):
                self.items = items

        default_snapshot = FakeSnapshot([FakeItem("001", 1.0)])
        public_snapshot = FakeSnapshot([FakeItem("001", 10.0), FakeItem("002", 20.0)])
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                if str(path) == "public-scan.json":
                    return public_snapshot
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "ma120": item.ma120,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        module._public_stock_static_codes = lambda: set()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual(len(rows), 2)
        self.assertEqual({row["code"] for row in rows}, {"001", "002"})

    def test_public_snapshot_projection_does_not_prefer_older_larger_public_snapshot_over_fresher_default_snapshot(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_avoids_stale_public", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, ma120: float) -> None:
                self.code = code
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, items, scanned_at: str) -> None:
                self.items = items
                self.scanned_at = scanned_at

        default_snapshot = FakeSnapshot([FakeItem("001", 1.0)], "2026-07-03T14:08:00+09:00")
        public_snapshot = FakeSnapshot(
            [FakeItem("001", 10.0), FakeItem("002", 20.0)],
            "2026-06-15T12:05:08+09:00",
        )
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"
        module._operator_chart_cache_codes = lambda _operator_api: {"001", "002"}
        module._public_stock_static_codes = lambda: set()

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                if str(path) == "public-scan.json":
                    return public_snapshot
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": float(item.ma120),
                    "ma120": item.ma120,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual(len(rows), 1)
        self.assertEqual([row["code"] for row in rows], ["001"])

    def test_public_snapshot_projection_prefers_verified_release_over_newer_partial_default(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_verified_release", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, score: float, scanned_at: str) -> None:
                self.code = code
                self.ma120 = 1.0
                self.score = score
                self.scanned_at = scanned_at

        class FakeSnapshot:
            def __init__(self, items, scanned_at: str) -> None:
                self.items = items
                self.scanned_at = scanned_at

        old_time = "2026-08-19T10:04:58+09:00"
        new_time = "2026-08-19T13:06:24+09:00"
        default_snapshot = FakeSnapshot(
            [FakeItem("000001", 99.0, new_time), FakeItem("000002", 20.0, old_time)],
            new_time,
        )
        public_snapshot = FakeSnapshot(
            [FakeItem("000001", 10.0, old_time), FakeItem("000002", 20.0, old_time)],
            old_time,
        )
        module._PUBLIC_SCAN_RELEASE_ROOT = "public-scan-releases"
        module._PUBLIC_SCAN_RELEASE_POINTER_PATH = "public-scan.release.json"
        module._active_universe_codes = lambda: {"000001", "000002"}
        module.verify_public_scan_snapshot_release = lambda **_kwargs: {
            "orders_authorized": False,
            "snapshot_path": "verified-scan.json",
            "release_id": "a" * 64,
            "snapshot_sha256": "a" * 64,
        }

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                return public_snapshot if str(path) == "verified-scan.json" else default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": item.score,
                    "ma120": item.ma120,
                    "scanned_at": item.scanned_at,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual({row["code"]: row["total_score"] for row in rows}, {"000001": 10.0, "000002": 20.0})

    def test_scan_endpoint_marks_only_the_release_that_produced_its_rows_verified(self) -> None:
        from types import SimpleNamespace

        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_provenance", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        as_of = "2026-10-30T16:00:00+09:00"
        daily_version = "industry-lead-lag-daily-role-max-v1"
        release_a = {"snapshot_path": "release-a.json", "release_id": "a" * 64, "snapshot_sha256": "1" * 64}
        release_b = {"snapshot_path": "release-b.json", "release_id": "b" * 64, "snapshot_sha256": "2" * 64}

        def item(code, score, *, ma120=120.0, version=daily_version):
            return SimpleNamespace(code=code, ma120=ma120, values={
                "code": code, "name": f"Stock-{code}", "ma120": ma120,
                "group_key": "semiconductor", "total_score": score, "scanned_at": as_of,
                "rs_scoring_version": version,
            })

        def snapshot(*items):
            return SimpleNamespace(items=list(items), scanned_at=as_of)

        state = {}

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default.json"

            @staticmethod
            def load_snapshot_json(path):
                return state.get(str(path))

            @staticmethod
            def _row_to_dict(value):
                return dict(value.values)

        module._PUBLIC_SCAN_SNAPSHOT_PATH = "fallback.json"
        module._load_operator_api = lambda: FakeOperatorApi()
        module._operator_longterm_board = lambda: {}
        module._active_universe_codes = lambda: {f"{i:06d}" for i in range(1, 6)}
        module.public_data_exclusion_codes = lambda: set()
        module._delegate = lambda name: {"ok": True, "data": {
            "total_scanned": 1, "scanned_at": as_of,
            "public_release_verified": True, "public_release_id": "stale", "public_release_sha256": "stale",
        } if name == "meta_snapshot" else {}}
        daily_signal_payload = module._daily_signal_payload

        def checked_scores(payload):
            result = daily_signal_payload(payload)
            self.assertIsNot(result["data"], payload["data"], "Exercise the real row-list replacement")
            return result

        module._daily_signal_payload = checked_scores
        default = snapshot(item("000005", 99.0))
        cases = (
            ("verified", default, snapshot(item("000001", 13.0), item("000002", 98.0, version="legacy")), None,
             ["000001"], [13.0], True),
            ("fallback", default, None, snapshot(item("000003", 60.0), item("000004", 40.0)),
             ["000003", "000004"], [60.0, 40.0], False),
            ("default", default, snapshot(item("000001", 13.0, ma120=None)), None,
             ["000005"], [99.0], False),
            ("empty", None, None, None, [], [], False),
        )
        for mode, default_snapshot, public_snapshot, fallback_snapshot, codes, scores, verified in cases:
            with self.subTest(selection=mode):
                state.clear()
                state.update({"default.json": default_snapshot, "release-a.json": public_snapshot,
                              "fallback.json": fallback_snapshot})
                reads = []

                def verify_release(**kwargs):
                    reads.append(kwargs)
                    if mode == "fallback" and len(reads) == 1:
                        raise RuntimeError("release A is unavailable")
                    return dict(release_a if len(reads) == 1 else release_b)

                module.verify_public_scan_snapshot_release = verify_release
                payload = module.scan_snapshot()["data"]
                meta = payload["snapshot"]
                self.assertEqual([row["code"] for row in payload["rows"]], codes)
                self.assertEqual([row["total_score"] for row in payload["rows"]], scores)
                self.assertEqual(meta["public_release_verified"], verified)
                if verified:
                    self.assertEqual(meta["public_release_id"], release_a["release_id"])
                    self.assertEqual(meta["public_release_sha256"], release_a["snapshot_sha256"])
                    self.assertEqual(payload["score_quarantine"]["codes"], ["000002"])
                else:
                    self.assertNotIn("public_release_id", meta)
                    self.assertNotIn("public_release_sha256", meta)
                self.assertEqual(len(reads), 1, "Do not verify a later pointer for previously selected rows")

    def test_public_scan_snapshot_endpoint_does_not_trim_larger_public_snapshot_to_smaller_default_meta(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_scan_snapshot_prefers_public_count", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, ma120: float) -> None:
                self.code = code
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, items):
                self.items = items

        default_snapshot = FakeSnapshot([FakeItem("001", 1.0)])
        public_snapshot = FakeSnapshot(
            [
                FakeItem("001", 10.0),
                FakeItem("002", 20.0),
                FakeItem("003", 30.0),
            ]
        )
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"
        module._operator_chart_cache_codes = lambda _operator_api: {"001", "002", "003"}
        module._public_stock_static_codes = lambda: set()

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                if str(path) == "public-scan.json":
                    return public_snapshot
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": float(item.ma120),
                    "ma120": item.ma120,
                    "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
                    "lead_lag_status": "caught_up",
                    "lead_lag_days": 0,
                    "rs_gap": None,
                    "similarity": None,
                    "rs_value": None,
                    "leader_rs_value": None,
                }

        def fake_delegate(handler_name, *args, **kwargs):
            if handler_name == "meta_filters":
                return {"ok": True, "data": {"group_keys": ["legacy"]}}
            if handler_name == "meta_snapshot":
                return {"ok": True, "data": {"total_scanned": 1, "scanned_at": "2026-07-03T09:08:20+09:00"}}
            return {"ok": True, "data": {}}

        module._load_operator_api = lambda: FakeOperatorApi()
        module._delegate = fake_delegate
        module._operator_longterm_board = lambda: {}

        response = module.scan_snapshot()

        self.assertTrue(response["ok"])
        data = response["data"]
        self.assertEqual(data["snapshot"]["total_scanned"], 3)
        self.assertEqual(len(data["rows"]), 3)
        self.assertEqual({row["code"] for row in data["rows"]}, {"001", "002", "003"})

    def test_public_scan_snapshot_endpoint_filters_exchange_traded_product_rows(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_scan_snapshot_filters_products", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, name: str, ma120: float) -> None:
                self.code = code
                self.name = name
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, items, scanned_at: str) -> None:
                self.items = items
                self.scanned_at = scanned_at

        default_snapshot = FakeSnapshot(
            [
                FakeItem("152870", "POWER 200", 10.0),
                FakeItem("005930", "Samsung Electronics", 20.0),
            ],
            "2026-07-03T14:08:00+09:00",
        )
        module._operator_chart_cache_codes = lambda _operator_api: {"152870", "005930"}
        module._public_stock_static_codes = lambda: set()

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(_path):
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": item.name,
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "UP_CHANNEL",
                    "group_key": "other",
                    "total_score": float(item.ma120),
                    "ma120": item.ma120,
                    "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
                    "lead_lag_status": "caught_up",
                    "lead_lag_days": 0,
                    "rs_gap": None,
                    "similarity": None,
                    "rs_value": None,
                    "leader_rs_value": None,
                }

        def fake_delegate(handler_name, *args, **kwargs):
            if handler_name == "meta_filters":
                return {"ok": True, "data": {"group_keys": []}}
            if handler_name == "meta_snapshot":
                return {"ok": True, "data": {"total_scanned": 2, "scanned_at": "2026-07-03T14:08:00+09:00"}}
            return {"ok": True, "data": {}}

        module._load_operator_api = lambda: FakeOperatorApi()
        module._delegate = fake_delegate
        module._operator_longterm_board = lambda: {}

        response = module.scan_snapshot()

        self.assertTrue(response["ok"])
        rows = response["data"]["rows"]
        self.assertEqual([row["code"] for row in rows], ["005930"])

    def test_public_snapshot_projection_filters_codes_without_chart_availability(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_chart_filter", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, ma120: float) -> None:
                self.code = code
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, items):
                self.items = items

        default_snapshot = FakeSnapshot([FakeItem("001", 1.0)])
        public_snapshot = FakeSnapshot([FakeItem("001", 10.0), FakeItem("002", 20.0)])
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"
        module._operator_chart_cache_codes = lambda _operator_api: {"001"}
        module._public_stock_static_codes = lambda: set()

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                if str(path) == "public-scan.json":
                    return public_snapshot
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "ma120": item.ma120,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual([row["code"] for row in rows], ["001"])

    def test_public_snapshot_projection_keeps_public_only_code_when_static_chart_assets_exist(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_static_chart_keep", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, ma120: float) -> None:
                self.code = code
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, items):
                self.items = items

        default_snapshot = FakeSnapshot([FakeItem("001", 1.0)])
        public_snapshot = FakeSnapshot([FakeItem("001", 10.0), FakeItem("002", 20.0)])
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"
        module._operator_chart_cache_codes = lambda _operator_api: {"001"}
        module._public_stock_static_codes = lambda: {"002"}

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                if str(path) == "public-scan.json":
                    return public_snapshot
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "ma120": item.ma120,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual({row["code"] for row in rows}, {"001", "002"})

    def test_public_snapshot_projection_bootstraps_active_code_before_static_assets_exist(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_active_keep", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str, ma120: float) -> None:
                self.code = code
                self.ma120 = ma120

        class FakeSnapshot:
            def __init__(self, items):
                self.items = items

        default_snapshot = FakeSnapshot([FakeItem("001", 1.0)])
        public_snapshot = FakeSnapshot([FakeItem("001", 10.0), FakeItem("002", 20.0)])
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"
        module._operator_chart_cache_codes = lambda _operator_api: {"001"}
        module._public_stock_static_codes = lambda: set()
        module._active_universe_codes = lambda: {"001", "002"}

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(path):
                if str(path) == "public-scan.json":
                    return public_snapshot
                return default_snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "ma120": item.ma120,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual({row["code"] for row in rows}, {"001", "002"})

    def test_public_snapshot_projection_excludes_stale_static_code_outside_active_universe(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_snapshot_active_exact", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeItem:
            def __init__(self, code: str) -> None:
                self.code = code
                self.ma120 = 1.0

        class FakeSnapshot:
            def __init__(self):
                self.items = [FakeItem("001"), FakeItem("002"), FakeItem("999")]

        snapshot = FakeSnapshot()
        module._PUBLIC_SCAN_SNAPSHOT_PATH = "public-scan.json"
        module._operator_chart_cache_codes = lambda _operator_api: {"001", "999"}
        module._public_stock_static_codes = lambda: {"999"}
        module._active_universe_codes = lambda: {"001", "002"}

        class FakeOperatorApi:
            DEFAULT_SNAPSHOT_PATH = "default-scan.json"

            @staticmethod
            def load_snapshot_json(_path):
                return snapshot

            @staticmethod
            def _row_to_dict(item):
                return {
                    "code": item.code,
                    "name": f"Name-{item.code}",
                    "signal_state": "BULLISH_CANDIDATE",
                    "pattern_name": "BREAKOUT_READY",
                    "group_key": "semiconductor",
                    "total_score": 68.0,
                    "ma120": item.ma120,
                }

        module._load_operator_api = lambda: FakeOperatorApi()
        rows = module._public_scan_rows_from_snapshot()

        self.assertEqual({row["code"] for row in rows}, {"001", "002"})

    def test_public_group_bridge_uses_canonical_longterm_industry_for_other_rows(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_group_bridge", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        board = {
            "candidates": [
                {"code": "122990", "industry": "technology_hardware", "recommendation_group": "electronic_parts"},
                {"code": "999999", "industry": "AI 인프라", "recommendation_group": "ai_compute"},
                {"code": "888888", "industry": "방산", "recommendation_group": "defense"},
            ]
        }

        self.assertEqual(
            module._bridge_public_group_key({"code": "122990", "group_key": "other"}, board),
            "technology_hardware",
        )
        self.assertEqual(
            module._bridge_public_group_key({"code": "999999", "group_key": "other"}, board),
            "ai_infrastructure",
        )
        self.assertEqual(
            module._bridge_public_group_key({"code": "888888", "group_key": "other"}, board),
            "defense",
        )
        self.assertEqual(
            module._bridge_public_group_key({"code": "005930", "group_key": "semiconductor"}, board),
            "semiconductor",
        )

    def test_public_group_bridge_uses_canonical_longterm_industry_for_other_rows(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_group_bridge_manual", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        board = {
            "candidates": [
                {"code": "122990", "group_key": "electronic_parts", "sector": "electronic_parts", "industry": "technology_hardware"},
                {"code": "999999", "group_key": "power_equipment", "sector": "power_equipment", "industry": "AI infrastructure"},
                {"code": "888888", "group_key": "defense", "sector": "defense", "industry": "defense"},
            ]
        }

        self.assertEqual(
            module._bridge_public_group_key({"code": "122990", "group_key": "other"}, board),
            "electronic_parts",
        )
        self.assertEqual(
            module._bridge_public_group_key({"code": "999999", "group_key": "other"}, board),
            "power_equipment",
        )
        self.assertEqual(
            module._bridge_public_group_key({"code": "888888", "group_key": "other"}, board),
            "defense",
        )
        self.assertEqual(
            module._bridge_public_group_key({"code": "005930", "group_key": "semiconductor"}, board),
            "semiconductor",
        )

    def test_public_group_bridge_collapses_unclassified_audit_tokens(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_unclassified_group", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        self.assertEqual(
            module._bridge_public_group_key({"code": "038530", "group_key": "unclassified_038530"}),
            "other",
        )
        self.assertEqual(
            module._public_longterm_group_key({"group_key": "unclassified_038530"}),
            "other",
        )
        self.assertEqual(
            module._public_rs_group_key(
                {"code": "038530", "group_key": "unclassified_038530"}
            ),
            "unclassified_038530",
        )

    def test_public_stock_detail_preserves_event_payload_fields(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_stock_event_payload", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        module._delegate = lambda handler_name, *args, **kwargs: {
            "ok": True,
            "data": {
                "code": "005930",
                "name": "Samsung Electronics",
                "signal_state": "BULLISH_CANDIDATE",
                "last_event_summary": "official filing with positive tone",
                "event_direction": "positive",
                "event_severity": 78,
                "event_signal_level": "actionable",
                "event_updated_at": "2026-07-02T09:05:00+09:00",
                "top_risks": ["supply delay"],
                "top_catalysts": ["buyback"],
                "event_payload": {
                    "last_event_summary": "official filing with positive tone",
                    "event_direction": "positive",
                    "event_severity": 78,
                    "event_signal_level": "actionable",
                    "direct_events": [{"source": "disclosure", "title": "buyback filing", "signal_level": "actionable"}],
                    "sector_events": [],
                    "macro_events": [],
                    "top_risks": ["supply delay"],
                    "top_catalysts": ["buyback"],
                    "total_events": 1,
                },
            },
        }

        response = module.get_stock("005930")

        self.assertTrue(response["ok"])
        data = response["data"]
        self.assertEqual(data["last_event_summary"], "official filing with positive tone")
        self.assertEqual(data["event_direction"], "positive")
        self.assertEqual(data["event_signal_level"], "actionable")
        self.assertEqual(data["top_catalysts"], ["buyback"])
        self.assertEqual(data["event_payload"]["event_signal_level"], "actionable")
        self.assertEqual(data["event_payload"]["direct_events"][0]["signal_level"], "actionable")
        self.assertEqual(data["event_payload"]["direct_events"][0]["source"], "disclosure")
        self.assertEqual(data["event_payload"]["total_events"], 1)

    def test_public_stock_detail_removes_only_generic_event_summary_copy(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_generic_event_copy", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        module._delegate = lambda handler_name, *args, **kwargs: {
            "ok": True,
            "data": {
                "code": "005930",
                "name": "Samsung Electronics",
                "last_event_summary": "관련 이벤트 확인. 추가 확인 필요.",
                "event_payload": {
                    "direct_events": [
                        {
                            "source": "disclosure",
                            "title": "buyback filing",
                            "summary": "관련 이벤트 확인. 추가 확인 필요.",
                            "published_at": "2026-07-15T09:00:00+09:00",
                        }
                    ],
                    "total_events": 1,
                },
            },
        }

        response = module.get_stock("005930")

        data = response["data"]
        self.assertNotIn("last_event_summary", data)
        event = data["event_payload"]["direct_events"][0]
        self.assertNotIn("summary", event)
        self.assertEqual(event["title"], "buyback filing")
        self.assertEqual(event["source"], "disclosure")
        self.assertEqual(event["published_at"], "2026-07-15T09:00:00+09:00")


if __name__ == "__main__":
    unittest.main()
