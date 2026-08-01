from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SIMULATION_PAGE = ROOT / "public-web" / "src" / "pages" / "public" / "SimulationPage.tsx"
RS_WORKSPACE = ROOT / "ui-shared" / "components" / "RsLeaderboardWorkspace.tsx"


class SimulationRsMobileUiContractTests(unittest.TestCase):
    def test_simulation_trade_exploration_is_available_on_mobile(self) -> None:
        source = SIMULATION_PAGE.read_text(encoding="utf-8")
        for token in (
            "type TradeSortKey",
            "sortTradeRows(rows, sortKey)",
            "sortedRows.map",
            "simulation-v2-mobile-trade-detail",
            "simulation-v2-mobile-detail-link",
            "simulation-v2-static-notice",
            "to={`/stocks/${row.code}`}",
        ):
            self.assertIn(token, source)

    def test_rs_mobile_lists_sorting_and_keyboard_selection_are_wired(self) -> None:
        source = RS_WORKSPACE.read_text(encoding="utf-8")
        for token in (
            "type RsGroupSortKey",
            "type RsMemberSortKey",
            "rs-mobile-group-list",
            "rs-mobile-member-list",
            "tabIndex={0}",
            "aria-selected=",
            "onKeyDown=",
            "scrollIntoView",
            "selectedMembers.map",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
