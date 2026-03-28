from __future__ import annotations

"""logic.rs_laggard — Pure RS (Relative Strength) leader-laggard algorithm.

No UI, no PyQt, no Kiwoom calls, no file I/O.

Input
-----
price_map : dict[str, pd.DataFrame]
    code → collector-normalized DataFrame.
    Required columns: 'date' (ascending), 'close'.
meta_map  : dict[str, SymbolMeta]
    code → SymbolMeta.  group_key drives grouping.
config    : LaggardConfig (optional, defaults to LaggardConfig())

Output
------
list[RSGroupResult]
    One RSGroupResult per group. Never raises; failures are recorded in
    RSGroupResult.notes and RSItem.notes.

────────────────────────────────────────────────────────────────────────────
Group key resolution policy
────────────────────────────────────────────────────────────────────────────
  1. meta.group_key    (primary — set explicitly per symbol)
  2. meta.industry     (fallback)
  3. "UNGROUPED"       (final fallback)

────────────────────────────────────────────────────────────────────────────
Leader selection
────────────────────────────────────────────────────────────────────────────
  Leader = code with the highest rs_value in the group.
  rs_value = (close[-1] / close[-(rs_window+1)]) − 1

  Tie-break: lexicographic on code (deterministic).
  If all rs_values are NaN → first code in the aligned DataFrame (fallback,
  recorded in group notes as "leader_fallback_first_aligned_code").

────────────────────────────────────────────────────────────────────────────
Score formulas
────────────────────────────────────────────────────────────────────────────
  rs_value    = (close[-1] / close[-(rs_window+1)]) − 1
  rs_gap      = leader_rs_value − rs_value          (positive → lagging)
  similarity  = Pearson ρ(daily_returns, leader_daily_returns)
                over the last corr_lookback bars
  trend_score = 0.5·(close[-1] > MA(close, ma_window))
              + 0.5·(slope(close, slope_window) > 0)         ∈ {0, 0.5, 1}

  gap_norm    = clamp(max(rs_gap, 0) / rs_span, 0, 1)
  sim_norm    = 0                                if ρ < min_corr or NaN
              = clamp((ρ−min_corr)/(1−min_corr), 0, 1)       otherwise
  total_score = (w_gap·gap_norm + w_sim·sim_norm + w_trend·trend_score)
                × score_max                                  ∈ [0, 100]

  is_laggard_candidate = not is_leader
                         and rs_gap > 0
                         and total_score ≥ laggard_min_score

────────────────────────────────────────────────────────────────────────────
Failure / exception policy
────────────────────────────────────────────────────────────────────────────
  Group < min_group_size    → RSItem.notes = ["group_too_small(N)"],
                               total_score = None
  Aligned rows < rs_window+2 → RSItem.notes = ["insufficient_rows"],
                               total_score = None
  Code missing from aligned DF → notes = ["no_close_data"]
  rs_value NaN               → notes = ["rs_nan"]
  similarity NaN             → sim_norm = 0, notes += ["sim_nan"]
  similarity < min_corr      → sim_norm = 0, notes += ["sim_low"]
  rs_gap ≤ 0                 → notes += ["not_laggard"]
  Per-code exception         → notes = ["score_error:<msg>"]
  Group-level exception      → all codes: notes = ["group_error:<msg>"]
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any

import numpy as np
import pandas as pd

from services.models import SymbolMeta, RSItem, RSGroupResult


# ─────────────────────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class LaggardConfig:
    # Lookback windows
    corr_lookback: int = 60     # bars for return-correlation window
    rs_window: int = 20         # bars for RS return  (N-day return)
    ma_window: int = 20         # bars for price-above-MA check
    slope_window: int = 10      # bars for linear-slope sign check

    # Thresholds
    min_corr: float = 0.30      # Pearson ρ below this → sim_norm = 0
    min_group_size: int = 2     # groups smaller than this → skipped

    # Laggard candidate threshold
    laggard_min_score: float = 30.0   # total_score must be ≥ this

    # Score weights  (w_gap + w_sim + w_trend should equal 1.0)
    w_gap: float = 0.55
    w_sim: float = 0.25
    w_trend: float = 0.20
    score_max: float = 100.0


# ─────────────────────────────────────────────────────────────────────────────
# Math helpers (private)
# ─────────────────────────────────────────────────────────────────────────────

def _prep_close(df: pd.DataFrame) -> pd.Series:
    """Return a date-indexed float close Series from a collector-normalised DataFrame."""
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d.dropna(subset=["date"]).sort_values("date")
    d["close"] = pd.to_numeric(d["close"], errors="coerce").abs()
    d = d[d["close"] > 0].drop_duplicates(subset=["date"], keep="last")
    return d.set_index("date")["close"]


def _align_closes(
    price_map: Dict[str, pd.DataFrame],
    codes: List[str],
    lookback: int,
) -> pd.DataFrame:
    """Inner-join close prices across codes, trim to the last `lookback` bars.

    Codes that fail to load or whose join would yield 0 rows are silently
    skipped.  Returns a DataFrame whose columns are the successfully aligned
    codes (may be a subset of `codes`).
    """
    merged: Optional[pd.DataFrame] = None
    included: List[str] = []

    for code in codes:
        if code not in price_map:
            continue
        try:
            s = _prep_close(price_map[code])
        except Exception:
            continue
        if len(s) == 0:
            continue

        df_col = s.rename(code).to_frame()
        if merged is None:
            merged = df_col
            included.append(code)
        else:
            candidate = merged.join(df_col, how="inner")
            if len(candidate) > 0:
                merged = candidate
                included.append(code)
            # else: skip — adding this code would empty the window

    if merged is None or len(merged) == 0:
        return pd.DataFrame(columns=codes)

    merged = merged.sort_index().tail(lookback).reset_index(drop=True)
    return merged[included]


def _pct_returns(closes: pd.DataFrame) -> pd.DataFrame:
    r = closes.pct_change()
    return r.replace([np.inf, -np.inf], np.nan)


def _corr_with(a: np.ndarray, b: np.ndarray) -> float:
    """Pearson correlation; returns nan when there are fewer than 8 finite pairs."""
    mask = np.isfinite(a) & np.isfinite(b)
    if mask.sum() < 8:
        return float("nan")
    aa, bb = a[mask], b[mask]
    if np.std(aa) == 0 or np.std(bb) == 0:
        return float("nan")
    return float(np.corrcoef(aa, bb)[0, 1])


def _ma(series: np.ndarray, window: int) -> float:
    if len(series) < window:
        return float("nan")
    return float(np.mean(series[-window:]))


def _slope(series: np.ndarray, window: int) -> float:
    """OLS slope coefficient (price units / bar) over the last `window` bars."""
    if len(series) < window:
        return float("nan")
    y = series[-window:].astype(float)
    x = np.arange(window, dtype=float)
    x -= x.mean()
    y -= y.mean()
    denom = float(np.dot(x, x))
    return float(np.dot(x, y) / denom) if denom > 0 else float("nan")


def _safe_float(v: Any) -> Optional[float]:
    """Return float or None; never returns nan."""
    if v is None:
        return None
    try:
        f = float(v)
        return None if (f != f) else f   # nan check without numpy
    except (TypeError, ValueError):
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Group key resolution
# ─────────────────────────────────────────────────────────────────────────────

def _resolve_group_key(meta: SymbolMeta) -> str:
    """Primary: group_key  →  fallback: industry  →  "UNGROUPED"."""
    if meta.group_key:
        return meta.group_key
    if meta.industry:
        return meta.industry
    return "UNGROUPED"


# ─────────────────────────────────────────────────────────────────────────────
# Per-group scoring
# ─────────────────────────────────────────────────────────────────────────────

def _score_group(
    group_key: str,
    codes: List[str],
    price_map: Dict[str, pd.DataFrame],
    meta_map: Dict[str, SymbolMeta],
    cfg: LaggardConfig,
) -> RSGroupResult:

    def _get_meta(code: str) -> SymbolMeta:
        return meta_map.get(code) or SymbolMeta(code=code, name=code)

    group_notes: List[str] = []

    # ── 1. Group size guard ───────────────────────────────────────────────
    if len(codes) < cfg.min_group_size:
        msg = f"group_too_small({len(codes)}),min_required={cfg.min_group_size}"
        group_notes.append(msg)
        items = [
            RSItem(
                code=c, name=_get_meta(c).name, group_key=group_key,
                leader_code=None, leader_name=None,
                rs_value=None, rs_gap=None, similarity=None,
                trend_score=None, total_score=None,
                notes=[f"group_too_small({len(codes)})"],
            )
            for c in codes
        ]
        return RSGroupResult(
            group_key=group_key, leader_code=None, leader_name=None,
            items=items, notes=group_notes,
        )

    # ── 2. Align closes ───────────────────────────────────────────────────
    needed = max(cfg.corr_lookback, cfg.ma_window, cfg.rs_window + 1, cfg.slope_window) + 5
    aligned = _align_closes(price_map, codes, lookback=needed)

    present = [c for c in codes if c in aligned.columns]
    missing = [c for c in codes if c not in aligned.columns]
    if missing:
        group_notes.append(f"no_data_for={missing}")

    if len(aligned) < cfg.rs_window + 2:
        group_notes.append(f"insufficient_rows({len(aligned)}),need>={cfg.rs_window + 2}")
        items = [
            RSItem(
                code=c, name=_get_meta(c).name, group_key=group_key,
                leader_code=None, leader_name=None,
                rs_value=None, rs_gap=None, similarity=None,
                trend_score=None, total_score=None,
                notes=["insufficient_rows"],
            )
            for c in codes
        ]
        return RSGroupResult(
            group_key=group_key, leader_code=None, leader_name=None,
            items=items, notes=group_notes,
        )

    # ── 3. RS values (recent N-day return) ────────────────────────────────
    rs_map: Dict[str, Optional[float]] = {}
    for code in present:
        try:
            s = aligned[code].to_numpy(dtype=float)
            base = s[-(cfg.rs_window + 1)]
            if np.isfinite(base) and base > 0 and np.isfinite(s[-1]):
                rs_map[code] = float(s[-1] / base - 1.0)
            else:
                rs_map[code] = None
        except Exception as exc:
            rs_map[code] = None
            group_notes.append(f"rs_error:{code}:{exc}")
    for code in missing:
        rs_map[code] = None

    # ── 4. Leader selection ───────────────────────────────────────────────
    valid_rs: Dict[str, float] = {c: v for c, v in rs_map.items() if v is not None}
    if valid_rs:
        leader_code: str = max(valid_rs, key=lambda c: (valid_rs[c], c))  # stable sort
    elif present:
        leader_code = present[0]
        group_notes.append("leader_fallback_first_aligned_code")
    else:
        # No aligned data at all
        items = [
            RSItem(
                code=c, name=_get_meta(c).name, group_key=group_key,
                leader_code=None, leader_name=None,
                rs_value=None, rs_gap=None, similarity=None,
                trend_score=None, total_score=None,
                notes=["no_aligned_data"],
            )
            for c in codes
        ]
        return RSGroupResult(
            group_key=group_key, leader_code=None, leader_name=None,
            items=items, notes=group_notes,
        )

    leader_meta = _get_meta(leader_code)
    leader_name = leader_meta.name
    leader_rs: Optional[float] = rs_map.get(leader_code)

    # ── 5. Trend scores ───────────────────────────────────────────────────
    trend_map: Dict[str, float] = {}
    for code in present:
        try:
            s = aligned[code].to_numpy(dtype=float)
            ts = 0.0
            ma_val = _ma(s, cfg.ma_window)
            if np.isfinite(ma_val) and s[-1] > ma_val:
                ts += 0.5
            sl = _slope(s, cfg.slope_window)
            if np.isfinite(sl) and sl > 0:
                ts += 0.5
            trend_map[code] = ts
        except Exception:
            trend_map[code] = 0.0
    for code in missing:
        trend_map[code] = 0.0

    # ── 6. Similarity to leader (Pearson ρ of daily returns) ──────────────
    rets = _pct_returns(aligned[present])
    leader_ret = (
        rets[leader_code].to_numpy(dtype=float)
        if leader_code in rets.columns
        else np.array([], dtype=float)
    )
    sim_map: Dict[str, Optional[float]] = {}
    for code in present:
        if code == leader_code:
            sim_map[code] = 1.0
        elif code not in rets.columns or len(leader_ret) == 0:
            sim_map[code] = None
        else:
            try:
                sim_map[code] = _corr_with(rets[code].to_numpy(dtype=float), leader_ret)
            except Exception:
                sim_map[code] = None
    for code in missing:
        sim_map[code] = None

    # ── 7. RS span for gap normalisation ──────────────────────────────────
    rs_list = list(valid_rs.values())
    rs_span = (max(rs_list) - min(rs_list)) if len(rs_list) >= 2 else 1.0
    if rs_span <= 1e-9:
        rs_span = 1.0

    # ── 8. Build RSItem list ───────────────────────────────────────────────
    items: List[RSItem] = []

    for code in codes:
        meta = _get_meta(code)
        item_notes: List[str] = []

        # ---- codes that had no close data in price_map --------------------
        if code in missing:
            item_notes.append("no_close_data")
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=None, rs_gap=None, similarity=None,
                trend_score=None, total_score=None,
                is_leader=False, is_laggard_candidate=False,
                notes=item_notes,
            ))
            continue

        is_leader = (code == leader_code)
        rs_val = rs_map.get(code)
        sim = sim_map.get(code)
        trend = trend_map.get(code, 0.0)

        # ---- leader -------------------------------------------------------
        if is_leader:
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=0.0, similarity=1.0,
                trend_score=trend, total_score=None,
                is_leader=True, is_laggard_candidate=False,
                notes=["leader"],
            ))
            continue

        # ---- no rs_value --------------------------------------------------
        if rs_val is None or leader_rs is None:
            item_notes.append("rs_nan")
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=None, similarity=_safe_float(sim),
                trend_score=trend, total_score=None,
                is_leader=False, is_laggard_candidate=False,
                notes=item_notes,
            ))
            continue

        # ---- full scoring -------------------------------------------------
        try:
            rs_gap = float(leader_rs - rs_val)
            gap_pos = max(rs_gap, 0.0)
            gap_norm = float(min(gap_pos / rs_span, 1.0))
            if rs_gap <= 0:
                item_notes.append("not_laggard")

            sim_f = _safe_float(sim)
            if sim_f is None:
                sim_norm = 0.0
                item_notes.append("sim_nan")
            elif sim_f < cfg.min_corr:
                sim_norm = 0.0
                item_notes.append("sim_low")
            else:
                sim_norm = float(min(max((sim_f - cfg.min_corr) / (1.0 - cfg.min_corr), 0.0), 1.0))

            raw = cfg.w_gap * gap_norm + cfg.w_sim * sim_norm + cfg.w_trend * float(trend)
            total = float(min(max(raw * cfg.score_max, 0.0), cfg.score_max))
            is_laggard = rs_gap > 0 and total >= cfg.laggard_min_score

            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=rs_gap, similarity=sim_f,
                trend_score=trend, total_score=total,
                is_leader=False, is_laggard_candidate=is_laggard,
                notes=item_notes,
            ))
        except Exception as exc:
            items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=leader_code, leader_name=leader_name,
                rs_value=rs_val, rs_gap=None, similarity=_safe_float(sim),
                trend_score=trend, total_score=None,
                is_leader=False, is_laggard_candidate=False,
                notes=[f"score_error:{exc}"],
            ))

    return RSGroupResult(
        group_key=group_key,
        leader_code=leader_code,
        leader_name=leader_name,
        items=items,
        notes=group_notes,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def compute_rs(
    price_map: Dict[str, pd.DataFrame],
    meta_map: Dict[str, SymbolMeta],
    config: Optional[LaggardConfig] = None,
) -> List[RSGroupResult]:
    """Compute RS leader-laggard scores for all groups.

    Parameters
    ----------
    price_map : dict[str, pd.DataFrame]
        code → collector-normalised DataFrame with 'date' (asc) and 'close'.
        Produced by ``MarketDataCollector``.
    meta_map : dict[str, SymbolMeta]
        code → SymbolMeta.  ``group_key`` is the primary grouping field.
    config : LaggardConfig | None
        Algorithm parameters.  Defaults are used when None.

    Returns
    -------
    list[RSGroupResult]
        One ``RSGroupResult`` per group.  Never raises; all errors are
        captured in ``RSGroupResult.notes`` and ``RSItem.notes``.
    """
    cfg = config or LaggardConfig()

    # Build groups
    groups: Dict[str, List[str]] = {}
    for code in price_map:
        meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
        gk = _resolve_group_key(meta)
        groups.setdefault(gk, []).append(code)

    results: List[RSGroupResult] = []
    for gk, codes in groups.items():
        try:
            gr = _score_group(gk, codes, price_map, meta_map, cfg)
        except Exception as exc:
            meta_lookup = {c: meta_map.get(c) or SymbolMeta(code=c, name=c) for c in codes}
            items = [
                RSItem(
                    code=c, name=meta_lookup[c].name, group_key=gk,
                    leader_code=None, leader_name=None,
                    rs_value=None, rs_gap=None, similarity=None,
                    trend_score=None, total_score=None,
                    is_leader=False, is_laggard_candidate=False,
                    notes=[f"group_error:{exc}"],
                )
                for c in codes
            ]
            gr = RSGroupResult(
                group_key=gk, leader_code=None, leader_name=None,
                items=items, notes=[f"group_error:{exc}"],
            )
        results.append(gr)

    return results
