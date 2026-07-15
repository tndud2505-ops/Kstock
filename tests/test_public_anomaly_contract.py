from __future__ import annotations

import json
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"
PUBLIC_WEB = ROOT / "public-web"
UI_SHARED = ROOT / "ui-shared"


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

    def test_public_anomaly_frontend_scaffold_exists(self) -> None:
        expected_files = [
            UI_SHARED / "types" / "publicAnomaly.ts",
            UI_SHARED / "api" / "publicAnomalyApi.ts",
            UI_SHARED / "components" / "PublicAnomalyWorkspace.tsx",
            PUBLIC_WEB / "src" / "api" / "anomalyApi.ts",
            PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx",
            PUBLIC_WEB / "public" / "data" / "anomaly-summary.json",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), f"missing anomaly scaffold file: {path}")

    def test_public_anomaly_api_and_source_remain_without_public_route(self) -> None:
        app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        static_fallback = (PUBLIC_WEB / "src" / "api" / "staticFallback.ts").read_text(encoding="utf-8")

        self.assertNotIn('path="/anomaly"', app_content)
        self.assertNotIn("AnomalyPage", app_content)
        self.assertNotIn('to: "/anomaly"', layout_content)
        self.assertIn("/api/anomaly/summary", static_fallback)
        self.assertIn("/data/anomaly-summary.json", static_fallback)

    def test_public_anomaly_page_uses_shared_workspace(self) -> None:
        page_content = (PUBLIC_WEB / "src" / "pages" / "public" / "AnomalyPage.tsx").read_text(encoding="utf-8")

        self.assertIn("PublicAnomalyWorkspace", page_content)
        self.assertIn("@shared/components/PublicAnomalyWorkspace", page_content)

    def test_public_anomaly_static_payload_shape(self) -> None:
        payload = json.loads((PUBLIC_WEB / "public" / "data" / "anomaly-summary.json").read_text(encoding="utf-8-sig"))

        self.assertIn("snapshot", payload)
        self.assertIn("loan_pressure", payload)
        self.assertIn("short_pressure", payload)
        self.assertIn("news", payload)

        self.assertGreaterEqual(len(payload["loan_pressure"]), 3)
        self.assertGreaterEqual(len(payload["short_pressure"]), 3)
        self.assertGreaterEqual(len(payload["news"]), 3)

        loan_row = payload["loan_pressure"][0]
        for key in ("code", "name", "loan_balance", "loan_change_5d_pct", "status", "summary_line"):
            self.assertIn(key, loan_row)

        short_row = payload["short_pressure"][0]
        for key in ("code", "name", "short_balance_ratio", "short_trade_ratio", "status", "summary_line"):
            self.assertIn(key, short_row)


if __name__ == "__main__":
    unittest.main()
