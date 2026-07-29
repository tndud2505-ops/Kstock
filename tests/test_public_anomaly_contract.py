from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from domains.anomaly.rest_snapshot_application import EXPECTED_PRODUCTION_UNIVERSE_COUNT

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"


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
            "universe_count": EXPECTED_PRODUCTION_UNIVERSE_COUNT,
            "collected_count": EXPECTED_PRODUCTION_UNIVERSE_COUNT,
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
                "short_trade_ratio": 7.5,
                "volume_ratio": 1.4,
                "price_change_5d_pct": -0.8,
                "status": "공매도 거래비중 관측",
                "summary_line": "검증된 거래 스냅샷",
            }
        ],
    }


class PublicAnomalyContractTest(unittest.TestCase):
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
        self.assertIn("snapshot.universe_count < 900", static_fallback)
        self.assertIn("snapshot.universe_count > 948", static_fallback)
        self.assertIn("short_balance_ratio", static_fallback)

    def test_repository_ships_a_verified_rest_snapshot_after_collection(self) -> None:
        snapshot_path = PUBLIC_WEB / "public" / "data" / "anomaly-summary.json"
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))

        snapshot = payload["snapshot"]
        self.assertEqual(snapshot["source"], "kiwoom_rest")
        self.assertEqual(snapshot["source_api_ids"], ["ka90012", "ka20068", "ka10014"])
        self.assertEqual(snapshot["freshness_status"], "fresh")
        self.assertEqual(snapshot["universe_count"], EXPECTED_PRODUCTION_UNIVERSE_COUNT)
        self.assertGreaterEqual(snapshot["collected_count"], int(EXPECTED_PRODUCTION_UNIVERSE_COUNT * 0.90))
        self.assertEqual(
            snapshot["collected_count"] + snapshot["excluded_count"],
            EXPECTED_PRODUCTION_UNIVERSE_COUNT,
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

        self.assertIn("PublicAnomalyWorkspace", page_content)
        self.assertIn("@shared/components/PublicAnomalyWorkspace", page_content)
        self.assertIn("fetchScannerSnapshot", page_content)
        self.assertIn("detailCodes.has(code)", page_content)
        self.assertIn('{ view: "short-sale", label: "공매도", to: "/methodology?view=short-sale" }', methodology_content)
        self.assertNotIn('{ view: "loan", label: "대차잔고", to: "/methodology?view=loan" }', methodology_content)
        self.assertIn('if (value === "anomaly" || value === "loan") return "short-sale";', methodology_content)
        self.assertIn("ShortSaleGuidePanel", methodology_content)
        self.assertIn("대차잔고 상위 200종목 중", methodology_content)
        self.assertIn("\\uC0C1\\uC704 200\\uC885\\uBAA9 \\uC911", shared_content)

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
            "short_trade_ratio",
            "volume_ratio",
            "price_change_5d_pct",
            "status",
            "summary_line",
        ):
            self.assertIn(key, type_content)

        for unsupported_key in (
            "PublicAnomalyNewsRow",
            "short_balance_ratio",
            "loan_repay_change_5d_pct",
            "news:",
        ):
            self.assertNotIn(unsupported_key, type_content)

    def test_public_anomaly_workspace_omits_missing_metrics_and_unsupported_claims(self) -> None:
        workspace = (UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx").read_text(encoding="utf-8")

        self.assertIn("loan_repayment_qty", workspace)
        self.assertIn("short_trade_qty", workspace)
        self.assertIn("hasNumber", workspace)
        self.assertIn("formatOptional", workspace)
        self.assertIn("LoanTable", workspace)
        self.assertIn("ShortTable", workspace)
        self.assertIn("anomaly-hub-table", workspace)
        self.assertIn("workspace-context-stamp", workspace)
        self.assertNotIn("anomaly-hub-meta-rail", workspace)
        self.assertNotIn("LABEL_META_FRESHNESS", workspace)
        self.assertNotIn("LABEL_READING_BODY", workspace)
        self.assertNotIn("anomaly-hub-source-line", workspace)
        self.assertNotIn("anomaly-hub-reading-rule", workspace)
        self.assertNotIn('snapshot.source === "kiwoom_rest" ? "Kiwoom REST"', workspace)
        self.assertNotIn("summary_line", workspace)
        self.assertNotIn("row.status", workspace)
        self.assertNotIn("short_balance_ratio", workspace)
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

        self.assertIn("<table", workspace)
        self.assertIn("workspace-context-stamp", public_css)
        self.assertIn("workspace-context-stamp", local_css)
        self.assertNotIn("anomaly-hub-meta-rail", public_css)
        self.assertNotIn("anomaly-hub-meta-rail", local_css)
        self.assertIn("anomaly-hub-table-shell", public_css)
        self.assertIn("anomaly-hub-table-shell", local_css)
        self.assertIn('"ka20068"', methodology)
        self.assertIn("공매도 대기수량과 같은 값이 아닙니다.", methodology)


if __name__ == "__main__":
    unittest.main()
