from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "ui-shared" / "components" / "StockPriceChart.tsx"
WORKSPACE = ROOT / "ui-shared" / "components" / "PublicStockDetailWorkspace.tsx"
FULL_CHART = ROOT / "public-web" / "src" / "pages" / "public" / "PublicStockFullChartView.tsx"
STORAGE = ROOT / "ui-shared" / "utils" / "chartAnnotations.ts"
CSS = ROOT / "public-web" / "src" / "styles" / "global.css"


class ChartAnnotationsContractTest(unittest.TestCase):
    def test_storage_is_versioned_and_per_stock(self) -> None:
        content = STORAGE.read_text(encoding="utf-8")
        self.assertIn('const STORAGE_PREFIX = "kiwom.chartAnnotations.v1"', content)
        self.assertIn("chartAnnotationStorageKey(stockCode: string)", content)
        self.assertIn("window.localStorage.getItem", content)
        self.assertIn("window.localStorage.setItem", content)

    def test_full_chart_exposes_tools_and_coordinate_rendering(self) -> None:
        chart = CHART.read_text(encoding="utf-8")
        workspace = WORKSPACE.read_text(encoding="utf-8")
        full_chart = FULL_CHART.read_text(encoding="utf-8")
        css = CSS.read_text(encoding="utf-8")
        for token in (
            'type AnnotationTool = "navigate" | "line" | "point"',
            'aria-label="직선 그리기"',
            'aria-label="점 찍기"',
            'aria-label="그리기 되돌리기"',
            'aria-label="그리기 전체 지우기"',
            "chartView.priceFromY(y)",
            "chartView.dateToX(anchor.date)",
            "handleCandleKeyDown",
            "annotations.map",
            "touch-action: none",
            "chart-overlay",
            "has-selected-candle-left",
            "has-selected-candle-right",
            "flex-direction: column",
        ):
            self.assertIn(token, chart + "\n" + css)
        self.assertIn("stockCode={code}", full_chart)
        self.assertIn("annotationsEnabled", full_chart)
        self.assertIn("stockCode={code}", workspace)
        self.assertNotIn('legend-swatch is-candle', chart)


if __name__ == "__main__":
    unittest.main()
