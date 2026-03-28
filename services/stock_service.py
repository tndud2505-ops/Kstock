from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from data.collector import MarketDataCollector
from services.models import AnalysisResult, CollectedSymbolData, ScanDecision


def _pct_gap(cur: Optional[float], ref: Optional[float]) -> Optional[float]:
    if cur is None or ref is None:
        return None
    try:
        if float(ref) == 0.0:
            return None
        return (float(cur) / float(ref) - 1.0) * 100.0
    except Exception:
        return None


def get_ma_status(df: pd.DataFrame) -> str:
    if df is None or len(df) < 120 or "close" not in df.columns:
        return "INSUFFICIENT"
    try:
        close = pd.to_numeric(df["close"], errors="coerce")
        ma5 = close.rolling(5).mean().iloc[-1]
        ma20 = close.rolling(20).mean().iloc[-1]
        ma60 = close.rolling(60).mean().iloc[-1]
        ma120 = close.rolling(120).mean().iloc[-1]
        if any(pd.isna(v) for v in (ma5, ma20, ma60, ma120)):
            return "INSUFFICIENT"
        if float(ma5) > float(ma20) > float(ma60) > float(ma120):
            return "BULLISH"
        return "MIXED"
    except Exception:
        return "ERROR"


def is_bullish_alignment(df: pd.DataFrame) -> bool:
    return get_ma_status(df) == "BULLISH"


def _linreg_slope_pct(arr: List[float], window: int) -> float:
    if len(arr) < window:
        return float("nan")
    y = arr[-window:]
    x_mean = (window - 1) / 2.0
    y_mean = sum(y) / window
    num = sum((i - x_mean) * (y[i] - y_mean) for i in range(window))
    denom = sum((i - x_mean) ** 2 for i in range(window))
    if denom == 0 or abs(y_mean) < 1e-9:
        return 0.0
    return (num / denom) / abs(y_mean) * 100.0


def _atr_pct(arr: List[float], window: int = 14) -> float:
    if len(arr) < window + 1:
        return float("nan")
    ranges = [abs(arr[-(window - i)] - arr[-(window - i) - 1]) for i in range(window)]
    mean_close = sum(arr[-window:]) / window
    if mean_close < 1e-9:
        return float("nan")
    return (sum(ranges) / window) / mean_close * 100.0


def _safe_pct(a: Optional[float], b: Optional[float]) -> float:
    if a is None or b is None:
        return float("nan")
    try:
        if abs(float(b)) < 1e-9:
            return float("nan")
        return (float(a) / float(b) - 1.0) * 100.0
    except Exception:
        return float("nan")


def _rolling_max(arr: List[float], window: int) -> Optional[float]:
    if len(arr) < window:
        return None
    return max(arr[-window:])


def _rolling_min(arr: List[float], window: int) -> Optional[float]:
    if len(arr) < window:
        return None
    return min(arr[-window:])


def _avg_volume_ratio(df: pd.DataFrame, short: int = 5, base: int = 20) -> float:
    if df is None or "volume" not in df.columns or len(df) < max(short, base):
        return float("nan")
    try:
        vol = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0)
        short_avg = float(vol.tail(short).mean())
        base_avg = float(vol.tail(base).mean())
        if base_avg <= 0:
            return float("nan")
        return short_avg / base_avg
    except Exception:
        return float("nan")


def _classify_pattern_v2(
    *,
    ma_status: str,
    cur: float,
    ma5: Optional[float],
    ma20: Optional[float],
    ma60: Optional[float],
    slope20: float,
    slope60: float,
    gap_ma20_pct: float,
    gap_ma60_pct: float,
    atr: float,
    pullback_from_20d_high_pct: float,
    rebound_from_20d_low_pct: float,
    vol_ratio_5_20: float,
) -> str:
    vals = [
        cur,
        slope20,
        slope60,
        gap_ma20_pct,
        gap_ma60_pct,
        atr,
        pullback_from_20d_high_pct,
        rebound_from_20d_low_pct,
    ]
    if any(v != v for v in vals):
        return "NONE"

    if gap_ma20_pct > 12.0:
        return "EXTENDED"

    if (
        ma_status == "MIXED"
        and slope20 > 0.03
        and slope60 >= 0.0
        and -2.5 <= gap_ma20_pct <= 4.0
        and gap_ma60_pct >= -3.0
        and rebound_from_20d_low_pct >= 5.0
        and atr < 3.0
    ):
        return "EARLY_TURN"

    if (
        slope20 > 0.02
        and slope60 >= 0.0
        and -2.0 <= gap_ma20_pct <= 3.0
        and 3.0 <= pullback_from_20d_high_pct <= 12.0
        and atr < 1.8
    ):
        return "TIGHT_BASE"

    if (
        slope20 > 0.03
        and slope60 > 0.01
        and -1.5 <= gap_ma20_pct <= 8.0
        and atr < 3.8
    ):
        return "UP_CHANNEL"

    if (
        slope20 >= 0.0
        and slope60 >= 0.0
        and 0.0 <= pullback_from_20d_high_pct <= 4.0
        and gap_ma20_pct >= -1.0
        and (vol_ratio_5_20 == vol_ratio_5_20 and vol_ratio_5_20 >= 0.9)
    ):
        return "BREAKOUT_READY"

    if ma_status == "MIXED":
        return "WEAK_MIXED"

    return "NONE"


def _score_pattern_v2(
    *,
    pattern_name: str,
    ma_status: str,
    slope20: float,
    slope60: float,
    gap_ma20_pct: float,
    gap_ma60_pct: float,
    atr: float,
    pullback_from_20d_high_pct: float,
    rebound_from_20d_low_pct: float,
    vol_ratio_5_20: float,
) -> float:
    score = 0.0
    score += max(0.0, min(slope20, 0.20)) / 0.20 * 22.0
    score += max(0.0, min(slope60, 0.12)) / 0.12 * 13.0

    if gap_ma20_pct == gap_ma20_pct and -2.0 <= gap_ma20_pct <= 6.0:
        ideal_gap = abs(gap_ma20_pct - 1.5)
        score += max(0.0, 1.0 - ideal_gap / 6.0) * 12.0
    if gap_ma60_pct == gap_ma60_pct and gap_ma60_pct >= -3.0:
        score += 8.0

    if pullback_from_20d_high_pct == pullback_from_20d_high_pct and 3.0 <= pullback_from_20d_high_pct <= 15.0:
        score += 10.0
    if rebound_from_20d_low_pct == rebound_from_20d_low_pct and rebound_from_20d_low_pct >= 5.0:
        score += min(rebound_from_20d_low_pct, 15.0) / 15.0 * 10.0

    if atr == atr and 0.0 < atr < 3.0:
        score += max(0.0, 1.0 - atr / 3.0) * 15.0

    if vol_ratio_5_20 == vol_ratio_5_20:
        if 0.9 <= vol_ratio_5_20 <= 1.8:
            score += 10.0
        elif 0.7 <= vol_ratio_5_20 < 0.9:
            score += 6.0
        elif 1.8 < vol_ratio_5_20 <= 2.5:
            score += 6.0

    bonus_map = {
        "EARLY_TURN": 8.0,
        "TIGHT_BASE": 10.0,
        "UP_CHANNEL": 6.0,
        "BREAKOUT_READY": 8.0,
        "WEAK_MIXED": -10.0,
        "EXTENDED": -20.0,
        "NONE": -15.0,
    }
    score += bonus_map.get(pattern_name, 0.0)

    if ma_status == "MIXED":
        score -= 3.0

    return round(min(100.0, max(0.0, score)), 2)


def evaluate_scan_pass(analysis: AnalysisResult) -> ScanDecision:
    pattern_name = str(analysis.pattern_name or "NONE")
    meaningful_mixed = (
        analysis.ma_status == "MIXED"
        and analysis.pattern_score >= 55.0
        and pattern_name in {"EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL"}
    )
    pass_ok = bool(analysis.is_bullish_alignment or meaningful_mixed)
    return ScanDecision(
        ok=pass_ok,
        reason=None if pass_ok else (analysis.error or "not_bullish_or_meaningful_mixed"),
    )


def analyze_collected(collected: CollectedSymbolData, *, intraday: bool = False, current_price: Optional[int] = None) -> AnalysisResult:
    df = collected.daily_df
    feature_dict: Dict[str, Any] = {}
    pattern_score = 0.0
    warnings = list(collected.warnings)
    ma_status = get_ma_status(df)
    ok = bool(collected.ok)
    error = collected.error

    if ok and df is not None and len(df) >= 20 and "close" in df.columns:
        try:
            close_ser = pd.to_numeric(df["close"], errors="coerce").ffill()
            arr: List[float] = [float(v) for v in close_ser.tolist() if not pd.isna(v)]
            n = len(arr)

            def _ma(w: int) -> Optional[float]:
                return round(sum(arr[-w:]) / w, 2) if n >= w else None

            ma5, ma20, ma60, ma120 = _ma(5), _ma(20), _ma(60), _ma(120)
            feature_dict.update({"ma5": ma5, "ma20": ma20, "ma60": ma60, "ma120": ma120})
            slope20 = _linreg_slope_pct(arr, 20)
            slope60 = _linreg_slope_pct(arr, 60)
            atr = _atr_pct(arr, 14)
            cur = arr[-1]
            recent_high_20 = _rolling_max(arr, 20)
            recent_low_20 = _rolling_min(arr, 20)
            gap_ma20 = _safe_pct(cur, ma20)
            gap_ma60 = _safe_pct(cur, ma60)
            pullback_from_20d_high = (-1.0 * _safe_pct(cur, recent_high_20)) if recent_high_20 is not None else float("nan")
            rebound_from_20d_low = _safe_pct(cur, recent_low_20) if recent_low_20 is not None else float("nan")
            vol_ratio_5_20 = _avg_volume_ratio(df, 5, 20)
            feature_dict.update(
                {
                    "slope_ma20_pct": round(slope20, 4) if slope20 == slope20 else None,
                    "slope_ma60_pct": round(slope60, 4) if slope60 == slope60 else None,
                    "atr_pct": round(atr, 4) if atr == atr else None,
                    "gap_ma20_pct": round(gap_ma20, 2) if gap_ma20 == gap_ma20 else None,
                    "gap_ma60_pct": round(gap_ma60, 2) if gap_ma60 == gap_ma60 else None,
                    "pullback_from_20d_high_pct": round(pullback_from_20d_high, 2) if pullback_from_20d_high == pullback_from_20d_high else None,
                    "rebound_from_20d_low_pct": round(rebound_from_20d_low, 2) if rebound_from_20d_low == rebound_from_20d_low else None,
                    "vol_ratio_5_20": round(vol_ratio_5_20, 3) if vol_ratio_5_20 == vol_ratio_5_20 else None,
                    "ma_status": ma_status,
                }
            )
            pattern_name = _classify_pattern_v2(
                ma_status=ma_status,
                cur=cur,
                ma5=ma5,
                ma20=ma20,
                ma60=ma60,
                slope20=slope20,
                slope60=slope60,
                gap_ma20_pct=gap_ma20,
                gap_ma60_pct=gap_ma60,
                atr=atr,
                pullback_from_20d_high_pct=pullback_from_20d_high,
                rebound_from_20d_low_pct=rebound_from_20d_low,
                vol_ratio_5_20=vol_ratio_5_20,
            )
            feature_dict["pattern_name"] = pattern_name
            feature_dict["pattern_score"] = pattern_score
            pattern_score = _score_pattern_v2(
                pattern_name=pattern_name,
                ma_status=ma_status,
                slope20=slope20,
                slope60=slope60,
                gap_ma20_pct=gap_ma20,
                gap_ma60_pct=gap_ma60,
                atr=atr,
                pullback_from_20d_high_pct=pullback_from_20d_high,
                rebound_from_20d_low_pct=rebound_from_20d_low,
                vol_ratio_5_20=vol_ratio_5_20,
            )
            feature_dict["pattern_score"] = pattern_score
        except Exception as exc:
            warnings.append(f"pattern_analysis_failed:{exc}")
            feature_dict.setdefault("pattern_name", "NONE")
            feature_dict.setdefault("pattern_score", 0.0)
    else:
        feature_dict.setdefault("pattern_name", "NONE")
        feature_dict.setdefault("pattern_score", 0.0)

    return AnalysisResult(
        code=collected.code,
        name=collected.name,
        meta=collected.meta,
        daily_df=collected.daily_df,
        ok=ok,
        ma_status=ma_status,
        is_bullish_alignment=(ma_status == "BULLISH"),
        pattern_name=str(feature_dict.get("pattern_name") or "NONE"),
        feature_dict=feature_dict,
        pattern_score=pattern_score,
        current_price=current_price,
        error=error,
        warnings=warnings,
        debug_info=dict(collected.debug_info),
    )


def _rolling_weighted_avg_price(qty: pd.Series, amt: Optional[pd.Series], close: pd.Series, window: int) -> Optional[float]:
    try:
        q = pd.to_numeric(qty, errors="coerce").fillna(0.0).tail(window)
        c = pd.to_numeric(close, errors="coerce").fillna(pd.NA).tail(window)
        if amt is not None:
            a = pd.to_numeric(amt, errors="coerce").fillna(0.0).tail(window)
            qsum = float(q.sum())
            return (float(a.sum()) / qsum) if qsum > 0 else None
        qsum = float(q.sum())
        num = (q * c).sum()
        return (float(num) / qsum) if qsum > 0 and not pd.isna(num) else None
    except Exception:
        return None


def compute_foreign_avg_prices(foreign_df: pd.DataFrame, daily_df: pd.DataFrame, windows: Tuple[int, int, int] = (5, 20, 40)):
    if foreign_df is None or len(foreign_df) == 0 or daily_df is None or len(daily_df) == 0:
        return (None, None, None, None, None, None)
    if "date" not in foreign_df.columns or "foreign_net_qty" not in foreign_df.columns or "date" not in daily_df.columns or "close" not in daily_df.columns:
        return (None, None, None, None, None, None)
    d = daily_df.copy().sort_values("date")
    f = foreign_df.copy()
    f["date"] = f["date"].astype(str).str.strip()
    m = pd.merge(d[["date", "close"]], f[["date", "foreign_net_qty", "foreign_net_amt"]], on="date", how="inner")
    if len(m) == 0:
        return (None, None, None, None, None, None)
    cur_price = float(d["close"].dropna().iloc[-1]) if not d["close"].dropna().empty else None
    qty = m["foreign_net_qty"]
    amt = m["foreign_net_amt"] if "foreign_net_amt" in m.columns else None
    close = m["close"]
    avg_vals = []
    gap_vals = []
    for w in windows:
        avg = _rolling_weighted_avg_price(qty, amt, close, w)
        avg_vals.append(avg)
        gap_vals.append(_pct_gap(cur_price, avg))
    return (*avg_vals, *gap_vals)


def _resolve_reference_price(daily_df: pd.DataFrame, current_price: Optional[int]) -> Optional[float]:
    if current_price is not None:
        try:
            return float(current_price)
        except Exception:
            pass
    if daily_df is None or len(daily_df) == 0 or "close" not in daily_df.columns:
        return None
    try:
        close_ser = pd.to_numeric(daily_df["close"], errors="coerce").dropna()
        if close_ser.empty:
            return None
        return float(close_ser.iloc[-1])
    except Exception:
        return None


class StockService:
    def __init__(self, client: Any, collector: MarketDataCollector | None = None):
        self.client = client
        self.collector = collector or MarketDataCollector(client)

    def _attach_foreign_metrics(
        self,
        ar: AnalysisResult,
        collected: CollectedSymbolData,
        *,
        current_price: Optional[int],
        today: str,
    ) -> AnalysisResult:
        fa5 = fa20 = fa40 = fg5 = fg20 = fg40 = None
        fsrc = None
        try:
            if collected.ok and hasattr(self.client, "get_foreign_avg_prices"):
                avg_map = self.client.get_foreign_avg_prices(collected.code, end_yyyymmdd=today, windows=(5, 20, 40))
                ref_price = _resolve_reference_price(collected.daily_df, current_price)
                fa5 = avg_map.get("5")
                fa20 = avg_map.get("20")
                fa40 = avg_map.get("40")
                fg5 = _pct_gap(ref_price, fa5)
                fg20 = _pct_gap(ref_price, fa20)
                fg40 = _pct_gap(ref_price, fa40)
                if hasattr(self.client, "get_foreign_avg_price_source"):
                    fsrc = self.client.get_foreign_avg_price_source(collected.code, end_yyyymmdd=today, count=200)
            elif collected.ok and hasattr(self.client, "get_foreign_avg_price_source"):
                fsrc = self.client.get_foreign_avg_price_source(collected.code, end_yyyymmdd=today, count=200)
                fa5, fa20, fa40, fg5, fg20, fg40 = compute_foreign_avg_prices(fsrc, collected.daily_df)

            if collected.ok:
                ar.feature_dict["foreign_avg"] = {"5": fa5, "20": fa20, "40": fa40}
                ar.feature_dict["foreign_gap_pct"] = {"5": fg5, "20": fg20, "40": fg40}
        except Exception as exc:
            ar.warnings.append(f"foreign_analysis_failed:{exc}")
            ar.feature_dict.setdefault("foreign_avg", {"5": None, "20": None, "40": None})
            ar.feature_dict.setdefault("foreign_gap_pct", {"5": None, "20": None, "40": None})
        ar.foreign_avg_5 = fa5
        ar.foreign_avg_20 = fa20
        ar.foreign_avg_40 = fa40
        ar.foreign_gap_5 = fg5
        ar.foreign_gap_20 = fg20
        ar.foreign_gap_40 = fg40
        ar.foreign_source_df = fsrc
        return ar

    def analyze_cached(self, collected: CollectedSymbolData, *, intraday: bool = False) -> AnalysisResult:
        today = datetime.now().strftime("%Y%m%d")
        current_price: Optional[int] = None
        if intraday and hasattr(self.client, "get_current_price"):
            try:
                current_price = self.client.get_current_price(collected.code)
            except Exception:
                current_price = None

        ar = analyze_collected(collected, intraday=intraday, current_price=current_price)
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

        ar = analyze_collected(collected, intraday=intraday, current_price=current_price)
        return self._attach_foreign_metrics(ar, collected, current_price=current_price, today=today)
