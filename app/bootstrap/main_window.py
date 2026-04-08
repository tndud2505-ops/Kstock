from __future__ import annotations

from typing import Any

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QMainWindow, QMessageBox, QTabWidget, QVBoxLayout, QWidget

from .container import AppContainer, build_container
from domains.events.application.watchlist_event_service import (
    GoogleNewsRssProvider,
    build_watchlist_signal_entries_with_events,
)
from domains.events.infra.event_store import EventStore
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

        self.tabs.addTab(self.main_page, "Main")
        self.tabs.addTab(self.recommend_page, "추천")
        self.tabs.addTab(self.rs_page, "RS")
        self.tabs.addTab(self.chart_page, "Chart")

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

        self.main_page.clear_cache_clicked = self.handle_clear_cache

        self.scan_service.on_log = self.main_page.append_log
        self.scan_service.on_progress = self.main_page.update_progress
        self.scan_service.on_item_done = self._on_scan_item_done
        self.scan_service.on_finished = self._on_scan_finished

    def handle_connect(self) -> None:
        try:
            self.client.ensure_login()
            self.main_page.append_log("로그인 성공")
            self.main_page.set_status("Connected")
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
            collected = self.collected_by_code.get(code)
            if collected is not None:
                result = self.stock_service.analyze_cached(collected)
                payload = self.chart_service.from_analysis(result)
                payload.trade_plan = self.trade_plan_by_code.get(code)
                self.chart_page.set_payload(payload)
                self.chart_page.set_code(code)
                self.tabs.setCurrentWidget(self.chart_page)
                self.main_page.append_log(
                    f"차트 표시 완료(수집 캐시 분석 사용): {code} / foreign_avg=5:{result.foreign_avg_5} 20:{result.foreign_avg_20} 40:{result.foreign_avg_40}"
                )
                return

            result = self.stock_service.analyze_code(code)
            payload = self.chart_service.from_analysis(result)
            payload.trade_plan = self.trade_plan_by_code.get(result.code)
            self.chart_page.set_payload(payload)
            self.chart_page.set_code(result.code)
            self.tabs.setCurrentWidget(self.chart_page)
            self.main_page.append_log(f"차트 분석 완료: {result.code} {result.name} / MA={result.ma_status} / pattern={result.pattern_name}")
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
        watchlist_codes = self.recommend_service.get_watchlist_code_set()
        recs = self.recommend_service.build_recommendations(
            self.all_main_rows,
            weights=weights,
            signal_filter=signal_filter,
            watchlist_codes=watchlist_codes,
        )
        self.recommend_page.set_results(recs)
        self._refresh_watchlist_with_events(source="recommendations", max_age_minutes=5)
        self._save_snapshot(recs, weights)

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
