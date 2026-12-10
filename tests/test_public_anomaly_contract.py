from __future__ import annotations

import json
import hashlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

from domains.universe.tradable_core import tradable_core_count
from scripts.verify_public_data_quality import QualityError, _validate_anomaly, _validate_scan

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"
RS_WORKSPACE = UI_SHARED / "components" / "RsLeaderboardWorkspace.tsx"
TEST_UNIVERSE_COUNT = tradable_core_count()


def _valid_anomaly_payload(*, as_of_age_days: int = 0) -> dict[str, object]:
    kst = timezone(timedelta(hours=9))
    now = datetime.now(kst)
    return {
        "snapshot": {
            "as_of_date": (now.date() - timedelta(days=as_of_age_days)).isoformat(),
            "collected_at": now.isoformat(),
            "source_note": "키움 REST 전일 기준",
            "source": "kiwoom_rest",
            "source_api_ids": ["ka90012", "ka20068", "ka10014"],
            "freshness_status": "fresh",
            "universe_count": TEST_UNIVERSE_COUNT,
            "collected_count": TEST_UNIVERSE_COUNT,
            "excluded_count": 0,
            "calculation_version": "kiwoom-rest-anomaly-v1",
        },
        "loan_pressure": [
            {
                "code": "000001",
                "name": "종목 1",
                "loan_balance": 1000,
                "loan_change_5d_pct": 4.2,
                "loan_repayment_qty": 50,
                "price_change_5d_pct": 1.3,
                "status": "대차잔고 증가",
                "summary_line": "검증된 대차거래 스냅샷",
            }
        ],
        "short_pressure": [
            {
                "code": "000002",
                "name": "종목 2",
                "short_trade_qty": 300,
                "short_trade_qty_5d": 1200,
                "short_trade_qty_20d": 4400,
                "short_trade_ratio": 7.5,
                "volume_ratio": 1.4,
                "price_change_5d_pct": -0.8,
                "status": "공매도 거래비중 관측",
                "summary_line": "검증된 거래 스냅샷",
            }
        ],
    }


class PublicAnomalyContractTest(unittest.TestCase):
    def test_modern_scan_requires_coherent_explicit_rs_leader_metadata(self) -> None:
        now = datetime.now(timezone(timedelta(hours=9))).isoformat()
        row = {
            "code": "000001",
            "name": "리더",
            "group_key": "group",
            "signal_state": "BULLISH_CANDIDATE",
            "pattern_name": "WEAK_MIXED",
            "primary_chart_state": "WEAK_MIXED",
            "scanned_at": now,
            "total_score": 50.0,
            "rs_score": 50.0,
            "quality_score": 50.0,
            "pattern_score": 50.0,
            "signal_reasons": ["fixture"],
            "rs_gap": 0.0,
            "rs_value": 12.5,
            "similarity": 1.0,
            "leader_code": "000001",
            "leader_name": "리더",
            "leader_rs_value": 12.5,
        }
        scan = {"snapshot": {"scanned_at": now, "total_scanned": 1}, "rows": [row]}
        codes, _ = _validate_scan(scan, expected_count=1, min_rows=1, strict_freshness=False)
        self.assertEqual(codes, ["000001"])

        for missing_field in ("leader_code", "leader_name", "leader_rs_value"):
            broken = {**row}
            broken.pop(missing_field)
            with self.subTest(missing_field=missing_field), self.assertRaisesRegex(QualityError, "missing fields"):
                _validate_scan(
                    {"snapshot": {"scanned_at": now, "total_scanned": 1}, "rows": [broken]},
                    expected_count=1,
                    min_rows=1,
                    strict_freshness=False,
                )

    def test_display_group_can_merge_distinct_rs_scoring_groups(self) -> None:
        now = datetime.now(timezone(timedelta(hours=9))).isoformat()
        shared = {
            "group_key": "other",
            "signal_state": "BEARISH_WATCH",
            "pattern_name": "WEAK_MIXED",
            "primary_chart_state": "WEAK_MIXED",
            "scanned_at": now,
            "total_score": 20.0,
            "rs_score": 0.0,
            "quality_score": 30.0,
            "pattern_score": 30.0,
            "signal_reasons": ["fixture"],
            "rs_gap": 0.0,
            "similarity": 0.0,
        }
        rows = [
            {
                **shared,
                "code": "000001",
                "name": "기존 기타 리더",
                "rs_group_key": "other",
                "rs_value": 4.0,
                "leader_code": "000001",
                "leader_name": "기존 기타 리더",
                "leader_rs_value": 4.0,
            },
            {
                **shared,
                "code": "000002",
                "name": "미분류 종목",
                "rs_group_key": "unclassified_000002",
                "rs_value": 0.0,
                "leader_code": None,
                "leader_name": None,
                "leader_rs_value": None,
            },
        ]

        codes, _ = _validate_scan(
            {"snapshot": {"scanned_at": now, "total_scanned": 2}, "rows": rows},
            expected_count=2,
            min_rows=2,
            strict_freshness=False,
        )

        self.assertEqual(codes, ["000001", "000002"])

        rows[1]["rs_group_key"] = "other"
        with self.assertRaisesRegex(QualityError, "leader metadata diverges"):
            _validate_scan(
                {"snapshot": {"scanned_at": now, "total_scanned": 2}, "rows": rows},
                expected_count=2,
                min_rows=2,
                strict_freshness=False,
            )

    def test_quality_gate_separates_v2_production_from_legacy_audit(self) -> None:
        legacy = _valid_anomaly_payload()

        with self.assertRaisesRegex(QualityError, "production requires anomaly v2"):
            _validate_anomaly(
                legacy,
                strict_freshness=False,
                expected_universe_count=TEST_UNIVERSE_COUNT,
                expected_codes={f"{index:06d}" for index in range(TEST_UNIVERSE_COUNT)},
                allow_legacy=False,
            )

        _validate_anomaly(
            legacy,
            strict_freshness=False,
            expected_universe_count=TEST_UNIVERSE_COUNT,
            expected_codes={f"{index:06d}" for index in range(TEST_UNIVERSE_COUNT)},
            allow_legacy=True,
        )

    def test_anomaly_partial_collection_warns_by_default_and_only_blocks_an_explicit_floor(self) -> None:
        payload = _valid_anomaly_payload()
        snapshot = payload["snapshot"]
        assert isinstance(snapshot, dict)
        snapshot["collected_count"] = 1
        snapshot["excluded_count"] = TEST_UNIVERSE_COUNT - 1
        warnings = _validate_anomaly(
            payload,
            strict_freshness=False,
            expected_universe_count=TEST_UNIVERSE_COUNT,
            expected_codes=set(),
            allow_legacy=True,
        )
        self.assertTrue(any("reconciled partial source set" in item for item in warnings))

        with self.assertRaisesRegex(QualityError, "explicitly requested floor"):
            _validate_anomaly(
                payload,
                strict_freshness=False,
                expected_universe_count=TEST_UNIVERSE_COUNT,
                expected_codes=set(),
                allow_legacy=True,
                minimum_coverage_ratio=0.90,
            )

    def test_production_quality_gate_requires_v2_policy_and_full_membership(self) -> None:
        codes = {"000001", "000002"}
        payload = _valid_anomaly_payload()
        snapshot = payload["snapshot"]
        assert isinstance(snapshot, dict)
        snapshot.update(
            {
                "universe_count": len(codes),
                "collected_count": len(codes),
                "excluded_count": 0,
                "calculation_version": "kiwoom-rest-anomaly-v2",
                "universe_fingerprint": hashlib.sha256(
                    "\n".join(sorted(codes)).encode("ascii")
                ).hexdigest(),
            }
        )
        payload["risk_pressure"] = [
            {
                "code": code,
                "anomaly_risk_score": 50.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "short_component_status": "observed",
                "loan_component_status": "not_collected",
                "net_short_component_status": "not_collected",
                "risk_policy_version": "short-loan-composite-risk-v2",
            }
            for code in sorted(codes)
        ]

        _validate_anomaly(
            payload,
            strict_freshness=False,
            expected_universe_count=len(codes),
            expected_codes=codes,
        )

        payload["risk_pressure"][0]["risk_policy_version"] = "short-loan-composite-risk-v1"
        with self.assertRaisesRegex(QualityError, "risk policy must be"):
            _validate_anomaly(
                payload,
                strict_freshness=False,
                expected_universe_count=len(codes),
                expected_codes=codes,
            )

        payload["risk_pressure"][0]["risk_policy_version"] = "short-loan-composite-risk-v2"
        payload["risk_pressure"].pop()
        with self.assertRaisesRegex(QualityError, "does not match the common scanner universe"):
            _validate_anomaly(
                payload,
                strict_freshness=False,
                expected_universe_count=len(codes),
                expected_codes=codes,
            )

    def test_public_anomaly_route_exists(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_anomaly_contract", PUBLIC_API_PATH)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        routes = {getattr(route, "path", "") for route in module.app.routes}
        self.assertIn("/api/anomaly/summary", routes)

    def test_public_api_rejects_stale_market_date_even_when_recently_collected(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_anomaly_freshness", PUBLIC_API_PATH)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        payload = _valid_anomaly_payload(as_of_age_days=11)
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / "anomaly.json"
            snapshot_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            module._PUBLIC_ANOMALY_SUMMARY_PATH = snapshot_path

            with self.assertRaises(module.ApiError) as raised:
                module._public_anomaly_summary_payload()

        self.assertEqual(raised.exception.error, "stale_anomaly_snapshot")

    def test_public_api_rejects_partial_universe_snapshot(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_anomaly_universe", PUBLIC_API_PATH)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        payload = _valid_anomaly_payload()
        snapshot = payload["snapshot"]
        assert isinstance(snapshot, dict)
        snapshot.update({"universe_count": 1, "collected_count": 1})

        with tempfile.TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / "anomaly.json"
            snapshot_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            module._PUBLIC_ANOMALY_SUMMARY_PATH = snapshot_path

            with self.assertRaises(module.ApiError) as raised:
                module._public_anomaly_summary_payload()

        self.assertEqual(raised.exception.error, "invalid_anomaly_snapshot")

    def test_public_api_uses_sealed_active_universe_for_anomaly_validation(self) -> None:
        spec = spec_from_file_location("kiwom_public_api_active_anomaly_universe", PUBLIC_API_PATH)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        codes = {"000001", "000002"}
        payload = _valid_anomaly_payload()
        snapshot = payload["snapshot"]
        assert isinstance(snapshot, dict)
        snapshot.update(
            {
                "universe_count": len(codes),
                "collected_count": len(codes),
                "excluded_count": 0,
                "calculation_version": "kiwoom-rest-anomaly-v2",
                "universe_fingerprint": hashlib.sha256(
                    "\n".join(sorted(codes)).encode("ascii")
                ).hexdigest(),
            }
        )
        payload["risk_pressure"] = [
            {
                "code": code,
                "name": f"종목 {code}",
                "anomaly_risk_score": None,
                "anomaly_risk_coverage_ratio": 0.0,
                "anomaly_risk_confidence": "low",
                "short_component_status": "missing",
                "short_trade_ratio": None,
                "short_trade_ratio_5d": None,
                "short_trade_ratio_20d": None,
                "short_trade_qty": None,
                "net_short_balance_ratio": None,
                "net_short_balance_change_5d_pct": None,
                "loan_component_status": "not_collected",
                "loan_balance": None,
                "loan_change_5d_pct": None,
                "net_short_component_status": "not_collected",
                "risk_policy_version": "short-loan-composite-risk-v2",
                "status": "관측 없음",
                "summary_line": "관측값이 없습니다.",
            }
            for code in sorted(codes)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / "anomaly.json"
            snapshot_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            module._PUBLIC_ANOMALY_SUMMARY_PATH = snapshot_path
            with patch.object(module, "_active_universe_codes", return_value=codes):
                result = module._public_anomaly_summary_payload()

        self.assertEqual(result["snapshot"]["universe_count"], len(codes))

    def test_public_anomaly_frontend_scaffold_exists(self) -> None:
        expected_files = [
            UI_SHARED / "types" / "publicAnomaly.ts",
            UI_SHARED / "api" / "publicAnomalyApi.ts",
            UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx",
            PUBLIC_WEB / "src" / "api" / "anomalyApi.ts",
            PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing anomaly scaffold file: {path}")

    def test_public_anomaly_api_and_route_are_wired(self) -> None:
        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        static_fallback = (PUBLIC_WEB / "src" / "api" / "staticFallback.ts").read_text(encoding="utf-8")

        self.assertIn('path="/anomaly"', app_content)
        self.assertIn("AnomalyPage", app_content)
        self.assertIn('to: "/anomaly"', layout_content)
        self.assertIn('label: "\\uACF5\\uB9E4\\uB3C4"', layout_content)
        self.assertIn("/api/anomaly/summary", static_fallback)
        self.assertIn("/data/anomaly-summary.json", static_fallback)
        self.assertIn("isPublishableAnomalySummary", static_fallback)
        self.assertIn('snapshot.source !== "kiwoom_rest"', static_fallback)
        self.assertIn("snapshot.universe_count <= 0", static_fallback)
        self.assertNotIn("snapshot.universe_count > 948", static_fallback)
        self.assertIn("short_balance_ratio", static_fallback)

    def test_repository_ships_a_verified_rest_snapshot_after_collection(self) -> None:
        snapshot_path = PUBLIC_WEB / "public" / "data" / "anomaly-summary.json"
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))

        snapshot = payload["snapshot"]
        self.assertEqual(snapshot["source"], "kiwoom_rest")
        self.assertEqual(snapshot["source_api_ids"], ["ka90012", "ka20068", "ka10014"])
        self.assertEqual(snapshot["freshness_status"], "fresh")
        self.assertEqual(snapshot["universe_count"], TEST_UNIVERSE_COUNT)
        self.assertGreaterEqual(snapshot["collected_count"], int(TEST_UNIVERSE_COUNT * 0.90))
        self.assertEqual(
            snapshot["collected_count"] + snapshot["excluded_count"],
            TEST_UNIVERSE_COUNT,
        )
        self.assertGreater(len(payload["loan_pressure"]), 0)
        self.assertGreater(len(payload["short_pressure"]), 0)

    def test_static_production_does_not_retry_anomaly_against_a_relative_api(self) -> None:
        client_content = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")

        self.assertIn('new Set(["/api/anomaly/summary"])', client_content)
        self.assertIn("Verified REST snapshot is unavailable", client_content)

    def test_public_anomaly_page_uses_shared_workspace(self) -> None:
        page_content = (PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx").read_text(encoding="utf-8")
        methodology_content = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(encoding="utf-8")
        shared_content = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        common_settings = (UI_SHARED / "components" / "PublicParameterSettings.tsx").read_text(encoding="utf-8")

        self.assertIn("PublicAnomalyWorkspace", page_content)
        self.assertIn("@shared/components/PublicAnomalyWorkspace", page_content)
        self.assertIn("fetchScannerSnapshot", page_content)
        self.assertIn("detailCodes.has(code)", page_content)
        self.assertIn('{ view: "short-sale", label: "공매도", to: "/methodology?view=short-sale" }', methodology_content)
        self.assertNotIn('{ view: "loan", label: "대차잔고", to: "/methodology?view=loan" }', methodology_content)
        self.assertIn('if (value === "anomaly" || value === "loan") return "short-sale";', methodology_content)
        self.assertIn("ShortSaleGuidePanel", methodology_content)
        self.assertIn("대차잔고 상위 200종목 중", methodology_content)
        self.assertIn('title="공매도·대차 감점"', common_settings)
        self.assertIn('label="최대 감점"', common_settings)
        self.assertIn('maxPenalty={parameterDefaults?.anomaly.max_penalty}', page_content)
        self.assertIn("anomalySettingsFromScoreParameters", page_content)
        self.assertIn("profileFingerprint={anomalyProfileFingerprint}", page_content)
        self.assertIn("universeRows={scannerQuery.data?.rows || []}", page_content)

    def test_public_anomaly_types_match_the_rest_only_contract(self) -> None:
        type_content = (UI_SHARED / "types" / "publicAnomaly.ts").read_text(encoding="utf-8")

        for key in (
            "as_of_date",
            "collected_at",
            "source_note",
            "source",
            "source_api_ids",
            "freshness_status",
            "universe_count",
            "collected_count",
            "excluded_count",
            "calculation_version",
        ):
            self.assertIn(key, type_content)

        for key in (
            "loan_balance",
            "loan_change_5d_pct",
            "loan_repayment_qty",
            "short_trade_qty",
            "short_trade_qty_5d",
            "short_trade_qty_20d",
            "short_trade_ratio",
            "volume_ratio",
            "price_change_5d_pct",
            "status",
            "summary_line",
            "short_component_status",
            "loan_component_status",
        ):
            self.assertIn(key, type_content)

        for unsupported_key in (
            "PublicAnomalyNewsRow",
            "loan_repay_change_5d_pct",
            "news:",
        ):
            self.assertNotIn(unsupported_key, type_content)
        self.assertNotIn("\n  short_balance_ratio:", type_content)
        self.assertIn("net_short_balance_ratio", type_content)
        self.assertIn("net_short_balance_change_5d_pct", type_content)

    def test_public_anomaly_workspace_omits_missing_metrics_and_unsupported_claims(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        self.assertIn("short_trade_qty", workspace)
        self.assertIn("hasNumber", workspace)
        self.assertIn("formatOptional", workspace)
        self.assertNotIn("function LoanTable", workspace)
        self.assertNotIn("function ShortTable", workspace)
        self.assertIn("mergeRiskRows", workspace)
        self.assertIn("SortButton", workspace)
        self.assertIn('type="search"', workspace)
        self.assertIn("적용 감점", workspace)
        self.assertIn("적용 감점", workspace)
        self.assertNotIn("workspace-context-stamp", workspace)
        self.assertNotIn('label="오늘"', workspace)
        self.assertNotIn('label="5일"', workspace)
        self.assertNotIn('label="대차잔고"', workspace)
        self.assertIn("anomaly-hub-table", workspace)
        self.assertNotIn("anomaly-hub-meta-rail", workspace)
        self.assertNotIn("LABEL_META_FRESHNESS", workspace)
        self.assertNotIn("LABEL_READING_BODY", workspace)
        self.assertNotIn("anomaly-hub-source-line", workspace)
        self.assertNotIn("anomaly-hub-reading-rule", workspace)
        self.assertNotIn('snapshot.source === "kiwoom_rest" ? "Kiwoom REST"', workspace)
        self.assertNotIn("summary_line", workspace)
        self.assertNotIn("row.status", workspace)
        self.assertNotIn("row.short_balance_ratio", workspace)
        self.assertNotIn("row.net_short_balance_ratio", workspace)
        self.assertNotIn("row.net_short_balance_change_5d_pct", workspace)
        self.assertIn("computePublicAnomalyPenaltyMetrics(row, settings)", workspace)
        self.assertNotIn('sortKey="coverage"', workspace)
        self.assertNotIn('label="관측 범위"', workspace)
        self.assertNotIn("coverageLabel", workspace)
        self.assertIn("AnomalyMetricHint", workspace)
        self.assertIn("공매도·대차 설정을 종합점수에 반영한 최종 감점", workspace)
        self.assertIn("당일 공매도 거래비중 / 공매도 수량", workspace)
        self.assertIn("`최근 ${sessions}거래일 평균 공매도 거래비중 / 일별 공매도 체결량 합계. 현재 순공매도 잔고가 아님`", workspace)
        self.assertIn("누적 수량 미집계", workspace)
        self.assertIn("수량 미집계", workspace)
        self.assertIn("shortWindowDetail(row.short_trade_ratio_5d, row.short_trade_qty_5d, 5)", workspace)
        self.assertIn("shortWindowDetail(row.short_trade_ratio_20d, row.short_trade_qty_20d, 20)", workspace)
        self.assertIn("netShortBalancePendingDetail", workspace)
        self.assertIn("공매도 잔고", workspace)
        self.assertIn("공매도 순보유잔고", workspace)
        self.assertIn("KRX 공식 공매도 순보유잔고 수집 경로 검증 후 제공", workspace)
        self.assertIn("실제 공매도 예정 물량이나 순공매도잔고가 아님", workspace)
        self.assertNotIn("anomaly-weight-controls", workspace)
        self.assertNotIn("updateRiskWeight", workspace)
        self.assertNotIn("PublicAnomalyNewsRow", workspace)
        self.assertNotIn("LABEL_NEWS", workspace)
        self.assertNotIn('return "--"', workspace)

    def test_public_anomaly_workspace_is_table_first_in_both_apps(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        local_css = (ROOT / "KIWOMWEB" / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        methodology = (PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx").read_text(
            encoding="utf-8"
        )
        common_settings = (UI_SHARED / "components" / "PublicParameterSettings.tsx").read_text(encoding="utf-8")

        self.assertIn("<table", workspace)
        self.assertIn("workspace-context-stamp", public_css)
        self.assertIn("workspace-context-stamp", local_css)
        self.assertNotIn("anomaly-hub-meta-rail", public_css)
        self.assertNotIn("anomaly-hub-meta-rail", local_css)
        self.assertIn("anomaly-hub-table-shell", public_css)
        self.assertIn("anomaly-hub-table-shell", local_css)
        self.assertIn("position: sticky", public_css)
        self.assertIn("position: sticky", local_css)
        self.assertNotIn("anomaly-policy-panel", workspace)
        self.assertNotIn("공통 기준", workspace)
        self.assertIn('title="공매도·대차 감점"', common_settings)
        self.assertIn('label="위험범위 배율"', common_settings)
        self.assertNotIn("AnomalySimulationSettingsEditor", workspace)
        self.assertNotIn('className="anomaly-score-overview"', workspace)
        self.assertNotIn('className="anomaly-score-settings"', workspace)
        self.assertIn('"ka20068"', methodology)
        self.assertIn("공매도 대기수량과 같은 값이 아닙니다.", methodology)

    def test_public_anomaly_workspace_exposes_shared_research_controls_and_raw_observations(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        simulation = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(encoding="utf-8")
        common_settings = (UI_SHARED / "components" / "PublicParameterSettings.tsx").read_text(encoding="utf-8")
        settings_surface = workspace + common_settings

        for expected in (
            "공매도·대차 감점 기준",
            "공매도·대차 감점",
            "최근 20거래일 공매도",
            "최대 감점",
            "기본값으로 초기화",
            "원자료 미관측",
            "당일 공매도",
            "20일 공매도",
            "대차 5일",
            "공매도 수량",
            "공매도 순보유잔고",
            "추후 제공",
            "anomaly-mobile-observation-strip",
            'aria-label="주요 공매도·대차 관측값"',
            "연구용 방어 감점 · 매도 신호 아님",
            "formatOptional(row.short_trade_ratio_20d",
            "anomaly_sort",
        ):
            self.assertIn(expected, settings_surface)
        self.assertIn("function ParameterSlider", common_settings)
        self.assertIn("aria-label={label}", common_settings)
        self.assertNotIn("위험점수 반응 속도", common_settings)
        self.assertNotIn("입력 합계", common_settings)
        self.assertNotIn("적용 미리보기", common_settings)
        self.assertNotIn("대차잔고 기준:", common_settings)
        self.assertIn("anomaly_risk_weights: anomalySimulationRiskWeights(simulationAnomalySettings)", simulation)
        self.assertIn("실매매 미적용", simulation)
        for key in ("shortFlowWeight", "loanBalanceWeight", "shortTodayWeight", "shortFiveDayWeight", "shortTwentyDayWeight"):
            self.assertIn(key, common_settings)
        self.assertIn("normalizeAnomalyPeriodWeights", workspace)
        self.assertIn("normalizeAnomalyCompositeWeights", workspace)
        self.assertIn("anomaly_score_parameters: anomalySimulationScoreParameters(simulationAnomalySettings)", simulation)
        self.assertNotIn("<AnomalySimulationSettingsEditor", simulation)
        self.assertIn("riskRangeScale", common_settings)
        self.assertFalse((UI_SHARED / "components" / "AnomalySimulationSettingsEditor.tsx").exists())

    def test_rs_and_anomaly_tables_use_direct_column_sorting_and_numbered_pages(self) -> None:
        anomaly = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        rs = RS_WORKSPACE.read_text(encoding="utf-8")

        for key in ("shortRatio", "shortRatio5d", "shortRatio20d", "loanChange"):
            self.assertIn(f'sortKey="{key}"', anomaly)
        self.assertIn("anomaly-page-number-group", anomaly)
        self.assertIn("visiblePageItems", anomaly)
        self.assertNotIn('aria-label="페이지 선택"', anomaly)
        self.assertNotIn('aria-label="공매도 종목 정렬"', anomaly)

        self.assertIn("RsTableSortButton", rs)
        self.assertNotIn("rs-sort-control", rs)
        self.assertIn('mobileSort={mobileSortControls}', rs)
        self.assertIn('<option value="rs">후발연동 점수</option>', rs)
        for label in (
            "업종",
            "리더종목",
            "최고 추종 종목",
            "후발연동 점수",
            "리더 대비 20일 수익률 격차",
            "리더와 일간수익률 상관",
            "종목 수",
        ):
            self.assertIn(f'label="{label}"', rs)
        self.assertIn('`${formatNumber(value, 1)}%p 뒤처짐`', rs)
        self.assertIn('`${formatNumber(Math.abs(value), 1)}%p 앞섬`', rs)
        self.assertNotIn('`${formatNumber(value, 1)}p`', rs)


if __name__ == "__main__":
    unittest.main()
