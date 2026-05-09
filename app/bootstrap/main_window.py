from __future__ import annotations

import os
import json
from pathlib import Path
from typing import Any

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QMainWindow, QMessageBox, QTabWidget, QVBoxLayout, QWidget

from common.debug_utils import append_jsonl_debug
from .container import AppContainer, build_container
from domains.events.watchlist_event_service_application import (
    GoogleNewsRssProvider,
    build_watchlist_signal_entries_with_events,
)
from domains.events.event_store_infra import EventStore
from domains.universe.universe_service_application import UniverseOptions
from shared.models import MainRowData, RSComputedData, ScanItemResult, SymbolMeta


class MainWindow(QMainWindow):
    def __init__(self, container: AppContainer | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Kiwoom Screener")
        self.resize(1400, 900)

        self.container = container or build_container()
        self.client = self.container.client
        self.collector = self.container.collector
        self.stock_service = self.container.stock_service
        self.scan_service = self.container.scan_service
        self.rs_service = self.container.rs_service
        self.chart_service = self.container.chart_service
        self.recommend_service = self.container.recommendation_service
        self.universe_service = self.container.universe_service
        self.position_service = self.container.position_service
        self.account_service = self.container.account_service
        self.execution_service = self.container.execution_service
        self.gateway_service = self.container.analysis_gateway_service

        # Account credentials for account snapshot TR calls.
        # KIWOM_ACCOUNT_HINT can be 7-10 digits; KIWOM_ACCOUNT_PW must be 4 digits.
        _acct_hint = os.getenv("KIWOM_ACCOUNT_HINT", "").strip()
        _acct_pw   = os.getenv("KIWOM_ACCOUNT_PW", "").strip()
        self.account_service.account_no = _acct_hint
        self.account_service.password   = _acct_pw
        _pw_len = len(str(_acct_pw).strip())
        append_jsonl_debug(
            "main_window",
            "account_credentials_init",
            {
                "account_hint": _acct_hint,
                "account_hint_len": len(str(_acct_hint).strip()),
                "password_len": _pw_len,
                "password_ok": (_pw_len == 4 and str(_acct_pw).strip().isdigit()),
                "env_KIWOM_ACCOUNT_HINT_set": os.getenv("KIWOM_ACCOUNT_HINT") is not None,
                "env_KIWOM_ACCOUNT_PW_set": os.getenv("KIWOM_ACCOUNT_PW") is not None,
            },
        )

        self.scan_results: dict[str, MainRowData] = {}
        self.scan_items_by_code: dict[str, ScanItemResult] = {}
        self.rs_results: RSComputedData | None = None
        self.collected_by_code: dict[str, Any] = {}
        self.all_main_rows: list[MainRowData] = []
        self.trade_plan_by_code: dict[str, Any] = {}

        self.default_universe = self.collector.build_default_universe()
        self.default_meta_map = {m.code: m for m in self.default_universe}

        self._event_store = EventStore()
        self._event_provider = GoogleNewsRssProvider()
        self._watchlist_event_refresh_timer: QTimer | None = None

        central = QWidget(self)
        root = QVBoxLayout(central)
        self.tabs = QTabWidget(self)
        root.addWidget(self.tabs)
        self.setCentralWidget(central)

        self.main_page = self.container.main_page
        self.rs_page = self.container.rs_page
        self.chart_page = self.container.chart_page
        self.recommend_page = self.container.recommend_page
        self.autotrade_page = self.container.autotrade_page

        self.tabs.addTab(self.main_page, "Main")
        self.tabs.addTab(self.recommend_page, "추천")
        self.tabs.addTab(self.rs_page, "RS")
        self.tabs.addTab(self.chart_page, "Chart")
        self.tabs.addTab(self.autotrade_page, "자동매매")

        # Keep the UI password box in sync when one was explicitly provided.
        if self.account_service.password:
            self.autotrade_page.pw_edit.setText(self.account_service.password)

        self._autotrade_candidate_timer: QTimer | None = None
        self._autotrade_monitor_timer: QTimer | None = None
        self._autotrade_event_timer: QTimer | None = None
        self._available_cash = 10000000.0

        self.main_page.set_codes([m.code for m in self.default_universe])
        self._bind_events()
        self._setup_watchlist_event_timer()
        self._refresh_watchlist_with_events(source="startup", max_age_minutes=5)

    def _bind_events(self) -> None:
        self.main_page.connect_clicked = self.handle_connect
        self.main_page.scan_clicked = self.handle_scan
        self.main_page.stop_clicked = self.handle_stop
        self.main_page.analyze_clicked = self.handle_analyze
        self.main_page.row_selected = self.handle_select_code

        self.rs_page.compute_clicked = self.handle_compute_rs
        self.rs_page.row_selected = self.handle_select_code

        self.chart_page.request_refresh = self.handle_analyze

        self.recommend_page.row_selected = self.handle_select_code
        self.recommend_page.refresh_requested = self._refresh_recommendations
        self.recommend_page.watchlist_add_requested = self._add_to_watchlist
        self.recommend_page.watchlist_remove_requested = self._remove_from_watchlist

        self.autotrade_page.start_clicked = self.handle_autotrade_start
        self.autotrade_page.stop_clicked = self.handle_autotrade_stop
        self.autotrade_page.refresh_clicked = self.handle_autotrade_refresh

        self.main_page.clear_cache_clicked = self.handle_clear_cache

        self.scan_service.on_log = self.main_page.append_log
        self.scan_service.on_progress = self.main_page.update_progress
        self.scan_service.on_item_done = self._on_scan_item_done
        self.scan_service.on_finished = self._on_scan_finished

    def handle_connect(self) -> None:
        # 연결 시점에도 UI의 비밀번호가 있다면 반영
        ui_pw = self.autotrade_page.pw_edit.text().strip()
        if ui_pw:
            self.account_service.password = ui_pw
        elif not self.account_service.password:
            self.main_page.append_log("⚠️ 경고: 계좌 비밀번호가 설정되지 않았습니다.")

        try:
            self.client.ensure_login()
            if (
                self.autotrade_page.mode() == "real"
                and hasattr(self.client, "is_real_server")
                and self.client.is_real_server()
                and hasattr(self.client, "show_account_window")
            ):
                self.main_page.append_log("실서버 감지: KHOpenAPI 계좌비밀번호 설정창을 띄웁니다. 등록 후 창을 닫아주세요.")
                self.client.show_account_window()
                self.main_page.append_log("계좌비밀번호 설정창이 닫혔습니다. 계좌정보 조회를 이어갑니다.")
            backend = self.client.backend_status() if hasattr(self.client, "backend_status") else {"backend": "unknown"}
            accounts = self.client.get_account_numbers() if hasattr(self.client, "get_account_numbers") else []
            append_jsonl_debug(
                "main_window",
                "connect_result",
                {
                    "backend": backend,
                    "accounts": accounts,
                    "account_lens": [len(x) for x in accounts],
                    "account_hint": self.account_service.account_no,
                },
            )
            _pw_len = len(str(self.account_service.password or "").strip())
            _pw_ok  = (_pw_len == 4 and str(self.account_service.password or "").strip().isdigit())
            append_jsonl_debug(
                "main_window",
                "connect_result",
                {
                    "backend": backend,
                    "accounts": accounts,
                    "account_lens": [len(x) for x in accounts],
                    "account_hint": self.account_service.account_no,
                    "password_len": _pw_len,
                    "password_ok":  _pw_ok,
                },
            )
            self.main_page.append_log("✅ 로그인 성공")
            self.main_page.append_log(f"   백엔드={backend.get('backend')} / 계좌수={len(accounts)}")
            self.main_page.append_log(f"   계좌힌트={self.account_service.account_no} / 비밀번호={'✅ 설정됨' if _pw_ok else '❌ 미설정(KIWOM_ACCOUNT_PW 환경변수 필요)'}")
            self.main_page.set_status("Connected")
            if self.autotrade_page.mode() == "real":
                if not _pw_ok:
                    self.main_page.append_log(
                        "⚠️  real 모드이지만 비밀번호 미설정 → 계좌 조회 불가\n"
                        "   해결: 프로그램 실행 전 cmd에서 set KIWOM_ACCOUNT_PW=<4자리>"
                    )
                self._refresh_account_snapshot()
            else:
                self.main_page.append_log("paper 모드: 로그인 시 계좌 조회 생략")
        except Exception as exc:
            QMessageBox.critical(self, "Login Error", str(exc))
            self.main_page.set_status("Disconnected")

    def handle_clear_cache(self) -> None:
        try:
            count = self.client.clear_daily_cache()
            self.main_page.append_log(f"캐시 삭제 완료: {count}개 파일 삭제됨 (다음 스캔 시 키움에서 새로 수집)")
        except Exception as exc:
            self.main_page.append_log(f"캐시 삭제 실패: {exc}")

    def _resolve_scan_metas(self) -> list[SymbolMeta]:
        codes = self.main_page.get_codes()
        if not codes:
            return list(self.default_universe)
        out: list[SymbolMeta] = []
        for code in codes:
            meta = self.default_meta_map.get(code)
            if meta is not None:
                out.append(meta)
            else:
                out.append(SymbolMeta(code=code, name="", group_key=None))
        return out

    def _resolve_autotrade_universe(self) -> tuple[list[SymbolMeta], dict[str, int]]:
        options_raw = self.autotrade_page.universe_options()
        options = UniverseOptions(
            include_base=bool(options_raw.get("include_base", True)),
            include_positions=bool(options_raw.get("include_positions", True)),
            include_watchlist=bool(options_raw.get("include_watchlist", True)),
            include_top_value=bool(options_raw.get("include_top_value", False)),
            include_events=bool(options_raw.get("include_events", False)),
            max_symbols=int(options_raw.get("max_symbols", 1200)),
        )
        positions = [p.get("code", "") for p in self.position_service.list_positions()]
        watchlist = [getattr(x, "code", "") for x in self.recommend_service.list_watchlist_items()]
        metas, stats = self.universe_service.build_universe(
            options=options,
            position_codes=positions,
            watchlist_codes=watchlist,
            top_value_codes=[],
            event_codes=[],
            manual_codes=self.main_page.get_codes(),
        )
        Path("cache").mkdir(parents=True, exist_ok=True)
        Path("cache/universe_today.json").write_text(
            json.dumps(
                {
                    "stats": stats,
                    "codes": [m.code for m in metas],
                    "items": [
                        {
                            "code": m.code,
                            "name": m.name,
                            "group_key": m.group_key,
                            "industry": m.industry,
                            "sub_industry": m.sub_industry,
                            "market": m.market,
                            "is_etf": bool(m.is_etf),
                        }
                        for m in metas
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return metas, stats

    def handle_scan(self) -> None:
        metas = self._resolve_scan_metas()
        if not metas:
            self.main_page.append_log("스캔할 코드가 없습니다.")
            return

        self.scan_results.clear()
        self.scan_items_by_code.clear()
        self.rs_results = None
        self.collected_by_code.clear()
        self.all_main_rows.clear()
        self.main_page.clear_results()
        self.rs_page.clear_results()
        self.recommend_page.clear_results()
        self.scan_service.start(metas)

    def handle_stop(self) -> None:
        self.scan_service.stop()

    def handle_analyze(self, code: str | None = None) -> None:
        code = code or self.chart_page.code_edit.text().strip() or self.main_page.get_single_code()
        if not code:
            self.chart_page.clear_chart("종목코드를 입력하세요.")
            self.main_page.append_log("분석할 종목코드를 입력하세요.")
            self.tabs.setCurrentWidget(self.chart_page)
            return

        try:
            bundle = self.gateway_service.get_stock_analysis_bundle(code)
            if bundle.chart_payload is not None:
                self.chart_page.set_payload(bundle.chart_payload)
                self.chart_page.set_code(bundle.code)
            else:
                result = self.stock_service.analyze_code(code)
                payload = self.chart_service.from_analysis(result)
                payload.trade_plan = self.trade_plan_by_code.get(result.code)
                self.chart_page.set_payload(payload)
                self.chart_page.set_code(result.code)
            self.tabs.setCurrentWidget(self.chart_page)
            self.main_page.append_log(f"차트 분석 완료: {code}")
        except Exception as exc:
            self.chart_page.clear_chart(f"차트 조회 실패: {code} / {exc}")
            self.main_page.append_log(f"분석 실패: {code} / {exc}")
            self.tabs.setCurrentWidget(self.chart_page)

    def handle_compute_rs(self) -> None:
        try:
            self.rs_results = self.rs_service.compute_from_collected(self.collected_by_code)
            self._apply_main_rows()
            self.rs_page.set_results(self.rs_results)
            self.main_page.append_log("RS 계산 완료")
            self.tabs.setCurrentWidget(self.rs_page)
        except Exception as exc:
            self.main_page.append_log(f"RS 계산 실패: {exc}")

    def handle_select_code(self, code: str) -> None:
        if not code:
            return
        self.main_page.set_single_code(code)
        self.chart_page.set_code(code)
        self.handle_analyze(code)

    def _on_scan_item_done(self, item: ScanItemResult) -> None:
        self.collected_by_code[item.code] = item.collected
        self.scan_items_by_code[item.code] = item

    def _apply_main_rows(self) -> None:
        self.scan_results, _, _ = self.scan_service.build_main_rows(self.scan_items_by_code, self.rs_results)
        self.all_main_rows = self.scan_service.build_all_main_rows(self.scan_items_by_code, self.rs_results)
        self.trade_plan_by_code = self.recommend_service.build_trade_plan_map(self.all_main_rows)
        self.gateway_service.update_context(
            scan_items_by_code=self.scan_items_by_code,
            collected_by_code=self.collected_by_code,
            rs_results=self.rs_results,
            all_main_rows=self.all_main_rows,
            trade_plan_by_code=self.trade_plan_by_code,
        )
        self.main_page.set_all_rows(self.all_main_rows, trade_plan_by_code=self.trade_plan_by_code)
        self._refresh_recommendations()

    def _setup_watchlist_event_timer(self) -> None:
        self._watchlist_event_refresh_timer = QTimer(self)
        self._watchlist_event_refresh_timer.setInterval(5 * 60 * 1000)
        self._watchlist_event_refresh_timer.timeout.connect(self._on_watchlist_event_timer)
        self._watchlist_event_refresh_timer.start()

    def _on_watchlist_event_timer(self) -> None:
        self._refresh_watchlist_with_events(source="timer", max_age_minutes=5)

    def _build_watchlist_items_for_events(self, raw_items: list[Any]) -> list[dict[str, Any]]:
        rows_by_code = {row.code: row for row in self.all_main_rows}
        items: list[dict[str, Any]] = []
        for item in raw_items:
            code = str(getattr(item, "code", "") or "").upper()
            name = str(getattr(item, "name", "") or "")
            added_at = str(getattr(item, "added_at", "") or "")
            row = rows_by_code.get(code)
            meta = self.default_meta_map.get(code)
            group_key = (row.group_key if row is not None else None) or (meta.group_key if meta is not None else None)
            items.append({
                "code": code,
                "name": name,
                "added_at": added_at,
                "group_key": group_key,
            })
        return items

    def _refresh_watchlist_with_events(self, *, source: str, max_age_minutes: int = 30) -> None:
        try:
            raw_items = self.recommend_service.list_watchlist_items()
            event_items = self._build_watchlist_items_for_events(raw_items)
            fetch_remote_if_missing = source in {"timer", "watchlist_add", "watchlist_remove"}
            enriched = build_watchlist_signal_entries_with_events(
                event_items,
                provider=self._event_provider,
                cache_store=self._event_store,
                max_age_minutes=max_age_minutes,
                include_payload=True,
                fetch_remote_if_missing=fetch_remote_if_missing,
            )
            self.recommend_page.set_watchlist_items(enriched)
            if source != "recommendations":
                self.main_page.append_log(f"관심종목 이슈 갱신({source}): {len(enriched)}건")
        except Exception as exc:
            self.main_page.append_log(f"관심종목 이슈 갱신 실패({source}): {exc}")

    def _refresh_recommendations(self) -> None:
        if not self.all_main_rows:
            self.recommend_page.clear_results()
            self._refresh_watchlist_with_events(source="recommendations", max_age_minutes=5)
            return
        weights = self.recommend_page.get_weights()
        signal_filter = self.recommend_page.get_signal_filter()
        recs = [v.raw for v in self.gateway_service.get_recommendation_bundle(signal_filter=signal_filter, weights=weights)]
        snapshot_recs = [v.raw for v in self.gateway_service.get_recommendation_bundle(signal_filter="all", weights=weights)]
        self.recommend_page.set_results(recs)
        self._refresh_watchlist_with_events(source="recommendations", max_age_minutes=5)
        self._save_snapshot(snapshot_recs, weights)

    def _ensure_autotrade_timers(self) -> None:
        if self._autotrade_candidate_timer is None:
            self._autotrade_candidate_timer = QTimer(self)
            self._autotrade_candidate_timer.setInterval(30 * 60 * 1000)
            self._autotrade_candidate_timer.timeout.connect(self.handle_autotrade_refresh)
        if self._autotrade_event_timer is None:
            self._autotrade_event_timer = QTimer(self)
            self._autotrade_event_timer.setInterval(5 * 60 * 1000)
            self._autotrade_event_timer.timeout.connect(lambda: self._refresh_watchlist_with_events(source="autotrade", max_age_minutes=5))
        if self._autotrade_monitor_timer is None:
            self._autotrade_monitor_timer = QTimer(self)
            self._autotrade_monitor_timer.setInterval(20 * 1000)
            self._autotrade_monitor_timer.timeout.connect(self._autotrade_monitor_tick)

    def _refresh_account_snapshot(self) -> dict[str, Any] | None:
        ui_pw = self.autotrade_page.pw_edit.text().strip()
        if ui_pw:
            self.account_service.password = ui_pw
        # ── [DEBUG] 계좌 snapshot 시작 ──────────────────────────────────
        _pw_len = len(str(self.account_service.password or "").strip())
        _pw_ok  = (_pw_len == 4 and str(self.account_service.password or "").strip().isdigit())
        append_jsonl_debug(
            "main_window",
            "refresh_account_snapshot_start",
            {
                "connected": self.client.is_connected(),
                "account_hint": self.account_service.account_no,
                "password_len": _pw_len,
                "password_ok": _pw_ok,
                "backend": self.client.backend_status() if hasattr(self.client, "backend_status") else {},
            },
        )
        # ────────────────────────────────────────────────────────────────
        try:
            if not self.client.is_connected():
                append_jsonl_debug("main_window", "refresh_account_snapshot_not_connected", {})
                self.autotrade_page.set_account_snapshot(None)
                self.autotrade_page.append_log("❌ 계좌 조회 실패: 키움 미연결 상태입니다. '연결' 버튼을 먼저 눌러주세요.")
                return None

            # 비밀번호 사전 검증 — 여기서 잡아내면 TR 불필요 호출 방지
            if not _pw_ok:
                append_jsonl_debug(
                    "main_window",
                    "refresh_account_snapshot_bad_password",
                    {"password_len": _pw_len, "password_ok": _pw_ok},
                )
                self.autotrade_page.set_account_snapshot(None)
                if _pw_len == 0:
                    self.autotrade_page.append_log(
                        "❌ 계좌 조회 실패: 비밀번호 미설정\n"
                        "   → 환경변수 KIWOM_ACCOUNT_PW=<4자리숫자> 를 설정하거나\n"
                        "   → 프로그램 실행 전 cmd에서: set KIWOM_ACCOUNT_PW=1234"
                    )
                else:
                    self.autotrade_page.append_log(
                        f"❌ 계좌 조회 실패: 비밀번호 형식 오류 (길이={_pw_len}, 4자리 숫자여야 함)"
                    )
                return None

            snapshot = self.account_service.get_snapshot()
            if snapshot is None:
                accounts = self.client.get_account_numbers() if hasattr(self.client, "get_account_numbers") else []
                backend  = self.client.backend_status()      if hasattr(self.client, "backend_status")      else {"backend": "unknown"}
                append_jsonl_debug(
                    "main_window",
                    "account_snapshot_none",
                    {
                        "backend": backend,
                        "accounts": accounts,
                        "account_hint": self.account_service.account_no,
                        "password_ok": _pw_ok,
                    },
                )
                self.autotrade_page.set_account_snapshot(None)
                self.autotrade_page.append_log(
                    f"❌ 계좌 조회 실패: snapshot=None "
                    f"(backend={backend.get('backend')}, 계좌수={len(accounts)}, "
                    f"account_hint={self.account_service.account_no})"
                )
                return None

            payload = {
                "account_no": snapshot.account_no,
                "deposit": snapshot.deposit,
                "orderable_cash": snapshot.orderable_cash,
                "withdrawable_cash": snapshot.withdrawable_cash,
                "d2_estimated_cash": snapshot.d2_estimated_cash,
                "total_eval_amount": snapshot.total_eval_amount,
                "total_buy_amount": snapshot.total_buy_amount,
                "total_pnl_amount": snapshot.total_pnl_amount,
                "total_return_pct": snapshot.total_return_pct,
            }
            append_jsonl_debug("main_window", "account_snapshot_ok", {k: str(v) for k, v in payload.items()})
            self.autotrade_page.set_account_snapshot(payload)
            if payload.get("orderable_cash") is not None:
                self._available_cash = float(payload["orderable_cash"])
            elif payload.get("deposit") is not None:
                self._available_cash = float(payload["deposit"])
            return payload
        except Exception as exc:
            append_jsonl_debug("main_window", "account_snapshot_exception", {"error": str(exc), "type": type(exc).__name__})
            self.autotrade_page.set_account_snapshot(None)
            self.autotrade_page.append_log(f"❌ 계좌 조회 예외: {type(exc).__name__}: {exc}")
            return None

    def handle_autotrade_start(self) -> None:
        self._ensure_autotrade_timers()
        
        # UI에서 입력한 비밀번호를 실제 서비스에 반영
        ui_pw = self.autotrade_page.pw_edit.text().strip()
        if ui_pw:
            self.account_service.password = ui_pw
            append_jsonl_debug("main_window", "autotrade_start_sync_pw", {"pw_len": len(ui_pw)})

        mode = self.autotrade_page.mode()
        self.execution_service.start(mode=mode)
        self.autotrade_page.set_engine_state(self.execution_service.engine_state())
        self.autotrade_page.append_log(f"자동매매 시작: mode={mode}")
        if mode == "paper":
            self.autotrade_page.set_account_snapshot(None)
            self.autotrade_page.append_log("paper 모드: 계좌 조회 생략")
        elif not self.client.is_connected():
            self.autotrade_page.append_log("키움 미연결 — 계좌 조회 생략")
        else:
            self._refresh_account_snapshot()

        metas, stats = self._resolve_autotrade_universe()
        self.autotrade_page.set_universe_stats(stats)
        self.main_page.set_codes([m.code for m in metas])
        self.handle_scan()

        if self._autotrade_candidate_timer is not None:
            self._autotrade_candidate_timer.start()
        if self._autotrade_event_timer is not None:
            self._autotrade_event_timer.start()
        if self._autotrade_monitor_timer is not None:
            self._autotrade_monitor_timer.start()

        # Run one cycle immediately so users don't wait for the first timer tick.
        self.handle_autotrade_refresh()

    def handle_autotrade_stop(self) -> None:
        self.execution_service.stop()
        self.autotrade_page.set_engine_state(self.execution_service.engine_state())
        self.autotrade_page.append_log("자동매매 중지")
        for t in (self._autotrade_candidate_timer, self._autotrade_event_timer, self._autotrade_monitor_timer):
            if t is not None:
                t.stop()

    def handle_autotrade_refresh(self) -> None:
        if self.autotrade_page.mode() == "real":
            self._refresh_account_snapshot()
        else:
            self.autotrade_page.set_account_snapshot(None)
        candidates = self.gateway_service.get_autotrade_candidates(signal_filter="bullish")
        self.autotrade_page.set_candidates(candidates)
        self.autotrade_page.set_positions(self.position_service.list_positions())
        self.autotrade_page.set_results(self.execution_service.last_orders(200))
        self.autotrade_page.append_log(f"후보 갱신: {len(candidates)}건")

        group_counts: dict[str, int] = {}
        for pos in self.position_service.list_positions():
            gk = str(pos.get("group_key") or "")
            group_counts[gk] = group_counts.get(gk, 0) + 1

        for c in candidates:
            if c.block_reason:
                continue
            current_price = c.current_price
            if current_price is None:
                self.autotrade_page.append_log(f"[{c.code}] BLOCK: 현재가 스냅샷 없음")
                continue
            group_count = group_counts.get(c.group_key, 0)
            ok, reason = self.execution_service.evaluate_and_buy(
                candidate=c,
                available_cash=self._available_cash,
                current_price=float(current_price),
                current_group_count=group_count,
            )
            self.autotrade_page.append_log(f"[{c.code}] {'BUY' if ok else 'BLOCK'}: {reason}")

    def _autotrade_monitor_tick(self) -> None:
        price_map: dict[str, float] = {}
        for pos in self.position_service.list_positions():
            code = str(pos.get("code", "")).upper()
            row = next((r for r in self.all_main_rows if r.code.upper() == code), None)
            if row is not None and row.ma20 is not None and row.gap20 is not None:
                price_map[code] = float(row.ma20) * (1.0 + float(row.gap20) / 100.0)
        actions = self.execution_service.monitor_and_sell(current_price_by_code=price_map)
        if actions:
            for action in actions:
                self.autotrade_page.append_log(f"[{action.get('code')}] {action.get('action')} / {action.get('reason')}")
        self.autotrade_page.set_positions(self.position_service.list_positions())
        self.autotrade_page.set_results(self.execution_service.last_orders(200))

    def _add_to_watchlist(self, code: str, name: str) -> None:
        try:
            ok = self.recommend_service.add_watchlist_item(code, name)
            self._refresh_watchlist_with_events(source="watchlist_add", max_age_minutes=0)
            self._refresh_recommendations()
            self.main_page.append_log(("관심종목 추가" if ok else "이미 관심종목에 있음") + f": {code} {name}")
        except Exception as exc:
            self.main_page.append_log(f"관심종목 추가 실패: {code} / {exc}")

    def _remove_from_watchlist(self, code: str) -> None:
        try:
            ok = self.recommend_service.remove_watchlist_item(code)
            self._refresh_watchlist_with_events(source="watchlist_remove", max_age_minutes=5)
            self._refresh_recommendations()
            self.main_page.append_log(("관심종목 삭제" if ok else "관심종목에 없음") + f": {code}")
        except Exception as exc:
            self.main_page.append_log(f"관심종목 삭제 실패: {code} / {exc}")

    def _save_snapshot(self, recs: list, weights=None) -> None:
        try:
            snapshot = self.recommend_service.build_snapshot(recs, weights=weights)
            path = self.recommend_service.save_snapshot_json(snapshot)
            self.main_page.append_log(f"스캔 결과 저장: {path}")
        except Exception as exc:
            self.main_page.append_log(f"스캔 결과 저장 실패: {exc}")

    def _on_scan_finished(self, msg: str) -> None:
        self.collected_by_code.update(self.scan_service.collected_cache_all)
        try:
            self.rs_results = self.rs_service.compute_from_collected(self.collected_by_code)
        except Exception as exc:
            self.main_page.append_log(f"RS 자동 계산 실패: {exc}")
            self.rs_results = None
        self._apply_main_rows()
        self.rs_page.set_results(self.rs_results)
        self.main_page.append_log(msg)
        self.main_page.set_status("Scan Finished")
