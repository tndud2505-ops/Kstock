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
        self.assertIn("color?: string;", content)
        self.assertIn("isAnnotationColor", content)

    def test_full_chart_uses_one_color_picker_for_lines_and_new_drawings(self) -> None:
        chart = CHART.read_text(encoding="utf-8")
        css = CSS.read_text(encoding="utf-8")

        for token in (
            'const CHART_LINE_COLORS_STORAGE_KEY = "kstock.chart.line-colors.v1"',
            'value: "drawing", label: "그리기 도형"',
            'className="chart-color-picker-trigger"',
            'id="chart-color-popover"',
            "color: lineColors.drawing",
            "style={annotation.color ? { stroke: annotation.color } : undefined}",
            "style={annotation.color ? { fill: annotation.color } : undefined}",
        ):
            self.assertIn(token, chart)

        self.assertNotIn("chart-legend-color-control", chart)
        self.assertIn(".chart-color-popover", css)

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
            "handleCandleKeyDown",
            "annotations.map",
            "touch-action: none",
        ):
            self.assertIn(token, chart + "\n" + css)
        self.assertIn("stockCode={code}", full_chart)
        self.assertIn("annotationsEnabled", full_chart)
        self.assertIn("stockCode={code}", workspace)
        self.assertIn("stock-full-chart-rail-body", full_chart)
        self.assertIn("aria-expanded={infoOpen}", full_chart)
        self.assertIn("grid-template-columns: minmax(0, 1fr) 0.7rem var(--stock-full-chart-rail-width, 24rem)", css)


if __name__ == "__main__":
    unittest.main()
