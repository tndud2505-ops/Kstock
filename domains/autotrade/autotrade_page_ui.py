from __future__ import annotations

from typing import Callable, Any

from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QComboBox,
    QCheckBox,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QPlainTextEdit,
    QGroupBox,
    QLineEdit,
)


class AutoTradePage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.start_clicked: Callable[[], None] | None = None
        self.stop_clicked: Callable[[], None] | None = None
        self.refresh_clicked: Callable[[], None] | None = None

        root = QVBoxLayout(self)

        control = QGroupBox("엔진 제어")
        ctl = QHBoxLayout(control)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["paper", "real"])
        self.state_label = QLabel("STOPPED")
        self.analysis_cycle_label = QLabel("분석 주기: 1800s")
        self.price_cycle_label = QLabel("가격 감시: 20s")
        self.event_cycle_label = QLabel("이벤트 감시: 300s")
        self.account_label = QLabel("계좌: -")
        self.orderable_cash_label = QLabel("주문가능: -")
        self.deposit_label = QLabel("예수금: -")
        self.eval_label = QLabel("평가금액: -")
        
        # 비밀번호 입력칸 추가
        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.Password)
        self.pw_edit.setPlaceholderText("비밀번호 4자리")
        self.pw_edit.setFixedWidth(80)

        btn_start = QPushButton("자동매매 시작")
        btn_stop = QPushButton("자동매매 중지")
        btn_refresh = QPushButton("새로고침")
        
        ctl.addWidget(QLabel("모드"))
        ctl.addWidget(self.mode_combo)
        ctl.addWidget(QLabel(" PW"))
        ctl.addWidget(self.pw_edit)
        ctl.addWidget(btn_start)
        ctl.addWidget(btn_stop)
        ctl.addWidget(btn_refresh)
        ctl.addWidget(QLabel("상태"))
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

        uni = QGroupBox("오늘의 유니버스")
        ul = QHBoxLayout(uni)
        self.chk_base = QCheckBox("기본 유니버스")
        self.chk_base.setChecked(True)
        self.chk_positions = QCheckBox("보유 종목 포함")
        self.chk_positions.setChecked(True)
        self.chk_watch = QCheckBox("watchlist 포함")
        self.chk_watch.setChecked(True)
        self.chk_top_value = QCheckBox("거래대금 상위")
        self.chk_events = QCheckBox("이벤트 종목")
        self.max_symbols_spin = QSpinBox()
        self.max_symbols_spin.setRange(10, 2000)
        self.max_symbols_spin.setValue(1200)
        self.uni_stats_label = QLabel("base=0 / positions=0 / watchlist=0 / top=0 / events=0 / final=0")
        ul.addWidget(self.chk_base)
        ul.addWidget(self.chk_positions)
        ul.addWidget(self.chk_watch)
        ul.addWidget(self.chk_top_value)
        ul.addWidget(self.chk_events)
        ul.addWidget(QLabel("최대 종목 수"))
        ul.addWidget(self.max_symbols_spin)
        ul.addWidget(self.uni_stats_label)
        ul.addStretch(1)
        root.addWidget(uni)

        self.candidate_table = QTableWidget(0, 11)
        self.candidate_table.setHorizontalHeaderLabels([
            "상태", "코드", "종목명", "시그널", "매매 타입", "실행 상태", "현재가", "진입 구간", "주문 가능", "차단 사유", "마지막 검사",
        ])
        self.candidate_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        root.addWidget(self.candidate_table)

        self.position_table = QTableWidget(0, 11)
        self.position_table.setHorizontalHeaderLabels([
            "코드", "종목명", "수량", "평균단가", "현재가", "손익률", "손절가", "목표가1", "목표가2", "상태", "마지막 액션",
        ])
        self.position_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        root.addWidget(self.position_table)

        self.result_table = QTableWidget(0, 7)
        self.result_table.setHorizontalHeaderLabels([
            "시간", "코드", "액션", "가격", "수량", "사유", "realized PnL",
        ])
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
            self.account_label.setText("계좌: -")
            self.orderable_cash_label.setText("주문가능: -")
            self.deposit_label.setText("예수금: -")
            self.eval_label.setText("평가금액: -")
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

        self.account_label.setText(f"계좌: {account_no}")
        self.orderable_cash_label.setText(f"주문가능: {_fmt(orderable)}")
        self.deposit_label.setText(f"예수금: {_fmt(deposit)}")
        self.eval_label.setText(f"평가금액: {_fmt(total_eval)}")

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
            f"base={stats.get('base', 0)} / positions={stats.get('positions', 0)} / watchlist={stats.get('watchlist', 0)} / top={stats.get('top_value_added', 0)} / events={stats.get('event_added', 0)} / final={stats.get('final', 0)}"
        )

    def set_candidates(self, rows: list[Any]) -> None:
        self.candidate_table.setRowCount(0)
        for r in rows:
            idx = self.candidate_table.rowCount()
            self.candidate_table.insertRow(idx)
            order_ok = "N" if r.block_reason else "Y"
            values = [
                "BLOCK" if r.block_reason else "READY",
                r.code,
                r.name,
                r.signal_state,
                r.trade_setup,
                r.execution_status,
                "-" if r.current_price is None else f"{float(r.current_price):.2f}",
                f"{r.entry_min}~{r.entry_max}",
                order_ok,
                r.block_reason or "",
                r.last_checked_at or "",
            ]
            for c, v in enumerate(values):
                self.candidate_table.setItem(idx, c, QTableWidgetItem(str(v)))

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
            for c, v in enumerate(values):
                self.position_table.setItem(idx, c, QTableWidgetItem(str(v)))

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
            for c, v in enumerate(values):
                self.result_table.setItem(idx, c, QTableWidgetItem(str(v)))
