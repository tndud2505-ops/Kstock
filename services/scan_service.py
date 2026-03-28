from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

try:
    from PyQt5.QtCore import QTimer
    _HAS_QT = True
except Exception:
    _HAS_QT = False

from common.debug_utils import append_jsonl_debug
from data.collector import MarketDataCollector
from services.models import MainRowData, RSComputedData, RSItem, ScanItemResult, SymbolMeta
from services.stock_service import analyze_collected, evaluate_scan_pass


class ScanService:
    def __init__(self, client: Any, collector: MarketDataCollector | None = None, interval_ms: int = 200):
        self.client = client
        self.collector = collector or MarketDataCollector(client)
        self.on_log: Optional[Callable[[str], None]] = None
        self.on_progress: Optional[Callable[[int, int, int], None]] = None
        self.on_item_done: Optional[Callable[[ScanItemResult], None]] = None
        self.on_finished: Optional[Callable[[str], None]] = None
        self.daily_cache_all: Dict[str, Any] = {}
        self.daily_cache_pass: Dict[str, Any] = {}
        self.collected_cache_all: Dict[str, Any] = {}
        self.collected_cache_pass: Dict[str, Any] = {}
        self._metas: List[SymbolMeta] = []
        self._idx = 0
        self._pass_count = 0
        self._running = False
        self._interval_ms = max(50, int(interval_ms))
        self._timer = None
        if _HAS_QT:
            self._timer = QTimer()
            self._timer.setInterval(self._interval_ms)
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self._step)

    def start(self, metas_or_codes: List[SymbolMeta | str]) -> None:
        self._metas = [m if isinstance(m, SymbolMeta) else SymbolMeta(code=str(m), name="") for m in metas_or_codes]
        self._idx = 0
        self._pass_count = 0
        self._running = True
        self.daily_cache_all.clear()
        self.daily_cache_pass.clear()
        self.collected_cache_all.clear()
        self.collected_cache_pass.clear()
        self._log(f"=== 스캔 시작 === (count={len(self._metas)})")
        if self._timer is not None:
            self._timer.start()
        else:
            while self._running and self._idx < len(self._metas):
                self._step()

    def stop(self) -> None:
        self._running = False
        if self._timer is not None:
            self._timer.stop()
        self._log("=== 스캔 중지 요청 ===")

    def _log(self, msg: str) -> None:
        if self.on_log:
            try:
                self.on_log(msg)
            except Exception:
                pass

    def _emit_progress(self) -> None:
        if self.on_progress:
            try:
                self.on_progress(self._idx, len(self._metas), self._pass_count)
            except Exception:
                pass

    def _display_group(self, meta: SymbolMeta) -> str:
        return meta.group_key or meta.industry or "UNSET"

    def _warnings_text(self, warnings: List[str]) -> str:
        return ", ".join(warnings[:3]) if warnings else ""

    def _safe_float(self, value: Any) -> float | None:
        try:
            if value is None:
                return None
            number = float(value)
            return None if number != number else number
        except Exception:
            return None

    def _is_gt(self, value: Any, threshold: float) -> bool:
        number = self._safe_float(value)
        return number is not None and number > threshold

    def _is_ge(self, value: Any, threshold: float) -> bool:
        number = self._safe_float(value)
        return number is not None and number >= threshold

    def _is_lt(self, value: Any, threshold: float) -> bool:
        number = self._safe_float(value)
        return number is not None and number < threshold

    def _in_range(self, value: Any, low: float, high: float) -> bool:
        number = self._safe_float(value)
        return number is not None and low <= number <= high

    def _grade_scan_item(self, item: ScanItemResult, rs_item: RSItem | None = None) -> str | None:
        feature = dict(item.feature_dict or {})
        pattern_name = item.pattern_name
        ma_status = item.ma_status
        pattern_score = float(item.pattern_score or 0.0)
        slope20 = feature.get("slope_ma20_pct")
        slope60 = feature.get("slope_ma60_pct")
        gap20 = feature.get("gap_ma20_pct")
        gap60 = feature.get("gap_ma60_pct")
        atr = feature.get("atr_pct")
        pullback20 = feature.get("pullback_from_20d_high_pct")
        rebound20 = feature.get("rebound_from_20d_low_pct")
        vol_ratio = feature.get("vol_ratio_5_20")

        rs_score = self._safe_float(getattr(rs_item, "total_score", None))
        similarity = self._safe_float(getattr(rs_item, "similarity", None))
        rs_gap = self._safe_float(getattr(rs_item, "rs_gap", None))

        if ma_status != "MIXED":
            return None
        if pattern_name in {"EXTENDED", "WEAK_MIXED", "NONE"} or pattern_score < 40:
            return None
        if not self._is_ge(slope20, 0.0001):
            return None
        if not self._in_range(gap20, -3.0, 8.0):
            return None
        if not self._is_lt(atr, 2.5):
            return None
        if rs_score is None or similarity is None or rs_gap is None or rs_gap <= 0:
            return None

        if (
            pattern_score >= 55.0
            and pattern_name in {"EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY"}
            and self._is_gt(slope60, 0.0)
            and self._in_range(gap20, 0.0, 6.0)
            and self._in_range(gap60, -3.0, 8.0)
            and self._in_range(pullback20, 0.0, 12.0)
            and self._is_ge(rebound20, 4.0)
            and self._is_ge(vol_ratio, 0.8)
            and rs_score >= 40.0
            and similarity >= 0.5
        ):
            return "1등급"

        if (
            pattern_name in {"EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL"}
            and self._in_range(gap60, -5.0, 10.0)
            and (pullback20 is None or self._in_range(pullback20, 0.0, 15.0))
            and (rebound20 is None or self._is_ge(rebound20, 3.0))
            and (vol_ratio is None or self._is_ge(vol_ratio, 0.7))
            and rs_score >= 30.0
            and similarity >= 0.3
        ):
            return "2등급"

        return None

    def build_main_rows(
        self,
        scan_items_by_code: Dict[str, ScanItemResult],
        rs_data: RSComputedData | None = None,
    ) -> tuple[Dict[str, MainRowData], list[MainRowData], list[MainRowData]]:
        scan_results: Dict[str, MainRowData] = {}
        grade1_rows: list[MainRowData] = []
        grade2_rows: list[MainRowData] = []
        by_code = (rs_data.by_code if rs_data is not None else {}) or {}

        for code, item in scan_items_by_code.items():
            rs_item = by_code.get(code)
            grade = self._grade_scan_item(item, rs_item)
            if grade is None:
                continue

            feature = dict(item.feature_dict or {})
            row = MainRowData(
                code=item.code,
                name=item.name,
                group_key=item.display_group,
                grade=grade,
                ma_status=item.ma_status,
                pattern_name=item.pattern_name,
                pattern_score=item.pattern_score,
                warnings=item.warnings_text,
                rs_score=self._safe_float(getattr(rs_item, "total_score", None)),
                similarity=self._safe_float(getattr(rs_item, "similarity", None)),
                rs_gap=self._safe_float(getattr(rs_item, "rs_gap", None)),
                is_laggard_candidate=bool(getattr(rs_item, "is_laggard_candidate", False)),
                gap20=self._safe_float(feature.get("gap_ma20_pct")),
                atr=self._safe_float(feature.get("atr_pct")),
                gap60=self._safe_float(feature.get("gap_ma60_pct")),
                pullback20=self._safe_float(feature.get("pullback_from_20d_high_pct")),
                rebound20=self._safe_float(feature.get("rebound_from_20d_low_pct")),
                vol_ratio=self._safe_float(feature.get("vol_ratio_5_20")),
            )
            scan_results[code] = row
            if grade == "1등급":
                grade1_rows.append(row)
            else:
                grade2_rows.append(row)

        grade1_rows.sort(key=lambda row: ((row.rs_score or 0.0), row.pattern_score), reverse=True)
        grade2_rows.sort(key=lambda row: ((row.rs_score or 0.0), row.pattern_score), reverse=True)
        return scan_results, grade1_rows, grade2_rows

    def build_all_main_rows(
        self,
        scan_items_by_code: Dict[str, ScanItemResult],
        rs_data: RSComputedData | None = None,
    ) -> list[MainRowData]:
        """모든 scan-pass 항목을 MainRowData 로 변환. 등급 판정 포함 (미통과 = '미분류')."""
        by_code = (rs_data.by_code if rs_data is not None else {}) or {}
        rows: list[MainRowData] = []
        for code, item in scan_items_by_code.items():
            if not item.ok:
                continue
            rs_item = by_code.get(code)
            grade = self._grade_scan_item(item, rs_item) or "미분류"
            feature = dict(item.feature_dict or {})
            row = MainRowData(
                code=item.code,
                name=item.name,
                group_key=item.display_group,
                grade=grade,
                ma_status=item.ma_status,
                pattern_name=item.pattern_name,
                pattern_score=item.pattern_score,
                warnings=item.warnings_text,
                rs_score=self._safe_float(getattr(rs_item, "total_score", None)),
                similarity=self._safe_float(getattr(rs_item, "similarity", None)),
                rs_gap=self._safe_float(getattr(rs_item, "rs_gap", None)),
                is_laggard_candidate=bool(getattr(rs_item, "is_laggard_candidate", False)),
                gap20=self._safe_float(feature.get("gap_ma20_pct")),
                atr=self._safe_float(feature.get("atr_pct")),
                gap60=self._safe_float(feature.get("gap_ma60_pct")),
                pullback20=self._safe_float(feature.get("pullback_from_20d_high_pct")),
                rebound20=self._safe_float(feature.get("rebound_from_20d_low_pct")),
                vol_ratio=self._safe_float(feature.get("vol_ratio_5_20")),
            )
            rows.append(row)
        rows.sort(key=lambda r: (r.pattern_score, r.rs_score or 0.0), reverse=True)
        return rows

    def _step(self) -> None:
        if not self._running:
            return
        if self._idx >= len(self._metas):
            self._finish()
            return

        meta = self._metas[self._idx]
        self._idx += 1
        collected = self.collector.collect_daily(meta.code, end_yyyymmdd=datetime.now().strftime("%Y%m%d"), meta=meta)
        self.collected_cache_all[collected.code] = collected
        if collected.ok:
            self.daily_cache_all[collected.code] = collected.daily_df

        analysis = analyze_collected(collected)
        decision = evaluate_scan_pass(analysis)
        result = ScanItemResult(
            code=analysis.code,
            name=analysis.name,
            meta=analysis.meta,
            collected=collected,
            ok=decision.ok,
            ma_status=analysis.ma_status,
            pattern_name=analysis.pattern_name,
            display_group=self._display_group(analysis.meta),
            warnings_text=self._warnings_text(analysis.warnings),
            error=decision.reason,
            warnings=list(analysis.warnings),
            debug_info=dict(analysis.debug_info),
            feature_dict=dict(analysis.feature_dict),
            pattern_score=analysis.pattern_score,
        )

        if result.ok:
            self._pass_count += 1
            self.daily_cache_pass[result.code] = collected.daily_df
            self.collected_cache_pass[result.code] = collected
        elif collected.error:
            append_jsonl_debug("scan_service", "invalid_collect", {"code": collected.code, "name": collected.name, "error": collected.error, "warnings": collected.warnings[:10]})

        self._emit_progress()
        if self.on_item_done:
            try:
                self.on_item_done(result)
            except Exception as exc:
                self._log(f"item callback error: {exc}")

        if self._idx < len(self._metas):
            if self._timer is not None:
                self._timer.start()
        else:
            self._finish()

    def _finish(self) -> None:
        self._running = False
        msg = f"=== 스캔 완료 === (pass={self._pass_count}/{len(self._metas)})"
        self._log(msg)
        if self.on_finished:
            try:
                self.on_finished(msg)
            except Exception:
                pass
