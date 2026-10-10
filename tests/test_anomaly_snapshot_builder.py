from __future__ import annotations

import tempfile
import unittest
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from domains.anomaly.scoring_policy import build_anomaly_risk_by_code
from domains.anomaly.rest_snapshot_application import (
    AnomalyCollectionPolicy,
    _short_history_payload,
    build_rest_anomaly_summary,
    validate_anomaly_scoring_snapshot,
    validate_anomaly_summary,
    write_anomaly_scoring_snapshot_atomic,
    write_anomaly_summary_atomic,
)
from scripts import refresh_public_anomaly_via_rest as anomaly_refresh
from shared.models import SymbolMeta


class _FakeAnomalyClient:
    def get_lending_market_snapshot(self, date: str, market_type: str) -> list[dict]:
        if date != "20260714":
            return []
        suffix = "0" if market_type == "001" else "1"
        return [
            {
                "stk_cd": f"00000{suffix}",
                "stk_nm": f"테스트{suffix}",
                "dbrt_trde_cntrcnt": "300",
                "dbrt_trde_rpy": "120",
                "rmnd": "1500",
                "remn_amt": "100",
            }
        ]
    def get_lending_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        return [
            {"dt": "20260714", "dbrt_trde_rpy": "120", "rmnd": "1500"},
            {"dt": "20260713", "dbrt_trde_rpy": "80", "rmnd": "1450"},
            {"dt": "20260710", "dbrt_trde_rpy": "70", "rmnd": "1400"},
            {"dt": "20260709", "dbrt_trde_rpy": "60", "rmnd": "1350"},
            {"dt": "20260708", "dbrt_trde_rpy": "50", "rmnd": "1300"},
            {"dt": "20260707", "dbrt_trde_rpy": "40", "rmnd": "1200"},
        ]

    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        return [
            {"dt": "20260714", "close_pric": "12000", "trde_qty": "2000", "shrts_qty": "240", "trde_wght": "12.0", "shrts_trde_prica": "2880", "shrts_avg_pric": "12000"},
            {"dt": "20260713", "close_pric": "11800", "trde_qty": "1000", "shrts_qty": "50", "trde_wght": "5.0", "shrts_trde_prica": "590", "shrts_avg_pric": "11800"},
            {"dt": "20260710", "close_pric": "11600", "trde_qty": "1000", "shrts_qty": "40", "trde_wght": "4.0", "shrts_trde_prica": "464", "shrts_avg_pric": "11600"},
            {"dt": "20260709", "close_pric": "11400", "trde_qty": "1000", "shrts_qty": "30", "trde_wght": "3.0", "shrts_trde_prica": "342", "shrts_avg_pric": "11400"},
            {"dt": "20260708", "close_pric": "11200", "trde_qty": "1000", "shrts_qty": "20", "trde_wght": "2.0", "shrts_trde_prica": "224", "shrts_avg_pric": "11200"},
            {"dt": "20260707", "close_pric": "11000", "trde_qty": "1000", "shrts_qty": "10", "trde_wght": "1.0", "shrts_trde_prica": "110", "shrts_avg_pric": "11000"},
        ]

    def get_daily_trade_details(self, code: str, base_date: str) -> list[dict]:
        return [
            {"dt": "20260714", "trde_prica": "24"},
            {"dt": "20260713", "trde_prica": "12"},
            {"dt": "20260710", "trde_prica": "12"},
            {"dt": "20260709", "trde_prica": "11"},
            {"dt": "20260708", "trde_prica": "11"},
            {"dt": "20260707", "trde_prica": "11"},
        ]


class _MissingCoreShortMetricClient(_FakeAnomalyClient):
    def __init__(self) -> None:
        self.short_call_count = 0

    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        self.short_call_count += 1
        rows = super().get_short_sale_trend(code, start_date, end_date)
        rows[0] = {**rows[0], "trde_wght": ""}
        return rows


class _RefreshesInvalidShortMetricClient(_FakeAnomalyClient):
    def __init__(self) -> None:
        self.short_calls_by_code: dict[str, int] = {}

    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        call_count = self.short_calls_by_code.get(code, 0) + 1
        self.short_calls_by_code[code] = call_count
        rows = super().get_short_sale_trend(code, start_date, end_date)
        if code == "000000" and call_count == 1:
            rows[0] = {**rows[0], "trde_wght": ""}
        return rows


class _TransportFailureShortClient(_FakeAnomalyClient):
    def __init__(self) -> None:
        self.short_call_count = 0

    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        self.short_call_count += 1
        raise RuntimeError("transport failed after its own retries")


class _StaleShortMetricClient(_FakeAnomalyClient):
    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        rows = super().get_short_sale_trend(code, start_date, end_date)
        for index, row in enumerate(rows):
            row["dt"] = f"202606{20 - index:02d}"
        return rows


class _StaleLendingMetricClient(_FakeAnomalyClient):
    def get_lending_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        rows = super().get_lending_trend(code, start_date, end_date)
        for index, row in enumerate(rows):
            row["dt"] = f"202606{20 - index:02d}"
        return rows


class _ZeroBaselineLendingMetricClient(_FakeAnomalyClient):
    def get_lending_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        rows = super().get_lending_trend(code, start_date, end_date)
        rows[-1] = {**rows[-1], "rmnd": "0"}
        return rows


class _UnadjustedCorporateActionPriceClient(_FakeAnomalyClient):
    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        rows = super().get_short_sale_trend(code, start_date, end_date)
        rows[0] = {**rows[0], "close_pric": "125127"}
        rows[4] = {**rows[4], "close_pric": "10000"}
        return rows


class _PartialLendingSnapshotClient(_FakeAnomalyClient):
    def get_lending_market_snapshot(self, date: str, market_type: str) -> list[dict]:
        rows = super().get_lending_market_snapshot(date, market_type)
        if rows and market_type == "101":
            rows[0] = {**rows[0], "stk_cd": "999999"}
        return rows


class _OneMissingShortRowClient(_FakeAnomalyClient):
    def get_lending_market_snapshot(self, date: str, market_type: str) -> list[dict]:
        if date != "20260714":
            return []
        start = 0 if market_type == "001" else 5
        return [
            {
                "stk_cd": f"{index:06d}",
                "stk_nm": f"테스트{index}",
                "dbrt_trde_cntrcnt": "300",
                "dbrt_trde_rpy": "120",
                "rmnd": "1500",
                "remn_amt": "100",
            }
            for index in range(start, start + 5)
        ]

    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        rows = super().get_short_sale_trend(code, start_date, end_date)
        if code == "000009":
            rows[0] = {**rows[0], "trde_wght": ""}
        return rows


class _OneMissingLendingRowClient(_OneMissingShortRowClient):
    def __init__(self) -> None:
        self.lending_calls: list[str] = []

    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        return _FakeAnomalyClient.get_short_sale_trend(self, code, start_date, end_date)

    def get_lending_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        self.lending_calls.append(code)
        if code == "000009":
            raise RuntimeError("lending history unavailable")
        return super().get_lending_trend(code, start_date, end_date)


def _policy(expected_count: int, **overrides) -> AnomalyCollectionPolicy:
    values = {
        "top_n": 10,
        "loan_candidate_limit": expected_count,
        "minimum_loan_candidate_count": expected_count,
        "expected_universe_count": expected_count,
        "max_lookback_calendar_days": 10,
    }
    values.update(overrides)
    return AnomalyCollectionPolicy(**values)


def _valid_summary_payload() -> dict:
    return {
        "snapshot": {
            "as_of_date": "2026-07-14",
            "collected_at": "2026-07-15T06:20:00+09:00",
            "source_note": "키움 REST 전일 기준",
            "source": "kiwoom_rest",
            "source_api_ids": ["ka90012", "ka20068", "ka10014"],
            "freshness_status": "fresh",
            "universe_count": 1,
            "collected_count": 1,
            "excluded_count": 0,
            "calculation_version": "kiwoom-rest-anomaly-v1",
        },
        "loan_pressure": [
            {
                "code": "000000",
                "name": "테스트0",
                "loan_balance": 1500,
                "loan_change_5d_pct": 25.0,
                "loan_repayment_qty": 120,
                "price_change_5d_pct": 9.09,
                "status": "대차 증가",
                "summary_line": "대차잔고 1,500주 · 5일 +25.0% · 당일 상환 120주",
            }
        ],
        "short_pressure": [
            {
                "code": "000000",
                "name": "테스트0",
                "short_trade_qty": 240,
                "short_trade_ratio": 12.0,
                "volume_ratio": 2.0,
                "price_change_5d_pct": 9.09,
                "status": "거래 비중 높음",
                "summary_line": "공매도 240주 · 거래 비중 12.0% · 거래배수 2.0",
            }
        ],
    }


class RestAnomalySummaryTest(unittest.TestCase):
    def test_empty_short_responses_publish_but_request_failures_remain_diagnostic(self) -> None:
        class _EmptyClient(_FakeAnomalyClient):
            def get_short_sale_trend(self, *args) -> list[dict]:
                return []

        class _MixedClient(_EmptyClient):
            def get_short_sale_trend(self, code: str, *args) -> list[dict]:
                if code == "000001":
                    raise RuntimeError("request failed")
                return []

        symbols = [SymbolMeta(code=f"{i:06d}", name=f"Test {i}", market="KOSPI") for i in range(2)]
        for client, reasons in (
            (_EmptyClient(), ["missing_or_stale_short_history", "missing_or_stale_short_history"]),
            (_MixedClient(), ["missing_or_stale_short_history", "request failed"]),
        ):
            diagnostics: list[dict] = []
            summary = build_rest_anomaly_summary(
                client, symbols, end_date="20260715", policy=_policy(2), diagnostic_callback=diagnostics.append,
            )
            self.assertEqual(summary["snapshot"]["collected_count"], 0)
            self.assertEqual(summary["short_pressure"], [])
            self.assertEqual([row["reason"] for row in diagnostics], reasons)
            self.assertTrue(all(row["anomaly_risk_score"] is None for row in summary["risk_pressure"]))

    def test_sparse_short_observations_do_not_block_public_or_operator_rows(self) -> None:
        class _SparseClient(_OneMissingShortRowClient):
            def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
                return _FakeAnomalyClient.get_short_sale_trend(self, code, start_date, end_date) if code == "000000" else []

        symbols = [SymbolMeta(code=f"{i:06d}", name=f"Test {i}", market="KOSPI") for i in range(10)]
        scoring: list[dict] = []
        diagnostics: list[dict] = []
        summary = build_rest_anomaly_summary(
            _SparseClient(), symbols, end_date="20260715", policy=_policy(10),
            scoring_snapshot_callback=scoring.append, diagnostic_callback=diagnostics.append,
        )
        self.assertEqual(summary["snapshot"]["collected_count"], 1)
        self.assertEqual(summary["snapshot"]["excluded_count"], 9)
        validate_anomaly_summary(summary, expected_universe_count=10)
        risk = build_anomaly_risk_by_code(scoring[0], expected_codes={s.code for s in symbols}, today=date(2026, 7, 14))
        self.assertIsNotNone(risk["000000"]["anomaly_risk_score"])
        self.assertNotIn("000009", risk)  # No invented risk score or loan-only penalty.
        self.assertEqual(summary["risk_pressure"][-1]["short_component_status"], "missing")
        self.assertTrue(all(row["row_count"] == 0 and row["latest_date"] is None for row in diagnostics))

        scoring[0]["snapshot"].update(collected_count=2, excluded_count=8)
        with self.assertRaisesRegex(ValueError, "does not match observed rows"):
            validate_anomaly_scoring_snapshot(scoring[0])

    def test_explicit_numeric_zero_is_observed_not_missing(self) -> None:
        class _ZeroClient(_FakeAnomalyClient):
            def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
                rows = super().get_short_sale_trend(code, start_date, end_date)
                rows[0].update(shrts_qty=0, trde_wght=0)
                return rows

        summary = build_rest_anomaly_summary(
            _ZeroClient(), [SymbolMeta(code="000000", name="Test", market="KOSPI")],
            end_date="20260715", policy=_policy(1),
        )
        self.assertEqual(summary["snapshot"]["collected_count"], 1)
        self.assertEqual(summary["risk_pressure"][0]["short_trade_qty"], 0)
        self.assertEqual(summary["risk_pressure"][0]["short_component_status"], "observed")

    def test_authentication_failure_is_not_treated_as_absent_short_data(self) -> None:
        from domains.market_data.kiwoom_rest_client import KiwoomRestAuthenticationError

        class _AuthFailureClient(_FakeAnomalyClient):
            def get_short_sale_trend(self, *args) -> list[dict]:
                raise KiwoomRestAuthenticationError("token rejected")

        with self.assertRaises(KiwoomRestAuthenticationError):
            build_rest_anomaly_summary(
                _AuthFailureClient(), [SymbolMeta(code="000000", name="Test", market="KOSPI")],
                end_date="20260715", policy=_policy(1),
            )

    def test_short_history_derives_value_ratio_prior_40_day_multiple_and_average_price(self) -> None:
        first = date(2026, 5, 1)
        rows = []
        total_trade_values: dict[str, int] = {}
        for index in range(41):
            compact = (first + timedelta(days=index)).strftime("%Y%m%d")
            current = index == 40
            rows.append(
                {
                    "dt": compact,
                    "shrts_qty": "30" if current else "10",
                    "trde_wght": "30" if current else "10",
                    "shrts_trde_prica": "300" if current else "100",
                    "shrts_avg_pric": "12000" if current else "10000",
                }
            )
            total_trade_values[compact] = 1_000_000

        latest = _short_history_payload(
            rows,
            total_trade_values_by_date=total_trade_values,
        )[-1]

        self.assertEqual(latest["short_trade_value_krw"], 300_000)
        self.assertEqual(latest["short_trade_value_ratio"], 30.0)
        self.assertEqual(latest["short_trade_value_40d_avg_krw"], 100_000)
        self.assertEqual(latest["short_trade_value_40d_multiple"], 3.0)
        self.assertEqual(latest["short_avg_price_krw"], 12_000)

    def test_short_history_sums_complete_five_and_twenty_session_quantities(self) -> None:
        rows = [
            {
                "dt": f"202607{day:02d}",
                "shrts_qty": str(day),
                "trde_wght": str(day),
            }
            for day in range(1, 21)
        ]

        latest = _short_history_payload(rows)[-1]

        self.assertEqual(latest["short_trade_qty_5d"], 90)
        self.assertEqual(latest["short_trade_qty_20d"], 210)

    def test_cli_defaults_to_latest_completed_krx_session(self) -> None:
        with mock.patch.object(sys, "argv", ["refresh_public_anomaly_via_rest.py"]), mock.patch.object(
            anomaly_refresh,
            "latest_completed_session_date",
            return_value="20260731",
        ) as latest_session:
            args = anomaly_refresh.parse_args()

        self.assertEqual(args.end_date, "20260731")
        latest_session.assert_called_once()

    def test_summary_uses_only_verified_rest_fields(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="테스트0", market="KOSPI"),
            SymbolMeta(code="000001", name="테스트1", market="KOSDAQ"),
        ]
        summary = build_rest_anomaly_summary(
            _FakeAnomalyClient(),
            symbols,
            end_date="20260715",
            policy=_policy(2),
        )

        self.assertEqual(summary["snapshot"]["as_of_date"], "2026-07-14")
        self.assertEqual(summary["snapshot"]["source"], "kiwoom_rest")
        self.assertEqual(
            summary["snapshot"]["source_api_ids"],
            ["ka90012", "ka20068", "ka10014", "ka10015"],
        )
        self.assertEqual(summary["snapshot"]["calculation_version"], "kiwoom-rest-anomaly-v3")
        self.assertEqual(summary["snapshot"]["freshness_status"], "fresh")
        self.assertEqual(summary["snapshot"]["universe_count"], 2)
        self.assertEqual(len(summary["loan_pressure"]), 2)
        self.assertEqual(len(summary["short_pressure"]), 2)
        self.assertNotIn("news", summary)
        self.assertNotIn("short_balance_ratio", summary["short_pressure"][0])
        self.assertEqual(summary["loan_pressure"][0]["loan_repayment_qty"], 120)
        self.assertAlmostEqual(summary["loan_pressure"][0]["loan_change_5d_pct"], 25.0)
        self.assertEqual(summary["short_pressure"][0]["short_trade_qty"], 240)
        self.assertEqual(summary["short_pressure"][0]["short_trade_qty_5d"], 380)
        self.assertIsNone(summary["short_pressure"][0]["short_trade_qty_20d"])
        self.assertAlmostEqual(summary["short_pressure"][0]["short_trade_ratio"], 12.0)
        self.assertAlmostEqual(summary["short_pressure"][0]["short_trade_ratio_5d"], 5.2)
        self.assertIsNone(summary["short_pressure"][0]["short_trade_ratio_20d"])
        self.assertEqual(summary["short_pressure"][0]["short_trade_value_krw"], 2_880_000)
        self.assertEqual(summary["short_pressure"][0]["short_trade_value_ratio"], 12.0)
        self.assertIsNone(summary["short_pressure"][0]["short_trade_value_40d_avg_krw"])
        self.assertIsNone(summary["short_pressure"][0]["short_trade_value_40d_multiple"])
        self.assertEqual(summary["short_pressure"][0]["short_avg_price_krw"], 12_000)
        self.assertEqual(
            summary["short_pressure"][0]["risk_policy_version"],
            "short-value-loan-composite-risk-v3",
        )
        self.assertIsNotNone(summary["short_pressure"][0]["anomaly_risk_score"])
        self.assertAlmostEqual(summary["short_pressure"][0]["volume_ratio"], 2.0)
        self.assertAlmostEqual(summary["short_pressure"][0]["price_change_5d_pct"], 9.09, places=2)
        self.assertNotIn("숏커버", summary["short_pressure"][0]["summary_line"])

    def test_validators_reject_cross_version_policy_and_fabricated_net_short(self) -> None:
        symbols = [SymbolMeta(code="000000", name="테스트0", market="KOSPI")]
        scoring_snapshots: list[dict] = []
        summary = build_rest_anomaly_summary(
            _FakeAnomalyClient(),
            symbols,
            end_date="20260715",
            policy=_policy(1),
            scoring_snapshot_callback=scoring_snapshots.append,
        )

        cross_version_summary = json.loads(json.dumps(summary))
        cross_version_summary["snapshot"]["calculation_version"] = "kiwoom-rest-anomaly-v2"
        cross_version_summary["snapshot"]["source_api_ids"] = ["ka90012", "ka20068", "ka10014"]
        with self.assertRaisesRegex(ValueError, "risk policy does not match calculation version"):
            validate_anomaly_summary(cross_version_summary)

        v1_with_v3_policy = _valid_summary_payload()
        v1_with_v3_policy["short_pressure"][0].update(
            {
                "risk_policy_version": "short-value-loan-composite-risk-v3",
                "short_trade_value_ratio": 25.0,
            }
        )
        with self.assertRaisesRegex(ValueError, "v1 risk policy is invalid"):
            validate_anomaly_summary(v1_with_v3_policy)

        fabricated_summary = json.loads(json.dumps(summary))
        fabricated_summary["risk_pressure"][0]["net_short_component_status"] = "observed"
        fabricated_summary["risk_pressure"][0]["net_short_balance_ratio"] = 0.25
        with self.assertRaisesRegex(ValueError, "net short component must be not_collected"):
            validate_anomaly_summary(fabricated_summary)

        scoring = scoring_snapshots[0]
        cross_version_scoring = json.loads(json.dumps(scoring))
        cross_version_scoring["snapshot"]["calculation_version"] = "kiwoom-rest-anomaly-v2"
        cross_version_scoring["snapshot"]["source_api_ids"] = ["ka90012", "ka20068", "ka10014"]
        with self.assertRaisesRegex(ValueError, "risk policy does not match calculation version"):
            validate_anomaly_scoring_snapshot(cross_version_scoring)

        v1_with_v3_scoring = json.loads(json.dumps(scoring))
        v1_with_v3_scoring["snapshot"]["calculation_version"] = "kiwoom-rest-anomaly-v1"
        v1_with_v3_scoring["snapshot"]["source_api_ids"] = ["ka90012", "ka20068", "ka10014"]
        with self.assertRaisesRegex(ValueError, "v1 risk policy is invalid"):
            validate_anomaly_scoring_snapshot(v1_with_v3_scoring)

        fabricated_scoring = json.loads(json.dumps(scoring))
        fabricated_scoring["rows"][0]["net_short_component_status"] = "observed"
        fabricated_scoring["rows"][0]["net_short_balance_ratio"] = 0.25
        fabricated_scoring["rows"][0]["net_short_as_of_date"] = "2026-07-14"
        with self.assertRaisesRegex(ValueError, "net short component must be not_collected"):
            validate_anomaly_scoring_snapshot(fabricated_scoring)

        fabricated_history = json.loads(json.dumps(scoring))
        fabricated_history["rows"][0]["history"][0]["net_short_balance_ratio"] = 0.25
        fabricated_history["rows"][0]["history"][0]["net_short_as_of_date"] = "2026-07-14"
        with self.assertRaisesRegex(ValueError, "history net short values must be null"):
            validate_anomaly_scoring_snapshot(fabricated_history)

        unsupported_history = json.loads(json.dumps(scoring))
        unsupported_history["rows"][0]["history"][0]["short_overheat_designated"] = True
        unsupported_history["rows"][0]["history"][0]["short_overheat_component_status"] = "observed"
        with self.assertRaisesRegex(ValueError, "history contains unsupported fields"):
            validate_anomaly_scoring_snapshot(unsupported_history)

    def test_unadjusted_four_digit_price_change_is_published_as_missing(self) -> None:
        symbols = [SymbolMeta(code="000000", name="Corporate action", market="KOSPI")]

        summary = build_rest_anomaly_summary(
            _UnadjustedCorporateActionPriceClient(),
            symbols,
            end_date="20260715",
            policy=_policy(1),
        )

        self.assertIsNone(summary["short_pressure"][0]["price_change_5d_pct"])
        self.assertIsNone(summary["loan_pressure"][0]["price_change_5d_pct"])
        self.assertIsNotNone(summary["short_pressure"][0]["anomaly_risk_score"])

    def test_private_scoring_snapshot_keeps_rows_outside_public_top_n(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="Test 0", market="KOSPI"),
            SymbolMeta(code="000001", name="Test 1", market="KOSDAQ"),
        ]
        scoring_snapshots: list[dict] = []

        summary = build_rest_anomaly_summary(
            _FakeAnomalyClient(),
            symbols,
            end_date="20260715",
            policy=_policy(2, top_n=1),
            scoring_snapshot_callback=scoring_snapshots.append,
        )

        self.assertEqual(len(summary["short_pressure"]), 1)
        self.assertEqual(len(summary["loan_pressure"]), 1)
        self.assertEqual(len(summary["risk_pressure"]), 2)
        self.assertEqual(
            {row["code"] for row in summary["risk_pressure"]},
            {"000000", "000001"},
        )
        self.assertTrue(all("history" not in row for row in summary["risk_pressure"]))
        self.assertTrue(all(row["short_component_status"] == "observed" for row in summary["risk_pressure"]))
        self.assertTrue(all(row["loan_balance"] == 1500 for row in summary["risk_pressure"]))
        self.assertEqual(len(scoring_snapshots), 1)
        self.assertEqual(len(scoring_snapshots[0]["rows"]), 2)
        scoring_row = scoring_snapshots[0]["rows"][0]
        self.assertEqual(scoring_row["risk_policy_version"], "short-value-loan-composite-risk-v3")
        self.assertAlmostEqual(scoring_row["short_trade_ratio_5d"], 5.2)
        self.assertIsNone(scoring_row["short_trade_ratio_20d"])
        self.assertEqual(scoring_row["net_short_component_status"], "not_collected")
        self.assertIsNone(scoring_row["net_short_balance_ratio"])
        self.assertEqual(
            [item["date"] for item in scoring_row["history"]],
            sorted(item["date"] for item in scoring_row["history"]),
        )
        self.assertEqual(scoring_row["history"][-1]["short_trade_ratio"], 12.0)
        self.assertAlmostEqual(scoring_row["history"][-1]["short_trade_ratio_5d"], 5.2)
        self.assertEqual(scoring_row["history"][-1]["short_trade_qty_5d"], 380)
        self.assertIsNone(scoring_row["history"][-1]["short_trade_qty_20d"])
        validate_anomaly_scoring_snapshot(
            scoring_snapshots[0],
            expected_codes={"000000", "000001"},
        )
        runtime_risk = build_anomaly_risk_by_code(
            scoring_snapshots[0],
            expected_codes={"000000", "000001"},
            today=date(2026, 7, 15),
        )
        self.assertEqual(
            runtime_risk[scoring_row["code"]]["anomaly_source_risk_policy_version"],
            "short-value-loan-composite-risk-v3",
        )
        self.assertEqual(
            runtime_risk[scoring_row["code"]]["risk_policy_version"],
            "short-value-loan-composite-risk-v3",
        )
        self.assertNotEqual(
            runtime_risk[scoring_row["code"]]["anomaly_risk_confidence"],
            "legacy",
        )
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "anomaly_scoring.json"
            write_anomaly_scoring_snapshot_atomic(target, scoring_snapshots[0])
            self.assertTrue(target.is_file())

    def test_v2_full_universe_keeps_missing_short_rows_as_null_not_zero(self) -> None:
        symbols = [
            SymbolMeta(code=f"{index:06d}", name=f"테스트{index}", market="KOSPI")
            for index in range(10)
        ]

        summary = build_rest_anomaly_summary(
            _OneMissingShortRowClient(),
            symbols,
            end_date="20260715",
            policy=_policy(10, top_n=1),
        )

        self.assertEqual(len(summary["risk_pressure"]), 10)
        missing = next(row for row in summary["risk_pressure"] if row["code"] == "000009")
        self.assertIsNone(missing["anomaly_risk_score"])
        self.assertEqual(missing["short_component_status"], "missing")
        self.assertEqual(missing["loan_balance"], 1500)
        self.assertNotIn("history", missing)
        validate_anomaly_summary(summary, expected_universe_count=10)

    def test_default_lending_history_attempts_every_dynamic_universe_symbol(self) -> None:
        symbols = [
            SymbolMeta(code=f"{index:06d}", name=f"Test {index}", market="KOSPI")
            for index in range(10)
        ]
        diagnostics: list[dict] = []
        scoring_snapshots: list[dict] = []
        client = _OneMissingLendingRowClient()

        summary = build_rest_anomaly_summary(
            client,
            symbols,
            end_date="20260715",
            policy=AnomalyCollectionPolicy(
                top_n=1,
                expected_universe_count=len(symbols),
                min_loan_coverage_ratio=0.90,
            ),
            diagnostic_callback=diagnostics.append,
            scoring_snapshot_callback=scoring_snapshots.append,
        )

        self.assertEqual(set(client.lending_calls), {f"{index:06d}" for index in range(10)})
        self.assertEqual(len(client.lending_calls), 10)
        self.assertEqual(scoring_snapshots[0]["snapshot"]["loan_collected_count"], 9)
        missing = next(row for row in summary["risk_pressure"] if row["code"] == "000009")
        self.assertEqual(missing["loan_component_status"], "not_collected")
        self.assertIsNone(missing["loan_change_5d_pct"])
        self.assertEqual(
            [item["api_id"] for item in diagnostics if item["code"] == "000009"],
            ["ka20068"],
        )

    def test_default_lending_history_keeps_publish_minimum_coverage(self) -> None:
        class _TwoMissingLendingRowsClient(_OneMissingLendingRowClient):
            def get_lending_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
                self.lending_calls.append(code)
                if code in {"000008", "000009"}:
                    raise RuntimeError("lending history unavailable")
                return _FakeAnomalyClient.get_lending_trend(self, code, start_date, end_date)

        symbols = [
            SymbolMeta(code=f"{index:06d}", name=f"Test {index}", market="KOSPI")
            for index in range(10)
        ]
        client = _TwoMissingLendingRowsClient()

        with self.assertRaisesRegex(
            RuntimeError,
            r"ka20068 coverage below threshold: collected=8 candidates=10 required_ratio=0.90 required_count=9",
        ):
            build_rest_anomaly_summary(
                client,
                symbols,
                end_date="20260715",
                policy=AnomalyCollectionPolicy(
                    expected_universe_count=len(symbols),
                    min_loan_coverage_ratio=0.90,
                ),
            )

        self.assertEqual(len(client.lending_calls), 10)

    def test_missing_core_short_metric_fails_closed(self) -> None:
        symbols = [SymbolMeta(code="000000", name="테스트0", market="KOSPI")]
        diagnostics: list[dict] = []
        client = _MissingCoreShortMetricClient()

        with self.assertRaisesRegex(RuntimeError, "no verified data or absence response"):
            build_rest_anomaly_summary(
                client,
                symbols,
                end_date="20260715",
                policy=_policy(1, min_short_coverage_ratio=1.0),
                diagnostic_callback=diagnostics.append,
            )

        self.assertEqual(diagnostics[0]["code"], "000000")
        self.assertEqual(diagnostics[0]["api_id"], "ka10014")
        self.assertEqual(diagnostics[0]["reason"], "invalid_short_metrics")
        self.assertEqual(diagnostics[0]["retry_count"], 0)
        self.assertEqual(diagnostics[0]["logical_refresh_count"], 1)
        self.assertEqual(client.short_call_count, 2)

    def test_invalid_short_metric_refreshes_only_the_failed_symbol_once(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="테스트0", market="KOSPI"),
            SymbolMeta(code="000001", name="테스트1", market="KOSDAQ"),
        ]
        diagnostics: list[dict] = []
        client = _RefreshesInvalidShortMetricClient()

        summary = build_rest_anomaly_summary(
            client,
            symbols,
            end_date="20260715",
            policy=_policy(2),
            diagnostic_callback=diagnostics.append,
        )

        self.assertEqual(summary["snapshot"]["collected_count"], 2)
        self.assertEqual(client.short_calls_by_code, {"000000": 2, "000001": 1})
        self.assertEqual(diagnostics, [])

    def test_transport_failure_does_not_trigger_a_logical_refresh(self) -> None:
        client = _TransportFailureShortClient()
        diagnostics: list[dict] = []

        with self.assertRaisesRegex(RuntimeError, "no verified data or absence response"):
            build_rest_anomaly_summary(
                client,
                [SymbolMeta(code="000000", name="테스트0", market="KOSPI")],
                end_date="20260715",
                policy=_policy(1, min_short_coverage_ratio=1.0),
                diagnostic_callback=diagnostics.append,
            )

        self.assertEqual(client.short_call_count, 1)
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(diagnostics[0]["logical_refresh_count"], 0)

    def test_partial_lending_snapshot_fails_before_trend_collection(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="테스트0", market="KOSPI"),
            SymbolMeta(code="000001", name="테스트1", market="KOSDAQ"),
        ]

        with self.assertRaisesRegex(RuntimeError, "ka90012 candidate coverage below minimum"):
            build_rest_anomaly_summary(
                _PartialLendingSnapshotClient(),
                symbols,
                end_date="20260715",
                policy=_policy(2),
            )

    def test_all_stale_short_rows_publish_as_absent_without_fabricated_metrics(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="테스트0", market="KOSPI"),
            SymbolMeta(code="000001", name="테스트1", market="KOSDAQ"),
        ]

        diagnostics: list[dict] = []
        scoring: list[dict] = []
        summary = build_rest_anomaly_summary(
            _StaleShortMetricClient(), symbols, end_date="20260715",
            policy=_policy(2, max_source_row_age_calendar_days=4),
            diagnostic_callback=diagnostics.append, scoring_snapshot_callback=scoring.append,
        )
        self.assertEqual(summary["snapshot"]["collected_count"], 0)
        self.assertEqual(summary["short_pressure"], [])
        self.assertEqual(len(summary["risk_pressure"]), 2)
        self.assertTrue(all(row["short_trade_qty"] is None and row["anomaly_risk_score"] is None for row in summary["risk_pressure"]))
        self.assertTrue(all(row["latest_date"] == "20260620" for row in diagnostics))
        self.assertTrue(all(row["history"] == [] for row in scoring[0]["rows"]))
        validate_anomaly_summary(summary, expected_universe_count=2)
        risk = build_anomaly_risk_by_code(scoring[0], expected_codes={s.code for s in symbols}, today=date(2026, 7, 14))
        self.assertEqual(risk, {})  # Absent evidence creates no scoring overlay.

    def test_stale_lending_rows_do_not_receive_a_fresh_snapshot_date(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="테스트0", market="KOSPI"),
            SymbolMeta(code="000001", name="테스트1", market="KOSDAQ"),
        ]

        with self.assertRaisesRegex(RuntimeError, "ka20068 coverage below threshold"):
            build_rest_anomaly_summary(
                _StaleLendingMetricClient(),
                symbols,
                end_date="20260715",
                policy=_policy(2, max_source_row_age_calendar_days=4),
            )

    def test_zero_lending_baseline_keeps_observed_balance_with_undefined_change(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="Test 0", market="KOSPI"),
            SymbolMeta(code="000001", name="Test 1", market="KOSDAQ"),
        ]
        scoring_snapshots: list[dict] = []

        summary = build_rest_anomaly_summary(
            _ZeroBaselineLendingMetricClient(),
            symbols,
            end_date="20260715",
            policy=_policy(2),
            scoring_snapshot_callback=scoring_snapshots.append,
        )

        self.assertTrue(
            all(row["loan_component_status"] == "observed" for row in summary["risk_pressure"])
        )
        self.assertTrue(all(row["loan_balance"] == 1500 for row in summary["risk_pressure"]))
        self.assertTrue(all(row["loan_change_5d_pct"] is None for row in summary["risk_pressure"]))
        validate_anomaly_summary(summary, expected_universe_count=2)

        scoring = scoring_snapshots[0]
        self.assertTrue(all(row["loan_component_status"] == "observed" for row in scoring["rows"]))
        self.assertTrue(all(row["loan_change_5d_pct"] is None for row in scoring["rows"]))
        validate_anomaly_scoring_snapshot(
            scoring,
            expected_codes={"000000", "000001"},
        )
        runtime_risk = build_anomaly_risk_by_code(
            scoring,
            expected_codes={"000000", "000001"},
            today=date(2026, 7, 15),
        )
        self.assertTrue(all(row["loan_risk_score"] == 0.0 for row in runtime_risk.values()))
        self.assertTrue(
            all("loan_balance_pressure" not in row["anomaly_risk_flags"] for row in runtime_risk.values())
        )

    def test_v2_validator_rejects_inconsistent_loan_component_values(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="Test 0", market="KOSPI"),
            SymbolMeta(code="000001", name="Test 1", market="KOSDAQ"),
        ]
        scoring_snapshots: list[dict] = []
        summary = build_rest_anomaly_summary(
            _FakeAnomalyClient(),
            symbols,
            end_date="20260715",
            policy=_policy(2),
            scoring_snapshot_callback=scoring_snapshots.append,
        )

        summary["risk_pressure"][0]["loan_component_status"] = "not_collected"
        with self.assertRaisesRegex(ValueError, "must not contain five-day change"):
            validate_anomaly_summary(summary, expected_universe_count=2)

        summary["risk_pressure"][0]["loan_component_status"] = "observed"
        summary["risk_pressure"][0]["loan_balance"] = None
        with self.assertRaisesRegex(ValueError, "requires a non-negative balance"):
            validate_anomaly_summary(summary, expected_universe_count=2)

        scoring_snapshots[0]["rows"][0]["loan_component_status"] = "not_collected"
        with self.assertRaisesRegex(ValueError, "must not contain five-day change"):
            validate_anomaly_scoring_snapshot(
                scoring_snapshots[0],
                expected_codes={"000000", "000001"},
            )

    def test_duplicate_or_wrong_sized_universe_fails_before_rest_calls(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="테스트0", market="KOSPI"),
            SymbolMeta(code="000000", name="중복", market="KOSPI"),
        ]

        with self.assertRaisesRegex(RuntimeError, "unique six-digit"):
            build_rest_anomaly_summary(
                _FakeAnomalyClient(),
                symbols,
                end_date="20260715",
                policy=_policy(2),
            )

    def test_limit_requires_explicit_non_production_output(self) -> None:
        production = anomaly_refresh.ROOT / "cache" / "public_anomaly_summary.json"

        with self.assertRaisesRegex(RuntimeError, "requires an explicit non-production --output"):
            anomaly_refresh._resolve_output_path(None, limit=1)
        with self.assertRaisesRegex(RuntimeError, "must not target the production anomaly cache"):
            anomaly_refresh._resolve_output_path(production, limit=1)

        smoke_output = anomaly_refresh.ROOT / "tmp" / "anomaly-smoke.json"
        self.assertEqual(
            anomaly_refresh._resolve_output_path(smoke_output, limit=1),
            smoke_output.resolve(),
        )

    def test_production_output_rejects_explicit_lending_candidate_limit(self) -> None:
        args = SimpleNamespace(
            output=None,
            limit=0,
            universe_path=anomaly_refresh.TRADABLE_CORE_REFERENCE_PATH,
            expected_count=len(
                anomaly_refresh._load_collection_universe(
                    anomaly_refresh.TRADABLE_CORE_REFERENCE_PATH
                )
            ),
            loan_candidate_limit=1,
        )

        with mock.patch.object(anomaly_refresh, "parse_args", return_value=args), self.assertRaisesRegex(
            RuntimeError,
            "complete active common universe",
        ):
            anomaly_refresh.main()

    def test_login_failure_replaces_stale_success_diagnostics(self) -> None:
        class _LoginFailureClient:
            def ensure_login(self) -> None:
                raise RuntimeError("oauth unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            diagnostics_path = root / "diagnostics.json"
            diagnostics_path.write_text(
                json.dumps({"ok": True, "status": "ok", "run_id": "stale"}),
                encoding="utf-8",
            )
            args = SimpleNamespace(
                output=root / "smoke.json",
                limit=1,
                universe_path=anomaly_refresh.TRADABLE_CORE_REFERENCE_PATH,
                expected_count=1,
                env_file=root / "kiwoom.rest.env",
                progress_every=100,
                loan_candidate_limit=1,
                top_n=1,
                end_date="20260715",
                min_coverage_ratio=0.9,
                min_loan_coverage_ratio=0.9,
                diagnostics_report=diagnostics_path,
            )
            symbols = [SymbolMeta(code="000000", name="테스트0", market="KOSPI")]

            with mock.patch.object(anomaly_refresh, "parse_args", return_value=args), mock.patch.object(
                anomaly_refresh, "_load_collection_universe", return_value=symbols
            ), mock.patch.object(
                anomaly_refresh, "create_market_data_client", return_value=_LoginFailureClient()
            ), self.assertRaisesRegex(RuntimeError, "oauth unavailable"):
                anomaly_refresh.main()

            payload = json.loads(diagnostics_path.read_text(encoding="utf-8"))
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["status"], "failed")
            self.assertEqual(payload["phase"], "oauth")
            self.assertNotEqual(payload["run_id"], "stale")
            self.assertEqual(payload["error"], "oauth unavailable")
            anomaly_refresh._write_diagnostics(diagnostics_path, {"status": "running", "run_id": "next"})
            retained = json.loads((root / "diagnostics.last-failed.json").read_text(encoding="utf-8"))
            self.assertEqual(retained, payload)


    def test_atomic_write_does_not_replace_valid_file_on_validation_failure(self) -> None:
        valid = _valid_summary_payload()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "anomaly.json"
            write_anomaly_summary_atomic(target, valid)
            previous = target.read_text(encoding="utf-8")

            with self.assertRaises(ValueError):
                write_anomaly_summary_atomic(target, {"snapshot": {}, "loan_pressure": [], "short_pressure": []})

            self.assertEqual(target.read_text(encoding="utf-8"), previous)

    def test_validator_rejects_extra_snapshot_fields_and_low_coverage(self) -> None:
        invalid_field = _valid_summary_payload()
        invalid_field["snapshot"]["account_no"] = "not-public"
        with self.assertRaisesRegex(ValueError, "unsupported fields"):
            validate_anomaly_summary(invalid_field)

        low_coverage = _valid_summary_payload()
        low_coverage["snapshot"].update(
            {"universe_count": 937, "collected_count": 468, "excluded_count": 469}
        )
        with self.assertRaisesRegex(ValueError, "coverage below threshold"):
            validate_anomaly_summary(low_coverage, min_short_coverage_ratio=0.90)

    def test_validator_rejects_unsupported_nested_fields(self) -> None:
        invalid = {
            "snapshot": {
                "as_of_date": "2026-07-14",
                "collected_at": "2026-07-15T06:20:00+09:00",
                "source_note": "키움 REST 전일 기준",
                "source": "kiwoom_rest",
                "source_api_ids": ["ka90012", "ka20068", "ka10014"],
                "freshness_status": "fresh",
                "universe_count": 1,
                "collected_count": 1,
                "excluded_count": 0,
                "calculation_version": "kiwoom-rest-anomaly-v1",
            },
            "loan_pressure": [],
            "short_pressure": [
                {
                    "code": "000000",
                    "name": "테스트",
                    "short_trade_qty": 10,
                    "short_trade_ratio": 1.2,
                    "short_balance_ratio": 9.9,
                    "status": "거래 비중 낮음",
                    "summary_line": "공매도 10주 · 거래 비중 1.2%",
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "unsupported fields"):
                write_anomaly_summary_atomic(Path(tmp) / "anomaly.json", invalid)


if __name__ == "__main__":
    unittest.main()
