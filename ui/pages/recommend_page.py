from __future__ import annotations

from typing import Callable, List

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QComboBox,
    QCheckBox, QDoubleSpinBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QGroupBox, QGridLayout, QToolButton, QMessageBox,
)

from services.models import RecommendationRowData, RecommendationWeights
from logic.core_logic import WEIGHT_PRESETS

# ---------------------------------------------------------------------------
# 추천 로직 설명 텍스트
# ---------------------------------------------------------------------------
_REC_HELP: dict[str, str] = {
    "추천 모드": (
        "TotalScore 계산 시 RS·Pattern·Quality 세 점수의\n"
        "가중치 비율을 한 번에 바꾸는 프리셋입니다.\n\n"
        "[ 프리셋별 가중치 (RS / Pattern / Quality) ]\n"
        "  · 균형형      : 50 / 35 / 15\n"
        "  · RS 우선형   : 65 / 25 / 10\n"
        "  · 패턴 우선형 : 35 / 50 / 15\n"
        "  · 안정형      : 40 / 30 / 30\n\n"
        "모드를 바꾸면 가중치가 자동 변경되고\n"
        "새로고침 시 TotalScore가 재계산되어 순위가 바뀝니다.\n"
        "프리셋 선택 후 수동으로 가중치를 미세 조정할 수도 있습니다."
    ),
    "TotalScore": (
        "최종 추천 점수 (0~100)입니다.\n\n"
        "[ 계산 공식 ]\n"
        "  TotalScore = w_rs × RS + w_pat × PatternScore + w_qual × QualityScore\n\n"
        "[ 가중치 정규화 ]\n"
        "  입력 가중치 합이 100이 아니어도 자동 정규화됩니다.\n"
        "  예) RS=50, Pattern=35, Quality=15 (합계 100)\n"
        "      → w_rs = 50/100 = 0.50\n"
        "      → w_pat = 35/100 = 0.35\n"
        "      → w_qual = 15/100 = 0.15\n\n"
        "  예) RS=80, Pattern=40, Quality=20 (합계 140)\n"
        "      → w_rs = 80/140 ≈ 0.571\n"
        "      → w_pat = 40/140 ≈ 0.286\n"
        "      → w_qual = 20/140 ≈ 0.143\n\n"
        "  세 가중치가 모두 0이면 각각 1/3로 균등 배분됩니다.\n\n"
        "[ 서브 점수가 None인 경우 ]\n"
        "  RS / PatternScore / QualityScore가 None이면 0으로 처리합니다.\n\n"
        "높을수록 종합 추천 우선순위가 높습니다."
    ),
    "RS 가중치": (
        "RS Score (0~100)에 부여하는 비중입니다.\n\n"
        "[ RS Score란? ]\n"
        "  같은 산업그룹 내 리더 종목 대비 후발주가\n"
        "  얼마나 잘 추종하는지를 점수화한 것입니다.\n"
        "  (rs_laggard.py에서 계산)\n\n"
        "[ TotalScore 반영 방식 ]\n"
        "  TotalScore += (RS가중치 / 전체가중치합) × RS Score\n\n"
        "[ 프리셋별 RS 가중치 ]\n"
        "  · 균형형 50  → 정규화 0.50\n"
        "  · RS 우선형 65  → 정규화 0.65\n"
        "  · 패턴 우선형 35  → 정규화 0.35\n"
        "  · 안정형 40  → 정규화 0.40\n\n"
        "값을 높이면 리더 추종 강한 후발주가 상위로 올라옵니다."
    ),
    "Pattern 가중치": (
        "PatternScore (0~100)에 부여하는 비중입니다.\n\n"
        "[ PatternScore란? ]\n"
        "  차트 패턴 품질 점수입니다. 패턴 종류별로\n"
        "  기본 점수가 부여되며 조건 충족 시 보너스가 가산됩니다.\n\n"
        "[ TotalScore 반영 방식 ]\n"
        "  TotalScore += (Pattern가중치 / 전체가중치합) × PatternScore\n\n"
        "[ 프리셋별 Pattern 가중치 ]\n"
        "  · 균형형 35  → 정규화 0.35\n"
        "  · RS 우선형 25  → 정규화 0.25\n"
        "  · 패턴 우선형 50  → 정규화 0.50\n"
        "  · 안정형 30  → 정규화 0.30\n\n"
        "값을 높이면 기술적 패턴이 좋은 종목이 상위로 올라옵니다."
    ),
    "Quality 가중치": (
        "QualityScore (0~100)에 부여하는 비중입니다.\n\n"
        "[ QualityScore 계산 로직 — 5가지 요소의 평균 ]\n"
        "  유효한 요소들의 개별 점수를 합산 후 개수로 나눕니다.\n\n"
        "  ① ATR (변동성) : 0~3 범위, 낮을수록 고점수\n"
        "     점수 = (1 - ATR/3) × 100  (안정적일수록 높음)\n\n"
        "  ② gap20 (MA20 괴리율) : 1.5% 부근이 이상적\n"
        "     점수 = (1 - |gap20 - 1.5| / 8) × 100\n\n"
        "  ③ gap60 (MA60 괴리율) : 2.0% 부근이 이상적\n"
        "     유효범위 -3~10%, 점수 = (1 - |gap60 - 2.0| / 10) × 100\n\n"
        "  ④ vol_ratio (거래량 비율) : 1.2 부근이 이상적\n"
        "     유효범위 0.5~3.0, 점수 = (1 - |vol_ratio - 1.2| / 1.2) × 100\n\n"
        "  ⑤ similarity (리더 유사도) : 높을수록 좋음\n"
        "     점수 = similarity × 100  (0~1 범위 클램프)\n\n"
        "  ▸ None이거나 NaN인 요소는 계산에서 제외 (개수에도 불포함)\n"
        "  ▸ 전부 None이면 QualityScore = 0\n\n"
        "[ TotalScore 반영 방식 ]\n"
        "  TotalScore += (Quality가중치 / 전체가중치합) × QualityScore\n\n"
        "[ 프리셋별 Quality 가중치 ]\n"
        "  · 균형형 15  → 정규화 0.15\n"
        "  · RS 우선형 10  → 정규화 0.10\n"
        "  · 패턴 우선형 15  → 정규화 0.15\n"
        "  · 안정형 30  → 정규화 0.30\n\n"
        "값을 높이면 변동성 낮고 이평선 근처인 안정 종목이 유리합니다."
    ),
    "Signal": (
        "종목의 시그널 상태입니다.\n\n"
        "[ 시그널 종류 ]\n"
        "  · BULLISH_CANDIDATE (상승 후보)\n"
        "    bullish_score ≥ 45 & bearish_score < 40\n"
        "    상승 추세 진입 가능성이 높은 종목\n\n"
        "  · BEARISH_WATCH (하락 주의)\n"
        "    bearish_score ≥ 40 & bullish_score < 45\n"
        "    하락 추세 진입 또는 약세 전환 가능성\n\n"
        "  · BREAKDOWN (이탈)\n"
        "    breakdown_score ≥ 35\n"
        "    지지선/이평선 이탈 이벤트 발생\n\n"
        "  · NEUTRAL (중립)\n"
        "    어느 방향으로도 명확한 신호 없음\n\n"
        "[ 시그널 필터 옵션 ]\n"
        "  · 전체: 모든 시그널 표시\n"
        "  · 상승후보만: BULLISH_CANDIDATE만\n"
        "  · 하락주의만: BEARISH_WATCH + BREAKDOWN\n"
        "  · 이탈만: BREAKDOWN만"
    ),
    "QualityScore": (
        "현재 자리의 숫자적 품질을 0~100으로 평가합니다.\n"
        "패턴 이름과 무관하게 숫자형 요소만 반영합니다.\n\n"
        "[ 계산 방법 ]\n"
        "  유효한 요소들의 개별 점수를 합산 후 개수로 나눈 평균입니다.\n\n"
        "  ① ATR (변동성, 0~3)\n"
        "     점수 = max(0, 1 - ATR/3) × 100\n"
        "     → ATR 0 = 100점, ATR 1.5 = 50점, ATR 3+ = 0점\n\n"
        "  ② gap20 (현재가와 MA20 괴리율)\n"
        "     이상값: 1.5%\n"
        "     점수 = max(0, 1 - |gap20 - 1.5| / 8) × 100\n"
        "     → gap20 = 1.5% → 100점, gap20 = 9.5% → 0점\n\n"
        "  ③ gap60 (현재가와 MA60 괴리율, 범위 -3~10%)\n"
        "     이상값: 2.0%\n"
        "     점수 = max(0, 1 - |gap60 - 2.0| / 10) × 100\n"
        "     → gap60 = 2% → 100점, gap60 = 12% → 0점\n\n"
        "  ④ vol_ratio (거래량 비율, 범위 0.5~3.0)\n"
        "     이상값: 1.2\n"
        "     점수 = max(0, 1 - |vol_ratio - 1.2| / 1.2) × 100\n"
        "     → vol_ratio = 1.2 → 100점, vol_ratio = 2.4+ → 0점\n\n"
        "  ⑤ similarity (리더와의 상관계수, 0~1)\n"
        "     점수 = similarity × 100\n"
        "     → similarity = 0.8 → 80점\n\n"
        "  ▸ None/NaN인 요소는 계산에서 제외됩니다.\n"
        "  ▸ 모든 요소가 None이면 QualityScore = 0"
    ),
    "Reason": (
        "해당 종목이 이 순위에 오른 주요 근거를 요약합니다.\n\n"
        "[ 표시 형식 ]\n"
        "  패턴이름 / RS 점수 / gap20 값 / ATR 값 / rebound20 값\n\n"
        "[ 예시 ]\n"
        "  TIGHT_BASE / RS 65 / gap20 1.2 / ATR 0.8 / rebound20 3.5\n\n"
        "  · 패턴 이름: 항상 표시\n"
        "  · RS: RS Score가 있을 때만 표시\n"
        "  · gap20: MA20 괴리율이 있을 때만 표시\n"
        "  · ATR: 변동성 값이 있을 때만 표시\n"
        "  · rebound20: 20일 반등폭이 있을 때만 표시\n\n"
        "None인 항목은 Reason에서 생략됩니다."
    ),
    "PatternScore": (
        "차트 패턴의 종합 품질 점수입니다 (0~100).\n\n"
        "[ 기본점수 구성 (합산 후 보너스 적용) ]\n"
        "  · slope20 (20일선 기울기)  : 최대 22점\n"
        "  · slope60 (60일선 기울기)  : 최대 13점\n"
        "  · gap_ma20 (20일선 괴리)   : 최대 12점\n"
        "  · gap_ma60 (60일선 괴리)   : 최대 8점\n"
        "  · pullback (고점 대비 눌림) : 최대 10점\n"
        "  · rebound (저점 대비 반등)  : 최대 10점\n"
        "  · ATR (변동성)             : 최대 15점\n"
        "  · 거래량 비율              : 최대 10점\n\n"
        "[ 패턴별 보너스/페널티 ]\n"
        "  TIGHT_BASE +10 / EARLY_TURN +8 / BREAKOUT_READY +8\n"
        "  UP_CHANNEL +6 / WEAK_MIXED -10 / EXTENDED -20 / NONE -15\n\n"
        "최종 = min(100, max(0, 기본 + 보너스))"
    ),
    "Pattern": (
        "종목에 감지된 차트 패턴 이름입니다.\n\n"
        "━━━ 패턴 종류 ━━━\n\n"
        "■ EARLY_TURN (초기 반전)\n"
        "  조정 후 20일선 기울기가 위로 꺾이고 저점 대비 5%↑ 반등.\n"
        "  MA=MIXED, slope20>0.03, -2.5%≤gap20≤4%, rebound≥5%, ATR<3%\n"
        "  보너스: +8점\n\n"
        "■ TIGHT_BASE (눌림 베이스)\n"
        "  좁은 범위 횡보하며 에너지 축적. 가장 신뢰도 높은 패턴.\n"
        "  slope20>0.02, -2%≤gap20≤3%, pullback 3~12%, ATR<1.8%\n"
        "  보너스: +10점 (최고)\n\n"
        "■ BREAKOUT_READY (돌파 대기)\n"
        "  고점 대비 4% 이내까지 접근, 거래량 유지.\n"
        "  slope20≥0, pullback 0~4%, gap20≥-1%, vol_ratio≥0.9\n"
        "  보너스: +8점\n\n"
        "■ UP_CHANNEL (상승 채널)\n"
        "  20일·60일선 모두 우상향, 꾸준한 상승 추세.\n"
        "  slope20>0.03, slope60>0.01, -1.5%≤gap20≤8%, ATR<3.8%\n"
        "  보너스: +6점\n\n"
        "■ EXTENDED (과열)\n"
        "  gap20 > 12%. 단기 과열 구간. 조정 가능성 높음.\n"
        "  페널티: -20점\n\n"
        "■ WEAK_MIXED (약한 혼합)\n"
        "  MIXED 상태이나 명확한 패턴 없음. 방향 불분명.\n"
        "  페널티: -10점\n\n"
        "■ NONE (패턴 없음)\n"
        "  모든 패턴 조건 불충족 또는 데이터 부족.\n"
        "  페널티: -15점"
    ),
}


class RecommendPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.row_selected: Callable[[str], None] | None = None
        self.refresh_requested: Callable[[], None] | None = None

        self._rows: list[RecommendationRowData] = []

        root = QVBoxLayout(self)

        # === 상단 설정 ===
        settings_row = QHBoxLayout()

        # -- 프리셋 --
        settings_row.addWidget(QLabel("추천 모드"))
        self._preset_combo = QComboBox()
        self._preset_combo.addItems(WEIGHT_PRESETS.keys())
        self._preset_combo.currentTextChanged.connect(self._on_preset_changed)
        settings_row.addWidget(self._preset_combo)
        settings_row.addWidget(self._make_help_btn("추천 모드"))

        # -- 가중치 조절 --
        weight_group = QGroupBox("가중치")
        wg_lay = QHBoxLayout(weight_group)
        wg_lay.addWidget(QLabel("RS"))
        self._w_rs = QDoubleSpinBox()
        self._w_rs.setRange(0, 100)
        self._w_rs.setValue(50)
        wg_lay.addWidget(self._w_rs)
        wg_lay.addWidget(self._make_help_btn("RS 가중치"))
        wg_lay.addWidget(QLabel("Pattern"))
        self._w_pat = QDoubleSpinBox()
        self._w_pat.setRange(0, 100)
        self._w_pat.setValue(35)
        wg_lay.addWidget(self._w_pat)
        wg_lay.addWidget(self._make_help_btn("Pattern 가중치"))
        wg_lay.addWidget(QLabel("Quality"))
        self._w_qual = QDoubleSpinBox()
        self._w_qual.setRange(0, 100)
        self._w_qual.setValue(15)
        wg_lay.addWidget(self._w_qual)
        wg_lay.addWidget(self._make_help_btn("Quality 가중치"))
        settings_row.addWidget(weight_group)

        # -- 시그널 필터 --
        settings_row.addWidget(QLabel("Signal"))
        self._signal_combo = QComboBox()
        self._signal_combo.addItems(["전체", "상승후보만", "하락주의만", "이탈만"])
        settings_row.addWidget(self._signal_combo)
        settings_row.addWidget(self._make_help_btn("Signal"))

        # -- 패턴/점수 설명 --
        settings_row.addWidget(self._make_help_btn("Pattern"))
        settings_row.addWidget(self._make_help_btn("PatternScore"))

        # -- 새로고침 --
        btn_refresh = QPushButton("새로고침")
        btn_refresh.setObjectName("PrimaryButton")
        btn_refresh.clicked.connect(self._on_refresh)
        settings_row.addWidget(btn_refresh)

        # -- 전체 로직 설명 --
        btn_help_all = QPushButton("📖 추천 로직 설명")
        btn_help_all.clicked.connect(self._show_all_help)
        settings_row.addWidget(btn_help_all)

        settings_row.addStretch(1)

        root.addLayout(settings_row)

        # === 요약 ===
        self.summary_label = QLabel("추천 결과 없음")
        root.addWidget(self.summary_label)

        # === 테이블 ===
        self._table = self._create_table()
        root.addWidget(self._table)

    # ------------------------------------------------------------------
    # 테이블
    # ------------------------------------------------------------------
    _HEADERS = [
        "Rank", "TotalScore", "Signal", "Code", "Name",
        "Group", "Pattern", "PatternScore", "RS", "QualityScore",
        "Bullish", "Bearish", "Reason",
    ]

    def _create_table(self) -> QTableWidget:
        table = QTableWidget(0, len(self._HEADERS))
        table.setHorizontalHeaderLabels(self._HEADERS)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.cellDoubleClicked.connect(self._on_double_click)
        return table

    # ------------------------------------------------------------------
    # 공개 API
    # ------------------------------------------------------------------
    def get_weights(self) -> RecommendationWeights:
        return RecommendationWeights(
            rs=self._w_rs.value(),
            pattern=self._w_pat.value(),
            quality=self._w_qual.value(),
        )

    def get_signal_filter(self) -> str:
        idx = self._signal_combo.currentIndex()
        return ["all", "bullish", "bearish", "breakdown"][idx]

    def set_results(self, rows: list[RecommendationRowData]) -> None:
        self._rows = list(rows)
        self._table.setRowCount(0)
        for row in rows:
            self._append_row(row)
        self.summary_label.setText(f"추천 {len(rows)}개")

    def clear_results(self) -> None:
        self._rows.clear()
        self._table.setRowCount(0)
        self.summary_label.setText("추천 결과 없음")

    # ------------------------------------------------------------------
    # 도우미: 설명 버튼
    # ------------------------------------------------------------------
    @staticmethod
    def _make_help_btn(key: str) -> QToolButton:
        text = _REC_HELP.get(key, "")
        btn = QToolButton()
        btn.setText("?")
        btn.setFixedSize(20, 20)
        btn.setStyleSheet(
            "QToolButton { border: 1px solid #94a3b8; border-radius: 10px; "
            "font-weight: bold; font-size: 11px; color: #2563eb; background: #eef2f7; }"
            "QToolButton:hover { background: #dbeafe; }"
        )
        btn.setToolTip(text)
        btn.clicked.connect(lambda _checked=False, t=text, k=key:
                            QMessageBox.information(None, k, t))
        return btn

    def _show_all_help(self) -> None:
        lines = []
        score_keys = ["추천 모드", "TotalScore", "RS 가중치", "Pattern 가중치",
                      "Quality 가중치", "QualityScore", "PatternScore", "Signal", "Reason"]
        pattern_key = "Pattern"
        lines.append("━━━ 추천 점수 로직 ━━━")
        for key in score_keys:
            if key in _REC_HELP:
                lines.append(f"\n■ {key}\n{_REC_HELP[key]}")
        if pattern_key in _REC_HELP:
            lines.append("\n━━━ 패턴 종류 설명 ━━━")
            lines.append(f"\n{_REC_HELP[pattern_key]}")
        QMessageBox.information(self, "추천 로직 & 패턴 설명", "\n".join(lines))

    # ------------------------------------------------------------------
    # 내부
    # ------------------------------------------------------------------
    def _append_row(self, row: RecommendationRowData) -> None:
        r = self._table.rowCount()
        self._table.insertRow(r)
        values = [
            str(row.rank),
            f"{row.total_score:.1f}",
            row.signal_state,
            row.code,
            row.name,
            row.group_key,
            row.pattern_name,
            f"{row.pattern_score:.1f}",
            f"{row.rs_score:.1f}",
            f"{row.quality_score:.1f}",
            f"{row.bullish_score:.0f}",
            f"{row.bearish_score:.0f}",
            row.reason,
        ]
        for c, v in enumerate(values):
            item = QTableWidgetItem(v)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            # Signal state 색상
            if c == 2:
                if row.signal_state == "BULLISH_CANDIDATE":
                    item.setForeground(Qt.darkGreen)
                elif row.signal_state == "BEARISH_WATCH":
                    item.setForeground(Qt.darkRed)
                elif row.signal_state == "BREAKDOWN":
                    item.setForeground(Qt.red)
            self._table.setItem(r, c, item)

    def _on_preset_changed(self, name: str) -> None:
        w = WEIGHT_PRESETS.get(name)
        if w is not None:
            self._w_rs.setValue(w.rs)
            self._w_pat.setValue(w.pattern)
            self._w_qual.setValue(w.quality)
            self._on_refresh()

    def _on_refresh(self) -> None:
        if self.refresh_requested:
            self.refresh_requested()

    def _on_double_click(self, row: int, _col: int) -> None:
        item = self._table.item(row, 3)  # Code 컬럼
        if item and self.row_selected:
            self.row_selected(item.text().strip())
