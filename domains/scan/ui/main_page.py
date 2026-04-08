from __future__ import annotations

from typing import Callable

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QMessageBox,
)

from shared.models import ComparisonRule, FilterCriteria, MainRowData
from shared.config.presets import FILTER_PRESETS
from domains.scan.domain.filter_logic import apply_main_filter as apply_filter

_PATTERN_ITEMS: list[tuple[str, str]] = [
    ("EARLY_TURN", "초기 반전"),
    ("TIGHT_BASE", "눌림 베이스"),
    ("BREAKOUT_READY", "돌파 직전"),
    ("UP_CHANNEL", "상승 채널"),
]
_PATTERN_LABELS = {k: v for k, v in _PATTERN_ITEMS}

_MA_STATE_ITEMS: list[tuple[str, str]] = [
    ("", "전체"),
    ("BULLISH", "정배열"),
    ("MIXED", "혼합"),
]
_MA_EVENT_ITEMS: list[tuple[str, str]] = [
    ("", "전체"),
    ("정배열 최근 5일", "최근 5일 내 정배열 전환"),
    ("정배열 최근 10일", "최근 10일 내 정배열 전환"),
    ("5일선 상향돌파 최근 5일", "최근 5일 내 5일선 상향돌파"),
    ("5일선 상향돌파 최근 10일", "최근 10일 내 5일선 상향돌파"),
]
_DROP_EVENT_ITEMS: list[tuple[str, str]] = [
    ("", "전체"),
    ("최근 큰하락 후 반등", "최근 큰하락 후 반등"),
    ("최근 큰하락 후 정배열", "최근 큰하락 후 정배열"),
    ("박스 상단 근접", "박스 상단 근접"),
]

_RULE_FIELDS: list[tuple[str, str]] = [
    ("", "(사용 안 함)"),
    ("현재가", "현재가"),
    ("MA5", "5일선"),
    ("MA20", "20일선"),
    ("MA60", "60일선"),
    ("MA120", "120일선"),
    ("gap5", "5일선 이격"),
    ("gap20", "20일선 이격"),
    ("gap60", "60일선 이격"),
    ("slope5", "5일선 기울기"),
    ("slope20", "20일선 기울기"),
    ("slope60", "60일선 기울기"),
    ("vol_ratio", "거래량 비율"),
    ("similarity", "RS 유사도"),
    ("box_width_pct", "박스폭"),
    ("breakout_proximity_pct", "박스 상단까지 거리"),
    ("recent_large_drop_pct_20d", "최근 20일 최대 하락폭"),
    ("recent_large_drop_pct_60d", "최근 60일 최대 하락폭"),
]
_RULE_OPERATORS: list[tuple[str, str]] = [
    (">", ">"),
    ("≥", ">="),
    ("<", "<"),
    ("≤", "<="),
    ("상향돌파", "cross_up"),
    ("하향이탈", "cross_down"),
]
_WITHIN_ITEMS: list[tuple[int | None, str]] = [
    (None, "현재"),
    (3, "최근 3일"),
    (5, "최근 5일"),
    (10, "최근 10일"),
    (20, "최근 20일"),
]
_HELP_TEXTS: dict[str, str] = {
    "시그널": "의미: 종목 상태를 상승 가능성/하락 주의/지지 이탈로 나눕니다.\n언제 쓰는지: 먼저 시장 상태를 빠르게 나눌 때 사용합니다.\n주의할 점: 신호 하나만 보고 진입하지 말고 패턴/실행 상태를 함께 확인하세요.",
    "패턴": "의미: 차트 모양을 초기 반전/눌림/돌파 직전/상승 채널로 구분합니다.\n언제 쓰는지: 비슷한 흐름의 종목만 모아 보고 싶을 때 사용합니다.\n주의할 점: 패턴은 확률 보조 정보이며 단독 매수 근거가 아닙니다.",
    "MA 상태": "의미: 정배열(상승 정렬) 또는 혼합 상태를 표시합니다.\n언제 쓰는지: 추세가 정리된 종목만 빠르게 선별할 때 사용합니다.\n주의할 점: 초기 반전 종목은 혼합으로 분류될 수 있습니다.",
    "최근 추세 변화": "의미: 최근 정배열 전환/단기선 상향 전환 시점을 찾습니다.\n언제 쓰는지: 막 추세가 전환된 초기 구간을 찾을 때 사용합니다.\n주의할 점: 전환 직후는 변동성이 커질 수 있습니다.",
    "최근 급락·회복": "의미: 큰 하락 후 반등, 회복형 흐름을 찾습니다.\n언제 쓰는지: 낙폭 이후 회복 후보를 찾을 때 사용합니다.\n주의할 점: 반등 실패 시 재하락 위험이 큽니다.",
    "패턴 점수": "의미: 패턴 적합도를 0~100으로 환산한 점수입니다.\n언제 쓰는지: 패턴 품질이 높은 순으로 정렬할 때 사용합니다.\n주의할 점: 점수가 높아도 실행 상태가 대기/추격 금지일 수 있습니다.",
    "RS 점수": "의미: 상대강도 기반 우선순위 점수입니다.\n언제 쓰는지: 섹터 내 주도/후발 흐름을 비교할 때 사용합니다.\n주의할 점: 가격 위치/리스크를 함께 확인해야 합니다.",
    "유사도": "의미: 리더 종목과의 흐름 유사도입니다.\n언제 쓰는지: 그룹 내 동행 가능성이 높은 종목을 찾을 때 사용합니다.\n주의할 점: 유사도가 높아도 타이밍이 맞지 않을 수 있습니다.",
    "20일선 이격": "의미: 현재가가 20일선 대비 얼마나 떨어져/올라 있는지입니다.\n언제 쓰는지: 과열/과매도 구간을 거르기 위해 사용합니다.\n주의할 점: 과도한 +이격은 추격 위험이 커집니다.",
    "60일선 이격": "의미: 중기 기준선 대비 가격 위치입니다.\n언제 쓰는지: 중기 추세와 현재 위치를 함께 확인할 때 사용합니다.\n주의할 점: 단기 반등과 중기 약세가 동시에 나타날 수 있습니다.",
    "눌림폭": "의미: 최근 고점 대비 눌림 깊이입니다.\n언제 쓰는지: 눌림 매수 후보를 찾을 때 사용합니다.\n주의할 점: 너무 깊은 눌림은 추세 훼손 신호일 수 있습니다.",
    "반등폭": "의미: 최근 저점 대비 반등 강도입니다.\n언제 쓰는지: 반등 초기 종목을 찾을 때 사용합니다.\n주의할 점: 반등폭이 너무 작으면 추세 지속성이 약할 수 있습니다.",
    "거래량 비율": "의미: 최근 거래량이 평소 대비 얼마나 늘었는지입니다.\n언제 쓰는지: 돌파/이탈의 신뢰도를 볼 때 사용합니다.\n주의할 점: 이벤트성 급증은 변동성을 키울 수 있습니다.",
    "변동성 최대": "의미: 변동성 지표 상한입니다.\n언제 쓰는지: 급등락 종목을 필터링할 때 사용합니다.\n주의할 점: 너무 낮게 설정하면 유망 종목도 제외될 수 있습니다.",
    "수치 필터": "의미: 위치/변동성/거래량 조건을 숫자로 제한합니다.\n언제 쓰는지: 후보를 정밀하게 좁힐 때 사용합니다.\n주의할 점: 조건을 너무 많이 걸면 결과가 과도하게 줄어듭니다.",
    "차트 모양으로 찾기": "의미: 최대 6개 규칙을 AND로 결합해 조건 검색합니다.\n언제 쓰는지: 명확한 패턴 조건으로 후보를 필터링할 때 사용합니다.\n주의할 점: 규칙이 많을수록 결과가 거의 없을 수 있습니다.",
    "규칙 행의 좌측 항목": "의미: 비교의 기준이 되는 값(현재가/이평/이격 등)입니다.\n언제 쓰는지: 어떤 값을 중심으로 조건을 만들지 정할 때 사용합니다.\n주의할 점: 항목 의미를 모르고 결합하면 의도와 다른 결과가 나옵니다.",
    "규칙 행의 연산자": "의미: 크기 비교(>, <) 또는 교차(상향돌파/하향이탈) 조건입니다.\n언제 쓰는지: 조건 유형을 결정할 때 사용합니다.\n주의할 점: 교차 조건은 숫자 비교와 동시 사용되지 않습니다.",
    "숫자 비교 토글": "의미: 우측 값을 다른 항목 대신 숫자로 비교합니다.\n언제 쓰는지: 임계값(예: 이격 3% 이하) 조건을 줄 때 사용합니다.\n주의할 점: 교차 연산에서는 자동으로 비활성화됩니다.",
    "기간": "의미: 조건을 현재값만 볼지, 최근 N일 내 발생으로 볼지 정합니다.\n언제 쓰는지: 최근 이벤트(상향 전환 등)를 찾을 때 사용합니다.\n주의할 점: 기간을 길게 잡으면 과거 신호가 섞일 수 있습니다.",
    "프리셋": "의미: 자주 쓰는 필터 조합을 한 번에 적용합니다.\n언제 쓰는지: 빠르게 후보군을 시작할 때 사용합니다.\n주의할 점: 프리셋 적용 후 수치 조건을 상황에 맞게 재조정하세요.",
}

_SIGNAL_LABELS = {
    "BULLISH_CANDIDATE": "상승 가능성 높음",
    "BEARISH_WATCH": "하락 주의",
    "BREAKDOWN": "지지 이탈",
    "NEUTRAL": "관망",
}
_MA_STATE_LABELS = {"BULLISH": "정배열", "MIXED": "혼합", "INSUFFICIENT": "데이터 부족", "ERROR": "계산 오류"}
_TRADE_SETUP_LABELS = {
    "breakout": "돌파",
    "pullback": "눌림",
    "rebound": "초기 반전",
    "breakdown_follow": "이탈 추세",
    "none": "관망",
}
_EXECUTION_LABELS = {
    "now": "지금 가능",
    "wait": "대기",
    "chase_forbidden": "추격 금지",
}


def _pattern_label(name: str) -> str:
    return _PATTERN_LABELS.get(name, name)


def _signal_label(name: str) -> str:
    return _SIGNAL_LABELS.get(name, name)


def _ma_state_label(name: str) -> str:
    return _MA_STATE_LABELS.get(name, name)


class MainPage(QWidget):
    _HEADERS = ["코드", "종목명", "시그널", "MA 상태", "패턴", "패턴 점수", "RS 점수", "20일선 이격", "변동성", "손절 위험", "매매 대응", "매매 타입", "실행 상태"]

    def __init__(self) -> None:
        super().__init__()
        self.connect_clicked: Callable[[], None] | None = None
        self.scan_clicked: Callable[[], None] | None = None
        self.stop_clicked: Callable[[], None] | None = None
        self.analyze_clicked: Callable[[], None] | None = None
        self.clear_cache_clicked: Callable[[], None] | None = None
        self.row_selected: Callable[[str], None] | None = None
        self.filter_applied: Callable[[FilterCriteria], None] | None = None

        self._all_rows: list[MainRowData] = []
        self._signal_filter = "all"
        self._rule_widgets: list[dict[str, object]] = []
        self._trade_plan_by_code: dict[str, object] = {}

        root = QVBoxLayout(self)
        root.setSpacing(8)

        root.addLayout(self._build_top_bar())
        root.addWidget(self._build_filter_area())

        self.summary_label = QLabel("결과 0개")
        root.addWidget(self.summary_label)

        self.result_table = self._create_result_table()
        root.addWidget(self.result_table)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(120)
        root.addWidget(self.log)

    def _build_top_bar(self) -> QHBoxLayout:
        top = QHBoxLayout()
        top.setSpacing(6)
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
        btn_clear_cache = QPushButton("캐시 삭제")
        btn_clear_cache.setToolTip("cache/daily/*.pkl 파일을 모두 삭제합니다. 다음 스캔 시 키움에서 새로 받아옵니다.")
        for w in [QLabel("Codes"), self.codes_edit, QLabel("Code"), self.code_edit,
                  btn_connect, btn_scan, btn_stop, btn_analyze, btn_clear_cache, self.status_label]:
            top.addWidget(w)
        btn_connect.clicked.connect(lambda: self.connect_clicked and self.connect_clicked())
        btn_scan.clicked.connect(lambda: self.scan_clicked and self.scan_clicked())
        btn_stop.clicked.connect(lambda: self.stop_clicked and self.stop_clicked())
        btn_analyze.clicked.connect(lambda: self.analyze_clicked and self.analyze_clicked())
        btn_clear_cache.clicked.connect(lambda: self.clear_cache_clicked and self.clear_cache_clicked())
        return top

    def _make_help_button(self, key: str) -> QToolButton:
        help_text = _HELP_TEXTS.get(key, "")
        btn = QToolButton()
        btn.setText("?")
        btn.setFixedSize(18, 18)
        btn.setStyleSheet(
            "QToolButton { border: 1px solid #94a3b8; border-radius: 9px; font-weight: bold; "
            "font-size: 10px; color: #2563eb; background: #eef2f7; }"
            "QToolButton:hover { background: #dbeafe; }"
        )
        btn.setToolTip(help_text)
        btn.clicked.connect(lambda _=False, t=help_text, k=key: QMessageBox.information(self, k, t))
        return btn

    def _group_title_row(self, parent_layout: QVBoxLayout, title: str, help_key: str) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(title)
        lbl.setStyleSheet("font-weight: 600;")
        row.addWidget(lbl)
        row.addWidget(self._make_help_button(help_key))
        row.addStretch(1)
        parent_layout.addLayout(row)

    def _build_filter_area(self) -> QFrame:
        frame = QFrame()
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        common_group = QGroupBox("기본 조건")
        common_lay = QGridLayout(common_group)
        common_lay.setHorizontalSpacing(8)
        common_lay.setVerticalSpacing(6)

        common_lay.addWidget(QLabel("시그널"), 0, 0)
        self._signal_combo = QComboBox()
        self._signal_combo.addItems(["전체", "상승 가능성 높음", "하락 주의", "지지 이탈"])
        self._signal_combo.currentIndexChanged.connect(self._on_signal_filter_changed)
        common_lay.addWidget(self._signal_combo, 0, 1)
        common_lay.addWidget(self._make_help_button("시그널"), 0, 2)

        common_lay.addWidget(QLabel("MA 상태"), 0, 3)
        self._ma_state_combo = QComboBox()
        for value, label in _MA_STATE_ITEMS:
            self._ma_state_combo.addItem(label, value)
        common_lay.addWidget(self._ma_state_combo, 0, 4)
        common_lay.addWidget(self._make_help_button("MA 상태"), 0, 5)

        common_lay.addWidget(QLabel("최근 추세 변화"), 1, 0)
        self._recent_ma_event_combo = QComboBox()
        for value, label in _MA_EVENT_ITEMS:
            self._recent_ma_event_combo.addItem(label, value)
        common_lay.addWidget(self._recent_ma_event_combo, 1, 1, 1, 2)
        common_lay.addWidget(self._make_help_button("최근 추세 변화"), 1, 3)

        common_lay.addWidget(QLabel("최근 급락·회복"), 1, 4)
        self._recent_drop_event_combo = QComboBox()
        for value, label in _DROP_EVENT_ITEMS:
            self._recent_drop_event_combo.addItem(label, value)
        common_lay.addWidget(self._recent_drop_event_combo, 1, 5, 1, 2)
        common_lay.addWidget(self._make_help_button("최근 급락·회복"), 1, 7)

        common_lay.addWidget(QLabel("패턴 점수 ≥"), 2, 0)
        self._min_pattern_score = QDoubleSpinBox()
        self._min_pattern_score.setRange(0, 100)
        self._min_pattern_score.setDecimals(1)
        self._min_pattern_score.setToolTip(_HELP_TEXTS["패턴 점수"])
        common_lay.addWidget(self._min_pattern_score, 2, 1)
        common_lay.addWidget(self._make_help_button("패턴 점수"), 2, 2)

        common_lay.addWidget(QLabel("RS 점수 ≥"), 2, 3)
        self._min_rs = QDoubleSpinBox()
        self._min_rs.setRange(0, 100)
        self._min_rs.setDecimals(1)
        self._min_rs.setToolTip(_HELP_TEXTS["RS 점수"])
        common_lay.addWidget(self._min_rs, 2, 4)
        common_lay.addWidget(self._make_help_button("RS 점수"), 2, 5)

        common_lay.addWidget(QLabel("유사도 ≥"), 2, 6)
        self._min_sim = QDoubleSpinBox()
        self._min_sim.setRange(0, 1)
        self._min_sim.setSingleStep(0.05)
        self._min_sim.setDecimals(2)
        self._min_sim.setToolTip(_HELP_TEXTS["유사도"])
        common_lay.addWidget(self._min_sim, 2, 7)
        common_lay.addWidget(self._make_help_button("유사도"), 2, 8)

        pat_row = QHBoxLayout()
        pat_row.setSpacing(8)
        pat_row.addWidget(QLabel("패턴"))
        pat_row.addWidget(self._make_help_button("패턴"))
        self._pat_checks: dict[str, QCheckBox] = {}
        for value, label in _PATTERN_ITEMS:
            cb = QCheckBox(label)
            self._pat_checks[value] = cb
            pat_row.addWidget(cb)
        pat_row.addStretch(1)
        common_lay.addLayout(pat_row, 3, 0, 1, 8)

        top_row.addWidget(common_group, 3)

        numeric_group = QGroupBox("수치 필터")
        numeric_lay = QGridLayout(numeric_group)
        numeric_lay.setHorizontalSpacing(8)
        numeric_lay.setVerticalSpacing(6)
        fields = [
            ("20일선 이격", "_gap20_min", "_gap20_max", -50, 50),
            ("60일선 이격", "_gap60_min", "_gap60_max", -50, 50),
            ("눌림폭", "_pb20_min", "_pb20_max", 0, 60),
            ("반등폭", "_rb20_min", "_rb20_max", 0, 60),
            ("거래량 비율", "_vr_min", "_vr_max", 0, 10),
        ]
        for row_idx, (label, min_attr, max_attr, lo, hi) in enumerate(fields):
            numeric_lay.addWidget(QLabel(label), row_idx, 0)
            numeric_lay.addWidget(self._make_help_button(label), row_idx, 1)
            min_spin = self._opt_spin(lo, hi)
            max_spin = self._opt_spin(lo, hi)
            min_spin.setToolTip(_HELP_TEXTS.get(label, ""))
            max_spin.setToolTip(_HELP_TEXTS.get(label, ""))
            setattr(self, min_attr, min_spin)
            setattr(self, max_attr, max_spin)
            numeric_lay.addWidget(QLabel("최소"), row_idx, 2)
            numeric_lay.addWidget(min_spin, row_idx, 3)
            numeric_lay.addWidget(QLabel("최대"), row_idx, 4)
            numeric_lay.addWidget(max_spin, row_idx, 5)
        numeric_lay.addWidget(QLabel("변동성 최대"), len(fields), 0)
        numeric_lay.addWidget(self._make_help_button("변동성 최대"), len(fields), 1)
        self._atr_max = self._opt_spin(0, 20)
        self._atr_max.setToolTip(_HELP_TEXTS["변동성 최대"])
        numeric_lay.addWidget(self._atr_max, len(fields), 3)
        top_row.addWidget(numeric_group, 2)

        outer.addLayout(top_row)

        rule_group = QGroupBox("차트 모양으로 찾기")
        rule_box = QVBoxLayout(rule_group)
        note = QLabel("규칙은 최대 6개까지 AND로 적용됩니다. 예: 20일선 < 5일선 (최근 5일) / 20일선 기울기 > 0 / 현재가 > 20일선")
        note.setWordWrap(True)
        note.setStyleSheet("color: #475569;")
        rule_box.addWidget(note)
        for idx in range(6):
            rule_box.addLayout(self._build_rule_row(idx + 1))
        outer.addWidget(rule_group)

        btn_row = QHBoxLayout()
        self._btn_apply = QPushButton("필터 적용")
        self._btn_apply.setObjectName("PrimaryButton")
        self._btn_apply.clicked.connect(self._on_apply_filter)
        btn_row.addWidget(self._btn_apply)

        self._btn_reset = QPushButton("필터 초기화")
        self._btn_reset.clicked.connect(self._on_reset_filter)
        btn_row.addWidget(self._btn_reset)

        btn_row.addWidget(QLabel("프리셋"))
        btn_row.addWidget(self._make_help_button("프리셋"))
        self._preset_combo = QComboBox()
        self._preset_combo.addItems(["(선택)", *FILTER_PRESETS.keys()])
        self._preset_combo.currentTextChanged.connect(self._on_preset_selected)
        btn_row.addWidget(self._preset_combo)

        btn_row.addStretch(1)
        outer.addLayout(btn_row)

        return frame

    def _build_rule_row(self, order: int) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(4)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(f"조건 {order}"))

        left = QComboBox()
        left.setMinimumWidth(120)
        left.setToolTip(_HELP_TEXTS["규칙 행의 좌측 항목"])
        for value, label in _RULE_FIELDS:
            left.addItem(label, value)
        row.addWidget(left)
        row.addWidget(self._make_help_button("규칙 행의 좌측 항목"))

        op = QComboBox()
        op.setMinimumWidth(84)
        op.setToolTip(_HELP_TEXTS["규칙 행의 연산자"])
        for value, label in _RULE_OPERATORS:
            op.addItem(label, value)
        row.addWidget(op)
        row.addWidget(self._make_help_button("규칙 행의 연산자"))

        number_toggle = QCheckBox("숫자")
        number_toggle.setToolTip(_HELP_TEXTS["숫자 비교 토글"])
        row.addWidget(number_toggle)
        row.addWidget(self._make_help_button("숫자 비교 토글"))

        right = QComboBox()
        right.setMinimumWidth(120)
        for value, label in _RULE_FIELDS[1:]:
            right.addItem(label, value)
        row.addWidget(right)

        value_spin = QDoubleSpinBox()
        value_spin.setRange(-9999.0, 9999.0)
        value_spin.setDecimals(2)
        value_spin.setSingleStep(0.5)
        value_spin.setVisible(False)
        value_spin.setMinimumWidth(90)
        row.addWidget(value_spin)

        row.addWidget(QLabel("최근"))
        within = QComboBox()
        within.setMinimumWidth(90)
        within.setToolTip(_HELP_TEXTS["기간"])
        for value, label in _WITHIN_ITEMS:
            within.addItem(label, value)
        row.addWidget(within)
        row.addWidget(self._make_help_button("기간"))
        row.addStretch(1)

        rule = {
            "left": left,
            "op": op,
            "number_toggle": number_toggle,
            "right": right,
            "value_spin": value_spin,
            "within": within,
        }
        self._rule_widgets.append(rule)

        number_toggle.toggled.connect(lambda _=False, rule=rule: self._sync_rule_widgets(rule))
        op.currentIndexChanged.connect(lambda _=0, rule=rule: self._sync_rule_widgets(rule))
        left.currentIndexChanged.connect(lambda _=0, rule=rule: self._sync_rule_widgets(rule))
        self._sync_rule_widgets(rule)
        return row

    @staticmethod
    def _opt_spin(lo: float, hi: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setRange(lo, hi)
        spin.setSpecialValueText("-")
        spin.setValue(lo)
        spin.setMinimumWidth(70)
        return spin

    @staticmethod
    def _spin_val(spin: QDoubleSpinBox) -> float | None:
        if spin.text() == "-" or spin.value() == spin.minimum():
            return None
        return float(spin.value())

    def _sync_rule_widgets(self, rule: dict[str, object]) -> None:
        left: QComboBox = rule["left"]  # type: ignore[assignment]
        op: QComboBox = rule["op"]  # type: ignore[assignment]
        number_toggle: QCheckBox = rule["number_toggle"]  # type: ignore[assignment]
        right: QComboBox = rule["right"]  # type: ignore[assignment]
        value_spin: QDoubleSpinBox = rule["value_spin"]  # type: ignore[assignment]
        within: QComboBox = rule["within"]  # type: ignore[assignment]

        left_value = str(left.currentData() or "")
        operator = str(op.currentData() or ">")
        enabled = bool(left_value)
        for widget in (op, number_toggle, right, value_spin, within):
            widget.setEnabled(enabled)

        is_cross = operator in {"cross_up", "cross_down"}
        if is_cross:
            number_toggle.setChecked(False)
            number_toggle.setEnabled(False)
            right.setVisible(True)
            value_spin.setVisible(False)
        else:
            number_toggle.setEnabled(enabled)
            use_value = number_toggle.isChecked()
            right.setVisible(not use_value)
            value_spin.setVisible(use_value)
        within.setVisible(enabled)

    def _on_preset_selected(self, name: str) -> None:
        if name in FILTER_PRESETS:
            self._load_criteria(FILTER_PRESETS[name])
            self._on_apply_filter()

    def _on_reset_filter(self) -> None:
        self._signal_combo.setCurrentIndex(0)
        self._ma_state_combo.setCurrentIndex(0)
        self._recent_ma_event_combo.setCurrentIndex(0)
        self._recent_drop_event_combo.setCurrentIndex(0)
        for cb in self._pat_checks.values():
            cb.setChecked(False)
        self._min_pattern_score.setValue(0)
        self._min_rs.setValue(0)
        self._min_sim.setValue(0)
        for attr in (
            "_gap20_min", "_gap20_max", "_gap60_min", "_gap60_max",
            "_pb20_min", "_pb20_max", "_rb20_min", "_rb20_max",
            "_vr_min", "_vr_max", "_atr_max",
        ):
            spin = getattr(self, attr, None)
            if isinstance(spin, QDoubleSpinBox):
                spin.setValue(spin.minimum())
        for rule in self._rule_widgets:
            cast_left: QComboBox = rule["left"]  # type: ignore[assignment]
            cast_op: QComboBox = rule["op"]  # type: ignore[assignment]
            cast_toggle: QCheckBox = rule["number_toggle"]  # type: ignore[assignment]
            cast_right: QComboBox = rule["right"]  # type: ignore[assignment]
            cast_value: QDoubleSpinBox = rule["value_spin"]  # type: ignore[assignment]
            cast_within: QComboBox = rule["within"]  # type: ignore[assignment]
            cast_left.setCurrentIndex(0)
            cast_op.setCurrentIndex(0)
            cast_toggle.setChecked(False)
            cast_right.setCurrentIndex(0)
            cast_value.setValue(0.0)
            cast_within.setCurrentIndex(0)
            self._sync_rule_widgets(rule)
        self._preset_combo.setCurrentIndex(0)
        self._on_apply_filter()

    def _read_criteria(self) -> FilterCriteria:
        patterns = [value for value, cb in self._pat_checks.items() if cb.isChecked()]
        ma_state = self._ma_state_combo.currentData()
        comparison_rules: list[ComparisonRule] = []
        for rule in self._rule_widgets:
            left: QComboBox = rule["left"]  # type: ignore[assignment]
            op: QComboBox = rule["op"]  # type: ignore[assignment]
            number_toggle: QCheckBox = rule["number_toggle"]  # type: ignore[assignment]
            right: QComboBox = rule["right"]  # type: ignore[assignment]
            value_spin: QDoubleSpinBox = rule["value_spin"]  # type: ignore[assignment]
            within: QComboBox = rule["within"]  # type: ignore[assignment]
            left_value = left.currentData()
            if not left_value:
                continue
            operator = str(op.currentData() or ">")
            use_value = number_toggle.isChecked() and operator not in {"cross_up", "cross_down"}
            comparison_rules.append(
                ComparisonRule(
                    enabled=True,
                    left=str(left_value),
                    operator=operator,
                    right_mode="value" if use_value else "field",
                    right=str(right.currentData() or ""),
                    value=float(value_spin.value()) if use_value else None,
                    within_days=within.currentData(),
                )
            )
        return FilterCriteria(
            patterns=patterns,
            ma_states=[str(ma_state)] if ma_state else [],
            min_pattern_score=float(self._min_pattern_score.value()),
            min_rs_score=float(self._min_rs.value()),
            min_similarity=float(self._min_sim.value()),
            gap20_min=self._spin_val(self._gap20_min),
            gap20_max=self._spin_val(self._gap20_max),
            atr_max=self._spin_val(self._atr_max),
            gap60_min=self._spin_val(self._gap60_min),
            gap60_max=self._spin_val(self._gap60_max),
            pullback20_min=self._spin_val(self._pb20_min),
            pullback20_max=self._spin_val(self._pb20_max),
            rebound20_min=self._spin_val(self._rb20_min),
            rebound20_max=self._spin_val(self._rb20_max),
            vol_ratio_min=self._spin_val(self._vr_min),
            vol_ratio_max=self._spin_val(self._vr_max),
            recent_ma_event=self._recent_ma_event_combo.currentData(),
            recent_drop_recovery_event=self._recent_drop_event_combo.currentData(),
            comparison_rules=comparison_rules,
        )

    def _load_criteria(self, c: FilterCriteria) -> None:
        for key, cb in self._pat_checks.items():
            cb.setChecked(key in c.patterns)
        target_ma_state = c.ma_states[0] if c.ma_states else ""
        idx = self._ma_state_combo.findData(target_ma_state)
        self._ma_state_combo.setCurrentIndex(max(0, idx))
        idx = self._recent_ma_event_combo.findData(c.recent_ma_event)
        self._recent_ma_event_combo.setCurrentIndex(max(0, idx))
        idx = self._recent_drop_event_combo.findData(c.recent_drop_recovery_event)
        self._recent_drop_event_combo.setCurrentIndex(max(0, idx))
        self._min_pattern_score.setValue(c.min_pattern_score)
        self._min_rs.setValue(c.min_rs_score)
        self._min_sim.setValue(c.min_similarity)
        for attr, value in [
            ("_gap20_min", c.gap20_min), ("_gap20_max", c.gap20_max),
            ("_gap60_min", c.gap60_min), ("_gap60_max", c.gap60_max),
            ("_pb20_min", c.pullback20_min), ("_pb20_max", c.pullback20_max),
            ("_rb20_min", c.rebound20_min), ("_rb20_max", c.rebound20_max),
            ("_vr_min", c.vol_ratio_min), ("_vr_max", c.vol_ratio_max),
            ("_atr_max", c.atr_max),
        ]:
            spin = getattr(self, attr)
            if value is None:
                spin.setValue(spin.minimum())
            else:
                spin.setValue(float(value))
        for idx, rule in enumerate(self._rule_widgets):
            if idx < len(c.comparison_rules):
                item = c.comparison_rules[idx]
                left: QComboBox = rule["left"]  # type: ignore[assignment]
                op: QComboBox = rule["op"]  # type: ignore[assignment]
                toggle: QCheckBox = rule["number_toggle"]  # type: ignore[assignment]
                right: QComboBox = rule["right"]  # type: ignore[assignment]
                value_spin: QDoubleSpinBox = rule["value_spin"]  # type: ignore[assignment]
                within: QComboBox = rule["within"]  # type: ignore[assignment]
                left.setCurrentIndex(max(0, left.findData(item.left)))
                op.setCurrentIndex(max(0, op.findData(item.operator)))
                toggle.setChecked(item.right_mode == "value")
                right.setCurrentIndex(max(0, right.findData(item.right)))
                value_spin.setValue(item.value or 0.0)
                within.setCurrentIndex(max(0, within.findData(item.within_days)))
                self._sync_rule_widgets(rule)
            else:
                self._rule_widgets[idx]["left"].setCurrentIndex(0)  # type: ignore[index]
                self._sync_rule_widgets(self._rule_widgets[idx])

    def _build_summary_text(self, criteria: FilterCriteria, shown_count: int) -> str:
        parts = [f"결과 {shown_count}개 / 전체 {len(self._all_rows)}개"]
        if self._signal_filter != "all":
            parts.append(f"시그널: {self._signal_combo.currentText()}")
        if criteria.ma_states:
            parts.append(f"MA 상태: {_ma_state_label(criteria.ma_states[0])}")
        if criteria.patterns:
            parts.append("패턴: " + ", ".join(_pattern_label(p) for p in criteria.patterns))
        if criteria.recent_ma_event:
            parts.append(self._recent_ma_event_combo.currentText())
        if criteria.recent_drop_recovery_event:
            parts.append(self._recent_drop_event_combo.currentText())
        if criteria.min_pattern_score > 0:
            parts.append(f"패턴점수≥{criteria.min_pattern_score:.0f}")
        if criteria.min_rs_score > 0:
            parts.append(f"RS 점수≥{criteria.min_rs_score:.0f}")
        if criteria.comparison_rules:
            parts.append(f"차트 모양 규칙 {len(criteria.comparison_rules)}개")
        return "  |  ".join(parts)

    def _on_apply_filter(self) -> None:
        criteria = self._read_criteria()
        filtered = apply_filter(self._all_rows, criteria)
        if self._signal_filter == "bullish":
            filtered = [r for r in filtered if r.signal_state == "BULLISH_CANDIDATE"]
        elif self._signal_filter == "bearish":
            filtered = [r for r in filtered if r.signal_state == "BEARISH_WATCH"]
        elif self._signal_filter == "breakdown":
            filtered = [r for r in filtered if r.signal_state == "BREAKDOWN"]
        self._populate_table(self.result_table, filtered)
        self.summary_label.setText(self._build_summary_text(criteria, len(filtered)))
        if self.filter_applied:
            self.filter_applied(criteria)

    def _on_signal_filter_changed(self, idx: int) -> None:
        self._signal_filter = ["all", "bullish", "bearish", "breakdown"][idx]
        self._on_apply_filter()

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

    def set_all_rows(self, rows: list[MainRowData], trade_plan_by_code: dict[str, object] | None = None) -> None:
        self._all_rows = list(rows)
        self._trade_plan_by_code = dict(trade_plan_by_code or {})
        self._on_apply_filter()

    def _create_result_table(self) -> QTableWidget:
        table = QTableWidget(0, len(self._HEADERS))
        table.setHorizontalHeaderLabels(self._HEADERS)
        header_tips = {
            "시그널": _HELP_TEXTS["시그널"],
            "MA 상태": _HELP_TEXTS["MA 상태"],
            "패턴": _HELP_TEXTS["패턴"],
            "패턴 점수": _HELP_TEXTS["패턴 점수"],
            "RS 점수": _HELP_TEXTS["RS 점수"],
            "20일선 이격": _HELP_TEXTS["20일선 이격"],
            "변동성": "의미: 변동성 지표 기반 값입니다.\n언제 쓰는지: 급등락 구간을 걸러낼 때 사용합니다.\n주의할 점: 낮다고 항상 안전한 것은 아닙니다.",
            "손절 위험": "의미: 현재 구조에서 주의해야 할 위험 요약입니다.\n언제 쓰는지: 빠른 리스크 체크에 사용합니다.\n주의할 점: 상세 판단은 추천/차트 탭에서 확인하세요.",
            "매매 대응": "의미: 현재 구간의 행동 요약입니다.\n언제 쓰는지: 종목별 우선 대응을 빠르게 볼 때 사용합니다.\n주의할 점: 실행 상태와 함께 해석해야 합니다.",
            "매매 타입": "의미: 돌파/눌림/초기 반전 등 계획 유형입니다.\n언제 쓰는지: 접근 방식 비교에 사용합니다.\n주의할 점: 관망은 미진입 권고입니다.",
            "실행 상태": "의미: 지금 가능/대기/추격 금지/관망 상태입니다.\n언제 쓰는지: 가장 먼저 행동 여부를 판단할 때 사용합니다.\n주의할 점: 추격 금지는 진입 보류 신호입니다.",
        }
        for idx, name in enumerate(self._HEADERS):
            item = table.horizontalHeaderItem(idx)
            if item is not None and name in header_tips:
                item.setToolTip(header_tips[name])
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
        plan = self._trade_plan_by_code.get(row.code)
        setup = _TRADE_SETUP_LABELS.get(getattr(plan, "trade_setup", "none"), "관망")
        exec_state = _EXECUTION_LABELS.get(getattr(plan, "execution_status", "wait"), "대기")
        r = table.rowCount()
        table.insertRow(r)
        values = [
            row.code,
            row.name,
            _signal_label(row.signal_state),
            _ma_state_label(row.ma_status),
            _pattern_label(row.pattern_name),
            f"{row.pattern_score:.1f}",
            f"{row.rs_score:.1f}" if row.rs_score is not None else "-",
            f"{row.gap20:.1f}%" if row.gap20 is not None else "-",
            f"{row.atr:.2f}%" if row.atr is not None else "-",
            " / ".join((row.risk_reasons or [])[:2]),
            row.action_hint or "관찰 유지",
            setup,
            exec_state,
        ]
        for c, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            if c == 2:
                if row.signal_state == "BULLISH_CANDIDATE":
                    item.setForeground(QColor("#15803d"))
                elif row.signal_state == "BEARISH_WATCH":
                    item.setForeground(QColor("#b91c1c"))
                elif row.signal_state == "BREAKDOWN":
                    item.setForeground(QColor("#dc2626"))
                elif row.signal_state == "NEUTRAL":
                    item.setForeground(QColor("#6b7280"))
            if c == 12:
                state_raw = getattr(plan, "execution_status", "wait") if plan is not None else "wait"
                if setup == "관망" and state_raw == "wait":
                    item.setText("관망")
                    item.setForeground(QColor("#ffffff"))
                    item.setBackground(QColor("#6b7280"))
                elif state_raw == "now":
                    item.setForeground(QColor("#ffffff"))
                    item.setBackground(QColor("#15803d"))
                elif state_raw == "wait":
                    item.setForeground(QColor("#111827"))
                    item.setBackground(QColor("#facc15"))
                else:
                    item.setForeground(QColor("#ffffff"))
                    item.setBackground(QColor("#b91c1c"))
                item.setTextAlignment(Qt.AlignCenter)
            table.setItem(r, c, item)

    def _on_double_click(self, row: int, _col: int) -> None:
        item = self.result_table.item(row, 0)
        if item and self.row_selected:
            self.row_selected(item.text().strip())
