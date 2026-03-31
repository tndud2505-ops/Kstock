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

from services.models import RecommendationRowData, RecommendationWeights
from logic.core_logic import WEIGHT_PRESETS

_SIGNAL_LABELS = {
    "BULLISH_CANDIDATE": "상승 후보",
    "BEARISH_WATCH": "하락 주의",
    "BREAKDOWN": "지지 이탈",
    "NEUTRAL": "중립",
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
    "시그널": "상승 후보 / 하락 주의 / 지지 이탈 중 어떤 상태를 볼지 정합니다.",
    "관심종목": "추천 목록에서 선택한 종목을 관심종목에 담고, 저장된 관심종목을 별도 창에서 확인합니다.",
}


def _signal_label(name: str) -> str:
    return _SIGNAL_LABELS.get(name, name)


def _pattern_label(name: str) -> str:
    return _PATTERN_LABELS.get(name, name)


class RecommendPage(QWidget):
    _HEADERS = [
        "관심", "순위", "추천점수", "시그널", "코드", "종목명",
        "그룹", "패턴", "패턴 점수", "RS 점수", "수치 품질", "근거",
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
        self._signal_combo.addItems(["전체", "상승 후보만", "하락 주의만", "지지 이탈만"])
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
        table.cellDoubleClicked.connect(self._on_double_click)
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

    def clear_results(self) -> None:
        self._rows.clear()
        self._table.setRowCount(0)
        self.summary_label.setText("추천 결과 없음")

    def set_watchlist_items(self, items: list[Any]) -> None:
        normalized: list[dict[str, str]] = []
        for item in items:
            if isinstance(item, dict):
                normalized.append({
                    "code": str(item.get("code", "")),
                    "name": str(item.get("name", "")),
                    "added_at": str(item.get("added_at", "")),
                })
            else:
                normalized.append({
                    "code": str(getattr(item, "code", "")),
                    "name": str(getattr(item, "name", "")),
                    "added_at": str(getattr(item, "added_at", "")),
                })
        self._watchlist_items = normalized
        self._refresh_watchlist_dialog()

    def _append_row(self, row: RecommendationRowData) -> None:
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
            row.reason,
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
        dialog.resize(520, 420)
        layout = QVBoxLayout(dialog)
        summary = QLabel("저장된 관심종목")
        layout.addWidget(summary)
        table = QTableWidget(0, 3, dialog)
        table.setHorizontalHeaderLabels(["코드", "종목명", "추가시각"])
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

    def _refresh_watchlist_dialog(self) -> None:
        if self._watch_table is None:
            return
        self._watch_table.setRowCount(0)
        for item in self._watchlist_items:
            r = self._watch_table.rowCount()
            self._watch_table.insertRow(r)
            for c, key in enumerate(("code", "name", "added_at")):
                cell = QTableWidgetItem(item.get(key, ""))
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

    def _on_watchlist_double_click(self, row: int, _col: int) -> None:
        if self._watch_table is None:
            return
        item = self._watch_table.item(row, 0)
        if item and self.row_selected:
            self.row_selected(item.text().strip())

    def _on_double_click(self, row: int, _col: int) -> None:
        item = self._table.item(row, 4)
        if item and self.row_selected:
            self.row_selected(item.text().strip())
