from __future__ import annotations

from typing import Callable, List, Any

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QComboBox,
    QHeaderView,
)

from shared.models import RecommendationRowData, RecommendationWeights
from shared.config.presets import WEIGHT_PRESETS

_SIGNAL_LABELS = {
    "BULLISH_CANDIDATE": "상승 가능성 높음",
    "BEARISH_WATCH": "하락 주의",
    "BREAKDOWN": "지지 이탈",
    "NEUTRAL": "관망",
}
_PATTERN_LABELS = {
    "EARLY_TURN": "초기 반전",
    "TIGHT_BASE": "눌림 베이스",
    "BREAKOUT_READY": "돌파 직전",
    "UP_CHANNEL": "상승 채널",
    "EXTENDED": "과열",
    "WEAK_MIXED": "애매한 흐름",
    "NONE": "패턴 없음",
}

_REC_HELP: dict[str, str] = {
    "추천 모드": "가중치 프리셋입니다. RS 점수, 패턴 점수, 수치 품질 비중을 한 번에 바꿉니다.",
    "RS 점수 가중치": "추천 점수에 RS 점수를 얼마나 반영할지 정합니다.",
    "패턴 점수 가중치": "추천 점수에 패턴 점수를 얼마나 반영할지 정합니다.",
    "수치 품질 가중치": "추천 점수에 변동성/이격/거래량 등 수치 품질을 얼마나 반영할지 정합니다.",
    "시그널": "상승 가능성 높음 / 하락 주의 / 지지 이탈 중 어떤 상태를 볼지 정합니다.",
    "관심종목": "추천 목록에서 선택한 종목을 관심종목에 담고, 저장된 관심종목을 별도 창에서 확인합니다.",
    "추천 비중": "의미: 한 종목에 배분할 권장 비율입니다.\n언제 쓰는지: 포지션 크기를 정할 때 사용합니다.\n주의할 점: 계좌/리스크 기준에 맞게 조정하세요.",
    "실행 상태": "의미: 지금 가능/대기/추격 금지/관망 상태입니다.\n언제 쓰는지: 진입 여부를 가장 먼저 판단할 때 사용합니다.\n주의할 점: 추격 금지는 진입 보류 의미입니다.",
    "매매 타입": "의미: 돌파/눌림/초기 반전/이탈 추세 방식 구분입니다.\n언제 쓰는지: 접근 전략을 비교할 때 사용합니다.\n주의할 점: 같은 종목도 구간에 따라 타입이 바뀔 수 있습니다.",
}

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


def _signal_label(name: str) -> str:
    return _SIGNAL_LABELS.get(name, name)


def _pattern_label(name: str) -> str:
    return _PATTERN_LABELS.get(name, name)


def _trade_setup_label(name: str) -> str:
    return _TRADE_SETUP_LABELS.get(name, "관망")


def _execution_label(name: str) -> str:
    return _EXECUTION_LABELS.get(name, "대기")


class RecommendPage(QWidget):
    _HEADERS = [
        "관심", "순위", "종합점수", "시그널", "코드", "종목명",
        "그룹", "패턴", "패턴 점수", "RS 점수", "차트 안정성", "매매 타입", "실행 상태", "추천 비중",
    ]

    def __init__(self) -> None:
        super().__init__()
        self.row_selected: Callable[[str], None] | None = None
        self.refresh_requested: Callable[[], None] | None = None
        self.watchlist_add_requested: Callable[[str, str], None] | None = None
        self.watchlist_remove_requested: Callable[[str], None] | None = None

        self._rows: list[RecommendationRowData] = []
        self._watchlist_items: list[dict[str, str]] = []
        self._watch_dialog: QDialog | None = None
        self._watch_table: QTableWidget | None = None
        self._watch_status_label: QLabel | None = None

        root = QVBoxLayout(self)
        settings_row = QHBoxLayout()

        settings_row.addWidget(QLabel("추천 모드"))
        self._preset_combo = QComboBox()
        self._preset_combo.addItems(WEIGHT_PRESETS.keys())
        self._preset_combo.currentTextChanged.connect(self._on_preset_changed)
        settings_row.addWidget(self._preset_combo)
        settings_row.addWidget(self._make_help_btn("추천 모드"))

        weight_group = QGroupBox("가중치")
        wg_lay = QHBoxLayout(weight_group)
        wg_lay.addWidget(QLabel("RS 점수"))
        self._w_rs = QDoubleSpinBox()
        self._w_rs.setRange(0, 100)
        self._w_rs.setValue(50)
        wg_lay.addWidget(self._w_rs)
        wg_lay.addWidget(self._make_help_btn("RS 점수 가중치"))
        wg_lay.addWidget(QLabel("패턴 점수"))
        self._w_pat = QDoubleSpinBox()
        self._w_pat.setRange(0, 100)
        self._w_pat.setValue(35)
        wg_lay.addWidget(self._w_pat)
        wg_lay.addWidget(self._make_help_btn("패턴 점수 가중치"))
        wg_lay.addWidget(QLabel("수치 품질"))
        self._w_qual = QDoubleSpinBox()
        self._w_qual.setRange(0, 100)
        self._w_qual.setValue(15)
        wg_lay.addWidget(self._w_qual)
        wg_lay.addWidget(self._make_help_btn("수치 품질 가중치"))
        settings_row.addWidget(weight_group)

        settings_row.addWidget(QLabel("시그널"))
        self._signal_combo = QComboBox()
        self._signal_combo.addItems(["전체", "상승 가능성 높음만", "하락 주의만", "지지 이탈만"])
        settings_row.addWidget(self._signal_combo)
        settings_row.addWidget(self._make_help_btn("시그널"))

        btn_refresh = QPushButton("새로고침")
        btn_refresh.setObjectName("PrimaryButton")
        btn_refresh.clicked.connect(self._on_refresh)
        settings_row.addWidget(btn_refresh)

        btn_add_watch = QPushButton("선택 종목 담기")
        btn_add_watch.clicked.connect(self._add_selected_to_watchlist)
        settings_row.addWidget(btn_add_watch)

        btn_show_watch = QPushButton("Watch List")
        btn_show_watch.clicked.connect(self._show_watchlist_dialog)
        settings_row.addWidget(btn_show_watch)
        settings_row.addWidget(self._make_help_btn("관심종목"))

        settings_row.addStretch(1)
        root.addLayout(settings_row)

        self.summary_label = QLabel("추천 결과 없음")
        root.addWidget(self.summary_label)

        self._table = self._create_table()
        root.addWidget(self._table)

        detail_box = QGroupBox("선택 종목 매매 계획 상세")
        detail_layout = QVBoxLayout(detail_box)
        detail_help_row = QHBoxLayout()
        detail_help_row.addWidget(QLabel("상세 읽는 법"))
        detail_help_row.addWidget(self._make_help_btn("매매 타입"))
        detail_help_row.addWidget(self._make_help_btn("실행 상태"))
        detail_help_row.addWidget(self._make_help_btn("추천 비중"))
        detail_help_row.addStretch(1)
        detail_layout.addLayout(detail_help_row)
        self._detail_label = QLabel("추천 목록에서 종목을 선택하면 매매 계획이 표시됩니다.")
        self._detail_label.setWordWrap(True)
        self._detail_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        detail_layout.addWidget(self._detail_label)
        root.addWidget(detail_box)

    @staticmethod
    def _make_help_btn(key: str) -> QToolButton:
        text = _REC_HELP.get(key, "")
        btn = QToolButton()
        btn.setText("?")
        btn.setFixedSize(20, 20)
        btn.setToolTip(text)
        btn.setStyleSheet(
            "QToolButton { border: 1px solid #94a3b8; border-radius: 10px; font-weight: bold; font-size: 11px; color: #2563eb; background: #eef2f7; }"
            "QToolButton:hover { background: #dbeafe; }"
        )
        btn.clicked.connect(lambda _checked=False, t=text, k=key: QMessageBox.information(None, k, t))
        return btn

    def _create_table(self) -> QTableWidget:
        table = QTableWidget(0, len(self._HEADERS))
        table.setHorizontalHeaderLabels(self._HEADERS)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.cellDoubleClicked.connect(self._on_double_click)
        table.itemSelectionChanged.connect(self._on_selection_changed)
        return table

    def get_weights(self) -> RecommendationWeights:
        return RecommendationWeights(rs=self._w_rs.value(), pattern=self._w_pat.value(), quality=self._w_qual.value())

    def get_signal_filter(self) -> str:
        idx = self._signal_combo.currentIndex()
        return ["all", "bullish", "bearish", "breakdown"][idx]

    def set_results(self, rows: list[RecommendationRowData]) -> None:
        self._rows = list(rows)
        self._table.setRowCount(0)
        for row in rows:
            self._append_row(row)
        watch_count = sum(1 for r in rows if getattr(r, "is_watchlist", False))
        self.summary_label.setText(f"추천 {len(rows)}개 / 관심종목 포함 {watch_count}개")
        if rows:
            self._table.selectRow(0)
            self._update_detail_panel(rows[0])
        else:
            self._detail_label.setText("추천 목록에서 종목을 선택하면 매매 계획이 표시됩니다.")

    def clear_results(self) -> None:
        self._rows.clear()
        self._table.setRowCount(0)
        self.summary_label.setText("추천 결과 없음")
        self._detail_label.setText("추천 목록에서 종목을 선택하면 매매 계획이 표시됩니다.")

    def set_watchlist_items(self, items: list[Any]) -> None:
        normalized: list[dict[str, Any]] = []
        for item in items:
            if isinstance(item, dict):
                normalized.append({
                    "code": str(item.get("code", "")),
                    "name": str(item.get("name", "")),
                    "added_at": str(item.get("added_at", "")),
                    "last_event_summary": str(item.get("last_event_summary", "") or ""),
                    "event_direction": str(item.get("event_direction", "") or ""),
                    "event_severity": item.get("event_severity"),
                    "event_updated_at": str(item.get("event_updated_at", "") or ""),
                    "event_payload": item.get("event_payload"),
                })
            else:
                normalized.append({
                    "code": str(getattr(item, "code", "")),
                    "name": str(getattr(item, "name", "")),
                    "added_at": str(getattr(item, "added_at", "")),
                    "last_event_summary": str(getattr(item, "last_event_summary", "") or ""),
                    "event_direction": str(getattr(item, "event_direction", "") or ""),
                    "event_severity": getattr(item, "event_severity", None),
                    "event_updated_at": str(getattr(item, "event_updated_at", "") or ""),
                    "event_payload": getattr(item, "event_payload", None),
                })
        self._watchlist_items = normalized
        self._refresh_watchlist_dialog()
        self._update_watchlist_status_label()

    def _update_watchlist_status_label(self) -> None:
        if self._watch_status_label is None:
            return
        total = len(self._watchlist_items)
        updated_times = [str(it.get("event_updated_at") or "").strip() for it in self._watchlist_items]
        last_updated = next((x for x in updated_times if x), "-")
        self._watch_status_label.setText(f"총 {total}개 / 최근 이슈 갱신: {last_updated}")

    def _append_row(self, row: RecommendationRowData) -> None:
        plan = getattr(row, "trade_plan", None)
        setup_label = _trade_setup_label(getattr(plan, "trade_setup", "none"))
        execution_state = str(getattr(plan, "execution_status", "wait")) if plan is not None else "wait"
        execution_label = "관망" if setup_label == "관망" and execution_state == "wait" else _execution_label(execution_state)
        position_text = f"{float(getattr(plan, 'suggested_position_pct', 0.0)):.0f}%" if plan is not None else "-"
        r = self._table.rowCount()
        self._table.insertRow(r)
        values = [
            "★" if getattr(row, "is_watchlist", False) else "",
            str(row.rank),
            f"{row.total_score:.1f}",
            _signal_label(row.signal_state),
            row.code,
            row.name,
            row.group_key,
            _pattern_label(row.pattern_name),
            f"{row.pattern_score:.1f}",
            f"{row.rs_score:.1f}",
            f"{row.quality_score:.1f}",
            setup_label,
            execution_label,
            position_text,
        ]
        for c, v in enumerate(values):
            item = QTableWidgetItem(v)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            if c == 0:
                item.setTextAlignment(Qt.AlignCenter)
            if c == 3:
                if row.signal_state == "BULLISH_CANDIDATE":
                    item.setForeground(Qt.darkGreen)
                elif row.signal_state == "BEARISH_WATCH":
                    item.setForeground(Qt.darkRed)
                elif row.signal_state == "BREAKDOWN":
                    item.setForeground(Qt.red)
            if c == 12:
                state = execution_state
                if execution_label == "관망":
                    item.setForeground(Qt.white)
                    item.setBackground(Qt.gray)
                elif state == "now":
                    item.setForeground(Qt.white)
                    item.setBackground(Qt.darkGreen)
                elif state == "wait":
                    item.setForeground(Qt.black)
                    item.setBackground(Qt.yellow)
                else:
                    item.setForeground(Qt.white)
                    item.setBackground(Qt.red)
                item.setTextAlignment(Qt.AlignCenter)
            self._table.setItem(r, c, item)

    def _on_selection_changed(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        self._update_detail_panel(row)

    @staticmethod
    def _fmt_num(v: Any, suffix: str = "") -> str:
        if v is None:
            return "-"
        try:
            num = float(v)
            if suffix == "%":
                return f"{num:.0f}{suffix}"
            if abs(num) >= 1000:
                return f"{num:,.0f}{suffix}"
            return f"{num:.2f}{suffix}"
        except Exception:
            return str(v)

    @staticmethod
    def _build_reasons(row: RecommendationRowData) -> list[str]:
        reasons: list[str] = []
        pattern = _pattern_label(row.pattern_name)
        if pattern not in {"패턴 없음", "애매한 흐름", "과열"}:
            reasons.append(f"{pattern} 흐름 유지")
        if row.signal_state == "BULLISH_CANDIDATE":
            reasons.append("상승 후보 신호가 유지되고 있습니다")
        elif row.signal_state in {"BEARISH_WATCH", "BREAKDOWN"}:
            reasons.append("약세/이탈 신호 구간으로 보수적 대응이 필요합니다")
        if row.rs_score >= 50:
            reasons.append("상대강도 점수가 비교적 우호적입니다")
        if row.quality_score >= 50:
            reasons.append("차트 안정성이 양호한 편입니다")
        if not reasons:
            reasons.append("추세 재확인 후 접근이 필요합니다")
        return reasons[:3]

    @staticmethod
    def _badge_html(text: str, state: str) -> str:
        color_map = {
            "now": "#15803d",
            "wait": "#a16207",
            "chase_forbidden": "#b91c1c",
            "idle": "#6b7280",
        }
        color = color_map.get(state, "#334155")
        return f'<span style="background:{color}; color:#fff; padding:2px 8px; border-radius:10px; font-weight:600;">{text}</span>'

    def _update_detail_panel(self, row: RecommendationRowData) -> None:
        plan = getattr(row, "trade_plan", None)
        if plan is None:
            self._detail_label.setText("매매 계획 데이터가 없습니다.")
            return
        signal_text = _signal_label(row.signal_state)
        setup_text = _trade_setup_label(getattr(plan, "trade_setup", "none"))
        execution_state = str(getattr(plan, "execution_status", "wait"))
        execution_text = "관망" if setup_text == "관망" and execution_state == "wait" else _execution_label(execution_state)
        badge_state = "idle" if execution_text == "관망" else execution_state
        reasons = self._build_reasons(row)
        reason_html = "".join([f"<li>{text}</li>" for text in reasons])

        action_text = {
            "지금 가능": "지금 행동: 진입 계획을 분할로 실행하세요.",
            "대기": "지금 행동: 진입 구간 도달 전까지 대기하세요.",
            "추격 금지": "지금 행동: 추격 매수는 금지입니다.",
            "관망": "지금 행동: 추가 신호 전까지 관망하세요.",
        }.get(execution_text, "지금 행동: 계획 재확인 후 대응하세요.")

        html = f"""
<div style='font-size:12px;'>
    <div style='font-size:15px; font-weight:700;'>{row.name} ({row.code})</div>
    <div style='margin-top:4px;'>{signal_text} &nbsp; {self._badge_html(execution_text, badge_state)} &nbsp; 매매 타입: <b>{setup_text}</b> &nbsp; 비중 <b>{self._fmt_num(getattr(plan, 'suggested_position_pct', None), '%')}</b></div>

    <div style='margin-top:10px; font-weight:700;'>핵심 결론</div>
    <div>{action_text}</div>
    <div>핵심 이유: {setup_text} 시나리오 / {reasons[0]}</div>
    <div>한 줄 판단: {getattr(plan, 'execution_reason', '-')}</div>

    <div style='margin-top:10px; font-weight:700;'>매매 계획</div>
    <table style='width:100%; border-collapse:collapse;'>
        <tr><td>진입 구간</td><td><b>{self._fmt_num(getattr(plan, 'entry_min', None))} ~ {self._fmt_num(getattr(plan, 'entry_max', None))}</b></td></tr>
        <tr><td>손절가</td><td><b>{self._fmt_num(getattr(plan, 'stop_loss', None))}</b></td></tr>
        <tr><td>1차 목표가</td><td>{self._fmt_num(getattr(plan, 'target_1', None))}</td></tr>
        <tr><td>2차 목표가</td><td>{self._fmt_num(getattr(plan, 'target_2', None))}</td></tr>
        <tr><td>손익비(1차)</td><td>{self._fmt_num(getattr(plan, 'risk_reward_1', None))}</td></tr>
        <tr><td>손익비(2차)</td><td>{self._fmt_num(getattr(plan, 'risk_reward_2', None))}</td></tr>
        <tr><td>추천 비중</td><td>{self._fmt_num(getattr(plan, 'suggested_position_pct', None), '%')}</td></tr>
    </table>

    <div style='margin-top:10px; font-weight:700;'>추천 이유</div>
    <ul style='margin:4px 0 8px 18px;'>{reason_html}</ul>

    <div style='margin-top:6px; padding:8px; border:1px solid #fca5a5; background:#fef2f2; color:#991b1b;'>
        <b>주의사항</b><br/>{getattr(plan, 'warning_text', '-')}
    </div>
</div>
"""
        self._detail_label.setText(html)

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

    def _selected_row(self) -> RecommendationRowData | None:
        indexes = self._table.selectionModel().selectedRows() if self._table.selectionModel() else []
        if not indexes:
            return None
        row_idx = indexes[0].row()
        if 0 <= row_idx < len(self._rows):
            return self._rows[row_idx]
        return None

    def _add_selected_to_watchlist(self) -> None:
        row = self._selected_row()
        if row is None:
            QMessageBox.information(self, "Watch List", "추천 목록에서 종목 한 개를 먼저 선택하세요.")
            return
        if self.watchlist_add_requested:
            self.watchlist_add_requested(row.code, row.name)

    def _ensure_watchlist_dialog(self) -> None:
        if self._watch_dialog is not None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Watch List")
        dialog.resize(980, 480)
        layout = QVBoxLayout(dialog)
        summary = QLabel("저장된 관심종목")
        layout.addWidget(summary)
        self._watch_status_label = QLabel("총 0개 / 최근 이슈 갱신: -")
        layout.addWidget(self._watch_status_label)
        table = QTableWidget(0, 7, dialog)
        table.setHorizontalHeaderLabels(["코드", "종목명", "추가시각", "최근 이슈", "방향", "강도", "업데이트"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.cellDoubleClicked.connect(self._on_watchlist_double_click)
        layout.addWidget(table)
        btn_row = QHBoxLayout()
        btn_remove = QPushButton("선택 삭제")
        btn_remove.clicked.connect(self._remove_selected_from_watchlist)
        btn_row.addWidget(btn_remove)
        btn_close = QPushButton("닫기")
        btn_close.clicked.connect(dialog.accept)
        btn_row.addWidget(btn_close)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)
        self._watch_dialog = dialog
        self._watch_table = table
        self._update_watchlist_status_label()

    def _refresh_watchlist_dialog(self) -> None:
        if self._watch_table is None:
            return
        self._watch_table.setRowCount(0)
        for item in self._watchlist_items:
            r = self._watch_table.rowCount()
            self._watch_table.insertRow(r)
            values = (
                str(item.get("code", "")),
                str(item.get("name", "")),
                str(item.get("added_at", "")),
                str(item.get("last_event_summary", "")),
                str(item.get("event_direction", "")),
                "" if item.get("event_severity") is None else str(item.get("event_severity")),
                str(item.get("event_updated_at", "")),
            )
            for c, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
                self._watch_table.setItem(r, c, cell)

    def _show_watchlist_dialog(self) -> None:
        self._ensure_watchlist_dialog()
        self._refresh_watchlist_dialog()
        assert self._watch_dialog is not None
        self._watch_dialog.show()
        self._watch_dialog.raise_()
        self._watch_dialog.activateWindow()

    def _remove_selected_from_watchlist(self) -> None:
        if self._watch_table is None:
            return
        indexes = self._watch_table.selectionModel().selectedRows() if self._watch_table.selectionModel() else []
        if not indexes:
            QMessageBox.information(self, "Watch List", "삭제할 종목을 먼저 선택하세요.")
            return
        code_item = self._watch_table.item(indexes[0].row(), 0)
        code = code_item.text().strip() if code_item else ""
        if not code:
            return
        if self.watchlist_remove_requested:
            self.watchlist_remove_requested(code)

    def _on_watchlist_double_click(self, row: int, col: int) -> None:
        if self._watch_table is None:
            return
        if 0 <= row < len(self._watchlist_items) and col >= 3:
            item = self._watchlist_items[row]
            payload = item.get("event_payload") or {}
            summary = str(item.get("last_event_summary", "") or "-")
            direction = str(item.get("event_direction", "") or "-")
            severity = item.get("event_severity")
            top_risks = ", ".join(payload.get("top_risks", [])[:3]) if isinstance(payload, dict) else ""
            top_catalysts = ", ".join(payload.get("top_catalysts", [])[:3]) if isinstance(payload, dict) else ""
            total_events = payload.get("total_events") if isinstance(payload, dict) else None
            details = [
                f"코드: {item.get('code', '')}",
                f"종목명: {item.get('name', '')}",
                f"요약: {summary}",
                f"방향: {direction}",
                f"강도: {severity if severity is not None else '-'}",
                f"이벤트 수: {total_events if total_events is not None else '-'}",
                f"리스크: {top_risks or '-'}",
                f"촉매: {top_catalysts or '-'}",
            ]
            QMessageBox.information(self, "관심종목 이슈 상세", "\n".join(details))
            return
        item = self._watch_table.item(row, 0)
        if item and self.row_selected:
            self.row_selected(item.text().strip())

    def _on_double_click(self, row: int, _col: int) -> None:
        item = self._table.item(row, 4)
        if item and self.row_selected:
            self.row_selected(item.text().strip())
