from __future__ import annotations

from typing import Any, Callable

from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class AutoTradePage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.start_clicked: Callable[[], None] | None = None
        self.stop_clicked: Callable[[], None] | None = None
        self.refresh_clicked: Callable[[], None] | None = None

        root = QVBoxLayout(self)

        control = QGroupBox("Engine Control")
        ctl = QHBoxLayout(control)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["paper", "real"])
        self.state_label = QLabel("STOPPED")
        self.analysis_cycle_label = QLabel("Analysis: 1800s")
        self.price_cycle_label = QLabel("Price: 20s")
        self.event_cycle_label = QLabel("Events: 300s")
        self.account_label = QLabel("Account: -")
        self.orderable_cash_label = QLabel("Orderable: -")
        self.deposit_label = QLabel("Deposit: -")
        self.eval_label = QLabel("Eval: -")

        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.Password)
        self.pw_edit.setPlaceholderText("PW 4 digits")
        self.pw_edit.setFixedWidth(90)

        btn_start = QPushButton("Start")
        btn_stop = QPushButton("Stop")
        btn_refresh = QPushButton("Refresh")

        ctl.addWidget(QLabel("Mode"))
        ctl.addWidget(self.mode_combo)
        ctl.addWidget(QLabel("PW"))
        ctl.addWidget(self.pw_edit)
        ctl.addWidget(btn_start)
        ctl.addWidget(btn_stop)
        ctl.addWidget(btn_refresh)
        ctl.addWidget(QLabel("State"))
        ctl.addWidget(self.state_label)
        ctl.addWidget(self.analysis_cycle_label)
        ctl.addWidget(self.price_cycle_label)
        ctl.addWidget(self.event_cycle_label)
        ctl.addWidget(self.account_label)
        ctl.addWidget(self.orderable_cash_label)
        ctl.addWidget(self.deposit_label)
        ctl.addWidget(self.eval_label)
        ctl.addStretch(1)
        root.addWidget(control)

        universe = QGroupBox("Universe")
        ul = QHBoxLayout(universe)
        self.chk_base = QCheckBox("Base")
        self.chk_base.setChecked(True)
        self.chk_positions = QCheckBox("Include positions")
        self.chk_positions.setChecked(True)
        self.chk_watch = QCheckBox("Include watchlist")
        self.chk_watch.setChecked(True)
        self.chk_top_value = QCheckBox("Top turnover")
        self.chk_events = QCheckBox("Event picks")
        self.max_symbols_spin = QSpinBox()
        self.max_symbols_spin.setRange(10, 2000)
        self.max_symbols_spin.setValue(1200)
        self.uni_stats_label = QLabel("base=0 / positions=0 / watchlist=0 / top=0 / events=0 / final=0")
        ul.addWidget(self.chk_base)
        ul.addWidget(self.chk_positions)
        ul.addWidget(self.chk_watch)
        ul.addWidget(self.chk_top_value)
        ul.addWidget(self.chk_events)
        ul.addWidget(QLabel("Max symbols"))
        ul.addWidget(self.max_symbols_spin)
        ul.addWidget(self.uni_stats_label)
        ul.addStretch(1)
        root.addWidget(universe)

        self.candidate_table = QTableWidget(0, 13)
        self.candidate_table.setHorizontalHeaderLabels(
            [
                "State",
                "Code",
                "Name",
                "Signal",
                "Setup",
                "Execution",
                "Current",
                "Entry Range",
                "CTX",
                "Watch",
                "Preclose",
                "Block / Memo",
                "Checked At",
            ]
        )
        self.candidate_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        root.addWidget(self.candidate_table)

        self.position_table = QTableWidget(0, 11)
        self.position_table.setHorizontalHeaderLabels(
            [
                "Code",
                "Name",
                "Qty",
                "Avg",
                "Current",
                "PnL %",
                "Stop",
                "Target 1",
                "Target 2",
                "Status",
                "Last Action",
            ]
        )
        self.position_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        root.addWidget(self.position_table)

        self.result_table = QTableWidget(0, 7)
        self.result_table.setHorizontalHeaderLabels(
            ["Time", "Code", "Action", "Price", "Qty", "Reason", "Realized PnL"]
        )
        self.result_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        root.addWidget(self.result_table)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(140)
        root.addWidget(self.log)

        btn_start.clicked.connect(lambda: self.start_clicked and self.start_clicked())
        btn_stop.clicked.connect(lambda: self.stop_clicked and self.stop_clicked())
        btn_refresh.clicked.connect(lambda: self.refresh_clicked and self.refresh_clicked())

    def append_log(self, text: str) -> None:
        self.log.appendPlainText(text)

    def set_engine_state(self, state: str) -> None:
        self.state_label.setText(state)

    def set_account_snapshot(self, snapshot: dict[str, Any] | None) -> None:
        if not snapshot:
            self.account_label.setText("Account: -")
            self.orderable_cash_label.setText("Orderable: -")
            self.deposit_label.setText("Deposit: -")
            self.eval_label.setText("Eval: -")
            return
        account_no = str(snapshot.get("account_no", "-") or "-")
        orderable = snapshot.get("orderable_cash")
        deposit = snapshot.get("deposit")
        total_eval = snapshot.get("total_eval_amount")

        def _fmt(v: Any) -> str:
            try:
                return f"{float(v):,.0f}"
            except Exception:
                return "-"

        self.account_label.setText(f"Account: {account_no}")
        self.orderable_cash_label.setText(f"Orderable: {_fmt(orderable)}")
        self.deposit_label.setText(f"Deposit: {_fmt(deposit)}")
        self.eval_label.setText(f"Eval: {_fmt(total_eval)}")

    def mode(self) -> str:
        return self.mode_combo.currentText().strip()

    def universe_options(self) -> dict[str, Any]:
        return {
            "include_base": self.chk_base.isChecked(),
            "include_positions": self.chk_positions.isChecked(),
            "include_watchlist": self.chk_watch.isChecked(),
            "include_top_value": self.chk_top_value.isChecked(),
            "include_events": self.chk_events.isChecked(),
            "max_symbols": int(self.max_symbols_spin.value()),
        }

    def set_universe_stats(self, stats: dict[str, Any]) -> None:
        self.uni_stats_label.setText(
            f"base={stats.get('base', 0)} / positions={stats.get('positions', 0)} / "
            f"watchlist={stats.get('watchlist', 0)} / top={stats.get('top_value_added', 0)} / "
            f"events={stats.get('event_added', 0)} / final={stats.get('final', 0)}"
        )

    def set_candidates(self, rows: list[Any]) -> None:
        self.candidate_table.setRowCount(0)
        for row in rows:
            idx = self.candidate_table.rowCount()
            self.candidate_table.insertRow(idx)
            order_ok = "N" if getattr(row, "block_reason", None) else "Y"
            ctx_score = "-"
            if getattr(row, "context_weakening_score", None) is not None:
                ctx_score = f"{float(getattr(row, 'context_weakening_score')):.0f}"
            watch_text = str(getattr(row, "watch_level", "") or "")
            if getattr(row, "watch_reason", None):
                watch_text = f"{watch_text} / {getattr(row, 'watch_reason')}".strip(" /")
            preclose_text = "READY" if bool(getattr(row, "preclose_entry_ready", False)) else "OFF"
            if getattr(row, "preclose_entry_score", None) is not None:
                preclose_text = f"{preclose_text} ({float(getattr(row, 'preclose_entry_score')):.0f})"
            block_or_memo = (
                getattr(row, "block_reason", None)
                or getattr(row, "warning_text", None)
                or getattr(row, "watch_reason", None)
                or ""
            )

            values = [
                "BLOCK" if getattr(row, "block_reason", None) else "READY",
                getattr(row, "code", ""),
                getattr(row, "name", ""),
                getattr(row, "signal_state", ""),
                getattr(row, "trade_setup", ""),
                getattr(row, "execution_status", ""),
                "-" if getattr(row, "current_price", None) is None else f"{float(getattr(row, 'current_price')):.2f}",
                f"{getattr(row, 'entry_min', None)}~{getattr(row, 'entry_max', None)}",
                f"{ctx_score} / order {order_ok}",
                watch_text,
                preclose_text,
                block_or_memo,
                getattr(row, "last_checked_at", "") or "",
            ]
            for col, value in enumerate(values):
                self.candidate_table.setItem(idx, col, QTableWidgetItem(str(value)))

    def set_positions(self, rows: list[dict[str, Any]]) -> None:
        self.position_table.setRowCount(0)
        for row in rows:
            idx = self.position_table.rowCount()
            self.position_table.insertRow(idx)
            values = [
                row.get("code", ""),
                row.get("name", ""),
                row.get("qty", 0),
                row.get("avg_price", ""),
                row.get("current_price", ""),
                row.get("unrealized_pct", ""),
                row.get("stop_loss", ""),
                row.get("target_1", ""),
                row.get("target_2", ""),
                row.get("status", "OPEN"),
                row.get("last_action", ""),
            ]
            for col, value in enumerate(values):
                self.position_table.setItem(idx, col, QTableWidgetItem(str(value)))

    def set_results(self, rows: list[dict[str, Any]]) -> None:
        self.result_table.setRowCount(0)
        for row in rows:
            idx = self.result_table.rowCount()
            self.result_table.insertRow(idx)
            values = [
                row.get("ts", ""),
                row.get("code", ""),
                row.get("action", ""),
                row.get("price", ""),
                row.get("qty", ""),
                row.get("reason", ""),
                row.get("realized_pnl", ""),
            ]
            for col, value in enumerate(values):
                self.result_table.setItem(idx, col, QTableWidgetItem(str(value)))
