from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AUTOTRADE_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "AutoTradePage.tsx"
SIDENAV = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "SideNav.tsx"
LONGTERM_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "LongTermPage.tsx"
LONGTERM_SHARED = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "LongTermSharedUi.tsx"
LONGTERM_LABELS = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "longtermLabels.ts"
CANDIDATE_TAB = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "CandidateTab.tsx"
SCAN_PAGE = ROOT / "KIWOMWEB" / "src" / "pages" / "ScanPage.tsx"
TOP_STATUS = ROOT / "KIWOMWEB" / "src" / "components" / "layout" / "TopStatusBar.tsx"
AUTOTRADE_OPERATOR_SUMMARY = ROOT / "KIWOMWEB" / "src" / "utils" / "autotradeOperatorSummary.ts"


class OperatorUiCopyContractTests(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_autotrade_exposes_real_only_engine_and_triage_tabs(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        sidenav = self.read(SIDENAV)
        top_status = self.read(TOP_STATUS)
        operator_summary = self.read(AUTOTRADE_OPERATOR_SUMMARY)
        for token in (
            '"buyReview"',
            '"blocked"',
            '실거래 엔진',
            '엔진 시작',
            '엔진 중지',
            '주문 가능',
            '재검토',
            '보류 후보',
            '후보 숨김',
            '보유·주문 기록',
            '로그인 후 ON',
            '서버 확인',
            '서버 확인 후 스캔',
            'API 연결 확인',
            '현재 상태',
            '가장 큰 문제',
            '다음 행동',
            '상세 보기',
            'useState<AutoTradeTab>("buyReview")',
            'contextBrakeVisualOn',
            'const [contextBrakePending, setContextBrakePending] = useState(false);',
            'const [pendingContextBrakeEnabled, setPendingContextBrakeEnabled] = useState<boolean | null>(null);',
            'checked={contextBrakeChecked}',
            '실거래 엔진을 먼저 중지하고 추격위험 방어를 끕니다. 계속할까요?',
            '엔진 중지 후 방어 OFF',
            'hasQueryError ? refreshConsole',
        ):
            self.assertIn(token, content + sidenav + top_status + operator_summary)
        self.assertNotIn('setActionBusy("ctx")', content)
        self.assertNotIn('engineActive && mode === "real" && contextBrakeEnabled', content)
        self.assertNotIn('모의 운용', content)
        self.assertNotIn('모의 엔진', content)

    def test_autotrade_external_gateway_uses_gateway_open_cta(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        for token in (
            'const openGatewaySessionConsole = () => {',
            'const disconnectedConnectAction = externalGatewayMode ? openGatewaySessionConsole : () => runAccountAction("connect");',
            'const disconnectedPrepareAction = externalGatewayMode ? openGatewaySessionConsole : () => runAccountAction("prepare");',
            '"로그인 서버 열기"',
            '"로그인 서버 여는 중..."',
            'onClick={readinessBannerUsesStatusRefresh ? refreshConsole : disconnectedPrepareAction}',
        ):
            self.assertIn(token, content)

    def test_longterm_uses_korean_operator_labels(self) -> None:
        labels = self.read(LONGTERM_LABELS)
        shared = self.read(LONGTERM_SHARED)
        page = self.read(LONGTERM_PAGE)
        candidate = self.read(CANDIDATE_TAB)

        for token in (
            '사이클 점검',
            '산업 분류',
            '테마 / 근거',
            '후보 보드',
            '검증 현황',
        ):
            self.assertIn(token, labels)

        for token in (
            '리서치 전용',
            '주문 분리',
            '요약 새로고침',
            '후보 보드 재계산',
            '우선 검토 후보',
        ):
            self.assertIn(token, shared)

        for token in (
            '한 화면 검토',
            '핵심 근거부터 점검',
            '실행 흐름에는 반영되지 않습니다.',
        ):
            self.assertIn(token, page)

        for token in (
            '다음 조치',
            '매핑 확인',
            '1500 준비',
            '점수 반영 검토',
            '관찰 유지',
        ):
            self.assertIn(token, candidate)

    def test_scan_reduces_internal_copy_and_raw_group_key_surface(self) -> None:
        content = self.read(SCAN_PAGE)
        self.assertNotIn('eyebrow="Signal Workbench"', content)
        self.assertNotIn('필요한 조건만 고른 뒤 적용하세요.', content)
        self.assertNotIn('{row.group_key || row.group || "--"}', content)
        self.assertIn('상태별 보기', content)
        self.assertIn('사용방법 보기', content)
        self.assertIn('openHelpContextMenu', content)
        self.assertIn('수치 조건', content)
        self.assertNotIn('비교 필터 추가', content)
        self.assertNotIn('compareRule', content)


if __name__ == "__main__":
    unittest.main()
