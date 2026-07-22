from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from domains.anomaly.rest_snapshot_application import (
    AnomalyCollectionPolicy,
    build_rest_anomaly_summary,
    validate_anomaly_summary,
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
            {"dt": "20260714", "close_pric": "12000", "trde_qty": "2000", "shrts_qty": "240", "trde_wght": "12.0"},
            {"dt": "20260713", "close_pric": "11800", "trde_qty": "1000", "shrts_qty": "50", "trde_wght": "5.0"},
            {"dt": "20260710", "close_pric": "11600", "trde_qty": "1000", "shrts_qty": "40", "trde_wght": "4.0"},
            {"dt": "20260709", "close_pric": "11400", "trde_qty": "1000", "shrts_qty": "30", "trde_wght": "3.0"},
            {"dt": "20260708", "close_pric": "11200", "trde_qty": "1000", "shrts_qty": "20", "trde_wght": "2.0"},
            {"dt": "20260707", "close_pric": "11000", "trde_qty": "1000", "shrts_qty": "10", "trde_wght": "1.0"},
        ]


class _MissingCoreShortMetricClient(_FakeAnomalyClient):
    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict]:
        rows = super().get_short_sale_trend(code, start_date, end_date)
        rows[0] = {**rows[0], "trde_wght": ""}
        return rows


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


class _PartialLendingSnapshotClient(_FakeAnomalyClient):
    def get_lending_market_snapshot(self, date: str, market_type: str) -> list[dict]:
        rows = super().get_lending_market_snapshot(date, market_type)
        if rows and market_type == "101":
            rows[0] = {**rows[0], "stk_cd": "999999"}
        return rows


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
        self.assertEqual(summary["snapshot"]["source_api_ids"], ["ka90012", "ka20068", "ka10014"])
        self.assertEqual(summary["snapshot"]["freshness_status"], "fresh")
        self.assertEqual(summary["snapshot"]["universe_count"], 2)
        self.assertEqual(len(summary["loan_pressure"]), 2)
        self.assertEqual(len(summary["short_pressure"]), 2)
        self.assertNotIn("news", summary)
        self.assertNotIn("short_balance_ratio", summary["short_pressure"][0])
        self.assertEqual(summary["loan_pressure"][0]["loan_repayment_qty"], 120)
        self.assertAlmostEqual(summary["loan_pressure"][0]["loan_change_5d_pct"], 25.0)
        self.assertEqual(summary["short_pressure"][0]["short_trade_qty"], 240)
        self.assertAlmostEqual(summary["short_pressure"][0]["short_trade_ratio"], 12.0)
        self.assertAlmostEqual(summary["short_pressure"][0]["volume_ratio"], 2.0)
        self.assertAlmostEqual(summary["short_pressure"][0]["price_change_5d_pct"], 9.09, places=2)
        self.assertNotIn("숏커버", summary["short_pressure"][0]["summary_line"])

    def test_missing_core_short_metric_fails_closed(self) -> None:
        symbols = [SymbolMeta(code="000000", name="테스트0", market="KOSPI")]
        diagnostics: list[dict] = []

        with self.assertRaisesRegex(RuntimeError, "ka10014 coverage below threshold"):
            build_rest_anomaly_summary(
                _MissingCoreShortMetricClient(),
                symbols,
                end_date="20260715",
                policy=_policy(1, min_short_coverage_ratio=1.0),
                diagnostic_callback=diagnostics.append,
            )

        self.assertEqual(diagnostics[0]["code"], "000000")
        self.assertEqual(diagnostics[0]["api_id"], "ka10014")
        self.assertEqual(diagnostics[0]["reason"], "invalid_short_metrics")
        self.assertEqual(diagnostics[0]["retry_count"], 0)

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

    def test_stale_short_rows_do_not_receive_a_fresh_snapshot_date(self) -> None:
        symbols = [
            SymbolMeta(code="000000", name="테스트0", market="KOSPI"),
            SymbolMeta(code="000001", name="테스트1", market="KOSDAQ"),
        ]

        with self.assertRaisesRegex(RuntimeError, "ka10014 coverage below threshold"):
            build_rest_anomaly_summary(
                _StaleShortMetricClient(),
                symbols,
                end_date="20260715",
                policy=_policy(2, max_source_row_age_calendar_days=4),
            )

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
            {"universe_count": 2000, "collected_count": 1000, "excluded_count": 1000}
        )
        with self.assertRaisesRegex(ValueError, "coverage below threshold"):
            validate_anomaly_summary(low_coverage)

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
