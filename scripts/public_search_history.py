"""Dated public search values, calculated once by the existing static factory."""
from __future__ import annotations

import math
from pathlib import Path
import pandas as pd
from shared.analysis.price_features import ATR_DEFINITION, compute_box_levels, _linreg_slope_pct
from scripts.market_data_lifecycle import assess_daily_frame


def _dated_atr(full: pd.DataFrame) -> dict[str, float]:
    """Advance the canonical Wilder recurrence once, instead of replaying 22 prefixes.

    The caller supplies the sorted, unique canonical cache. Match the scalar
    helper's abs/dropna, first-14 seed and arithmetic before public rounding.
    """
    bars = full[["high", "low", "close"]].apply(pd.to_numeric, errors="coerce").abs().dropna()
    previous = bars["close"].shift(1)
    ranges = pd.concat([bars["high"] - bars["low"],
                        (bars["high"] - previous).abs(),
                        (bars["low"] - previous).abs()], axis=1).max(axis=1)
    observations = {}
    atr = float(ranges.iloc[:14].mean())
    for offset in range(13, len(bars)):
        if offset > 13:
            atr = (13 * atr + float(ranges.iloc[offset])) / 14
        index = bars.index[offset]
        close = float(bars["close"].iloc[offset])
        observations[index] = atr / close * 100.0 if close > 0 else float("nan")
    result = {}
    latest = float("nan")
    for index, day in full["date"].items():
        latest = observations.get(index, latest)
        result[str(day)] = latest
    return result


def build_search_history(chart: dict, source: dict, *, daily_cache: Path | None = None, scanner_date: str | None = None) -> dict:
    records = [*chart.get("indicator_history", []), *chart.get("candles", [])]
    if not records:
        return {"dates": [], "columns": {}}
    df = pd.DataFrame(records)
    df["date"] = df["date"].astype(str).str.replace("-", "", regex=False).str[:8]
    if not df["date"].str.fullmatch(r"\d{8}").all() or df["date"].duplicated().any() or not df["date"].is_monotonic_increasing:
        raise ValueError("Invalid public history dates")
    if scanner_date and df["date"].iloc[-1] > scanner_date:
        return {"dates": [], "columns": {}, "reason": "검색 스냅샷보다 최신인 일봉 · 자료 갱신 필요"}
    for key in ("close", "high", "low", "volume"):
        df[key] = pd.to_numeric(df.get(key, pd.Series(index=df.index, dtype=float)), errors="coerce")
    # ATR must retain the canonical full-history seed. A chart excerpt is not a fallback.
    full = None
    try:
      if daily_cache and daily_cache.is_file():
        candidate = pd.read_pickle(daily_cache)
        candidate = candidate.copy()
        candidate["date"] = candidate["date"].astype(str).str.replace("-", "", regex=False).str[:8]
        candidate = candidate.sort_values("date", kind="stable")
        if not candidate["date"].duplicated().any():
            overlap = df.merge(candidate, on="date", suffixes=("", "_cache"))
            if len(overlap) == len(df) and all(
                pd.to_numeric(overlap[k], errors="coerce").eq(pd.to_numeric(overlap[f"{k}_cache"], errors="coerce")).all()
                for k in ("close", "high", "low", "volume")
            ):
                candidate = candidate[candidate["date"] <= df["date"].iloc[-1]]
                healthy = assess_daily_frame(candidate, target_as_of=str(df["date"].iloc[-1]), min_rows=20).state == "reused"
                if healthy:
                    # Preserve warmup for MA120 comparisons and 250-session extrema.
                    df = candidate.reset_index(drop=True)
                    for key in ("close", "high", "low", "volume"):
                        df[key] = pd.to_numeric(df[key], errors="coerce")
                # Exact OHLCV overlap with the healthy canonical cache is the
                # provenance check. The published row can lag that cache by one
                # completed session, so equality with only its latest ATR must
                # not erase every historical ATR. Each dated value is still
                # recomputed from the canonical prefix below; no fill-forward.
                if healthy and source.get("atr_definition") == ATR_DEFINITION:
                    full = candidate
    except Exception:
        # An unreadable optional local cache must not remove valid chart-based values.
        full = None
    close = df["close"].where(df["close"] > 0)
    ma = {n: close.rolling(n, min_periods=n).mean() for n in (5, 20, 60, 120)}
    volumes = {n: df["volume"].where(df["volume"] >= 0).rolling(n, min_periods=n).mean() for n in (5, 20, 60)}
    atr_by_date = _dated_atr(full.reset_index(drop=True)) if full is not None else {}
    dates, rows = [], []
    def clean(v, key):
        digits = 4 if key == "atr" or key.startswith("slope") or "_slope" in key or "_change_" in key else 3 if key == "vol_ratio" or key.startswith("volume") else 6 if "_gap_pct" in key else 2
        return round(float(v), digits) if v is not None and math.isfinite(float(v)) else None
    def ratio(a, b):
        return (a / b - 1) * 100 if pd.notna(a) and pd.notna(b) and b > 0 else None
    for i in range(max(0, len(df) - 22), len(df)):
        day = df["date"].iloc[i]
        cur = close.iloc[i]
        r = {"current_price": cur}
        for n in (5, 20, 60, 120):
            # Match scanner MA precision for distances and line relationships.
            r[f"ma{n}"] = round(ma[n].iloc[i], 2)
            r[f"gap{n}"] = ratio(cur, r[f"ma{n}"])
            for lag in (1, 5, 20, 60):
                key = f"ma{n}_slope" if lag == 1 and n in (20, 60) else f"ma{n}_change_{lag}"
                r[key] = ratio(ma[n].iloc[i], ma[n].iloc[i-lag]) if i >= lag else None
        for n in (5, 20, 60, 120):
            for b in (5, 20, 60, 120):
                if n != b:
                    r[f"ma{n}_ma{b}_gap_pct"] = ratio(r[f"ma{n}"], r[f"ma{b}"])
        for n in (5, 20, 60, 250):
            sample = close.iloc[max(0, i-n+1):i+1]
            valid = len(sample) == n and sample.notna().all() and sample.map(math.isfinite).all()
            high, low = (sample.max(), sample.min()) if valid else (None, None)
            r[f"pullback{n}"] = -ratio(cur, high) if high is not None and pd.notna(cur) else None
            r[f"rebound{n}"] = ratio(cur, low)
            if n in (5, 20, 60):
                r[f"slope{n}"] = _linreg_slope_pct(sample.tolist(), n) if valid else None
                r[f"recent_large_drop_pct_{n}d" if n in (20, 60) else f"range{n}"] = round((high-low)/high*100, 2) if valid else None
        for n in (20, 40, 60):
            upper, lower = compute_box_levels(df.iloc[:i+1], n)
            r[f"box{n}_upper"], r[f"box{n}_lower"] = upper, lower
            r[f"box{n}_distance"] = (upper-cur)/upper*100 if upper and pd.notna(cur) else None
            r[f"box{n}_width"] = (upper-lower)/lower*100 if upper and lower else None
            if n == 40:
                r.update(box_upper=upper, box_lower=lower, breakout_proximity_pct=r[f"box{n}_distance"], box_width_pct=r[f"box{n}_width"])
        for a, b in ((5, 20), (5, 60), (20, 60)):
            va, vb = volumes[a].iloc[i], volumes[b].iloc[i]
            r["vol_ratio" if (a, b) == (5, 20) else f"volume{a}_{b}"] = va/vb if pd.notna(va) and pd.notna(vb) and vb > 0 else None
        r["atr"] = atr_by_date.get(day)
        aligned = source.get("current_price") == cur and all(source.get(f"ma{n}") is None or source.get(f"ma{n}") == r[f"ma{n}"] for n in (5, 20, 60, 120))
        if i == len(df)-1 and aligned:
            # Preserve existing latest scanner values/rounding, including canonical ATR.
            for key, value in source.items():
                if key in ("pullback250", "rebound250"):
                    continue  # These search-only values require their complete dated prefix.
                if key == "atr" and full is not None:
                    continue  # Dated canonical ATR must never be replaced by a different scanner observation.
                if key in r and isinstance(value, (float, int)) and math.isfinite(value):
                    r[key] = value
        dates.append(day)
        rows.append({key: clean(value, key) for key, value in r.items()})
    latest_source_atr = source.get("atr")
    latest_matches = (
        clean(latest_source_atr, "atr") == rows[-1]["atr"]
        if full is not None and isinstance(latest_source_atr, (int, float)) and math.isfinite(latest_source_atr)
        else None
    )
    return {"dates": dates, "columns": {key: [row[key] for row in rows] for key in rows[0]},
            "atr_history_status": "canonical" if full is not None else "insufficient",
            "atr_latest_matches_scanner": latest_matches}
