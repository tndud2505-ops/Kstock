from __future__ import annotations

from typing import Dict

from PyQt5.QtWidgets import QMainWindow, QWidget, QVBoxLayout, QTabWidget, QMessageBox

from kiwoom_client import KiwoomClient
from data.collector import MarketDataCollector
from services.screener_service import (
    StockService, ScanService, RSService, ChartService, RecommendationService,
)
from services.models import MainRowData, RSComputedData, ScanItemResult, SymbolMeta
from ui.pages.main_page import MainPage
from ui.pages.rs_page import RSPage
from ui.pages.chart_page import ChartPage
from ui.pages.recommend_page import RecommendPage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Kiwoom Screener")
        self.resize(1400, 900)

        self.client = KiwoomClient()
        self.collector = MarketDataCollector(self.client)
        self.stock_service = StockService(self.client, collector=self.collector)
        self.scan_service = ScanService(self.client, collector=self.collector)
        self.rs_service = RSService()
        self.chart_service = ChartService()
        self.recommend_service = RecommendationService()

        self.scan_results: Dict[str, MainRowData] = {}
        self.scan_items_by_code: Dict[str, ScanItemResult] = {}
        self.rs_results: RSComputedData | None = None
        self.collected_by_code: Dict[str, object] = {}
        self.all_main_rows: list[MainRowData] = []

        self.default_universe = self.collector.build_default_universe()
        self.default_meta_map = {m.code: m for m in self.default_universe}

        central = QWidget(self)
        root = QVBoxLayout(central)
        self.tabs = QTabWidget(self)
        root.addWidget(self.tabs)
        self.setCentralWidget(central)

        self.main_page = MainPage()
        self.rs_page = RSPage()
        self.chart_page = ChartPage()
        self.recommend_page = RecommendPage()

        self.tabs.addTab(self.main_page, "Main")
        self.tabs.addTab(self.recommend_page, "추천")
        self.tabs.addTab(self.rs_page, "RS")
        self.tabs.addTab(self.chart_page, "Chart")

        self.main_page.set_codes([m.code for m in self.default_universe])

        self._bind_events()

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
        code = (
            code
            or self.chart_page.code_edit.text().strip()
            or self.main_page.get_single_code()
        )

        if not code:
            self.chart_page.clear_chart("종목코드를 입력하세요.")
            self.main_page.append_log("분석할 종목코드를 입력하세요.")
            self.tabs.setCurrentWidget(self.chart_page)
            return

        try:
            # 1) 이미 수집된 데이터가 있으면 그걸 우선 사용
            collected = self.collected_by_code.get(code)
            if collected is not None:
                result = self.stock_service.analyze_cached(collected)
                payload = self.chart_service.from_analysis(result)
                self.chart_page.set_payload(payload)
                self.chart_page.set_code(code)
                self.tabs.setCurrentWidget(self.chart_page)
                self.main_page.append_log(
                    f"차트 표시 완료(수집 캐시 분석 사용): {code} / "
                    f"foreign_avg=5:{result.foreign_avg_5} 20:{result.foreign_avg_20} 40:{result.foreign_avg_40}"
                )
                return

            # 2) 없으면 개별 분석 수행
            result = self.stock_service.analyze_code(code)
            payload = self.chart_service.from_analysis(result)
            self.chart_page.set_payload(payload)
            self.chart_page.set_code(result.code)
            self.tabs.setCurrentWidget(self.chart_page)
            self.main_page.append_log(
                f"차트 분석 완료: {result.code} {result.name} / "
                f"MA={result.ma_status} / "
                f"pattern={result.pattern_name}"
            )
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

    def _on_scan_item_done(self, item) -> None:
        self.collected_by_code[item.code] = item.collected
        self.scan_items_by_code[item.code] = item

    def _apply_main_rows(self) -> None:
        self.scan_results, bullish_rows, bearish_rows = self.scan_service.build_main_rows(
            self.scan_items_by_code,
            self.rs_results,
        )
        # 전체 행 (필터용)
        self.all_main_rows = self.scan_service.build_all_main_rows(
            self.scan_items_by_code,
            self.rs_results,
        )
        self.main_page.set_all_rows(self.all_main_rows)
        self._refresh_recommendations()

    def _refresh_recommendations(self) -> None:
        if not self.all_main_rows:
            self.recommend_page.clear_results()
            return
        weights = self.recommend_page.get_weights()
        signal_filter = self.recommend_page.get_signal_filter()
        watchlist_codes = self.recommend_service.get_watchlist_code_set()
        recs = self.recommend_service.build_recommendations(
            self.all_main_rows, weights=weights, signal_filter=signal_filter, watchlist_codes=watchlist_codes,
        )
        self.recommend_page.set_results(recs)
        self.recommend_page.set_watchlist_items(self.recommend_service.list_watchlist_items())
        # JSON snapshot 저장
        self._save_snapshot(recs, weights)


    def _add_to_watchlist(self, code: str, name: str) -> None:
        try:
            ok = self.recommend_service.add_watchlist_item(code, name)
            self.recommend_page.set_watchlist_items(self.recommend_service.list_watchlist_items())
            self._refresh_recommendations()
            self.main_page.append_log(("관심종목 추가" if ok else "이미 관심종목에 있음") + f": {code} {name}")
        except Exception as exc:
            self.main_page.append_log(f"관심종목 추가 실패: {code} / {exc}")

    def _remove_from_watchlist(self, code: str) -> None:
        try:
            ok = self.recommend_service.remove_watchlist_item(code)
            self.recommend_page.set_watchlist_items(self.recommend_service.list_watchlist_items())
            self._refresh_recommendations()
            self.main_page.append_log(("관심종목 삭제" if ok else "관심종목에 없음") + f": {code}")
        except Exception as exc:
            self.main_page.append_log(f"관심종목 삭제 실패: {code} / {exc}")

    def _save_snapshot(
        self,
        recs: list,
        weights=None,
    ) -> None:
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