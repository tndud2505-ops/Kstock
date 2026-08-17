from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


class PublicAdFitScoreCleanupContractTest(unittest.TestCase):
    def test_desktop_adfit_uses_the_approved_right_rail_unit(self) -> None:
        banner = (PUBLIC_WEB / "src" / "app" / "KakaoAdFitBanner.tsx").read_text(encoding="utf-8")
        layout = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            'id: "DAN-nAlLQwAbcgXEhRnk"',
            'width: "160"',
            'height: "600"',
            '"https://t1.kakaocdn.net/kas/static/ba.min.js"',
            '"(min-width: 1360px)"',
            "useDesktopAdFitVisibility",
        ):
            self.assertIn(token, banner)
        self.assertIn("showDesktopAd", layout)
        self.assertIn("@media (min-width: 1360px)", stylesheet)
        self.assertIn("grid-template-columns: 4.7rem minmax(0, 1fr) 160px;", stylesheet)
        self.assertNotIn("DAN-NuCEQmwakaAKHv6p", banner)
        self.assertNotIn("DAN-BSqyibr7MQgFxk0p", banner)
        self.assertNotIn("public-adfit-banner.is-mobile", stylesheet)

    def test_scanner_keeps_filters_without_the_redundant_score_tab(self) -> None:
        scanner = (PUBLIC_WEB / "src" / "pages" / "public" / "ScannerPage.tsx").read_text(encoding="utf-8")
        stylesheet = (PUBLIC_WEB / "src" / "styles" / "global.css").read_text(encoding="utf-8")

        for token in (
            '<summary>필터</summary>',
            'className="scanner-workbench-panel"',
            'aria-label="차트 유형"',
            'aria-label="보조 조건"',
            'aria-label="수치 조건"',
        ):
            self.assertIn(token, scanner)
        for removed_token in (
            "activeWorkbenchTab",
            "scanner-workbench-tabs",
            "scanner-score-panel",
            'nextParams.set("tab"',
            'searchParams.get("tab")',
        ):
            self.assertNotIn(removed_token, scanner)
        self.assertNotIn(".scanner-workbench-tabs", stylesheet)


if __name__ == "__main__":
    unittest.main()
