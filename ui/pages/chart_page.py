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
)
from PyQt5.QtCore import Qt

from renderers.chart_renderer import ChartRenderer
from services.models import ChartPayload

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
        feature_layout.addWidget(QLabel("분석 요약"))
        self.feature_label = QLabel("차트 정보를 불러오면 여기에 표시됩니다.")
        self.feature_label.setWordWrap(True)
        self.feature_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        feature_layout.addWidget(self.feature_label, 1)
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

        lines: list[str] = []
        key_order = [
            ("ma_status", "MA 상태"),
            ("pattern_name", "패턴"),
            ("pattern_score", "패턴점수"),
            ("gap_ma5_pct", "5일선 이격"),
            ("gap_ma20_pct", "20일선 이격"),
            ("gap_ma60_pct", "60일선 이격"),
            ("slope_ma5_pct", "5일선 기울기"),
            ("slope_ma20_pct", "20일선 기울기"),
            ("slope_ma60_pct", "60일선 기울기"),
            ("atr_pct", "ATR"),
            ("box_width_pct", "박스폭"),
            ("breakout_proximity_pct", "상단거리"),
            ("days_since_bullish_alignment", "정배열 전환후"),
            ("days_since_ma5_cross_ma20", "MA5>MA20 전환후"),
        ]
        for key, label in key_order:
            value = info.get(key)
            if value is None:
                continue
            if key == "ma_status":
                lines.append(f"{label}: {_MA_LABELS.get(str(value), str(value))}")
                continue
            if key == "pattern_name":
                lines.append(f"{label}: {_PATTERN_LABELS.get(str(value), str(value))}")
                continue
            if isinstance(value, float):
                suffix = "%" if ("pct" in key or key == "atr_pct") else ("일" if key.startswith("days_since_") else "")
                lines.append(f"{label}: {value:.2f}{suffix}")
            else:
                lines.append(f"{label}: {value}")

        for key, label in (("foreign_avg", "외인 평단"), ("foreign_gap_pct", "외인 괴리")):
            value = info.get(key)
            if not isinstance(value, dict):
                continue
            parts: list[str] = []
            for subkey in ("5", "20", "40"):
                subvalue = value.get(subkey)
                if subvalue is None:
                    continue
                if isinstance(subvalue, float):
                    fmt = f"{subvalue:,.0f}" if key == "foreign_avg" else f"{subvalue:.2f}%"
                else:
                    fmt = str(subvalue)
                parts.append(f"{subkey}:{fmt}")
            if parts:
                lines.append(f"{label}: {' | '.join(parts)}")

        self.feature_label.setText("\n".join(lines) if lines else "표시할 분석 정보가 없습니다.")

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