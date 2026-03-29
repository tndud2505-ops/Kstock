from __future__ import annotations

from typing import Callable, List

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit,
    QPlainTextEdit, QTableWidget, QTableWidgetItem, QHeaderView, QGroupBox,
    QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QFrame,
    QToolButton, QMessageBox, QToolTip,
)
from PyQt5.QtCore import QPoint

from services.models import FilterCriteria, MainRowData
from logic.core_logic import FILTER_PRESETS, apply_main_filter as apply_filter

# ---------------------------------------------------------------------------
# 필터 설명 텍스트 (한국어)
# ---------------------------------------------------------------------------
_HELP_TEXTS: dict[str, str] = {
    "Signal": (
        "종목의 양방향 시그널 상태입니다.\n\n"
        "[ 시그널 종류 ]\n"
        "  · BULLISH_CANDIDATE (상승 후보)\n"
        "    bullish_score ≥ 45 & bearish_score < 40\n"
        "    정배열 또는 의미있는 패턴을 가진 상승 후보\n\n"
        "  · BEARISH_WATCH (하락 주의)\n"
        "    bearish_score ≥ 40 & bullish_score < 45\n"
        "    MA 하향, 이평선 아래, 반등 약화 등 약세 신호\n\n"
        "  · BREAKDOWN (이탈)\n"
        "    breakdown_score ≥ 35\n"
        "    박스 하단, 20일선, 60일선 이탈 이벤트\n\n"
        "  · NEUTRAL (중립)\n"
        "    어느 방향으로도 명확한 신호 없음"
    ),
    "Bullish": (
        "상승 시그널 점수 (0~100)입니다.\n\n"
        "기존 PatternScore를 기반으로 MA 정배열 보너스,\n"
        "상향 기울기 보너스를 더해 계산합니다.\n"
        "45 이상이면 상승 후보로 분류합니다."
    ),
    "Bearish": (
        "하락 시그널 점수 (0~100)입니다.\n"
        "(상승 점수의 역이 아니라 별도로 채점합니다)\n\n"
        "[ 채점 요소 ]\n"
        "  · 20일선 기울기 음수: 최대 20점\n"
        "  · 60일선 기울기 음수: 최대 12점\n"
        "  · 현재가 20일선 아래: 최대 15점\n"
        "  · 현재가 60일선 아래: 최대 10점\n"
        "  · 고점 대비 하락폭 큼: 최대 12점\n"
        "  · 반등 약화 (3% 미만): 최대 8점\n"
        "  · 변동성 급등 (ATR>3%): 최대 10점\n"
        "  · 거래량 위축/패닉: 최대 13점\n\n"
        "40 이상이면 하락 주의 종목으로 분류합니다."
    ),
    "PatternScore": (
        "차트 패턴의 종합 품질 점수입니다 (0~100).\n\n"
        "[ 기본점수 구성 (최대 100점) ]\n"
        "  · slope20 (20일선 기울기)  : 최대 22점\n"
        "    max(0, min(slope20, 0.20)) / 0.20 × 22\n"
        "  · slope60 (60일선 기울기)  : 최대 13점\n"
        "    max(0, min(slope60, 0.12)) / 0.12 × 13\n"
        "  · gap_ma20 (20일선 괴리)   : 최대 12점\n"
        "    -2%~6% 범위, 1.5% 부근이 이상적\n"
        "  · gap_ma60 (60일선 괴리)   : 최대 8점\n"
        "    -3% 이상이면 만점\n"
        "  · pullback (고점 대비 눌림) : 최대 10점\n"
        "    3~15% 범위가 유효\n"
        "  · rebound (저점 대비 반등)  : 최대 10점\n"
        "    5% 이상 시 점수 부여 (상한 15%)\n"
        "  · ATR (변동성)             : 최대 15점\n"
        "    (1 - ATR/3) × 15, 낮을수록 고점수\n"
        "  · 거래량 비율              : 최대 10점\n"
        "    0.9~1.8이면 +10, 0.7~2.5이면 +6\n\n"
        "[ 패턴별 보너스/페널티 ]\n"
        "  EARLY_TURN    : +8점\n"
        "  TIGHT_BASE    : +10점\n"
        "  UP_CHANNEL    : +6점\n"
        "  BREAKOUT_READY: +8점\n"
        "  WEAK_MIXED    : -10점\n"
        "  EXTENDED      : -20점\n"
        "  NONE          : -15점\n\n"
        "[ MA 상태 페널티 ]\n"
        "  MIXED 상태이면 추가 -3점\n\n"
        "최종 점수 = min(100, max(0, 기본점수 합 + 보너스))\n"
        "보통 45 이상이면 의미 있는 패턴으로 봅니다."
    ),
    "EARLY_TURN": (
        "■ 초기 반전 (EARLY_TURN)\n\n"
        "[ 의미 ]\n"
        "  조정 후 초기 반전 신호가 감지된 상태입니다.\n"
        "  20일선 기울기가 위로 꺾이기 시작하고,\n"
        "  저점 대비 반등이 나타나는 초기 단계입니다.\n\n"
        "[ 감지 조건 (모두 충족) ]\n"
        "  · MA 상태 = MIXED (아직 완전 정배열 전)\n"
        "  · slope20 > 0.03 (20일선 기울기 상향)\n"
        "  · slope60 >= 0.0 (60일선 기울기 수평 이상)\n"
        "  · -2.5% ≤ gap20 ≤ 4.0% (20일선 근처)\n"
        "  · gap60 ≥ -3.0% (60일선에서 너무 안 떨어짐)\n"
        "  · rebound20 ≥ 5.0% (저점 대비 5%이상 반등)\n"
        "  · ATR < 3.0% (변동성 적당)\n\n"
        "[ PatternScore 보너스: +8점 ]\n\n"
        "▸ 눌림목 진입이나 추세 전환 초기 접근에 적합합니다."
    ),
    "TIGHT_BASE": (
        "■ 눌림 베이스 (TIGHT_BASE)\n\n"
        "[ 의미 ]\n"
        "  상승 추세 중 좁은 범위에서 횡보하며\n"
        "  다음 상승을 위한 에너지를 축적하는 구간입니다.\n"
        "  변동성이 낮고 이평선 가까이 눌려 있습니다.\n\n"
        "[ 감지 조건 (모두 충족) ]\n"
        "  · slope20 > 0.02 (20일선 상향 유지)\n"
        "  · slope60 >= 0.0 (60일선 수평 이상)\n"
        "  · -2.0% ≤ gap20 ≤ 3.0% (이평선 밀착)\n"
        "  · 3.0% ≤ pullback20 ≤ 12.0% (적당한 눌림)\n"
        "  · ATR < 1.8% (낮은 변동성)\n\n"
        "[ PatternScore 보너스: +10점 (최고) ]\n\n"
        "▸ 가장 신뢰도 높은 패턴. 돌파 시 강한 상승 기대."
    ),
    "BREAKOUT_READY": (
        "■ 돌파 대기 (BREAKOUT_READY)\n\n"
        "[ 의미 ]\n"
        "  최근 고점에 바짝 다가서면서\n"
        "  거래량이 유지되는 돌파 직전 상태입니다.\n"
        "  고점 대비 눌림이 4% 이하로 매우 작습니다.\n\n"
        "[ 감지 조건 (모두 충족) ]\n"
        "  · slope20 >= 0.0 (20일선 수평 이상)\n"
        "  · slope60 >= 0.0 (60일선 수평 이상)\n"
        "  · 0.0% ≤ pullback20 ≤ 4.0% (고점 근접)\n"
        "  · gap20 ≥ -1.0% (20일선 위)\n"
        "  · vol_ratio ≥ 0.9 (거래량 유지/증가)\n\n"
        "[ PatternScore 보너스: +8점 ]\n\n"
        "▸ 돌파 성공 시 급등 가능. 거래량 동반 확인 필수."
    ),
    "UP_CHANNEL": (
        "■ 상승 채널 (UP_CHANNEL)\n\n"
        "[ 의미 ]\n"
        "  20일선·60일선 모두 우상향하며\n"
        "  꾸준히 상승 추세를 이어가는 상태입니다.\n"
        "  정배열이 유지되고 있습니다.\n\n"
        "[ 감지 조건 (모두 충족) ]\n"
        "  · slope20 > 0.03 (20일선 확실한 상향)\n"
        "  · slope60 > 0.01 (60일선 상향)\n"
        "  · -1.5% ≤ gap20 ≤ 8.0% (이평선 위)\n"
        "  · ATR < 3.8% (과도한 변동성 아님)\n\n"
        "[ PatternScore 보너스: +6점 ]\n\n"
        "▸ 추세 추종 매매에 적합. 이탈 시 손절 기준 명확."
    ),
    "EXTENDED": (
        "■ 과열 (EXTENDED)\n\n"
        "[ 의미 ]\n"
        "  현재가가 20일 이평선보다 12% 이상 위에 있어\n"
        "  단기 과열 구간에 진입한 상태입니다.\n"
        "  조정 가능성이 높습니다.\n\n"
        "[ 감지 조건 ]\n"
        "  · gap20 > 12.0% (20일선 괴리 과대)\n\n"
        "[ PatternScore 페널티: -20점 ]\n\n"
        "▸ 매수보다는 관망/차익실현이 적합한 구간입니다."
    ),
    "WEAK_MIXED": (
        "■ 약한 혼합 (WEAK_MIXED)\n\n"
        "[ 의미 ]\n"
        "  MA 상태가 MIXED이지만 어떤 명확한 패턴에도\n"
        "  해당하지 않는 애매한 상태입니다.\n"
        "  추세 방향이 불분명합니다.\n\n"
        "[ 감지 조건 ]\n"
        "  · MA 상태 = MIXED\n"
        "  · EARLY_TURN 등 다른 패턴 조건 미충족\n\n"
        "[ PatternScore 페널티: -10점 ]\n\n"
        "▸ 매매 신호가 약하므로 추가 확인 필요."
    ),
    "NONE": (
        "■ 패턴 없음 (NONE)\n\n"
        "[ 의미 ]\n"
        "  어떤 기술적 패턴에도 해당하지 않거나\n"
        "  필수 데이터가 충분하지 않은 상태입니다.\n\n"
        "[ 감지 조건 ]\n"
        "  · 모든 패턴 조건 불충족\n"
        "  · 또는 필수 값(slope, gap 등)이 NaN\n\n"
        "[ PatternScore 페널티: -15점 ]\n\n"
        "▸ 현재로서는 매매 근거가 부족합니다."
    ),
    "RS": (
        "그룹 내 리더 대비 후발 추종 강도 점수입니다 (0~100).\n"
        "높을수록 리더를 잘 따라가는 후발주입니다.\n"
        "40 이상이면 유력한 후발 후보로 봅니다."
    ),
    "Similarity": (
        "리더 종목과의 일간 수익률 상관계수입니다 (0~1).\n"
        "1에 가까울수록 리더와 움직임이 비슷합니다.\n"
        "0.5 이상이면 유의미한 추종으로 판단합니다."
    ),
    "gap20": (
        "현재가가 20일 이동평균선에서 얼마나 떨어져 있는지(%)입니다.\n"
        "너무 높으면 과열, 너무 낮으면 약세일 수 있습니다.\n"
        "보통 20일선 근처(0~4%)가 진입에 유리합니다."
    ),
    "gap60": (
        "현재가가 60일 이동평균선에서 얼마나 떨어져 있는지(%)입니다.\n"
        "60일선 위에 있으면 중기 추세가 양호한 것이고,\n"
        "너무 멀면 단기 조정 가능성이 있습니다."
    ),
    "ATR": (
        "최근 14일 평균 변동폭(%) — 변동성 지표입니다.\n"
        "낮을수록 안정적이고 관리하기 쉬운 종목입니다.\n"
        "보통 2% 이하면 저변동성, 3% 이상이면 고변동성입니다."
    ),
    "pullback20": (
        "최근 20일 고점 대비 현재가 하락폭(%)입니다.\n"
        "적당한 눌림(3~12%)이 있으면 진입 자리가 좋습니다.\n"
        "너무 크면 추세 이탈, 너무 작으면 아직 고점 부근입니다."
    ),
    "rebound20": (
        "최근 20일 저점 대비 현재가 반등폭(%)입니다.\n"
        "높을수록 저점에서 힘차게 반등한 것입니다.\n"
        "5% 이상이면 반등 모멘텀이 있는 것으로 봅니다."
    ),
    "vol_ratio": (
        "최근 5일 평균 거래량 ÷ 20일 평균 거래량입니다.\n"
        "1 이상이면 최근 거래가 활발해지는 중이고,\n"
        "0.7 미만이면 관심이 줄고 있는 상태입니다."
    ),
}


class MainPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.connect_clicked: Callable[[], None] | None = None
        self.scan_clicked: Callable[[], None] | None = None
        self.stop_clicked: Callable[[], None] | None = None
        self.analyze_clicked: Callable[[], None] | None = None
        self.row_selected: Callable[[str], None] | None = None
        self.filter_applied: Callable[[FilterCriteria], None] | None = None

        self._all_rows: list[MainRowData] = []
        self._show_advanced = False

        root = QVBoxLayout(self)

        # === 상단: 접속 / 스캔 컨트롤 ===
        top = QHBoxLayout()
        self.status_label = QLabel("Disconnected")
        self.status_label.setObjectName("StatusBadge")
        self.codes_edit = QLineEdit()
        self.codes_edit.setPlaceholderText("예: 005930,000660,035420")
        self.code_edit = QLineEdit()
        self.code_edit.setPlaceholderText("단건 차트/분석 코드")
        btn_connect = QPushButton("Connect")
        btn_scan = QPushButton("Start Scan")
        btn_scan.setObjectName("PrimaryButton")
        btn_stop = QPushButton("Stop")
        btn_analyze = QPushButton("Show Chart")
        for w in [QLabel("Codes"), self.codes_edit, QLabel("Code"), self.code_edit,
                   btn_connect, btn_scan, btn_stop, btn_analyze, self.status_label]:
            top.addWidget(w)
        root.addLayout(top)

        # === 필터 영역 ===
        filter_frame = self._build_filter_area()
        root.addWidget(filter_frame)

        # === 요약 ===
        self.summary_label = QLabel("결과 0개")
        root.addWidget(self.summary_label)

        # === 결과 테이블 (단일) ===
        self.result_table = self._create_result_table()
        root.addWidget(self.result_table)

        # === 로그 ===
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(120)
        root.addWidget(self.log)

        # 시그널 연결
        btn_connect.clicked.connect(lambda: self.connect_clicked and self.connect_clicked())
        btn_scan.clicked.connect(lambda: self.scan_clicked and self.scan_clicked())
        btn_stop.clicked.connect(lambda: self.stop_clicked and self.stop_clicked())
        btn_analyze.clicked.connect(lambda: self.analyze_clicked and self.analyze_clicked())

    # ------------------------------------------------------------------
    # 도우미: 설명 버튼
    # ------------------------------------------------------------------
    @staticmethod
    def _make_help_button(help_text: str) -> QToolButton:
        btn = QToolButton()
        btn.setText("?")
        btn.setFixedSize(20, 20)
        btn.setStyleSheet(
            "QToolButton { border: 1px solid #94a3b8; border-radius: 10px; "
            "font-weight: bold; font-size: 11px; color: #2563eb; background: #eef2f7; }"
            "QToolButton:hover { background: #dbeafe; }"
        )
        btn.setToolTip(help_text)
        btn.clicked.connect(lambda _checked=False, t=help_text:
                            QMessageBox.information(None, "필터 설명", t))
        return btn

    def _show_help(self, text: str) -> None:
        QToolTip.showText(self.mapToGlobal(QPoint(200, 80)), text, self, self.rect(), 5000)

    def _add_label_with_help(self, layout, label_text: str, help_key: str,
                              row: int = -1, col: int = -1) -> QLabel:
        """라벨 + ? 버튼을 layout 에 추가. QGridLayout 이면 row/col 사용, 아니면 addWidget."""
        lbl = QLabel(label_text)
        btn = self._make_help_button(_HELP_TEXTS.get(help_key, ""))
        container = QHBoxLayout()
        container.setContentsMargins(0, 0, 0, 0)
        container.setSpacing(2)
        container.addWidget(lbl)
        container.addWidget(btn)
        container.addStretch(1)
        wrapper = QWidget()
        wrapper.setLayout(container)
        if isinstance(layout, QGridLayout) and row >= 0 and col >= 0:
            layout.addWidget(wrapper, row, col)
        else:
            layout.addWidget(wrapper)
        return lbl

    def _show_all_help(self) -> None:
        lines = []
        # 패턴 설명과 필터 설명 구분
        pattern_keys = ["EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY",
                        "UP_CHANNEL", "EXTENDED", "WEAK_MIXED", "NONE"]
        filter_keys = [k for k in _HELP_TEXTS if k not in pattern_keys]
        lines.append("━━━ 필터 항목 설명 ━━━")
        for key in filter_keys:
            lines.append(f"\n■ {key}\n{_HELP_TEXTS[key]}")
        lines.append("\n━━━ 패턴 종류 설명 ━━━")
        for key in pattern_keys:
            if key in _HELP_TEXTS:
                lines.append(f"\n{_HELP_TEXTS[key]}")
        QMessageBox.information(self, "필터 & 패턴 설명", "\n".join(lines))

    # ------------------------------------------------------------------
    # 필터 UI 구축
    # ------------------------------------------------------------------
    def _build_filter_area(self) -> QFrame:
        frame = QFrame()
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)

        row1 = QHBoxLayout()

        # -- 패턴 필터 --
        pat_group = QGroupBox("패턴 필터")
        pat_lay = QVBoxLayout(pat_group)
        self._pat_checks: dict[str, QCheckBox] = {}
        for p in ["EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL"]:
            cb = QCheckBox(p)
            self._pat_checks[p] = cb
            row_h = QHBoxLayout()
            row_h.setContentsMargins(0, 0, 0, 0)
            row_h.setSpacing(4)
            row_h.addWidget(cb)
            row_h.addWidget(self._make_help_button(_HELP_TEXTS.get(p, "")))
            row_h.addStretch(1)
            pat_lay.addLayout(row_h)
        pat_score_lay = QHBoxLayout()
        self._add_label_with_help(pat_score_lay, "최소 PatternScore", "PatternScore")
        self._min_pattern_score = QDoubleSpinBox()
        self._min_pattern_score.setRange(0, 100)
        self._min_pattern_score.setValue(0)
        pat_score_lay.addWidget(self._min_pattern_score)
        pat_lay.addLayout(pat_score_lay)
        row1.addWidget(pat_group)

        # -- RS 필터 --
        rs_group = QGroupBox("RS 필터")
        rs_lay = QGridLayout(rs_group)
        self._add_label_with_help(rs_lay, "최소 RS", "RS", row=0, col=0)
        self._min_rs = QDoubleSpinBox()
        self._min_rs.setRange(0, 100)
        self._min_rs.setValue(0)
        rs_lay.addWidget(self._min_rs, 0, 1)
        self._add_label_with_help(rs_lay, "최소 Similarity", "Similarity", row=1, col=0)
        self._min_sim = QDoubleSpinBox()
        self._min_sim.setRange(0, 1)
        self._min_sim.setSingleStep(0.05)
        self._min_sim.setDecimals(2)
        self._min_sim.setValue(0)
        rs_lay.addWidget(self._min_sim, 1, 1)
        row1.addWidget(rs_group)

        # -- 퀄리티 필터 (기본) --
        qual_group = QGroupBox("퀄리티 필터")
        qual_lay = QGridLayout(qual_group)
        self._add_label_with_help(qual_lay, "gap20 최소", "gap20", row=0, col=0)
        self._gap20_min = self._opt_spin(-50, 50, None)
        qual_lay.addWidget(self._gap20_min, 0, 1)
        self._add_label_with_help(qual_lay, "gap20 최대", "gap20", row=0, col=2)
        self._gap20_max = self._opt_spin(-50, 50, None)
        qual_lay.addWidget(self._gap20_max, 0, 3)
        self._add_label_with_help(qual_lay, "ATR 최대", "ATR", row=1, col=0)
        self._atr_max = self._opt_spin(0, 20, None)
        qual_lay.addWidget(self._atr_max, 1, 1)
        row1.addWidget(qual_group)

        outer.addLayout(row1)

        # -- 고급 퀄리티 필터 (접히기) --
        self._adv_group = QGroupBox("고급 퀄리티 필터")
        self._adv_group.setVisible(False)
        adv_lay = QGridLayout(self._adv_group)
        field_defs = [
            ("gap60 최소", "_gap60_min", -50, 50, "gap60"),
            ("gap60 최대", "_gap60_max", -50, 50, "gap60"),
            ("pullback20 최소", "_pb20_min", 0, 50, "pullback20"),
            ("pullback20 최대", "_pb20_max", 0, 50, "pullback20"),
            ("rebound20 최소", "_rb20_min", 0, 50, "rebound20"),
            ("rebound20 최대", "_rb20_max", 0, 50, "rebound20"),
            ("vol_ratio 최소", "_vr_min", 0, 10, "vol_ratio"),
            ("vol_ratio 최대", "_vr_max", 0, 10, "vol_ratio"),
        ]
        for i, (label, attr, lo, hi, help_key) in enumerate(field_defs):
            r, c = divmod(i, 4)
            self._add_label_with_help(adv_lay, label, help_key, row=r, col=c * 2)
            spin = self._opt_spin(lo, hi, None)
            setattr(self, attr, spin)
            adv_lay.addWidget(spin, r, c * 2 + 1)
        outer.addWidget(self._adv_group)

        # -- 버튼 행 --
        btn_row = QHBoxLayout()
        self._btn_apply = QPushButton("필터 적용")
        self._btn_apply.setObjectName("PrimaryButton")
        self._btn_apply.clicked.connect(self._on_apply_filter)
        btn_row.addWidget(self._btn_apply)

        self._btn_reset = QPushButton("필터 초기화")
        self._btn_reset.clicked.connect(self._on_reset_filter)
        btn_row.addWidget(self._btn_reset)

        self._btn_adv_toggle = QPushButton("고급 ▼")
        self._btn_adv_toggle.clicked.connect(self._toggle_advanced)
        btn_row.addWidget(self._btn_adv_toggle)

        btn_row.addWidget(QLabel("프리셋"))
        self._preset_combo = QComboBox()
        self._preset_combo.addItems(["(선택)", *FILTER_PRESETS.keys()])
        self._preset_combo.currentTextChanged.connect(self._on_preset_selected)
        btn_row.addWidget(self._preset_combo)

        btn_help_all = QPushButton("📖 필터 설명")
        btn_help_all.clicked.connect(self._show_all_help)
        btn_row.addWidget(btn_help_all)

        btn_row.addStretch(1)
        outer.addLayout(btn_row)

        return frame

    def _opt_spin(self, lo: float, hi: float, val: float | None) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setRange(lo, hi)
        spin.setSpecialValueText("-")
        spin.setValue(lo)  # lo = special "무시" 값
        return spin

    def _spin_val(self, spin: QDoubleSpinBox) -> float | None:
        if spin.text() == "-" or spin.value() == spin.minimum():
            return None
        return spin.value()

    # ------------------------------------------------------------------
    # 필터 이벤트
    # ------------------------------------------------------------------
    def _toggle_advanced(self) -> None:
        self._show_advanced = not self._show_advanced
        self._adv_group.setVisible(self._show_advanced)
        self._btn_adv_toggle.setText("고급 ▲" if self._show_advanced else "고급 ▼")

    def _on_preset_selected(self, name: str) -> None:
        if name in FILTER_PRESETS:
            self._load_criteria(FILTER_PRESETS[name])
            self._on_apply_filter()

    def _on_reset_filter(self) -> None:
        for cb in self._pat_checks.values():
            cb.setChecked(False)
        self._min_pattern_score.setValue(0)
        self._min_rs.setValue(0)
        self._min_sim.setValue(0)
        for attr in ("_gap20_min", "_gap20_max", "_atr_max",
                      "_gap60_min", "_gap60_max", "_pb20_min", "_pb20_max",
                      "_rb20_min", "_rb20_max", "_vr_min", "_vr_max"):
            spin: QDoubleSpinBox = getattr(self, attr, None)
            if spin is not None:
                spin.setValue(spin.minimum())
        self._preset_combo.setCurrentIndex(0)
        self._on_apply_filter()

    def _on_apply_filter(self) -> None:
        criteria = self._read_criteria()
        filtered = apply_filter(self._all_rows, criteria)
        self._populate_table(self.result_table, filtered)
        self.summary_label.setText(f"결과 {len(filtered)}개 (전체 {len(self._all_rows)}개)")
        if self.filter_applied:
            self.filter_applied(criteria)

    def _read_criteria(self) -> FilterCriteria:
        patterns = [p for p, cb in self._pat_checks.items() if cb.isChecked()]
        return FilterCriteria(
            patterns=patterns,
            min_pattern_score=self._min_pattern_score.value(),
            min_rs_score=self._min_rs.value(),
            min_similarity=self._min_sim.value(),
            gap20_min=self._spin_val(self._gap20_min),
            gap20_max=self._spin_val(self._gap20_max),
            atr_max=self._spin_val(self._atr_max),
            gap60_min=self._spin_val(self._gap60_min) if hasattr(self, '_gap60_min') else None,
            gap60_max=self._spin_val(self._gap60_max) if hasattr(self, '_gap60_max') else None,
            pullback20_min=self._spin_val(self._pb20_min) if hasattr(self, '_pb20_min') else None,
            pullback20_max=self._spin_val(self._pb20_max) if hasattr(self, '_pb20_max') else None,
            rebound20_min=self._spin_val(self._rb20_min) if hasattr(self, '_rb20_min') else None,
            rebound20_max=self._spin_val(self._rb20_max) if hasattr(self, '_rb20_max') else None,
            vol_ratio_min=self._spin_val(self._vr_min) if hasattr(self, '_vr_min') else None,
            vol_ratio_max=self._spin_val(self._vr_max) if hasattr(self, '_vr_max') else None,
        )

    def _load_criteria(self, c: FilterCriteria) -> None:
        for p, cb in self._pat_checks.items():
            cb.setChecked(p in c.patterns)
        self._min_pattern_score.setValue(c.min_pattern_score)
        self._min_rs.setValue(c.min_rs_score)
        self._min_sim.setValue(c.min_similarity)
        self._set_spin(self._gap20_min, c.gap20_min)
        self._set_spin(self._gap20_max, c.gap20_max)
        self._set_spin(self._atr_max, c.atr_max)
        if hasattr(self, '_gap60_min'):
            self._set_spin(self._gap60_min, c.gap60_min)
        if hasattr(self, '_gap60_max'):
            self._set_spin(self._gap60_max, c.gap60_max)
        if hasattr(self, '_pb20_min'):
            self._set_spin(self._pb20_min, c.pullback20_min)
        if hasattr(self, '_pb20_max'):
            self._set_spin(self._pb20_max, c.pullback20_max)
        if hasattr(self, '_rb20_min'):
            self._set_spin(self._rb20_min, c.rebound20_min)
        if hasattr(self, '_rb20_max'):
            self._set_spin(self._rb20_max, c.rebound20_max)
        if hasattr(self, '_vr_min'):
            self._set_spin(self._vr_min, c.vol_ratio_min)
        if hasattr(self, '_vr_max'):
            self._set_spin(self._vr_max, c.vol_ratio_max)

    def _set_spin(self, spin: QDoubleSpinBox, val: float | None) -> None:
        if val is None:
            spin.setValue(spin.minimum())
        else:
            spin.setValue(val)

    # ------------------------------------------------------------------
    # 공개 API  (MainWindow 에서 호출)
    # ------------------------------------------------------------------
    def get_codes(self) -> list[str]:
        text = self.codes_edit.text().strip()
        return [x.strip() for x in text.replace("\n", ",").split(",") if x.strip()]

    def set_codes(self, codes: list[str]) -> None:
        self.codes_edit.setText(",".join(codes))

    def get_single_code(self) -> str:
        return self.code_edit.text().strip()

    def set_single_code(self, code: str) -> None:
        self.code_edit.setText(code)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def append_log(self, msg: str) -> None:
        self.log.appendPlainText(msg)

    def update_progress(self, idx: int, total: int, pass_count: int) -> None:
        self.status_label.setText(f"Scan {idx}/{total} pass={pass_count}")

    def clear_results(self) -> None:
        self._all_rows.clear()
        self.result_table.setRowCount(0)
        self.summary_label.setText("결과 0개")

    def set_all_rows(self, rows: list[MainRowData]) -> None:
        """전체 행 설정 후 현재 필터 자동 적용."""
        self._all_rows = list(rows)
        self._on_apply_filter()

    # ------------------------------------------------------------------
    # 테이블
    # ------------------------------------------------------------------
    _HEADERS = ["Code", "Name", "Signal", "Group", "Pattern", "PatternScore",
                "Bullish", "Bearish", "RS", "gap20", "ATR"]

    def _create_result_table(self) -> QTableWidget:
        table = QTableWidget(0, len(self._HEADERS))
        table.setHorizontalHeaderLabels(self._HEADERS)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.cellDoubleClicked.connect(self._on_double_click)
        return table

    def _populate_table(self, table: QTableWidget, rows: list[MainRowData]) -> None:
        table.setRowCount(0)
        for row in rows:
            self._append_row(table, row)

    def _append_row(self, table: QTableWidget, row: MainRowData) -> None:
        r = table.rowCount()
        table.insertRow(r)
        values = [
            row.code,
            row.name,
            row.signal_state,
            row.group_key,
            row.pattern_name,
            f"{row.pattern_score:.1f}",
            f"{row.bullish_score:.1f}",
            f"{row.bearish_score:.1f}",
            f"{row.rs_score:.1f}" if row.rs_score is not None else "-",
            f"{row.gap20:.1f}" if row.gap20 is not None else "-",
            f"{row.atr:.2f}" if row.atr is not None else "-",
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
            table.setItem(r, c, item)

    def _on_double_click(self, row: int, _col: int) -> None:
        item = self.result_table.item(row, 0)  # Code 컬럼
        if item and self.row_selected:
            self.row_selected(item.text().strip())
