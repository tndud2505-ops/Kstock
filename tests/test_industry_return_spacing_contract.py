from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UI_SHARED = ROOT / "ui-shared"
PUBLIC_WEB = ROOT / "public-web"


class IndustryReturnSpacingContractTest(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_industry_return_charts_use_shared_period_weighted_spacing(self) -> None:
        helper = UI_SHARED / "utils" / "industryReturnSpacing.ts"
        self.assertTrue(helper.is_file(), "expected shared industry return spacing helper")

        helper_content = self.read(helper)
        for token in (
            'export const INDUSTRY_RETURN_HORIZON_POSITION_UNITS = {',
            '"12M": 0',
            '"6M": 2',
            '"3M": 4',
            '"1M": 5',
            '"5D": 5.5',
            "export function buildWeightedHorizonXPositions",
        ):
            self.assertIn(token, helper_content)

        shared_industry_component = self.read(UI_SHARED / "components" / "LongTermIndustryExplorer.tsx")
        methodology_page = self.read(PUBLIC_WEB / "src" / "pages" / "public" / "MethodologyPage.tsx")

        self.assertGreaterEqual(
            shared_industry_component.count("buildWeightedHorizonXPositions("),
            2,
        )
        self.assertNotIn("x: 24 + index * 63", shared_industry_component)
        self.assertNotIn("x: 24 + index * 46", shared_industry_component)

        self.assertGreaterEqual(
            methodology_page.count("buildWeightedHorizonXPositions("),
            1,
        )
        self.assertNotIn("x: 24 + index * 46", methodology_page)


if __name__ == "__main__":
    unittest.main()
