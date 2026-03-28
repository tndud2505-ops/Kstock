from __future__ import annotations

from typing import Callable

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit,
    QPlainTextEdit, QTableWidget, QTableWidgetItem, QHeaderView, QTabWidget
)

from services.models import MainRowData


class MainPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.connect_clicked: Callable[[], None] | None = None
        self.scan_clicked: Callable[[], None] | None = None
        self.stop_clicked: Callable[[], None] | None = None
        self.analyze_clicked: Callable[[], None] | None = None
        self.row_selected: Callable[[str], None] | None = None

        root = QVBoxLayout(self)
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
        for w in [QLabel("Codes"), self.codes_edit, QLabel("Code"), self.code_edit, btn_connect, btn_scan, btn_stop, btn_analyze, self.status_label]:
            top.addWidget(w)
        root.addLayout(top)

        self.summary_label = QLabel("1등급 0개 / 2등급 0개")
        root.addWidget(self.summary_label)

        self.result_tabs = QTabWidget()
        self.grade1_table = self._create_result_table()
        self.grade2_table = self._create_result_table()
        self.result_tabs.addTab(self.grade1_table, "1등급")
        self.result_tabs.addTab(self.grade2_table, "2등급")
        root.addWidget(self.result_tabs)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        root.addWidget(self.log)

        btn_connect.clicked.connect(lambda: self.connect_clicked and self.connect_clicked())
        btn_scan.clicked.connect(lambda: self.scan_clicked and self.scan_clicked())
        btn_stop.clicked.connect(lambda: self.stop_clicked and self.stop_clicked())
        btn_analyze.clicked.connect(lambda: self.analyze_clicked and self.analyze_clicked())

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
        self.grade1_table.setRowCount(0)
        self.grade2_table.setRowCount(0)
        self.summary_label.setText("1등급 0개 / 2등급 0개")

    def set_grade_results(self, grade1_rows: list[MainRowData], grade2_rows: list[MainRowData]) -> None:
        self._populate_table(self.grade1_table, grade1_rows)
        self._populate_table(self.grade2_table, grade2_rows)
        self.summary_label.setText(f"1등급 {len(grade1_rows)}개 / 2등급 {len(grade2_rows)}개")

    def _create_result_table(self) -> QTableWidget:
        table = QTableWidget(0, 10)
        table.setHorizontalHeaderLabels([
            "Grade", "Code", "Name", "Group", "MA", "Pattern", "PatternScore", "RS", "Similarity", "Warnings"
        ])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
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
            row.grade,
            row.code,
            row.name,
            row.group_key,
            row.ma_status,
            row.pattern_name,
            f"{row.pattern_score:.2f}",
            f"{row.rs_score:.2f}" if row.rs_score is not None else "-",
            f"{row.similarity:.2f}" if row.similarity is not None else "-",
            row.warnings,
        ]
        for c, v in enumerate(values):
            item = QTableWidgetItem(v)
            item.setFlags(item.flags() ^ Qt.ItemIsEditable)
            table.setItem(r, c, item)

    def _on_double_click(self, row: int, _col: int) -> None:
        table = self.result_tabs.currentWidget()
        if not isinstance(table, QTableWidget):
            return
        item = table.item(row, 1)
        if item and self.row_selected:
            self.row_selected(item.text().strip())
