from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import pandas as pd

from domains.scan.analysis_logic_domain import PatternScoringParameters, analyze_collected
from domains.scan.market_data_collector_infra import MarketDataCollector
from shared.analysis.price_features import FOREIGN_AVG_METHOD, _pct_gap, compute_foreign_avg_prices
from shared.models import AnalysisResult, CollectedSymbolData


def _resolve_reference_price(daily_df: pd.DataFrame, current_price: int | None) -> float | None:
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
    def __init__(
        self,
        client: Any,
        collector: MarketDataCollector | None = None,
        *,
        include_foreign_metrics: bool = True,
        pattern_scoring_parameters: (
            PatternScoringParameters | Mapping[str, Any] | None
        ) = None,
    ):
        self.client = client
        self.collector = collector or MarketDataCollector(client)
        self.include_foreign_metrics = bool(include_foreign_metrics)
        self.pattern_scoring_parameters = pattern_scoring_parameters

    def _attach_foreign_metrics(
        self,
        ar: AnalysisResult,
        collected: CollectedSymbolData,
        *,
        current_price: int | None,
        today: str,
    ) -> AnalysisResult:
        fa5 = fa20 = fa40 = fg5 = fg20 = fg40 = None
        foreign_avg_method = None
        fsrc = None
        if collected.ok and not self.include_foreign_metrics:
            ar.feature_dict["foreign_avg"] = {"5": None, "20": None, "40": None}
            ar.feature_dict["foreign_gap_pct"] = {"5": None, "20": None, "40": None}
            ar.foreign_avg_5, ar.foreign_avg_20, ar.foreign_avg_40 = None, None, None
            ar.foreign_gap_5, ar.foreign_gap_20, ar.foreign_gap_40 = None, None, None
            ar.foreign_source_df = None
            ar.foreign_avg_method = None
            ar.feature_dict["foreign_avg_method"] = None
            return ar
        try:
            if collected.ok and hasattr(self.client, "get_foreign_avg_prices"):
                avg_map = self.client.get_foreign_avg_prices(collected.code, end_yyyymmdd=today, windows=(5, 20, 40))
                ref_price = _resolve_reference_price(collected.daily_df, current_price)
                fa5, fa20, fa40 = avg_map.get("5"), avg_map.get("20"), avg_map.get("40")
                fg5 = _pct_gap(ref_price, fa5)
                fg20 = _pct_gap(ref_price, fa20)
                fg40 = _pct_gap(ref_price, fa40)
                if hasattr(self.client, "get_foreign_avg_price_source"):
                    fsrc = self.client.get_foreign_avg_price_source(collected.code, end_yyyymmdd=today, count=40)
            elif collected.ok and hasattr(self.client, "get_foreign_avg_price_source"):
                fsrc = self.client.get_foreign_avg_price_source(collected.code, end_yyyymmdd=today, count=40)
                fa5, fa20, fa40, fg5, fg20, fg40 = compute_foreign_avg_prices(fsrc, collected.daily_df)

            source_frame = (
                fsrc
                if isinstance(fsrc, pd.DataFrame)
                else pd.DataFrame(fsrc) if isinstance(fsrc, list) else pd.DataFrame()
            )
            if not source_frame.empty:
                has_gross_buy_fields = {"foreign_buy_qty", "foreign_buy_amt"}.issubset(source_frame.columns)
                source_methods = set(source_frame.get("source_method", pd.Series(dtype=str)).dropna().astype(str))
                if has_gross_buy_fields and source_methods == {FOREIGN_AVG_METHOD}:
                    foreign_avg_method = FOREIGN_AVG_METHOD

            if foreign_avg_method != FOREIGN_AVG_METHOD:
                fa5 = fa20 = fa40 = fg5 = fg20 = fg40 = None

            if collected.ok:
                ar.feature_dict["foreign_avg"] = {"5": fa5, "20": fa20, "40": fa40}
                ar.feature_dict["foreign_gap_pct"] = {"5": fg5, "20": fg20, "40": fg40}
                ar.feature_dict["foreign_avg_method"] = foreign_avg_method
        except Exception as exc:
            ar.warnings.append(f"foreign_analysis_failed:{exc}")
            ar.feature_dict.setdefault("foreign_avg", {"5": None, "20": None, "40": None})
            ar.feature_dict.setdefault("foreign_gap_pct", {"5": None, "20": None, "40": None})
            ar.feature_dict.setdefault("foreign_avg_method", None)

        ar.foreign_avg_5, ar.foreign_avg_20, ar.foreign_avg_40 = fa5, fa20, fa40
        ar.foreign_gap_5, ar.foreign_gap_20, ar.foreign_gap_40 = fg5, fg20, fg40
        ar.foreign_source_df = fsrc
        ar.foreign_avg_method = foreign_avg_method
        return ar

    def analyze_cached(self, collected: CollectedSymbolData, *, intraday: bool = False) -> AnalysisResult:
        today = datetime.now().strftime("%Y%m%d")
        current_price: int | None = None
        if intraday and hasattr(self.client, "get_current_price"):
            try:
                current_price = self.client.get_current_price(collected.code)
            except Exception:
                current_price = None
        ar = analyze_collected(
            collected,
            current_price=current_price,
            pattern_scoring_parameters=self.pattern_scoring_parameters,
        )
        return self._attach_foreign_metrics(ar, collected, current_price=current_price, today=today)

    def analyze_code(self, code: str, *, intraday: bool = False) -> AnalysisResult:
        today = datetime.now().strftime("%Y%m%d")
        collected = self.collector.collect_daily(code, end_yyyymmdd=today)
        current_price: int | None = None
        if intraday and hasattr(self.client, "get_current_price"):
            try:
                current_price = self.client.get_current_price(code)
            except Exception:
                current_price = None
        ar = analyze_collected(
            collected,
            current_price=current_price,
            pattern_scoring_parameters=self.pattern_scoring_parameters,
        )
        return self._attach_foreign_metrics(ar, collected, current_price=current_price, today=today)
