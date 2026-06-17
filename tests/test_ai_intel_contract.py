from __future__ import annotations

import importlib.util
import pickle
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AI_DIGEST_PATH = ROOT / "domains" / "events" / "ai_digest_domain.py"
API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
STUB_VALIDATION_PATH = ROOT / "scripts" / "stub_validation.py"
STOCK_API_PATH = ROOT / "KIWOMWEB" / "src" / "api" / "stockApi.ts"
RESEARCH_LAB_API_PATH = ROOT / "KIWOMWEB" / "src" / "api" / "researchLabApi.ts"
CHART_TYPES_PATH = ROOT / "KIWOMWEB" / "src" / "types" / "chart.ts"
RESEARCH_LAB_TYPES_PATH = ROOT / "KIWOMWEB" / "src" / "types" / "researchLab.ts"
STOCK_DETAIL_PAGE_PATH = ROOT / "KIWOMWEB" / "src" / "pages" / "StockDetailPage.tsx"
RESEARCH_LAB_PAGE_PATH = ROOT / "KIWOMWEB" / "src" / "pages" / "ResearchLabPage.tsx"
APP_PATH = ROOT / "KIWOMWEB" / "src" / "app" / "App.tsx"
SIDENAV_PATH = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "SideNav.tsx"


def _load_module(path: Path, name: str):
    if not path.exists():
        raise AssertionError(f"Missing required file: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"Unable to load module from: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AiIntelBackendContractTest(unittest.TestCase):
    def test_ai_digest_domain_keeps_research_lab_summary_and_drops_stock_ai_intel_metadata(self) -> None:
        module = _load_module(AI_DIGEST_PATH, "ai_digest_domain_test")
        summary_builder = getattr(module, "build_research_lab_summary", None)
        self.assertTrue(callable(summary_builder), "build_research_lab_summary should exist")

        content = AI_DIGEST_PATH.read_text(encoding="utf-8")
        for token in (
            "def build_research_lab_summary(",
            '"id": "longterm_summary"',
            '"id": "research_lab_summary"',
        ):
            self.assertIn(token, content)

        for token in (
            "def build_stock_ai_intel_payload(",
            '"id": "stock_ai_intel"',
            '"/api/stocks/{code}/intel"',
            "build_stock_ai_intel_payload()",
        ):
            self.assertNotIn(token, content)

    def test_api_server_removes_research_lab_routes_and_drops_stock_event_ai_routes(self) -> None:
        content = API_SERVER_PATH.read_text(encoding="utf-8")
        for token in (
            '@app.get("/api/research-lab/summary"',
            "def research_lab_summary(",
            '@app.get("/api/stocks/{code}/events"',
            "def get_stock_events(",
            '@app.get("/api/stocks/{code}/intel"',
            "def get_stock_ai_intel(",
        ):
            self.assertNotIn(token, content)

    def test_stub_validation_drops_removed_stock_event_probe(self) -> None:
        content = STUB_VALIDATION_PATH.read_text(encoding="utf-8")
        for token in (
            'results["stock_events"]',
            '"stock_events": "/api/stocks/{code}/events"',
            "/api/stocks/005930/events",
        ):
            self.assertNotIn(token, content)

    def test_stub_validation_drops_legacy_desktop_runtime_outputs(self) -> None:
        content = STUB_VALIDATION_PATH.read_text(encoding="utf-8")
        for token in (
            "from bootstrap.main_window import MainWindow",
            '"modules": ["platform-contracts", "web-frontend", "desktop-runtime"',
            "desktop-report.json",
            "desktop_passed",
            'report.get("desktop"',
            "def run_desktop_validation(",
        ):
            self.assertNotIn(token, content)

    def test_api_server_normalizes_kiwoom_daily_cache_columns_for_chart_payload(self) -> None:
        module = _load_module(API_SERVER_PATH, "api_server_chart_contract_test")
        normalizer = getattr(module, "_load_chart_daily_df", None)
        candle_builder = getattr(module, "_to_chart_candles", None)
        self.assertTrue(callable(normalizer), "_load_chart_daily_df should exist")
        self.assertTrue(callable(candle_builder), "_to_chart_candles should exist")

        cache_dir = ROOT / "cache" / "daily"
        cache_dir.mkdir(parents=True, exist_ok=True)
        temp_code = "ZZTEST"
        temp_path = cache_dir / f"{temp_code}.pkl"
        fixture = [
            {"일자": "20260605", "시가": "1000", "고가": "1100", "저가": "990", "현재가": "1080", "거래량": "10000"},
            {"일자": "20260604", "시가": "980", "고가": "1020", "저가": "970", "현재가": "1005", "거래량": "8000"},
        ]
        with temp_path.open("wb") as handle:
            pickle.dump(fixture, handle)
        self.addCleanup(lambda: temp_path.unlink(missing_ok=True))

        normalized = normalizer(temp_code)
        self.assertFalse(normalized.empty)
        self.assertEqual(["date", "open", "high", "low", "close", "volume"], normalized.columns[:6].tolist())

        candles = candle_builder(normalized, 120)
        self.assertEqual(2, len(candles))
        self.assertEqual("20260604", candles[0]["date"])
        self.assertEqual(1005.0, candles[0]["close"])


class AiIntelUiContractTest(unittest.TestCase):
    def test_frontend_removes_research_lab_contracts(self) -> None:
        stock_api = STOCK_API_PATH.read_text(encoding="utf-8")
        chart_types = CHART_TYPES_PATH.read_text(encoding="utf-8")
        app_content = APP_PATH.read_text(encoding="utf-8")
        nav_content = SIDENAV_PATH.read_text(encoding="utf-8")

        for token in (
            "ResearchLabPage",
            'path="/research-lab"',
            'to="/research-lab"',
            "AI Research Lab",
            "fetchResearchLabSummary",
            "ResearchLabSummary",
            "fetchStockAiIntel",
            "fetchStockEvents",
            "StockAiIntelPayload",
            "StockEventsPayload",
        ):
            self.assertNotIn(token, stock_api + "\n" + chart_types + "\n" + app_content + "\n" + nav_content)

        self.assertFalse(RESEARCH_LAB_API_PATH.exists())
        self.assertFalse(RESEARCH_LAB_TYPES_PATH.exists())
        self.assertFalse(RESEARCH_LAB_PAGE_PATH.exists())

    def test_stock_detail_page_does_not_render_event_or_ai_panels(self) -> None:
        content = STOCK_DETAIL_PAGE_PATH.read_text(encoding="utf-8")
        chart_types = CHART_TYPES_PATH.read_text(encoding="utf-8")
        for token in (
            "fetchStockAiIntel",
            "fetchStockEvents",
            "aiIntelQuery",
            "eventsQuery",
            'Panel title="AI 인텔"',
            'Panel title="이벤트 · 리스크"',
            "AI 요약",
            "추가 설명",
        ):
            self.assertNotIn(token, content)

        for token in (
            "chartStartIndex",
            "foreign_avg_source",
        ):
            self.assertIn(token, content + "\n" + chart_types)

    def test_chart_contract_tracks_foreign_avg_source(self) -> None:
        api_content = API_SERVER_PATH.read_text(encoding="utf-8")
        chart_types = CHART_TYPES_PATH.read_text(encoding="utf-8")
        for token in (
            "foreign_avg_source",
            '"scan_snapshot"',
            '"close_placeholder"',
        ):
            self.assertIn(token, api_content + "\n" + chart_types)

    def test_local_operator_routes_are_search_longterm_and_autotrade_only(self) -> None:
        app_content = APP_PATH.read_text(encoding="utf-8")
        nav_content = SIDENAV_PATH.read_text(encoding="utf-8")

        for token in (
            'path="/scanner"',
            'to: "/scanner"',
            'path="/longterm"',
            'to: "/longterm"',
            'path="/autotrade"',
            'to: "/autotrade"',
            "종목검색",
            "산업군",
            "자동매매",
        ):
            self.assertIn(token, app_content + "\n" + nav_content)

        for token in (
            "ResearchLabPage",
            'path="/research-lab"',
            'to="/research-lab"',
            "AI Lab",
            "AI Research Lab",
        ):
            self.assertNotIn(token, app_content + "\n" + nav_content)
