from __future__ import annotations

import json
import hashlib
import subprocess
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
            "lead_lag_score": 50.0,
            "chart_type_score": 25.0,
            "trend_structure_score": 50.0,
            "quality_score": 50.0,
            "pattern_score": 50.0,
            "signal_reasons": ["fixture"],
            "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
            "rs_group_key": "industry:group",
            "lead_lag_status": "leader",
            "lead_lag_days": None,
            "rs_gap": None,
            "rs_value": None,
            "similarity": None,
            "leader_code": "000001",
            "leader_name": "리더",
            "leader_rs_value": None,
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
            "lead_lag_score": 0.0,
            "chart_type_score": 25.0,
            "trend_structure_score": 20.0,
            "quality_score": 30.0,
            "pattern_score": 30.0,
            "signal_reasons": ["fixture"],
            "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
            "lead_lag_status": "relationship_unconfirmed",
            "lead_lag_days": None,
            "rs_gap": None,
            "rs_value": None,
            "similarity": None,
            "leader_rs_value": None,
        }
        rows = [
            {
                **shared,
                "code": "000001",
                "name": "기존 기타 리더",
                "rs_group_key": "other",
                "leader_code": "000001",
                "leader_name": "기존 기타 리더",
            },
            {
                **shared,
                "code": "000002",
                "name": "미분류 종목",
                "rs_group_key": "unclassified_000002",
                "leader_code": None,
                "leader_name": None,
            },
        ]

        codes, _ = _validate_scan(
            {"snapshot": {"scanned_at": now, "total_scanned": 2}, "rows": rows},
            expected_count=2,
            min_rows=2,
            strict_freshness=False,
        )

        self.assertEqual(codes, ["000001", "000002"])

        rows[1]["leader_code"] = "000001"
        rows[1]["leader_name"] = "기존 기타 리더"
        with self.assertRaisesRegex(QualityError, "identity mismatch"):
            _validate_scan(
                {"snapshot": {"scanned_at": now, "total_scanned": 2}, "rows": rows},
                expected_count=2,
                min_rows=2,
                strict_freshness=False,
            )

    def test_quality_gate_separates_v3_production_from_legacy_audit(self) -> None:
        legacy = _valid_anomaly_payload()

        with self.assertRaisesRegex(QualityError, "production requires anomaly v2 or v3"):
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

    def test_production_quality_gate_requires_v3_policy_and_full_membership(self) -> None:
        codes = {"000001", "000002"}
        payload = _valid_anomaly_payload()
        snapshot = payload["snapshot"]
        assert isinstance(snapshot, dict)
        snapshot.update(
            {
                "universe_count": len(codes),
                "collected_count": len(codes),
                "excluded_count": 0,
                "calculation_version": "kiwoom-rest-anomaly-v3",
                "source_api_ids": ["ka90012", "ka20068", "ka10014", "ka10015"],
                "universe_fingerprint": hashlib.sha256(
                    "\n".join(sorted(codes)).encode("ascii")
                ).hexdigest(),
            }
        )
        short_row = payload["short_pressure"][0]
        assert isinstance(short_row, dict)
        short_row.update(
            {
                "short_trade_value_krw": 3_000_000,
                "short_trade_value_ratio": 7.5,
                "short_trade_value_40d_avg_krw": 2_000_000,
                "short_trade_value_40d_multiple": 1.5,
                "short_avg_price_krw": 10_000,
                "risk_policy_version": "short-value-loan-composite-risk-v3",
            }
        )
        payload["risk_pressure"] = [
            {
                "code": code,
                "anomaly_risk_score": 50.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "short_component_status": "observed",
                "short_trade_qty": 300,
                "short_trade_qty_5d": 1_200,
                "short_trade_qty_20d": 4_400,
                "loan_component_status": "not_collected",
                "loan_balance": None,
                "loan_change_5d_pct": None,
                "net_short_component_status": "not_collected",
                "net_short_balance_ratio": None,
                "net_short_balance_change_5d_pct": None,
                "risk_policy_version": "short-value-loan-composite-risk-v3",
                "short_trade_value_krw": 3_000_000,
                "short_trade_value_ratio": 7.5,
                "short_trade_value_40d_avg_krw": 2_000_000,
                "short_trade_value_40d_multiple": 1.5,
                "short_avg_price_krw": 10_000,
            }
            for code in sorted(codes)
        ]
        for section in ("loan_pressure", "short_pressure"):
            for row in payload[section]:
                row["risk_policy_version"] = "short-value-loan-composite-risk-v3"
                row["net_short_component_status"] = "not_collected"

        _validate_anomaly(
            payload,
            strict_freshness=False,
            expected_universe_count=len(codes),
            expected_codes=codes,
        )

        payload["risk_pressure"][0]["net_short_component_status"] = "observed"
        payload["risk_pressure"][0]["net_short_balance_ratio"] = 0.25
        with self.assertRaisesRegex(QualityError, "net short status must be not_collected"):
            _validate_anomaly(
                payload,
                strict_freshness=False,
                expected_universe_count=len(codes),
                expected_codes=codes,
            )
        payload["risk_pressure"][0]["net_short_component_status"] = "not_collected"
        payload["risk_pressure"][0]["net_short_balance_ratio"] = None

        payload["risk_pressure"][0]["risk_policy_version"] = "short-loan-composite-risk-v1"
        with self.assertRaisesRegex(QualityError, "risk policy must be"):
            _validate_anomaly(
                payload,
                strict_freshness=False,
                expected_universe_count=len(codes),
                expected_codes=codes,
            )

        payload["risk_pressure"][0]["risk_policy_version"] = "short-value-loan-composite-risk-v3"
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
                "collected_count": 0,
                "excluded_count": len(codes),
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
        for section in ("loan_pressure", "short_pressure"):
            for row in payload[section]:
                row["risk_policy_version"] = "short-loan-composite-risk-v2"
                row["net_short_component_status"] = "not_collected"
        payload["short_pressure"] = []
        warnings = _validate_anomaly(
            payload, strict_freshness=False, expected_universe_count=len(codes), expected_codes=codes,
        )
        self.assertTrue(any("collected=0" in warning for warning in warnings))
        with tempfile.TemporaryDirectory() as tmp:
            snapshot_path = Path(tmp) / "anomaly.json"
            snapshot_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            module._PUBLIC_ANOMALY_SUMMARY_PATH = snapshot_path
            with patch.object(module, "_active_universe_codes", return_value=codes):
                result = module._public_anomaly_summary_payload()

        self.assertEqual(result["snapshot"]["universe_count"], len(codes))
        self.assertEqual(result["snapshot"]["collected_count"], 0)

    def test_collection_count_is_not_a_filtered_search_result_count(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        self.assertIn("summary.snapshot.collected_count.toLocaleString", workspace)
        self.assertIn("summary.snapshot.universe_count.toLocaleString", workspace)
        self.assertIn("공매도 자료 없음", workspace)
        self.assertIn('meta={<span className="anomaly-collection-meta">{collectionLabel}</span>}', workspace)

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

    def test_static_anomaly_boundary_rejects_cross_version_and_fabricated_net_short(self) -> None:
        static_path = PUBLIC_WEB / "src" / "api" / "staticFallback.ts"
        typescript_path = PUBLIC_WEB / "node_modules" / "typescript"
        script = f"""
const fs = require("fs");
const ts = require({json.dumps(str(typescript_path))});
const source = fs.readFileSync({json.dumps(str(static_path))}, "utf8");
const compiled = ts.transpileModule(source, {{
  compilerOptions: {{ module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 }},
}}).outputText;
const moduleValue = {{ exports: {{}} }};
const boundaryRequire = (name) => {{
  if (name === "./publicDataMeta") return {{ fetchPublicDataManifest: () => {{ throw new Error("network outside boundary test"); }} }};
  throw new Error(`unexpected runtime import: ${{name}}`);
}};
new Function("exports", "module", "require", compiled)(moduleValue.exports, moduleValue, boundaryRequire);
const isPublishable = moduleValue.exports.isPublishableAnomalySummary;
const now = new Date();
const payload = {{
  snapshot: {{
    as_of_date: now.toISOString().slice(0, 10),
    collected_at: now.toISOString(),
    source_note: "test",
    source: "kiwoom_rest",
    source_api_ids: ["ka90012", "ka20068", "ka10014"],
    freshness_status: "fresh",
    universe_count: 1,
    collected_count: 1,
    excluded_count: 0,
    calculation_version: "kiwoom-rest-anomaly-v2",
  }},
  loan_pressure: [{{ code: "000001", name: "Test", loan_balance: 1000, loan_change_5d_pct: 5, status: "observed", summary_line: "test", risk_policy_version: "short-loan-composite-risk-v2", net_short_component_status: "not_collected" }}],
  short_pressure: [{{ code: "000001", name: "Test", short_trade_qty: 100, short_trade_ratio: 4, status: "observed", summary_line: "test", risk_policy_version: "short-loan-composite-risk-v2", net_short_component_status: "not_collected" }}],
  risk_pressure: [{{
    code: "000001", name: "Test", anomaly_risk_score: 25, anomaly_risk_coverage_ratio: 1,
    anomaly_risk_confidence: "observed", short_component_status: "observed",
    short_trade_ratio: 4, short_trade_ratio_5d: 3.5, short_trade_ratio_20d: 3,
    short_trade_qty: 100, net_short_balance_ratio: null, net_short_balance_change_5d_pct: null,
    net_short_component_status: "not_collected", loan_component_status: "observed",
    loan_balance: 1000, loan_change_5d_pct: 5, risk_policy_version: "short-loan-composite-risk-v2",
    status: "observed", summary_line: "test",
  }}],
}};
if (!isPublishable(payload)) throw new Error("valid v2 fixture was rejected");
payload.risk_pressure[0].risk_policy_version = "short-value-loan-composite-risk-v3";
if (isPublishable(payload)) throw new Error("cross-version risk policy was accepted");
payload.risk_pressure[0].risk_policy_version = "short-loan-composite-risk-v2";
payload.risk_pressure[0].net_short_component_status = "observed";
payload.risk_pressure[0].net_short_balance_ratio = 0.25;
if (isPublishable(payload)) throw new Error("fabricated net-short balance was accepted");
payload.risk_pressure[0].net_short_component_status = "not_collected";
payload.risk_pressure[0].net_short_balance_ratio = null;
payload.snapshot.collected_count = 0;
payload.snapshot.excluded_count = 1;
payload.short_pressure = [];
Object.assign(payload.risk_pressure[0], {{
  short_component_status: "missing", anomaly_risk_score: null,
  short_trade_ratio: null, short_trade_ratio_5d: null, short_trade_ratio_20d: null, short_trade_qty: null,
}});
if (!isPublishable(payload)) throw new Error("verified all-short-absent fixture was rejected");
payload.snapshot.collected_count = 1;
payload.snapshot.excluded_count = 0;
if (isPublishable(payload)) throw new Error("fabricated collected count was accepted");
"""
        completed = subprocess.run(
            ["node", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)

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

    def test_repository_keeps_a_coherent_verified_v3_rest_snapshot(self) -> None:
        snapshot_path = PUBLIC_WEB / "public" / "data" / "anomaly-summary.json"
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))

        snapshot = payload["snapshot"]
        if snapshot.get("calculation_version") != "kiwoom-rest-anomaly-v3":
            self.skipTest(
                "generated public snapshot is refreshed and verified by the release pipeline"
            )
        self.assertEqual(snapshot["source"], "kiwoom_rest")
        self.assertEqual(
            snapshot["source_api_ids"],
            ["ka90012", "ka20068", "ka10014", "ka10015"],
        )
        self.assertEqual(snapshot["calculation_version"], "kiwoom-rest-anomaly-v3")
        self.assertEqual(snapshot["freshness_status"], "fresh")
        self.assertGreater(snapshot["universe_count"], 0)
        self.assertGreater(snapshot["collected_count"], 0)
        self.assertEqual(
            snapshot["collected_count"] + snapshot["excluded_count"],
            snapshot["universe_count"],
        )
        self.assertGreater(len(payload["loan_pressure"]), 0)
        self.assertGreater(len(payload["short_pressure"]), 0)
        self.assertEqual(len(payload["risk_pressure"]), snapshot["universe_count"])
        self.assertTrue(
            all(
                row["risk_policy_version"]
                == "short-value-loan-composite-risk-v3"
                for row in payload["risk_pressure"]
            )
        )

    def test_static_production_does_not_retry_anomaly_against_a_relative_api(self) -> None:
        client_content = (PUBLIC_WEB / "src" / "api" / "client.ts").read_text(encoding="utf-8")

        self.assertIn('new Set(["/api/anomaly/summary"])', client_content)
        self.assertIn("Verified REST snapshot is unavailable", client_content)

    def test_public_anomaly_page_uses_shared_workspace(self) -> None:
        page_content = (PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx").read_text(encoding="utf-8")
        shared_content = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        common_settings = (UI_SHARED / "components" / "PublicParameterSettings.tsx").read_text(encoding="utf-8")

        self.assertIn("PublicAnomalyWorkspace", page_content)
        self.assertIn("@shared/components/PublicAnomalyWorkspace", page_content)
        self.assertIn("fetchScannerSnapshot", page_content)
        self.assertIn("detailCodes.has(code)", page_content)
        self.assertIn("최근 5거래일의 일별 공매도 비중 합계 ÷ 5", shared_content)
        self.assertIn("대차잔고는 빌려진 주식 수", shared_content)
        self.assertIn('title="공매도·대차 감점"', common_settings)
        self.assertIn('label="공개 비교 최대 감점"', common_settings)
        self.assertIn('maxPenalty={parameterDefaults?.anomaly.max_penalty ?? 0}', page_content)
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
            "short_trade_value_krw",
            "short_trade_value_ratio",
            "short_trade_value_40d_avg_krw",
            "short_trade_value_40d_multiple",
            "short_avg_price_krw",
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
        self.assertIn("short_overheat_component_status", type_content)
        self.assertIn("short_overheat_designated", type_content)

    def test_public_anomaly_workspace_omits_missing_metrics_and_unsupported_claims(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        self.assertIn("short_trade_qty", workspace)
        self.assertIn("hasNumber", workspace)
        self.assertIn("formatOptional", workspace)
        self.assertNotIn("function LoanTable", workspace)
        self.assertNotIn("function ShortTable", workspace)
        self.assertIn("mergeRiskRows", workspace)
        self.assertIn("const explicitLoanStatus = risk?.loan_component_status ?? signal?.loan_component_status", workspace)
        self.assertIn("loan_component_status: loanStatus", workspace)
        self.assertIn("SortButton", workspace)
        self.assertIn('type="search"', workspace)
        self.assertIn("위험점수 / 추천 감점", workspace)
        self.assertNotIn("점수 산정 가능", workspace)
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
        self.assertNotIn("AnomalyMetricHint", workspace)
        self.assertIn("추천 감점 = 위험점수", workspace)
        self.assertIn("공매도 거래량 비중", workspace)
        self.assertIn("공매도 거래대금", workspace)
        self.assertIn("거래대금 40일 대비", workspace)
        self.assertIn("당일 체결 수량", workspace)
        self.assertIn("5일 평균 비중", workspace)
        self.assertIn("20일 평균 비중", workspace)
        self.assertIn("당일 거래대금", workspace)
        self.assertIn("40일 평균 대비", workspace)
        self.assertIn("비교 평균", workspace)
        self.assertNotIn('shortQuantityLabel(row.short_trade_qty_5d) || "수량 미집계"', workspace)
        self.assertNotIn('shortQuantityLabel(row.short_trade_qty_20d) || "수량 미집계"', workspace)
        self.assertNotIn("자료 상태:", workspace)
        self.assertNotIn("순보유잔고·과열 지정 미수집", workspace)
        self.assertIn("당일 체결 수량", workspace)
        self.assertIn("short_trade_value_ratio", workspace)
        self.assertIn("short_trade_value_40d_multiple", workspace)
        self.assertIn('className="anomaly-table-head"', workspace)
        self.assertNotIn("anomaly-period-metrics", workspace)
        self.assertNotIn('className="anomaly-table-subhead"', workspace)
        self.assertNotIn("anomaly-weight-controls", workspace)
        self.assertNotIn("updateRiskWeight", workspace)
        self.assertNotIn("PublicAnomalyNewsRow", workspace)
        self.assertNotIn("LABEL_NEWS", workspace)
        self.assertNotIn('return "--"', workspace)

    def test_public_anomaly_workspace_is_table_first(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        common_settings = (UI_SHARED / "components" / "PublicParameterSettings.tsx").read_text(encoding="utf-8")

        self.assertIn("<table", workspace)
        self.assertIn("workspace-context-stamp", public_css)
        self.assertNotIn("anomaly-hub-meta-rail", public_css)
        self.assertIn("anomaly-hub-table-shell", public_css)
        self.assertIn("position: sticky", public_css)
        self.assertNotIn("anomaly-policy-panel", workspace)
        self.assertNotIn("공통 기준", workspace)
        self.assertIn('title="공매도·대차 감점"', common_settings)
        self.assertIn('label="3. 최종 위험점수"', common_settings)
        self.assertNotIn("AnomalySimulationSettingsEditor", workspace)
        self.assertNotIn('className="anomaly-score-overview"', workspace)
        self.assertNotIn('className="anomaly-score-settings"', workspace)
        self.assertIn("실제 공매도 잔고나 예정 매도물량과 같지 않습니다", workspace)

    def test_public_anomaly_workspace_exposes_shared_research_controls_and_raw_observations(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        common_settings = (UI_SHARED / "components" / "PublicParameterSettings.tsx").read_text(encoding="utf-8")
        settings_surface = workspace + common_settings

        for expected in (
            "공매도·대차 감점",
            "1. 거래량 기간",
            "2. 공매도 근거",
            "3. 최종 위험점수",
            "공개 비교 최대 감점",
            "기본값으로 초기화",
            "당일 ${Math.round(settings.anomaly.shortTodayWeight)}%",
            "20일 ${Math.round(settings.anomaly.shortTwentyDayWeight)}%",
            "대차잔고 5일 변화",
            "공매도 거래대금 비중",
            "거래대금 40일 대비",
            "anomaly-mobile-observation-grid",
            'aria-label="주요 공매도·대차 관측값"',
            "위험점수 / 추천 감점",
            "percentLabel(row.short_trade_ratio_20d",
            "anomaly_sort",
        ):
            self.assertIn(expected, settings_surface)
        self.assertIn("function ParameterSlider", common_settings)
        self.assertIn("aria-label={label}", common_settings)
        self.assertNotIn("위험점수 반응 속도", common_settings)
        self.assertNotIn("입력 합계", common_settings)
        self.assertNotIn("적용 미리보기", common_settings)
        self.assertNotIn("대차잔고 기준:", common_settings)
        for key in ("shortFlowWeight", "loanBalanceWeight", "shortTodayWeight", "shortFiveDayWeight", "shortTwentyDayWeight"):
            self.assertIn(key, common_settings)
        self.assertIn("normalizeAnomalyPeriodWeights", workspace)
        self.assertIn("normalizeAnomalyCompositeWeights", workspace)
        self.assertNotIn("aggregateAvailabilityLabel", workspace)
        self.assertIn('status === "not_collected"', workspace)
        self.assertFalse((PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").exists())
        self.assertNotIn("riskRangeScale", common_settings)
        self.assertIn("shortVolumeFlowWeight", common_settings)
        self.assertIn("shortValueRatioWeight", common_settings)
        self.assertIn("shortValueSpikeWeight", common_settings)
        self.assertIn("내부 고정", common_settings)
        self.assertFalse((UI_SHARED / "components" / "AnomalySimulationSettingsEditor.tsx").exists())

    def test_stock_detail_keeps_objective_short_sale_evidence_and_collection_states(self) -> None:
        detail = (UI_SHARED / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        full_chart = (PUBLIC_WEB / "src" / "pages" / "public" / "PublicStockFullChartView.tsx").read_text(encoding="utf-8")
        adapter = (UI_SHARED / "adapters" / "publicReadModels.ts").read_text(encoding="utf-8")
        public_css = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            "KSTOCK 연구용 위험 감점",
            "당일 공매도 거래량 비중",
            "5일 평균 공매도 거래량 비중",
            "20일 평균 공매도 거래량 비중",
            "공매도 거래대금 비중",
            "거래대금 40일 대비",
            "당일 공매도 평균 체결가",
            "남아 있는 공매도 포지션의 평단이 아닙니다.",
            "공매도 순보유잔고 비중",
            "공매도 과열종목 지정",
            "미수집",
            "stock-detail-anomaly-evidence",
        ):
            self.assertIn(token, detail)
        self.assertIn('net_short_component_status: detail.net_short_component_status ?? "not_collected"', adapter)
        self.assertIn('short_overheat_component_status: detail.short_overheat_component_status ?? "not_collected"', adapter)
        self.assertIn(".stock-detail-anomaly-evidence", public_css)
        self.assertIn("computePublicAnomalyPenaltyMetrics", full_chart)
        self.assertIn("readPublicParameterSettings", full_chart)
        self.assertIn("PUBLIC_PARAMETER_SETTINGS_EVENT", full_chart)
        self.assertNotIn("현재 브라우저 설정을 반영합니다.", full_chart)

    def test_objective_short_trade_values_survive_shared_read_models(self) -> None:
        fields = (
            "short_trade_value_krw",
            "short_trade_value_ratio",
            "short_trade_value_40d_avg_krw",
            "short_trade_value_40d_multiple",
            "short_avg_price_krw",
        )
        signal_type = (UI_SHARED / "types" / "publicSignals.ts").read_text(encoding="utf-8")
        longterm_type = (UI_SHARED / "types" / "publicLongterm.ts").read_text(encoding="utf-8")
        adapter = (UI_SHARED / "adapters" / "publicReadModels.ts").read_text(encoding="utf-8")
        local_autotrade_type = (ROOT / "KIWOMWEB" / "src" / "types" / "autotrade.ts").read_text(encoding="utf-8")

        for field in fields:
            for source in (signal_type, longterm_type, local_autotrade_type):
                self.assertIn(f"{field}?: number | null", source)
            self.assertIn(f"{field}: row.{field} ?? null", adapter)
            self.assertIn(f"{field}: candidate.{field} ?? null", adapter)

    def test_rs_and_anomaly_tables_use_direct_column_sorting_and_numbered_pages(self) -> None:
        anomaly = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")
        lead_lag = (UI_SHARED / "components" / "DailyLeadLagWorkspace.tsx").read_text(encoding="utf-8")

        for key in ("riskScore", "shortRatio", "loanChange"):
            self.assertIn(f'sortKey="{key}"', anomaly)
        for key in ("shortRatio5d", "shortRatio20d", "shortValueMultiple"):
            self.assertIn(f'<option value="{key}">', anomaly)
        for workspace in (anomaly, lead_lag):
            self.assertIn("<PublicPagination", workspace)
            self.assertIn("PUBLIC_LIST_PAGE_SIZE", workspace)
        self.assertNotIn('aria-label="페이지 선택"', anomaly)
        self.assertNotIn('aria-label="공매도 종목 정렬"', anomaly)

        self.assertIn("SortHeader", lead_lag)
        self.assertIn('aria-label="선행·후행 정렬 기준"', lead_lag)
        self.assertIn('params.set("sort", sortKey)', lead_lag)
        self.assertIn('params.set("dir", sortDirection)', lead_lag)
        for column, key, label in (
            ("stock", "name", "종목"),
            ("industry", "industry", "업종"),
            ("leader", "leader", "선행주"),
            ("lag", "lag", "시차"),
            ("status", "status", "현재 단계"),
            ("score", "score", "관계점수"),
        ):
            self.assertIn(f'renderHeader("{column}", "{key}", "{label}")', lead_lag)


if __name__ == "__main__":
    unittest.main()
