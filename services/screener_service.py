"""services.screener_service — Unified orchestration service for Kiwoom Screener.

Responsibilities:
  - Collector invocation
  - Logic invocation (delegates all computation to logic.core_logic)
  - Dataclass assembly (AnalysisResult, ScanItemResult, MainRowData, etc.)
  - UI-friendly & mobile-friendly method surface
  - Scan loop orchestration (QTimer-based)
  - Chart payload generation
  - Watchlist orchestration (delegates to storage.watchlist_store)

Persistence is delegated to ``storage.snapshot_store`` / ``storage.watchlist_store``.

This module does NOT contain computation logic.  All math/rules live in
``logic.core_logic``.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

try:
    from PyQt5.QtCore import QTimer
    _HAS_QT = True
except Exception:
    _HAS_QT = False

from common.debug_utils import append_jsonl_debug
from data.collector import MarketDataCollector
from logic.core_logic import (
    # MA / features
    compute_ma_status,
    compute_feature_bundle,
    compute_foreign_avg_prices,
    # Pattern / analysis
    analyze_collected,
    decide_scan_pass,
    # Signal scoring (NEW)
    compute_bullish_score,
    compute_bearish_score,
    compute_breakdown_score,
    compute_box_levels,
    decide_signal_state,
    build_signal_reasons,
    # Recommendation
    compute_quality_score,
    compute_total_score,
    build_reason,
    apply_main_filter,
    # RS
    LaggardConfig,
    compute_rs_groups,
    # Presets
    WEIGHT_PRESETS,
    FILTER_PRESETS,
    # helpers
    _pct_gap,
)
from services.models import (
    AnalysisResult,
    ChartPayload,
    CollectedSymbolData,
    FilterCriteria,
    MainRowData,
    RecommendationRowData,
    RecommendationSnapshot,
    RecommendationWeights,
    RSComputedData,
    RSGroupResult,
    RSItem,
    ScanDecision,
    ScanItemResult,
    SymbolMeta,
)
from storage.snapshot_store import (
    save_snapshot_json,
    load_snapshot_json,
    snapshot_to_dict,
    dict_to_snapshot,
    DEFAULT_SNAPSHOT_PATH,
)
from storage.watchlist_store import WatchlistStore


# ═══════════════════════════════════════════════════════════════════════════
# Constants
# ═══════════════════════════════════════════════════════════════════════════

_KST = timezone(timedelta(hours=9))
_SCHEMA_VERSION = 1


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        number = float(value)
        return None if number != number else number
    except Exception:
        return None


# ═══════════════════════════════════════════════════════════════════════════
# StockService  — single-symbol analysis orchestration
# ═══════════════════════════════════════════════════════════════════════════

def _resolve_reference_price(
    daily_df: pd.DataFrame, current_price: Optional[int],
) -> Optional[float]:
    if current_price is not None:
        try:
            return float(current_price)
        except Exception:
            pass
    if daily_df is None or len(daily_df) == 0 or "close" not in daily_df.columns:
        return None
    try:
        close_ser = pd.to_numeric(daily_df["close"], errors="coerce").dropna()
        return float(close_ser.iloc[-1]) if not close_ser.empty else None
    except Exception:
        return None


class StockService:
    def __init__(self, client: Any, collector: MarketDataCollector | None = None):
        self.client = client
        self.collector = collector or MarketDataCollector(client)

    def _attach_foreign_metrics(
        self, ar: AnalysisResult, collected: CollectedSymbolData,
        *, current_price: Optional[int], today: str,
    ) -> AnalysisResult:
        fa5 = fa20 = fa40 = fg5 = fg20 = fg40 = None
        fsrc = None
        try:
            if collected.ok and hasattr(self.client, "get_foreign_avg_prices"):
                avg_map = self.client.get_foreign_avg_prices(
                    collected.code, end_yyyymmdd=today, windows=(5, 20, 40))
                ref_price = _resolve_reference_price(collected.daily_df, current_price)
                fa5, fa20, fa40 = avg_map.get("5"), avg_map.get("20"), avg_map.get("40")
                fg5 = _pct_gap(ref_price, fa5)
                fg20 = _pct_gap(ref_price, fa20)
                fg40 = _pct_gap(ref_price, fa40)
                if hasattr(self.client, "get_foreign_avg_price_source"):
                    fsrc = self.client.get_foreign_avg_price_source(
                        collected.code, end_yyyymmdd=today, count=200)
            elif collected.ok and hasattr(self.client, "get_foreign_avg_price_source"):
                fsrc = self.client.get_foreign_avg_price_source(
                    collected.code, end_yyyymmdd=today, count=200)
                fa5, fa20, fa40, fg5, fg20, fg40 = compute_foreign_avg_prices(
                    fsrc, collected.daily_df)

            if collected.ok:
                ar.feature_dict["foreign_avg"] = {"5": fa5, "20": fa20, "40": fa40}
                ar.feature_dict["foreign_gap_pct"] = {"5": fg5, "20": fg20, "40": fg40}
        except Exception as exc:
            ar.warnings.append(f"foreign_analysis_failed:{exc}")
            ar.feature_dict.setdefault("foreign_avg", {"5": None, "20": None, "40": None})
            ar.feature_dict.setdefault("foreign_gap_pct", {"5": None, "20": None, "40": None})
        ar.foreign_avg_5, ar.foreign_avg_20, ar.foreign_avg_40 = fa5, fa20, fa40
        ar.foreign_gap_5, ar.foreign_gap_20, ar.foreign_gap_40 = fg5, fg20, fg40
        ar.foreign_source_df = fsrc
        return ar

    def analyze_cached(
        self, collected: CollectedSymbolData, *, intraday: bool = False,
    ) -> AnalysisResult:
        today = datetime.now().strftime("%Y%m%d")
        current_price: Optional[int] = None
        if intraday and hasattr(self.client, "get_current_price"):
            try:
                current_price = self.client.get_current_price(collected.code)
            except Exception:
                current_price = None
        ar = analyze_collected(collected, current_price=current_price)
        return self._attach_foreign_metrics(ar, collected, current_price=current_price, today=today)

    def analyze_code(self, code: str, *, intraday: bool = False) -> AnalysisResult:
        today = datetime.now().strftime("%Y%m%d")
        collected = self.collector.collect_daily(code, end_yyyymmdd=today)
        current_price: Optional[int] = None
        if intraday and hasattr(self.client, "get_current_price"):
            try:
                current_price = self.client.get_current_price(code)
            except Exception:
                current_price = None
        ar = analyze_collected(collected, current_price=current_price)
        return self._attach_foreign_metrics(ar, collected, current_price=current_price, today=today)


# ═══════════════════════════════════════════════════════════════════════════
# ScanService  — multi-symbol scan loop orchestration
# ═══════════════════════════════════════════════════════════════════════════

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

    def build_main_rows(
        self,
        scan_items_by_code: Dict[str, ScanItemResult],
        rs_data: RSComputedData | None = None,
    ) -> tuple[Dict[str, MainRowData], list[MainRowData], list[MainRowData]]:
        """시그널 기반 메인 행 생성.

        Returns (all_map, bullish_rows, bearish_rows).
        """
        scan_results: Dict[str, MainRowData] = {}
        bullish_rows: list[MainRowData] = []
        bearish_rows: list[MainRowData] = []
        by_code = (rs_data.by_code if rs_data is not None else {}) or {}

        for code, item in scan_items_by_code.items():
            if not item.ok:
                continue
            rs_item = by_code.get(code)
            feature = dict(item.feature_dict or {})
            daily_df = getattr(item.collected, "daily_df", None) if hasattr(item, "collected") else None

            bull = compute_bullish_score(feature, item.ma_status, item.pattern_score)
            bear = compute_bearish_score(feature, item.ma_status)
            bd = compute_breakdown_score(feature, daily_df)
            state = decide_signal_state(bull, bear, bd)
            reasons = build_signal_reasons(
                signal_state=state, pattern_name=item.pattern_name,
                bullish_score=bull, bearish_score=bear, breakdown_score=bd,
                feature=feature,
                rs_score=_safe_float(getattr(rs_item, "total_score", None)),
            )
            box_upper, box_lower = compute_box_levels(daily_df) if daily_df is not None else (None, None)

            row = MainRowData(
                code=item.code, name=item.name,
                group_key=item.display_group, signal_state=state,
                ma_status=item.ma_status, pattern_name=item.pattern_name,
                pattern_score=item.pattern_score,
                bullish_score=bull, bearish_score=bear,
                breakdown_score=bd, signal_reasons=reasons,
                warnings=item.warnings_text,
                rs_score=_safe_float(getattr(rs_item, "total_score", None)),
                similarity=_safe_float(getattr(rs_item, "similarity", None)),
                rs_gap=_safe_float(getattr(rs_item, "rs_gap", None)),
                is_laggard_candidate=bool(getattr(rs_item, "is_laggard_candidate", False)),
                gap20=_safe_float(feature.get("gap_ma20_pct")),
                atr=_safe_float(feature.get("atr_pct")),
                gap60=_safe_float(feature.get("gap_ma60_pct")),
                pullback20=_safe_float(feature.get("pullback_from_20d_high_pct")),
                rebound20=_safe_float(feature.get("rebound_from_20d_low_pct")),
                vol_ratio=_safe_float(feature.get("vol_ratio_5_20")),
                box_upper=box_upper, box_lower=box_lower,
            )
            scan_results[code] = row
            if state == "BULLISH_CANDIDATE":
                bullish_rows.append(row)
            elif state in ("BEARISH_WATCH", "BREAKDOWN"):
                bearish_rows.append(row)

        bullish_rows.sort(key=lambda r: r.bullish_score, reverse=True)
        bearish_rows.sort(key=lambda r: r.bearish_score, reverse=True)
        return scan_results, bullish_rows, bearish_rows

    def build_all_main_rows(
        self,
        scan_items_by_code: Dict[str, ScanItemResult],
        rs_data: RSComputedData | None = None,
    ) -> list[MainRowData]:
        """모든 scan-pass 항목을 MainRowData로 변환 (시그널 상태 포함)."""
        by_code = (rs_data.by_code if rs_data is not None else {}) or {}
        rows: list[MainRowData] = []
        for code, item in scan_items_by_code.items():
            if not item.ok:
                continue
            rs_item = by_code.get(code)
            feature = dict(item.feature_dict or {})
            daily_df = getattr(item.collected, "daily_df", None) if hasattr(item, "collected") else None

            bull = compute_bullish_score(feature, item.ma_status, item.pattern_score)
            bear = compute_bearish_score(feature, item.ma_status)
            bd = compute_breakdown_score(feature, daily_df)
            state = decide_signal_state(bull, bear, bd)
            reasons = build_signal_reasons(
                signal_state=state, pattern_name=item.pattern_name,
                bullish_score=bull, bearish_score=bear, breakdown_score=bd,
                feature=feature,
                rs_score=_safe_float(getattr(rs_item, "total_score", None)),
            )
            box_upper, box_lower = compute_box_levels(daily_df) if daily_df is not None else (None, None)

            row = MainRowData(
                code=item.code, name=item.name,
                group_key=item.display_group, signal_state=state,
                ma_status=item.ma_status, pattern_name=item.pattern_name,
                pattern_score=item.pattern_score,
                bullish_score=bull, bearish_score=bear,
                breakdown_score=bd, signal_reasons=reasons,
                warnings=item.warnings_text,
                rs_score=_safe_float(getattr(rs_item, "total_score", None)),
                similarity=_safe_float(getattr(rs_item, "similarity", None)),
                rs_gap=_safe_float(getattr(rs_item, "rs_gap", None)),
                is_laggard_candidate=bool(getattr(rs_item, "is_laggard_candidate", False)),
                gap20=_safe_float(feature.get("gap_ma20_pct")),
                atr=_safe_float(feature.get("atr_pct")),
                gap60=_safe_float(feature.get("gap_ma60_pct")),
                pullback20=_safe_float(feature.get("pullback_from_20d_high_pct")),
                rebound20=_safe_float(feature.get("rebound_from_20d_low_pct")),
                vol_ratio=_safe_float(feature.get("vol_ratio_5_20")),
                box_upper=box_upper, box_lower=box_lower,
            )
            rows.append(row)
        rows.sort(key=lambda r: (r.bullish_score, r.pattern_score), reverse=True)
        return rows

    def _step(self) -> None:
        if not self._running:
            return
        if self._idx >= len(self._metas):
            self._finish()
            return

        meta = self._metas[self._idx]
        self._idx += 1
        collected = self.collector.collect_daily(
            meta.code, end_yyyymmdd=datetime.now().strftime("%Y%m%d"), meta=meta)
        self.collected_cache_all[collected.code] = collected
        if collected.ok:
            self.daily_cache_all[collected.code] = collected.daily_df

        analysis = analyze_collected(collected)
        decision = decide_scan_pass(analysis)
        result = ScanItemResult(
            code=analysis.code, name=analysis.name, meta=analysis.meta,
            collected=collected, ok=decision.ok, ma_status=analysis.ma_status,
            pattern_name=analysis.pattern_name,
            display_group=self._display_group(analysis.meta),
            warnings_text=self._warnings_text(analysis.warnings),
            error=decision.reason, warnings=list(analysis.warnings),
            debug_info=dict(analysis.debug_info),
            feature_dict=dict(analysis.feature_dict),
            pattern_score=analysis.pattern_score,
        )

        if result.ok:
            self._pass_count += 1
            self.daily_cache_pass[result.code] = collected.daily_df
            self.collected_cache_pass[result.code] = collected
        elif collected.error:
            append_jsonl_debug("scan_service", "invalid_collect", {
                "code": collected.code, "name": collected.name,
                "error": collected.error, "warnings": collected.warnings[:10],
            })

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


# ═══════════════════════════════════════════════════════════════════════════
# RSService  — RS computation orchestration
# ═══════════════════════════════════════════════════════════════════════════

class RSService:
    def __init__(self, cfg: LaggardConfig | None = None):
        self.cfg = cfg or LaggardConfig()

    def _is_usable_price_df(self, df: object) -> bool:
        if not isinstance(df, pd.DataFrame) or df.empty:
            return False
        if "date" not in df.columns or "close" not in df.columns:
            return False
        min_rows = max(self.cfg.ma_window, self.cfg.rs_window, self.cfg.corr_lookback) + 5
        return len(df) >= min_rows

    def _build_inputs(
        self, collected_by_code: Dict[str, CollectedSymbolData],
    ) -> tuple[Dict[str, pd.DataFrame], Dict[str, SymbolMeta], Dict[str, str]]:
        price_map: Dict[str, pd.DataFrame] = {}
        meta_map: Dict[str, SymbolMeta] = {}
        skipped: Dict[str, str] = {}
        for code, collected in collected_by_code.items():
            df = getattr(collected, "daily_df", None)
            if not getattr(collected, "ok", False):
                skipped[code] = getattr(collected, "error", None) or "invalid_collected"
                continue
            if not self._is_usable_price_df(df):
                skipped[code] = "invalid_price_df"
                continue
            price_map[code] = df
            meta_map[code] = getattr(collected, "meta", None) or SymbolMeta(
                code=code, name=getattr(collected, "name", code))
        return price_map, meta_map, skipped

    def _index_results(self, groups: list[RSGroupResult]) -> dict[str, RSItem]:
        indexed: dict[str, RSItem] = {}
        for group in groups:
            for item in group.items:
                indexed[item.code] = item
        return indexed

    def compute_from_collected(
        self, collected_by_code: Dict[str, CollectedSymbolData],
    ) -> RSComputedData:
        price_map, meta_map, skipped = self._build_inputs(collected_by_code)
        if not price_map:
            raise RuntimeError("RS 계산용 데이터가 없습니다. 먼저 스캔을 수행하세요.")

        sample_codes = list(price_map.keys())[:10]
        append_jsonl_debug("rs_service", "compute_input_summary", {
            "price_map_count": len(price_map),
            "meta_map_count": len(meta_map),
            "sample": [
                {"code": code, "name": meta_map[code].name,
                 "group_key": meta_map[code].group_key,
                 "industry": meta_map[code].industry,
                 "sub_industry": meta_map[code].sub_industry}
                for code in sample_codes
            ],
            "skipped": skipped,
        })

        groups = compute_rs_groups(price_map=price_map, meta_map=meta_map, config=self.cfg)
        return RSComputedData(groups=groups, by_code=self._index_results(groups))


# ═══════════════════════════════════════════════════════════════════════════
# ChartService  — chart payload generation
# ═══════════════════════════════════════════════════════════════════════════

class ChartService:
    def _to_chart_df(self, df: Any) -> pd.DataFrame | None:
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return None
        required = ["date", "open", "high", "low", "close"]
        if not all(c in df.columns for c in required):
            return None
        out = df.copy()
        out["date"] = pd.to_datetime(out["date"], errors="coerce")
        out = out.dropna(subset=["date", "open", "high", "low", "close"])
        out = out.reset_index(drop=True)
        return out if not out.empty else None

    def from_analysis(self, result) -> ChartPayload:
        df = self._to_chart_df(getattr(result, "daily_df", None))
        meta = getattr(result, "meta", None)
        code = getattr(result, "code", "")
        name = getattr(result, "name", "")
        feature_dict = dict(getattr(result, "feature_dict", {}) or {})
        warnings = list(getattr(result, "warnings", []) or [])
        if df is None:
            return ChartPayload(
                code=code, name=name, title=f"{code} {name}".strip(),
                meta=meta, daily_df=None, feature_dict=feature_dict,
                warnings=warnings,
                message="분석 결과는 있으나 차트용 데이터가 없습니다.",
                valid=False, row_count=0, last_date=None, last_close=None)
        last_date = str(df["date"].iloc[-1].date()) if len(df) else None
        last_close = float(df["close"].iloc[-1]) if len(df) else None
        return ChartPayload(
            code=code, name=name, title=f"{code} {name}".strip(),
            meta=meta, daily_df=df, feature_dict=feature_dict,
            warnings=warnings, message="차트 렌더 완료",
            valid=True, row_count=len(df), last_date=last_date, last_close=last_close)


# ═══════════════════════════════════════════════════════════════════════════
# RecommendationService  — recommendation list & snapshot orchestration
# ═══════════════════════════════════════════════════════════════════════════

class RecommendationService:
    def build_recommendations(
        self,
        all_rows: List[MainRowData],
        weights: RecommendationWeights | None = None,
        signal_filter: str = "all",
    ) -> List[RecommendationRowData]:
        if weights is None:
            weights = WEIGHT_PRESETS["균형형"]

        results: list[RecommendationRowData] = []
        for r in all_rows:
            quality = compute_quality_score(
                atr=r.atr, gap20=r.gap20, gap60=r.gap60,
                vol_ratio=r.vol_ratio, similarity=r.similarity)
            total = compute_total_score(
                rs_score=r.rs_score, pattern_score=r.pattern_score,
                quality_score=quality, weights=weights)
            row = RecommendationRowData(
                rank=0, total_score=total, signal_state=r.signal_state,
                code=r.code, name=r.name, group_key=r.group_key,
                pattern_name=r.pattern_name, pattern_score=r.pattern_score,
                rs_score=float(r.rs_score or 0), quality_score=quality,
                reason="",
                bullish_score=r.bullish_score, bearish_score=r.bearish_score,
                breakdown_score=r.breakdown_score,
                similarity=r.similarity,
                gap20=r.gap20, gap60=r.gap60, atr=r.atr,
                pullback20=r.pullback20, rebound20=r.rebound20,
                vol_ratio=r.vol_ratio)
            row.reason = build_reason(row)
            results.append(row)

        if signal_filter == "bullish":
            results = [r for r in results if r.signal_state == "BULLISH_CANDIDATE"]
        elif signal_filter == "bearish":
            results = [r for r in results if r.signal_state in ("BEARISH_WATCH", "BREAKDOWN")]
        elif signal_filter == "breakdown":
            results = [r for r in results if r.signal_state == "BREAKDOWN"]

        results.sort(key=lambda r: r.total_score, reverse=True)
        for i, r in enumerate(results, 1):
            r.rank = i
        return results

    def build_snapshot(
        self,
        rows: List[RecommendationRowData],
        weights: RecommendationWeights | None = None,
        scanned_at: str | None = None,
    ) -> RecommendationSnapshot:
        if weights is None:
            weights = WEIGHT_PRESETS["균형형"]
        if scanned_at is None:
            scanned_at = _now_iso()
        return RecommendationSnapshot(
            scanned_at=scanned_at, weights=weights,
            items=list(rows), schema_version=_SCHEMA_VERSION)

    def save_snapshot_json(
        self, snapshot: RecommendationSnapshot,
        path: str | Path = DEFAULT_SNAPSHOT_PATH,
    ) -> Path:
        return save_snapshot_json(snapshot, path)

    @staticmethod
    def load_snapshot_json(
        path: str | Path = DEFAULT_SNAPSHOT_PATH,
    ) -> RecommendationSnapshot | None:
        return load_snapshot_json(path)


# ═══════════════════════════════════════════════════════════════════════════
# Mobile / API query functions  (snapshot-backed)
# ═══════════════════════════════════════════════════════════════════════════

def get_top_recommendations(
    n: int = 10, *, signal_filter: str = "all",
    preset: str | None = None,
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> list[RecommendationRowData]:
    snap = load_snapshot_json(path)
    if snap is None:
        return []
    items = list(snap.items)
    if preset and preset in WEIGHT_PRESETS:
        weights = WEIGHT_PRESETS[preset]
        for row in items:
            row.total_score = compute_total_score(
                rs_score=row.rs_score, pattern_score=row.pattern_score,
                quality_score=row.quality_score, weights=weights)
    if signal_filter == "bullish":
        items = [r for r in items if r.signal_state == "BULLISH_CANDIDATE"]
    elif signal_filter == "bearish":
        items = [r for r in items if r.signal_state in ("BEARISH_WATCH", "BREAKDOWN")]
    elif signal_filter == "breakdown":
        items = [r for r in items if r.signal_state == "BREAKDOWN"]
    items.sort(key=lambda r: r.total_score, reverse=True)
    for i, r in enumerate(items, 1):
        r.rank = i
    return items[:n]


def search_recommendations(
    *, keyword: str | None = None, group: str | None = None,
    pattern: str | None = None, min_total_score: float = 0.0,
    signal_filter: str = "all",
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> list[RecommendationRowData]:
    snap = load_snapshot_json(path)
    if snap is None:
        return []
    results: list[RecommendationRowData] = []
    kw = (keyword or "").strip().upper()
    for row in snap.items:
        if kw and kw not in row.code and kw not in row.name.upper():
            continue
        if group and row.group_key != group:
            continue
        if pattern and row.pattern_name != pattern:
            continue
        if row.total_score < min_total_score:
            continue
        if signal_filter == "bullish" and row.signal_state != "BULLISH_CANDIDATE":
            continue
        if signal_filter == "bearish" and row.signal_state not in ("BEARISH_WATCH", "BREAKDOWN"):
            continue
        if signal_filter == "breakdown" and row.signal_state != "BREAKDOWN":
            continue
        results.append(row)
    results.sort(key=lambda r: r.total_score, reverse=True)
    for i, r in enumerate(results, 1):
        r.rank = i
    return results


def get_stock_detail(
    code: str, *, path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> RecommendationRowData | None:
    """단건 종목 상세를 snapshot에서 조회."""
    snap = load_snapshot_json(path)
    if snap is None:
        return None
    for row in snap.items:
        if row.code == code:
            return row
    return None


def get_snapshot_meta(
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> dict[str, Any]:
    """스냅샷 메타 정보 (scanned_at, total_items, signal_counts)."""
    snap = load_snapshot_json(path)
    if snap is None:
        return {"scanned_at": None, "total_items": 0, "signal_counts": {}}
    counts: dict[str, int] = {}
    for row in snap.items:
        counts[row.signal_state] = counts.get(row.signal_state, 0) + 1
    return {
        "scanned_at": snap.scanned_at,
        "total_items": len(snap.items),
        "signal_counts": counts,
    }

