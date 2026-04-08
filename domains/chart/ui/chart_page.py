from __future__ import annotations

from typing import Callable

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLineEdit,
    QLabel,
    QGridLayout,
    QScrollBar,
    QFrame,
    QToolButton,
    QMessageBox,
)
from PyQt5.QtCore import Qt

from domains.chart.infra.chart_renderer import ChartRenderer
from shared.models import ChartPayload

_PATTERN_LABELS = {
    "EARLY_TURN": "초기 반전",
    "TIGHT_BASE": "눌림 베이스",
    "BREAKOUT_READY": "돌파 직전",
    "UP_CHANNEL": "상승 채널",
    "EXTENDED": "과열",
    "WEAK_MIXED": "애매한 흐름",
    "NONE": "패턴 없음",
}
_MA_LABELS = {"BULLISH": "정배열", "MIXED": "혼합", "INSUFFICIENT": "데이터 부족", "ERROR": "계산 오류"}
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

_CHART_HELP: dict[str, str] = {
    "분석 요약": "의미: 현재 차트 상태를 핵심 지표로 요약한 블록입니다.\n언제 쓰는지: 종목의 구조적 강약을 빠르게 판단할 때 사용합니다.\n주의할 점: 단일 지표보다 상태/패턴/실행 상태를 함께 보세요.\n\n포함 항목: MA 상태, 패턴, 20일선 대비 위치, 60일선 대비 위치, 변동성 지표, 박스폭, 박스 상단 거리, 정배열 전환 후, 단기 추세 전환 후, 외인 기준 단가, 외인 기준 괴리",
    "매매 계획": "의미: 진입-손절-목표-손익비를 한 번에 보는 실행 계획입니다.\n언제 쓰는지: 실제 주문 전 최종 체크리스트로 사용합니다.\n주의할 점: 실행 상태가 대기/추격 금지면 즉시 진입보다 조건 충족을 우선하세요.\n\n포함 항목: 매매 타입, 실행 상태, 추천 비중, 진입 구간, 손절가, 1/2차 목표가, 손익비, 실행 이유, 주의사항",
}


def _badge_html(text: str, state: str) -> str:
    color_map = {
        "now": "#15803d",
        "wait": "#a16207",
        "chase_forbidden": "#b91c1c",
        "idle": "#6b7280",
    }
    color = color_map.get(state, "#334155")
    return f'<span style="background:{color}; color:#fff; padding:2px 8px; border-radius:10px; font-weight:600;">{text}</span>'


class ChartPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.request_refresh: Callable[[str | None], None] | None = None

        self.renderer = ChartRenderer()
        self.figure = Figure(figsize=(10, 6))
        self.canvas = FigureCanvas(self.figure)
        self._payload: ChartPayload | None = None

        root = QVBoxLayout(self)

        top = QHBoxLayout()
        self.code_edit = QLineEdit()
        self.code_edit.setPlaceholderText("종목코드 입력 예: 005930")
        self.name_label = QLabel("-")

        self.refresh_btn = QPushButton("차트 조회")
        self.refresh_btn.setObjectName("PrimaryButton")

        self.zoom_in_btn = QPushButton("+")
        self.zoom_out_btn = QPushButton("-")
        self.reset_btn = QPushButton("Reset")
        self.pan_scroll = QScrollBar(Qt.Horizontal)
        self.pan_scroll.setEnabled(False)
        self.pan_scroll.setSingleStep(5)
        self.pan_scroll.setPageStep(20)
        self.pan_scroll.setToolTip("하단 스크롤로 좌우 구간을 이동합니다.")

        for btn in (self.zoom_in_btn, self.zoom_out_btn):
            btn.setFixedWidth(40)
        self.reset_btn.setFixedWidth(60)

        top.addWidget(QLabel("Code"))
        top.addWidget(self.code_edit)
        top.addWidget(QLabel("Name"))
        top.addWidget(self.name_label)
        top.addWidget(self.refresh_btn)

        root.addLayout(top)

        info = QGridLayout()
        self.group_label = QLabel("-")
        self.rows_label = QLabel("0")
        self.last_date_label = QLabel("-")
        self.last_close_label = QLabel("-")

        info.addWidget(QLabel("Group"), 0, 0)
        info.addWidget(self.group_label, 0, 1)
        info.addWidget(QLabel("Rows"), 0, 2)
        info.addWidget(self.rows_label, 0, 3)
        info.addWidget(QLabel("LastDate"), 0, 4)
        info.addWidget(self.last_date_label, 0, 5)
        info.addWidget(QLabel("LastClose"), 0, 6)
        info.addWidget(self.last_close_label, 0, 7)
        root.addLayout(info)

        self.message_label = QLabel("종목을 선택하거나 코드를 입력하세요.")
        self.message_label.setWordWrap(True)
        root.addWidget(self.message_label)

        chart_row = QHBoxLayout()
        chart_row.addWidget(self.canvas, 1)

        side_controls = QVBoxLayout()

        self.feature_panel = QFrame()
        self.feature_panel.setFrameShape(QFrame.StyledPanel)
        self.feature_panel.setMinimumWidth(240)
        feature_layout = QVBoxLayout(self.feature_panel)
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("분석 요약"))
        title_row.addWidget(self._make_help_btn("분석 요약"))
        title_row.addStretch(1)
        feature_layout.addLayout(title_row)
        self.feature_label = QLabel("차트 정보를 불러오면 여기에 표시됩니다.")
        self.feature_label.setWordWrap(True)
        self.feature_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        feature_layout.addWidget(self.feature_label, 1)
        self.trade_plan_label = QLabel("매매 계획이 없으면 관망으로 표시됩니다.")
        self.trade_plan_label.setWordWrap(True)
        self.trade_plan_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        plan_row = QHBoxLayout()
        plan_row.addWidget(QLabel("매매 계획"))
        plan_row.addWidget(self._make_help_btn("매매 계획"))
        plan_row.addStretch(1)
        feature_layout.addLayout(plan_row)
        feature_layout.addWidget(self.trade_plan_label, 1)
        side_controls.addWidget(self.feature_panel)

        side_controls.addWidget(self.zoom_in_btn)
        side_controls.addWidget(self.zoom_out_btn)
        side_controls.addWidget(self.reset_btn)
        side_controls.addStretch(1)
        chart_row.addLayout(side_controls)

        root.addLayout(chart_row)
        root.addWidget(self.pan_scroll)

        self.refresh_btn.clicked.connect(self._emit_refresh)
        self.code_edit.returnPressed.connect(self._emit_refresh)
        self.zoom_in_btn.clicked.connect(self._zoom_in)
        self.zoom_out_btn.clicked.connect(self._zoom_out)
        self.reset_btn.clicked.connect(self._reset)
        self.pan_scroll.valueChanged.connect(self._on_pan_scroll_changed)

    def _make_help_btn(self, key: str) -> QToolButton:
        btn = QToolButton()
        btn.setText("?")
        btn.setFixedSize(18, 18)
        btn.setStyleSheet(
            "QToolButton { border: 1px solid #94a3b8; border-radius: 9px; font-weight: bold; "
            "font-size: 10px; color: #2563eb; background: #eef2f7; }"
            "QToolButton:hover { background: #dbeafe; }"
        )
        text = _CHART_HELP.get(key, "")
        btn.setToolTip(text)
        btn.clicked.connect(lambda _=False, t=text, k=key: QMessageBox.information(self, k, t))
        return btn

    def _emit_refresh(self) -> None:
        if self.request_refresh:
            self.request_refresh(self.code_edit.text().strip() or None)

    def set_code(self, code: str) -> None:
        self.code_edit.setText(code)

    def set_payload(self, payload: ChartPayload) -> None:
        self._payload = payload
        meta = payload.meta

        self.code_edit.setText(payload.code or "")
        self.name_label.setText(payload.name or "-")
        self.group_label.setText(
            getattr(meta, "group_key", None) or getattr(meta, "industry", None) or "-"
        )
        self.rows_label.setText(str(payload.row_count))
        self.last_date_label.setText(payload.last_date or "-")
        self.last_close_label.setText(
            f"{payload.last_close:,.0f}" if payload.last_close is not None else "-"
        )

        warning_text = "; ".join(payload.warnings[:3]) if payload.warnings else ""
        msg = payload.message or warning_text or "차트 렌더 완료"
        self.message_label.setText(msg)

        self.renderer.render(
            self.figure,
            payload.daily_df,
            payload.title,
            payload.feature_dict,
        )
        self._update_feature_panel(payload.feature_dict)
        self._update_trade_plan_panel(payload.trade_plan)
        self._sync_pan_scroll()
        self.canvas.draw_idle()

    def clear_chart(self, message: str = "차트 데이터가 없습니다.") -> None:
        self._payload = None
        self.name_label.setText("-")
        self.group_label.setText("-")
        self.rows_label.setText("0")
        self.last_date_label.setText("-")
        self.last_close_label.setText("-")
        self.message_label.setText(message)
        self.renderer.render(self.figure, None, "", {})
        self._update_feature_panel({})
        self._update_trade_plan_panel(None)
        self._sync_pan_scroll()
        self.canvas.draw_idle()

    def _rerender(self) -> None:
        if self._payload is None:
            return
        self.renderer.render(
            self.figure,
            self._payload.daily_df,
            self._payload.title,
            self._payload.feature_dict,
        )
        self._update_feature_panel(self._payload.feature_dict)
        self._sync_pan_scroll()
        self.canvas.draw_idle()

    def _update_feature_panel(self, feature_dict: dict[str, object]) -> None:
        info = feature_dict or {}
        if not info:
            self.feature_label.setText("표시할 분석 정보가 없습니다.")
            return
        def _fmt_pct(v: object) -> str:
            try:
                return f"{float(v):.2f}%"
            except Exception:
                return "-"

        def _fmt_num(v: object) -> str:
            try:
                num = float(v)
                if abs(num) >= 1000:
                    return f"{num:,.0f}"
                return f"{num:.2f}"
            except Exception:
                return "-"

        ma_status = _MA_LABELS.get(str(info.get("ma_status") or ""), "-")
        pattern = _PATTERN_LABELS.get(str(info.get("pattern_name") or ""), "-")
        pattern_score = _fmt_num(info.get("pattern_score"))
        gap20 = _fmt_pct(info.get("gap_ma20_pct"))
        gap60 = _fmt_pct(info.get("gap_ma60_pct"))
        vol = _fmt_pct(info.get("atr_pct"))
        box_width = _fmt_pct(info.get("box_width_pct"))
        proximity = _fmt_pct(info.get("breakout_proximity_pct"))
        days_align = info.get("days_since_bullish_alignment")
        days_cross = info.get("days_since_ma5_cross_ma20")

        fa = info.get("foreign_avg") if isinstance(info.get("foreign_avg"), dict) else {}
        fg = info.get("foreign_gap_pct") if isinstance(info.get("foreign_gap_pct"), dict) else {}
        foreign_avg = " / ".join([f"{k}:{_fmt_num(fa.get(k))}" for k in ("5", "20", "40")]) if fa else "-"
        foreign_gap = " / ".join([f"{k}:{_fmt_pct(fg.get(k))}" for k in ("5", "20", "40")]) if fg else "-"

        html = f"""
<div style='font-size:12px;'>
  <div style='font-weight:700; margin-bottom:6px;'>분석 요약</div>
  <table style='width:100%; border-collapse:collapse;'>
    <tr><td>MA 상태</td><td><b>{ma_status}</b></td></tr>
    <tr><td>패턴</td><td>{pattern}</td></tr>
    <tr><td>패턴 점수</td><td>{pattern_score}</td></tr>
    <tr><td>20일선 대비 위치</td><td>{gap20}</td></tr>
    <tr><td>60일선 대비 위치</td><td>{gap60}</td></tr>
    <tr><td>변동성 지표</td><td>{vol}</td></tr>
    <tr><td>박스폭</td><td>{box_width}</td></tr>
    <tr><td>박스 상단 거리</td><td>{proximity}</td></tr>
    <tr><td>정배열 전환 후</td><td>{days_align if days_align is not None else '-'}</td></tr>
    <tr><td>단기 추세 전환 후</td><td>{days_cross if days_cross is not None else '-'}</td></tr>
    <tr><td>외인 기준 단가</td><td>{foreign_avg}</td></tr>
    <tr><td>외인 기준 괴리</td><td>{foreign_gap}</td></tr>
  </table>
</div>
"""
        self.feature_label.setText(html)

    def _update_trade_plan_panel(self, trade_plan: object) -> None:
        if trade_plan is None:
            self.trade_plan_label.setText("<b>매매 계획 없음</b><br/>실행 상태: 관망")
            return
        setup = _TRADE_SETUP_LABELS.get(str(getattr(trade_plan, "trade_setup", "none")), "관망")
        execution = _EXECUTION_LABELS.get(str(getattr(trade_plan, "execution_status", "wait")), "대기")
        execution_state = str(getattr(trade_plan, "execution_status", "wait"))
        if setup == "관망" and execution == "대기":
            execution = "관망"
            execution_state = "idle"

        def _fmt(v: object) -> str:
            if v is None:
                return "-"
            try:
                return f"{float(v):.2f}"
            except Exception:
                return str(v)

                html = f"""
<div style='font-size:12px;'>
    <div style='font-weight:700;'>한 줄 요약</div>
    <div style='margin-top:4px;'>
        매매 타입: <b>{setup}</b> &nbsp; { _badge_html(execution, execution_state) } &nbsp; 비중 <b>{_fmt(getattr(trade_plan, 'suggested_position_pct', None))}%</b>
    </div>

    <div style='margin-top:10px; font-weight:700;'>매매 계획</div>
    <table style='width:100%; border-collapse:collapse;'>
        <tr><td>진입 구간</td><td><b>{_fmt(getattr(trade_plan, 'entry_min', None))} ~ {_fmt(getattr(trade_plan, 'entry_max', None))}</b></td></tr>
        <tr><td>손절가</td><td><b>{_fmt(getattr(trade_plan, 'stop_loss', None))}</b></td></tr>
        <tr><td>1차 목표가</td><td>{_fmt(getattr(trade_plan, 'target_1', None))}</td></tr>
        <tr><td>2차 목표가</td><td>{_fmt(getattr(trade_plan, 'target_2', None))}</td></tr>
        <tr><td>손익비(1차/2차)</td><td>{_fmt(getattr(trade_plan, 'risk_reward_1', None))} / {_fmt(getattr(trade_plan, 'risk_reward_2', None))}</td></tr>
    </table>

    <div style='margin-top:8px;'>실행 이유: {getattr(trade_plan, 'execution_reason', '-')}</div>
    <div style='margin-top:6px; padding:8px; border:1px solid #fca5a5; background:#fef2f2; color:#991b1b;'>
        <b>주의사항</b><br/>{getattr(trade_plan, 'warning_text', '-')}
    </div>
</div>
"""
                self.trade_plan_label.setText(html)

    def _sync_pan_scroll(self) -> None:
        row_count = self._payload.row_count if self._payload and self._payload.daily_df is not None else 0
        max_offset = self.renderer.get_max_offset(row_count)
        self.pan_scroll.blockSignals(True)
        self.pan_scroll.setRange(0, max_offset)
        self.pan_scroll.setPageStep(max(1, min(self.renderer.lookback, max_offset or self.renderer.lookback)))
        self.pan_scroll.setEnabled(max_offset > 0)
        self.pan_scroll.setValue(max_offset - self.renderer.offset)
        self.pan_scroll.blockSignals(False)

    def _on_pan_scroll_changed(self, value: int) -> None:
        if self._payload is None or self._payload.daily_df is None:
            return
        max_offset = self.renderer.get_max_offset(self._payload.row_count)
        self.renderer.set_offset(max_offset - value, self._payload.row_count)
        self._rerender()

    def _zoom_in(self) -> None:
        self.renderer.zoom_in()
        self._rerender()

    def _zoom_out(self) -> None:
        self.renderer.zoom_out()
        self._rerender()

    def _reset(self) -> None:
        self.renderer.reset_view()
        self._rerender()