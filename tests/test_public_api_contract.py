from __future__ import annotations

import json
import hashlib
import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"


def test_public_replay_cache_input_invalidation(tmp_path, monkeypatch):
    import copy
    import pandas as pd
    from types import SimpleNamespace
    from domains.recommendation import simulation_service as simulation

    spec = spec_from_file_location("public_input_cache_contract", PUBLIC_API_PATH)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    daily_root = tmp_path / "daily"
    daily_root.mkdir()
    module._PUBLIC_SIMULATION_DAILY_ROOT = daily_root
    module._PUBLIC_SHORTTERM_SIMULATION_BASE_PATH = tmp_path / "base.json"
    module._PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH = tmp_path / "summary.json"
    rows = [{"code": "000001", "name": "Fixture", "group_key": "test", "rs_group_key": "industry:test"}]
    frame = pd.DataFrame({"date": pd.bdate_range(end="2026-08-31", periods=180).strftime("%Y%m%d"),
                          "open": 100., "high": 102., "low": 98., "close": 100., "volume": 1000.})
    path = daily_root / "000001.pkl"
    frame.to_pickle(path)
    loads = []
    def load(code):
        loads.append(code)
        return pd.read_pickle(daily_root / f"{code}.pkl")
    module._load_operator_api = lambda: SimpleNamespace(_load_daily_cache_df=load, _DAILY_CACHE_DIR=daily_root)
    module._PUBLIC_SIMULATION_DAILY_ROOT = tmp_path / "not-the-loaded-directory"
    base = simulation.build_shortterm_simulation_base(
        snapshot_rows=rows, load_daily_df=load, score_cache_dir=tmp_path / "factors")
    token = module._simulation_source_token(rows)
    assert module._public_simulation_inputs_match(base, rows)
    loaded = len(loads)
    assert module._public_simulation_inputs_match(base, rows)
    assert len(loads) == loaded  # No repeated pickle parse or factor work.
    bad = copy.deepcopy(base)
    bad["meta"]["rs_scoring_version"] = "legacy"
    assert not module._public_simulation_inputs_match(bad, rows)
    with monkeypatch.context() as patch:
        patch.setattr(simulation, "simulation_calculation_identity", lambda: "changed-formula")
        assert module._simulation_source_token(rows) != token
        assert not module._public_simulation_inputs_match(base, rows)
    original_read = Path.read_text
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", lambda path, *args, **kwargs:
                      original_read(path, *args, **kwargs) + ("\n# changed formula" if path.name == "price_features.py" else ""))
        assert module._simulation_source_token(rows) != token
        assert not module._public_simulation_inputs_match(base, rows)
    assert not module._public_simulation_inputs_match(base, [{**rows[0], "rs_group_key": "industry:corrected"}])
    assert not module._public_simulation_inputs_match(base, [{**rows[0], "rs_score": 99.0}])
    frame.loc[frame.index[-5], "volume"] *= 1.1
    frame.to_pickle(path)
    assert module._simulation_source_token(rows) != token
    assert not module._public_simulation_inputs_match(base, rows)
    repaired = simulation.build_shortterm_simulation_base(
        snapshot_rows=rows, load_daily_df=load, score_cache_dir=tmp_path / "factors")
    assert module._public_simulation_inputs_match(repaired, rows)
    safe_meta = module._public_replay_input_meta({**repaired["meta"], "replay_input_fingerprints": {
        **repaired["meta"]["replay_input_fingerprints"], "account_id": "secret", "000002": "private-value"}})
    assert set(safe_meta["replay_input_fingerprints"]) == {"000001"}
    # A later cache session must not leak into the sealed scanner's history.
    future = pd.concat([frame, pd.DataFrame([{**frame.iloc[-1].to_dict(), "date": "20260901"}])], ignore_index=True)
    future.to_pickle(path)
    scanned_at = "2026-08-31T18:00:00+09:00"
    assert module._public_simulation_inputs_match(repaired, rows, scanned_at=scanned_at)
    assert not module._public_simulation_inputs_match(repaired, rows)
    membership = module._public_simulation_membership_identity(rows)
    _, source_meta = module._filter_public_simulation_rows(rows)
    anomaly = {"history_by_code": {}, "mode": "unavailable_not_scored", "row_count": 0,
               "scoring_version": repaired["meta"]["anomaly_scoring_version"],
               "snapshot_id": "", "universe_fingerprint": "", "artifact_fingerprint": ""}
    module._attach_anomaly_source_identity(repaired, anomaly)
    repaired["meta"].update(snapshot_scanned_at=scanned_at, simulation_filter_version=5, **source_meta)
    module._write_public_shortterm_simulation_base(repaired)
    assert module._load_static_public_shortterm_simulation_base(
        scanned_at, source_meta=source_meta, membership_identity=membership,
        anomaly_source=anomaly, source_rows=rows) is not None
    summary = simulation.summarize_shortterm_simulation_base(repaired)
    summary["meta"] = dict(repaired["meta"])
    module._PUBLIC_SHORTTERM_SIMULATION_SUMMARY_PATH.write_text(json.dumps(summary), encoding="utf-8")
    static_args = dict(membership_identity=membership, anomaly_source=anomaly,
                       source_rows=rows, window="1m", industry="all", top_n=5)
    assert module._load_static_public_shortterm_simulation_summary(scanned_at, **static_args) is not None
    assert module._load_static_public_shortterm_simulation_summary(
        scanned_at, **static_args, expected_base_id="wrong-base") is None
    module._operator_longterm_board = lambda: None
    module._delegate = lambda name: {"ok": True, "data": {"scanned_at": scanned_at}}
    module._public_scan_rows_from_snapshot = lambda board=None: rows
    module._slice_public_scan_rows = lambda values, meta=None: values
    module._anomaly_history_source = lambda codes: anomaly
    request = dict(window="1m", industry="all", top_n=5)
    first = module._public_shortterm_simulation_payload(**request)
    assert module._public_shortterm_simulation_payload(**request) == first
    # Exercise the memory key, not just the matcher: same scan, corrected input.
    future.loc[future.index[-6], "volume"] *= 1.2
    future.to_pickle(path)
    rebuilt = module._public_shortterm_simulation_payload(**request)
    assert rebuilt["meta"]["replay_input_fingerprints"] != first["meta"]["replay_input_fingerprints"]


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
            "/api/simulation/shortterm/summary",
            "/api/simulation/shortterm/weight-grid",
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
            "/api/simulation/shortterm/replay-base",
        }
        for route in routes:
            self.assertFalse(route in forbidden_exact, f"forbidden public route leaked: {route}")
            self.assertFalse(route.startswith(forbidden_prefixes), f"forbidden public route leaked: {route}")

    def test_public_shortterm_simulation_filters_exchange_traded_products(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_simulation_filter", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        filtered_rows, meta = module._filter_public_simulation_rows(
            [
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
        )

        self.assertEqual(["005930", "045300", "046940", "047310", "000660"], [row["code"] for row in filtered_rows])
        self.assertEqual(meta["raw_row_count"], 9)
        self.assertEqual(meta["raw_bullish_count"], 8)
        self.assertEqual(meta["included_row_count"], 5)
        self.assertEqual(meta["included_bullish_count"], 4)
        self.assertEqual(meta["excluded_row_count"], 4)
        self.assertEqual(meta["excluded_bullish_count"], 4)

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
                "short_trade_qty": 123456,
                "short_trade_qty_5d": 543210,
                "short_trade_qty_20d": 987654,
                "short_trade_value_krw": 1234567890,
                "short_trade_value_ratio": 18.4,
                "short_trade_value_40d_avg_krw": 800000000,
                "short_trade_value_40d_multiple": 1.54,
                "short_avg_price_krw": 142300,
                "loan_balance": 7654321,
                "account_id": "must-not-leak",
            }
        )

        self.assertEqual(row["leader_code"], "000660")
        self.assertEqual(row["leader_name"], "SK hynix")
        self.assertEqual(row["leader_rs_value"], 30.75)
        self.assertEqual(row["short_trade_qty"], 123456)
        self.assertEqual(row["short_trade_qty_5d"], 543210)
        self.assertEqual(row["short_trade_qty_20d"], 987654)
        self.assertEqual(row["short_trade_value_krw"], 1234567890)
        self.assertEqual(row["short_trade_value_ratio"], 18.4)
        self.assertEqual(row["short_trade_value_40d_avg_krw"], 800000000)
        self.assertEqual(row["short_trade_value_40d_multiple"], 1.54)
        self.assertEqual(row["short_avg_price_krw"], 142300)
        self.assertEqual(row["loan_balance"], 7654321)
        self.assertNotIn("account_id", row)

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

    def test_public_shortterm_simulation_endpoint_forwards_filter_query_params(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_simulation_query_params", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        captured: dict[str, object] = {}

        def fake_payload(
            *,
            window: str,
            industry: str,
            top_n: int,
            min_total_score: float = 55.0,
            start_date: str | None = None,
            end_date: str | None = None,
            score_preset: str = "default",
            score_weights: dict[str, object] | None = None,
            quality_weights: dict[str, object] | None = None,
            rs_score_parameters: dict[str, object] | None = None,
            anomaly_risk_weights: dict[str, object] | None = None,
            anomaly_score_parameters: dict[str, object] | None = None,
        ):
            captured.update(
                {
                    "window": window,
                    "industry": industry,
                    "top_n": top_n,
                    "min_total_score": min_total_score,
                    "start_date": start_date,
                    "end_date": end_date,
                    "score_preset": score_preset,
                    "score_weights": score_weights,
                    "quality_weights": quality_weights,
                    "rs_score_parameters": rs_score_parameters,
                    "anomaly_risk_weights": anomaly_risk_weights,
                    "anomaly_score_parameters": anomaly_score_parameters,
                }
            )
            return {"filters": dict(captured)}

        module._public_shortterm_simulation_payload = fake_payload

        response = module.shortterm_simulation_summary(
            window="6m",
            industry="semiconductor",
            top_n=7,
            min_total_score=53,
            start_date="20250103",
            end_date="20250630",
            score_preset="custom",
            rs_weight=70,
            rs_gap_weight=65,
            rs_similarity_weight=35,
            rs_score_max=100,
            chart_weight=20,
            quality_weight=10,
            quality_atr_weight=40,
            quality_gap20_weight=20,
            quality_gap60_weight=20,
            quality_vol_ratio_weight=20,
            anomaly_max_penalty=6,
            anomaly_short_today_weight=60,
            anomaly_short_5d_weight=30,
            anomaly_short_flow_weight=90,
            anomaly_short_value_ratio_weight=None,
            anomaly_short_value_spike_weight=None,
            anomaly_risk_range_scale=1.2,
        )

        self.assertTrue(response["ok"])
        self.assertEqual(
            captured,
            {
                "window": "6m",
                "industry": "semiconductor",
                "top_n": 7,
                "min_total_score": 53,
                "start_date": "20250103",
                "end_date": "20250630",
                "score_preset": "custom",
                "score_weights": {"rs": 70, "chart": 20, "quality": 10},
                "quality_weights": {"atr": 40, "gap20": 20, "gap60": 20, "vol_ratio": 20},
                "rs_score_parameters": {
                    "gap_weight": 65,
                    "similarity_weight": 35,
                    "score_max": 100,
                },
                "anomaly_risk_weights": {"max_penalty": 6},
                "anomaly_score_parameters": {
                    "short_window_weights": {
                        "short_today": 60.0,
                        "short_5d": 30.0,
                        "short_20d": 10.0,
                    },
                    "composite_weights": {
                        "short_flow": 90.0,
                        "loan_balance": 10.0,
                    },
                    "short_evidence_weights": {
                        "volume_ratio_flow": 70.0,
                        "trade_value_ratio": 15.0,
                        "trade_value_spike": 15.0,
                    },
                    "short_ratio_risk_start_pct": 10.0,
                    "short_ratio_risk_full_pct": 46.0,
                    "short_value_ratio_risk_start_pct": 10.0,
                    "short_value_ratio_risk_full_pct": 46.0,
                    "short_value_multiple_risk_start": 2.0,
                    "short_value_multiple_risk_full": 6.8,
                    "loan_change_risk_start_pct": 10.0,
                    "loan_change_risk_full_pct": 58.0,
                    "loan_requires_short_confirmation": True,
                    "net_short_balance_enabled": False,
                },
            },
        )
        self.assertEqual(response["data"]["filters"]["top_n"], 7)

    def test_public_weight_grid_records_each_combination_duration_and_aggregates(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_weight_grid_timing",
            PUBLIC_API_PATH,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        module._candidate_weight_grid = lambda: [
            {"rs": 50.0, "chart": 35.0, "quality": 15.0},
            {"rs": 55.0, "chart": 30.0, "quality": 15.0},
        ]
        module._public_shortterm_simulation_payload = lambda **kwargs: {
            "models": {
                "recommendation_plan_guard": {
                    "cumulative_return_pct": 1.0,
                    "max_drawdown_pct": -0.5,
                    "win_rate_pct": 50.0,
                    "average_trade_return_pct": 0.1,
                    "trade_count": 2,
                }
            },
            "filters": {
                "window": "3m",
                "start_date": "20260501",
                "end_date": "20260731",
                "top_n": 5,
                "anomaly_risk_weights": {},
            },
            "meta": {},
            "methodology": {
                "fees_slippage_included": False,
                "price_basis": "next_session_open",
            },
        }
        clock_values = iter((0.0, 1.0, 3.0, 4.0, 7.0, 8.0))
        original_perf_counter = module.time.perf_counter
        module.time.perf_counter = lambda: next(clock_values)
        try:
            payload = module._public_shortterm_weight_grid_payload(window="3m")
        finally:
            module.time.perf_counter = original_perf_counter

        self.assertEqual([1, 2], [row["combination_index"] for row in payload["results"]])
        self.assertEqual([2.0, 3.0], [row["duration_seconds"] for row in payload["results"]])
        self.assertEqual(payload["timing"]["combination_count"], 2)
        self.assertEqual(payload["timing"]["completed_count"], 2)
        self.assertEqual(payload["timing"]["total_duration_seconds"], 8.0)
        self.assertEqual(payload["timing"]["sum_combination_duration_seconds"], 5.0)
        self.assertEqual(payload["timing"]["average_combination_duration_seconds"], 2.5)
        self.assertEqual(payload["timing"]["min_combination_duration_seconds"], 2.0)
        self.assertEqual(payload["timing"]["max_combination_duration_seconds"], 3.0)

    def test_public_shortterm_simulation_rejects_invalid_anomaly_grid(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_invalid_anomaly_grid",
            PUBLIC_API_PATH,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        with self.assertRaises(module.ApiError) as raised:
            module._public_anomaly_score_parameters(
                short_today_weight=70,
                short_5d_weight=40,
            )

        self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(raised.exception.error, "invalid_anomaly_parameter")

    def test_public_shortterm_simulation_normalizes_arbitrary_anomaly_weights(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_normalized_anomaly_weights",
            PUBLIC_API_PATH,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        parameters = module._public_anomaly_score_parameters(
            short_today_weight=33.3,
            short_5d_weight=33.3,
            short_flow_weight=41.0,
        )

        self.assertAlmostEqual(parameters["short_window_weights"]["short_20d"], 33.4)
        self.assertEqual(parameters["composite_weights"], {"short_flow": 41.0, "loan_balance": 59.0})

    def test_public_one_month_summary_builds_only_a_one_month_replay_base(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_simulation_window", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        captured: dict[str, object] = {}
        module._PUBLIC_SHORTTERM_SIMULATION_CACHE.clear()
        module._PUBLIC_SHORTTERM_SIMULATION_BASE_CACHE.clear()
        module._operator_longterm_board = lambda: None
        module._delegate = lambda name: {
            "ok": True,
            "data": {"scanned_at": "2026-07-28T18:00:00+09:00"},
        }
        module._public_scan_rows_from_snapshot = lambda board=None: [
            {
                "code": "005930",
                "name": "Samsung",
                "group_key": "semiconductor",
                "signal_state": "NEUTRAL",
            }
        ]
        module._slice_public_scan_rows = lambda rows, meta=None: rows
        module._load_static_public_shortterm_simulation_base = lambda *args, **kwargs: None
        module._load_static_public_shortterm_simulation_summary = lambda *args, **kwargs: None
        module._write_public_shortterm_simulation_base = lambda payload: None
        module._anomaly_history_source = lambda expected_codes: {
            "history_by_code": {},
            "mode": "unavailable_not_scored",
            "row_count": 0,
            "scoring_version": "short-loan-composite-risk-v2",
            "snapshot_id": "",
            "universe_fingerprint": "",
            "artifact_fingerprint": "",
        }
        module._load_operator_api = lambda: type(
            "FakeOperatorApi",
            (),
            {"_load_daily_cache_df": staticmethod(lambda code: None)},
        )()

        def fake_build(
            *,
            snapshot_rows,
            load_daily_df,
            max_window,
            anomaly_history_by_code=None,
            anomaly_scoring_version="",
        ):
            captured["max_window"] = max_window
            captured["anomaly_history_by_code"] = anomaly_history_by_code
            captured["anomaly_scoring_version"] = anomaly_scoring_version
            identity = module._public_simulation_membership_identity(snapshot_rows)
            return {
                "schema_version": 5,
                "max_window": max_window,
                "symbol_meta": [{"code": "005930", "name": "Samsung", "group_key": "semiconductor", "rs_score": 50.0}],
                "replays": [
                    {
                        "code": "005930",
                        "name": "Samsung",
                        "rows": [{"date": "20260731"}],
                    }
                ],
                "meta": {
                    "universe_count": 1,
                    "membership_fingerprint": identity["fingerprint"],
                    "anomaly_history_mode": "unavailable_not_scored",
                    "anomaly_history_row_count": 0,
                    "anomaly_scoring_version": "short-loan-composite-risk-v2",
                },
            }

        def fake_summarize(base_payload, **kwargs):
            return {
                "filters": {"window": kwargs["window"]},
                "coverage": {},
                "models": {},
                "trade_rows": [],
                "methodology": {},
            }

        module._load_public_simulation_helpers = lambda: (fake_build, fake_summarize)

        payload = module._public_shortterm_simulation_payload(
            window="1m",
            industry="all",
            top_n=5,
        )

        self.assertEqual(captured["max_window"], "1m")
        self.assertEqual(captured["anomaly_scoring_version"], "short-loan-composite-risk-v2")
        self.assertEqual(payload["filters"]["window"], "1m")

    def test_public_simulation_base_rejects_empty_replay_membership(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_simulation_coverage", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        payload = {
            "max_window": "1y",
            "symbol_meta": [{"code": "005930"}],
            "replays": [],
        }
        self.assertFalse(
            module._public_simulation_base_covers_window(payload, required_window="1m")
        )
        payload["replays"] = [{"code": "005930", "rows": [{"date": "20260731"}]}]
        self.assertTrue(
            module._public_simulation_base_covers_window(payload, required_window="1m")
        )
    def test_public_shortterm_simulation_replay_base_projects_an_allowlisted_schema(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_contract_simulation_base", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        source_meta = {
            "raw_row_count": 2,
            "raw_bullish_count": 1,
            "included_row_count": 2,
            "included_bullish_count": 1,
            "excluded_row_count": 0,
            "excluded_bullish_count": 0,
        }
        payload = {
            "schema_version": 5,
            "max_window": "1y",
            "symbol_meta": [
                {"code": "005930", "name": "Samsung", "group_key": "semiconductor", "rs_score": 72.5, "account_id": "private"},
                {"code": "000660", "name": "SK hynix", "group_key": "semiconductor", "rs_score": 65.0},
            ],
            "replays": [
                {
                    "code": "005930",
                    "name": "Samsung",
                    "rows": [
                        {
                            "date": "20250701",
                            "open": 70000,
                            "high": 71000,
                            "low": 69500,
                            "close": 70500,
                            "trade_setup": "pullback",
                            "trade_side": "long",
                            "total_score": 80,
                            "pattern_score": 75,
                            "rs_score": 72.5,
                            "rs_gap": 10.0,
                            "similarity": 0.5,
                            "quality_score": 68,
                            "gap20": 1.5,
                            "gap60": 2.0,
                            "atr": 1.2,
                            "vol_ratio": 1.1,
                            "stop_loss": 68000,
                            "target_1": 73000,
                            "order_id": "must-not-leak",
                        }
                    ],
                },
                {
                    "code": "000660",
                    "name": "SK hynix",
                    "rows": [
                        {
                            "date": "20250701",
                            "open": 200000,
                            "high": 202000,
                            "low": 198000,
                            "close": 201000,
                            "trade_setup": "none",
                            "trade_side": "avoid",
                            "total_score": 45,
                            "pattern_score": 40,
                            "rs_score": 65,
                            "rs_gap": 10.0,
                            "similarity": 0.5,
                            "quality_score": 55,
                            "gap20": -0.5,
                            "gap60": 1.0,
                            "atr": 1.5,
                            "vol_ratio": 0.9,
                            "stop_loss": None,
                            "target_1": None,
                        }
                    ],
                },
            ],
            "meta": {
                "private_token": "must-not-leak",
                "universe_count": 2,
                "membership_fingerprint": module._public_simulation_membership_identity(
                    [{"code": "005930"}, {"code": "000660"}]
                )["fingerprint"],
            },
        }
        membership_identity = module._public_simulation_membership_identity(
            [{"code": "005930"}, {"code": "000660"}]
        )

        projected = module._serialize_public_shortterm_simulation_base(
            payload,
            scanned_at="2025-07-01T18:00:00+09:00",
            source_meta=source_meta,
            membership_identity=membership_identity,
        )

        self.assertEqual(
            set(projected),
            {
                "schema_version",
                "base_id",
                "max_window",
                "symbol_meta",
                "replays",
                "anomaly_history",
                "meta",
            },
        )
        self.assertNotIn("account_id", projected["symbol_meta"][0])
        self.assertNotIn("order_id", projected["replays"][0]["rows"][0])
        self.assertNotIn("private_token", projected["meta"])
        self.assertEqual(projected["meta"]["simulation_filter_version"], 5)
        self.assertEqual(len(projected["symbol_meta"]), projected["meta"]["included_row_count"])
        self.assertEqual(len(projected["replays"]), projected["meta"]["included_row_count"])
        self.assertEqual(projected["meta"]["included_bullish_count"], 1)

    def test_public_simulation_base_rejects_same_count_different_membership(
        self,
    ) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_simulation_membership",
            PUBLIC_API_PATH,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        expected = module._public_simulation_membership_identity(
            [{"code": "000001"}, {"code": "000002"}, {"code": "000003"}]
        )
        stale = module._public_simulation_membership_identity(
            [{"code": "000001"}, {"code": "000002"}, {"code": "000004"}]
        )
        payload = {
            "symbol_meta": [
                {"code": code}
                for code in stale["codes"]
            ],
            "replays": [
                {"code": code, "rows": [{"date": "20260731"}]}
                for code in stale["codes"]
            ],
            "meta": {
                "universe_count": stale["count"],
                "membership_fingerprint": stale["fingerprint"],
            },
        }

        self.assertFalse(
            module._public_simulation_base_matches_membership(payload, expected)
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "simulation-base.json"
            cached_payload = {
                "schema_version": 5,
                "max_window": "1y",
                **payload,
                "meta": {
                    **payload["meta"],
                    "simulation_filter_version": 5,
                    "snapshot_scanned_at": "2026-07-31T18:00:00+09:00",
                    "included_row_count": 3,
                    "included_bullish_count": 1,
                    "raw_row_count": 3,
                },
            }
            cache_path.write_text(json.dumps(cached_payload), encoding="utf-8")
            module._PUBLIC_SHORTTERM_SIMULATION_BASE_PATH = cache_path

            loaded = module._load_static_public_shortterm_simulation_base(
                "2026-07-31T18:00:00+09:00",
                source_meta={
                    "included_row_count": 3,
                    "included_bullish_count": 1,
                    "raw_row_count": 3,
                },
                membership_identity=expected,
                anomaly_source={
                    "mode": "unavailable_not_scored",
                    "row_count": 0,
                    "scoring_version": "short-loan-composite-risk-v2",
                    "snapshot_id": "",
                    "universe_fingerprint": "",
                    "artifact_fingerprint": "",
                },
                required_window="1m",
            )

            self.assertIsNone(loaded)

    def test_public_simulation_base_accepts_later_same_kst_session_scan(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_same_session_simulation_base",
            PUBLIC_API_PATH,
        )
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        # This case isolates scan-clock compatibility; source changes are
        # exercised end-to-end by test_public_replay_cache_input_invalidation.
        module._public_simulation_inputs_match = lambda payload, source_rows=None, **kwargs: True
        membership = module._public_simulation_membership_identity(
            [{"code": "000001"}]
        )
        anomaly_source = {
            "mode": "unavailable_not_scored",
            "row_count": 0,
            "scoring_version": "short-loan-composite-risk-v2",
            "snapshot_id": "",
            "universe_fingerprint": "",
            "artifact_fingerprint": "",
        }
        payload = {
            "schema_version": 5,
            "max_window": "1y",
            "symbol_meta": [{"code": "000001"}],
            "replays": [{"code": "000001", "rows": [{"date": "20260825"}]}],
            "meta": {
                "universe_count": membership["count"],
                "membership_fingerprint": membership["fingerprint"],
                "simulation_filter_version": 5,
                "snapshot_scanned_at": "2026-08-26T00:16:45+09:00",
                "included_row_count": 1,
                "included_bullish_count": 1,
                "raw_row_count": 1,
                "anomaly_history_mode": anomaly_source["mode"],
                "anomaly_history_row_count": 0,
                "anomaly_scoring_version": anomaly_source["scoring_version"],
                "anomaly_snapshot_id": "",
                "anomaly_snapshot_universe_fingerprint": "",
                "anomaly_snapshot_artifact_fingerprint": "",
            },
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "simulation-base.json"
            cache_path.write_text(json.dumps(payload), encoding="utf-8")
            module._PUBLIC_SHORTTERM_SIMULATION_BASE_PATH = cache_path

            loaded = module._load_static_public_shortterm_simulation_base(
                "2026-08-26T12:18:41+09:00",
                source_meta={
                    "included_row_count": 1,
                    "included_bullish_count": 0,
                    "raw_row_count": 1,
                },
                membership_identity=membership,
                anomaly_source=anomaly_source,
                required_window="1m",
            )

            self.assertIsNotNone(loaded)

            rejected = module._load_static_public_shortterm_simulation_base(
                "2026-08-26T00:16:45+09:00",
                source_meta={
                    "included_row_count": 1,
                    "included_bullish_count": 0,
                    "raw_row_count": 1,
                },
                membership_identity=membership,
                anomaly_source=anomaly_source,
                required_window="1m",
            )

            self.assertIsNone(rejected)

    def test_public_simulation_base_rejects_cross_session_scan(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_cross_session_simulation_base",
            PUBLIC_API_PATH,
        )
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertFalse(
            module._compatible_daily_scan_timestamp(
                "2026-08-25T23:59:59+09:00",
                "2026-08-26T00:00:01+09:00",
            )
        )

    def test_public_simulation_base_rejects_changed_anomaly_snapshot_identity(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_anomaly_cache_identity",
            PUBLIC_API_PATH,
        )
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        membership = module._public_simulation_membership_identity(
            [{"code": "000001"}, {"code": "000002"}]
        )
        first_source = {
            "mode": "derived_unverified_scored",
            "row_count": 12,
            "scoring_version": "short-loan-composite-risk-v2",
            "snapshot_id": "a" * 64,
            "universe_fingerprint": membership["fingerprint"],
            "artifact_fingerprint": "b" * 64,
        }
        payload = {
            "symbol_meta": [{"code": code} for code in membership["codes"]],
            "replays": [
                {"code": code, "rows": [{"date": "20260731"}]}
                for code in membership["codes"]
            ],
            "meta": {
                "universe_count": membership["count"],
                "membership_fingerprint": membership["fingerprint"],
                "anomaly_history_mode": first_source["mode"],
                "anomaly_history_row_count": first_source["row_count"],
                "anomaly_scoring_version": first_source["scoring_version"],
                "anomaly_snapshot_id": first_source["snapshot_id"],
                "anomaly_snapshot_universe_fingerprint": first_source["universe_fingerprint"],
                "anomaly_snapshot_artifact_fingerprint": first_source["artifact_fingerprint"],
            },
        }

        self.assertTrue(
            module._public_simulation_base_matches_membership(
                payload,
                membership,
                first_source,
            )
        )
        changed_source = {
            **first_source,
            "snapshot_id": "c" * 64,
            "artifact_fingerprint": "d" * 64,
            "row_count": 13,
        }
        self.assertFalse(
            module._public_simulation_base_matches_membership(
                payload,
                membership,
                changed_source,
            )
        )
        self.assertFalse(
            module._public_simulation_base_matches_membership(
                payload,
                membership,
                {**first_source, "mode": "derived_unverified_scored", "row_count": 0},
            )
        )

    def test_invalid_anomaly_scoring_snapshot_is_not_silently_downgraded(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_invalid_anomaly_history",
            PUBLIC_API_PATH,
        )
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "anomaly-scoring.json"
            path.write_text("{not-json", encoding="utf-8")
            module._ANOMALY_SCORING_SNAPSHOT_PATH = path
            module._ANOMALY_HISTORY_SOURCE_CACHE.clear()

            with self.assertRaises(module.ApiError) as raised:
                module._anomaly_history_source({"000001"})

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.error, "invalid_anomaly_history")

    def test_valid_anomaly_scoring_snapshot_hashes_source_bytes_after_row_iteration(self) -> None:
        spec = spec_from_file_location(
            "kiwom_public_api_contract_valid_anomaly_history",
            PUBLIC_API_PATH,
        )
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        code = "000001"
        universe_fingerprint = hashlib.sha256(code.encode("ascii")).hexdigest()
        payload = {
            "snapshot": {
                "as_of_date": "2026-07-31",
                "collected_at": "2026-08-02T06:11:36+09:00",
                "source": "kiwoom_rest",
                "source_api_ids": ["ka90012", "ka20068", "ka10014"],
                "freshness_status": "fresh",
                "universe_count": 1,
                "collected_count": 1,
                "excluded_count": 0,
                "calculation_version": "kiwoom-rest-anomaly-v2",
                "snapshot_id": "a" * 64,
                "universe_fingerprint": universe_fingerprint,
                "scoring_row_count": 1,
                "loan_collected_count": 1,
            },
            "rows": [
                {
                    "code": code,
                    "name": "Test",
                    "short_component_status": "observed",
                    "loan_component_status": "observed",
                    "net_short_component_status": "not_collected",
                    "risk_policy_version": "short-loan-composite-risk-v2",
                    "short_trade_ratio": 12.0,
                    "short_trade_ratio_5d": 10.0,
                    "short_trade_ratio_20d": None,
                    "net_short_balance_ratio": None,
                    "net_short_balance_change_5d_pct": None,
                    "net_short_as_of_date": None,
                    "loan_change_5d_pct": None,
                    "anomaly_risk_score": 1.0,
                    "anomaly_risk_coverage_ratio": 0.68,
                    "anomaly_risk_confidence": "partial",
                    "history": [
                        {
                            "date": "2026-07-31",
                            "short_trade_ratio": 12.0,
                            "loan_change_5d_pct": None,
                        }
                    ],
                }
            ],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "anomaly-scoring.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            raw_bytes = path.read_bytes()
            module._ANOMALY_SCORING_SNAPSHOT_PATH = path
            module._ANOMALY_HISTORY_SOURCE_CACHE.clear()

            source = module._anomaly_history_source({code})

        self.assertEqual(source["row_count"], 1)
        self.assertEqual(source["mode"], "derived_unverified_scored")
        self.assertEqual(
            source["artifact_fingerprint"],
            hashlib.sha256(raw_bytes).hexdigest(),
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
                "ma120": 120000.0,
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
