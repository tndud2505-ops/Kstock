from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "ui-shared" / "components" / "StockPriceChart.tsx"
CHART_STYLES = ROOT / "ui-shared" / "styles" / "stockDetailV2.css"


class StockPriceChartInteractionContractTests(unittest.TestCase):
    def test_selected_candle_exposes_complete_daily_values(self) -> None:
        source = CHART.read_text(encoding="utf-8")

        for token in (
            "selectedCandleDate",
            "previousClose",
            "selectedPreviousCloseMovePct",
            "chart-selected-candle",
            "선택한 캔들 상세정보",
            "시가",
            "종가",
            "고가",
            "저가",
            "전일 종가",
            "전일 대비",
            "시가 대비",
            "거래량",
        ):
            self.assertIn(token, source)

    def test_pointer_keyboard_close_and_drag_guard_are_preserved(self) -> None:
        source = CHART.read_text(encoding="utf-8")

        self.assertIn("DRAG_THRESHOLD_PX", source)
        self.assertIn("dragMovedRef.current", source)
        self.assertIn("pointerCandleDateRef.current", source)
        self.assertIn('event.key !== "Enter" && event.key !== " "', source)
        self.assertIn('event.key !== "Escape"', source)
        self.assertIn('aria-label="일봉 정보 닫기"', source)
        self.assertIn("else setSelectedCandleDate(null)", source)
        self.assertIn("current === date ? null : date", source)
        self.assertIn("onPointerCancel={cancelDrag}", source)

    def test_shared_styles_define_korean_market_colors_and_are_loaded_by_both_apps(self) -> None:
        styles = CHART_STYLES.read_text(encoding="utf-8")
        public_main = (ROOT / "public-web" / "src" / "main.tsx").read_text(encoding="utf-8")
        operator_main = (ROOT / "KIWOMWEB" / "src" / "main.tsx").read_text(encoding="utf-8")

        self.assertRegex(styles, r"--chart-up-color:\s*#[0-9a-fA-F]{6}")
        self.assertRegex(styles, r"--chart-down-color:\s*#[0-9a-fA-F]{6}")
        self.assertIn(".candle-up", styles)
        self.assertIn("fill: var(--chart-up-color)", styles)
        self.assertIn(".candle-down", styles)
        self.assertIn("fill: var(--chart-down-color)", styles)
        self.assertRegex(styles, r"\.chart-stage\.rich-chart\s*\{[^}]*position:\s*relative")
        self.assertRegex(
            styles,
            re.compile(
                r"\.legend-swatch\.is-candle\s*\{[^}]*linear-gradient\([^;]*var\(--chart-up-color\)[^;]*var\(--chart-down-color\)",
                re.DOTALL,
            ),
        )
        self.assertIn("../../ui-shared/styles/stockDetailV2.css", public_main)
        self.assertIn("../../ui-shared/styles/stockDetailV2.css", operator_main)

    def test_volume_band_is_visibly_labeled_without_covering_chart_data(self) -> None:
        source = CHART.read_text(encoding="utf-8")
        styles = CHART_STYLES.read_text(encoding="utf-8")

        self.assertIn('className="chart-volume-surface"', source)
        self.assertIn('className="chart-volume-baseline"', source)
        self.assertIn('className="chart-volume-label"', source)
        self.assertIn("거래량", source)
        self.assertIn(".chart-volume-surface", styles)
        self.assertIn(".chart-volume-baseline", styles)
        self.assertIn(".chart-volume-label", styles)

    def test_full_chart_controls_stay_in_one_row_without_candle_legend(self) -> None:
        source = CHART.read_text(encoding="utf-8")

        self.assertIn('className="chart-controls"', source)
        self.assertIn('aria-label="차트 확대 축소"', source)
        self.assertIn("availableLegendItems.map", source)
        self.assertNotIn('<i className="legend-swatch is-candle" /> 캔들', source)
        self.assertNotIn("\n              전체\n", source)
        self.assertNotIn("toggleCandleOnly", source)
        self.assertNotIn('className="chart-reset-button" onClick', source)


if __name__ == "__main__":
    unittest.main()
