from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from shared.analysis.signal_helpers import safe_float
from shared.models import RSGroupResult, RSItem, SymbolMeta


@dataclass
class LaggardConfig:
    corr_lookback: int = 60
    rs_window: int = 20
    ma_window: int = 20
    slope_window: int = 10
    min_corr: float = 0.30
    min_group_size: int = 2
    laggard_min_score: float = 30.0
    w_gap: float = 70.0
    w_sim: float = 30.0
    score_max: float = 100.0


def _prep_close(df: pd.DataFrame) -> pd.Series:
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d.dropna(subset=["date"]).sort_values("date")
    d["close"] = pd.to_numeric(d["close"], errors="coerce").abs()
    d = d[d["close"] > 0].drop_duplicates(subset=["date"], keep="last")
    return d.set_index("date")["close"]


def _align_closes(price_map: dict[str, pd.DataFrame], codes: list[str], lookback: int) -> pd.DataFrame:
    merged: pd.DataFrame | None = None
    included: list[str] = []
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
    if merged is None or len(merged) == 0:
        return pd.DataFrame(columns=codes)
    merged = merged.sort_index().tail(lookback).reset_index(drop=True)
    return merged[included]


def _pct_returns(closes: pd.DataFrame) -> pd.DataFrame:
    r = closes.pct_change()
    return r.replace([np.inf, -np.inf], np.nan)


def _corr_with(a: np.ndarray, b: np.ndarray) -> float:
    mask = np.isfinite(a) & np.isfinite(b)
    if mask.sum() < 8:
        return float("nan")
    aa, bb = a[mask], b[mask]
    if np.std(aa) == 0 or np.std(bb) == 0:
        return float("nan")
    return float(np.corrcoef(aa, bb)[0, 1])


def _clamp_score(value: float, min_value: float = 0.0, max_value: float = 100.0) -> float:
    if not np.isfinite(value):
        return min_value
    return float(min(max(value, min_value), max_value))


def compute_rs_follow_score(
    *,
    rs_gap: float | None,
    similarity: float | None,
    trend_score: float | None = None,
    is_leader: bool = False,
    gap_weight: float = 70.0,
    similarity_weight: float = 30.0,
    score_max: float = 100.0,
) -> float:
    """Score leader-follow strength from gap and similarity only.

    ``trend_score`` remains a compatibility input for saved/replay callers, but
    is intentionally excluded from this score.  ``LaggardConfig`` therefore no
    longer exposes a misleading trend weight.
    """
    del trend_score
    gap_w = max(0.0, float(gap_weight or 0.0))
    sim_w = max(0.0, float(similarity_weight or 0.0))
    total_w = gap_w + sim_w
    resolved_score_max = max(0.0, float(score_max or 0.0))
    if total_w <= 0 or resolved_score_max <= 0:
        return 0.0

    gap_component = 0.0 if is_leader else _clamp_score(float(rs_gap or 0.0))
    sim_raw = safe_float(similarity)
    if sim_raw is None:
        sim_component = 0.0
    else:
        sim_unit = sim_raw / 100.0 if abs(sim_raw) > 1.0 else sim_raw
        sim_component = _clamp_score(sim_unit * 100.0)

    raw_score = ((gap_component * gap_w) + (sim_component * sim_w)) / total_w
    return round(_clamp_score(raw_score, max_value=resolved_score_max), 1)


def _rs_ma(series: np.ndarray, window: int) -> float:
    if len(series) < window:
        return float("nan")
    return float(np.mean(series[-window:]))


def _rs_slope(series: np.ndarray, window: int) -> float:
    if len(series) < window:
        return float("nan")
    y = series[-window:].astype(float)
    x = np.arange(window, dtype=float)
    x -= x.mean()
    y -= y.mean()
    denom = float(np.dot(x, x))
    return float(np.dot(x, y) / denom) if denom > 0 else float("nan")


def _resolve_group_key(meta: SymbolMeta) -> str:
    if meta.group_key:
        return meta.group_key
    if meta.industry:
        return meta.industry
    return "UNGROUPED"


def _score_rs_group(
    group_key: str,
    codes: list[str],
    price_map: dict[str, pd.DataFrame],
    meta_map: dict[str, SymbolMeta],
    cfg: LaggardConfig,
) -> RSGroupResult:
    def _get_meta(code: str) -> SymbolMeta:
        return meta_map.get(code) or SymbolMeta(code=code, name=code)

    group_notes: list[str] = []
    if len(codes) < cfg.min_group_size:
        items = [
            RSItem(
                code=c,
                name=_get_meta(c).name,
                group_key=group_key,
                leader_code=None,
                leader_name=None,
                rs_value=None,
                rs_gap=None,
                similarity=None,
                trend_score=None,
                total_score=None,
                notes=[f"group_too_small({len(codes)})"],
            )
            for c in codes
        ]
        return RSGroupResult(group_key=group_key, leader_code=None, leader_name=None, items=items, notes=group_notes)

    needed = max(cfg.corr_lookback, cfg.ma_window, cfg.rs_window + 1, cfg.slope_window) + 5
    aligned = _align_closes(price_map, codes, lookback=needed)
    present = [c for c in codes if c in aligned.columns]
    missing = [c for c in codes if c not in aligned.columns]

    if len(aligned) < cfg.rs_window + 2:
        items = [
            RSItem(
                code=c,
                name=_get_meta(c).name,
                group_key=group_key,
                leader_code=None,
                leader_name=None,
                rs_value=None,
                rs_gap=None,
                similarity=None,
                trend_score=None,
                total_score=None,
                notes=["insufficient_rows"],
            )
            for c in codes
        ]
        return RSGroupResult(group_key=group_key, leader_code=None, leader_name=None, items=items, notes=group_notes)

    rs_map: dict[str, float | None] = {}
    for code in present:
        try:
            s = aligned[code].to_numpy(dtype=float)
            base = s[-(cfg.rs_window + 1)]
            rs_map[code] = float(s[-1] / base - 1.0) if np.isfinite(base) and base > 0 and np.isfinite(s[-1]) else None
        except Exception:
            rs_map[code] = None
    for code in missing:
        rs_map[code] = None

    valid_rs: dict[str, float] = {c: v for c, v in rs_map.items() if v is not None}
    if valid_rs:
        leader_code = max(valid_rs, key=lambda c: (valid_rs[c], c))
    elif present:
        leader_code = present[0]
    else:
        return RSGroupResult(group_key=group_key, leader_code=None, leader_name=None, items=[], notes=group_notes)

    leader_name = _get_meta(leader_code).name
    leader_rs = rs_map.get(leader_code)
    leader_rs_value = (leader_rs * 100.0) if leader_rs is not None else None

    trend_map: dict[str, float] = {}
    for code in present:
        try:
            s = aligned[code].to_numpy(dtype=float)
            ts = 0.0
            ma_val = _rs_ma(s, cfg.ma_window)
            if np.isfinite(ma_val) and s[-1] > ma_val:
                ts += 0.5
            sl = _rs_slope(s, cfg.slope_window)
            if np.isfinite(sl) and sl > 0:
                ts += 0.5
            trend_map[code] = ts
        except Exception:
            trend_map[code] = 0.0
    for code in missing:
        trend_map[code] = 0.0

    rets = _pct_returns(aligned[present])
    leader_ret = rets[leader_code].to_numpy(dtype=float) if leader_code in rets.columns else np.array([], dtype=float)
    sim_map: dict[str, float | None] = {}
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

    items: list[RSItem] = []
    for code in codes:
        meta = _get_meta(code)
        item_notes: list[str] = []
        if code in missing:
            items.append(
                RSItem(
                    code=code,
                    name=meta.name,
                    group_key=group_key,
                    leader_code=leader_code,
                    leader_name=leader_name,
                    rs_value=None,
                    rs_gap=None,
                    similarity=None,
                    trend_score=None,
                    total_score=None,
                    leader_rs_value=leader_rs_value,
                    is_leader=False,
                    is_laggard_candidate=False,
                    notes=["no_close_data"],
                )
            )
            continue

        is_leader = code == leader_code
        rs_val = rs_map.get(code)
        sim = sim_map.get(code)
        trend = trend_map.get(code, 0.0)

        if is_leader:
            rs_value_pct = (rs_val * 100.0) if rs_val is not None else None
            items.append(
                RSItem(
                    code=code,
                    name=meta.name,
                    group_key=group_key,
                    leader_code=leader_code,
                    leader_name=leader_name,
                    rs_value=rs_value_pct,
                    rs_gap=0.0,
                    similarity=1.0,
                    trend_score=trend,
                    total_score=compute_rs_follow_score(
                        rs_gap=0.0,
                        similarity=1.0,
                        trend_score=trend,
                        is_leader=True,
                        gap_weight=cfg.w_gap,
                        similarity_weight=cfg.w_sim,
                        score_max=cfg.score_max,
                    ),
                    leader_rs_value=leader_rs_value,
                    is_leader=True,
                    is_laggard_candidate=False,
                    notes=["leader"],
                )
            )
            continue

        if rs_val is None or leader_rs is None:
            items.append(
                RSItem(
                    code=code,
                    name=meta.name,
                    group_key=group_key,
                    leader_code=leader_code,
                    leader_name=leader_name,
                    rs_value=(rs_val * 100.0) if rs_val is not None else None,
                    rs_gap=None,
                    similarity=safe_float(sim),
                    trend_score=trend,
                    total_score=None,
                    leader_rs_value=leader_rs_value,
                    is_leader=False,
                    is_laggard_candidate=False,
                    notes=["rs_nan"],
                )
            )
            continue

        rs_gap_val = float((leader_rs - rs_val) * 100.0)
        if rs_gap_val <= 0:
            item_notes.append("not_laggard")

        sim_f = safe_float(sim)
        if sim_f is None:
            item_notes.append("sim_nan")
        elif sim_f < cfg.min_corr:
            item_notes.append("sim_low")

        total = compute_rs_follow_score(
            rs_gap=rs_gap_val,
            similarity=sim_f,
            trend_score=trend,
            is_leader=False,
            gap_weight=cfg.w_gap,
            similarity_weight=cfg.w_sim,
            score_max=cfg.score_max,
        )
        is_laggard = rs_gap_val > 0 and total >= cfg.laggard_min_score

        items.append(
            RSItem(
                code=code,
                name=meta.name,
                group_key=group_key,
                leader_code=leader_code,
                leader_name=leader_name,
                rs_value=rs_val * 100.0,
                rs_gap=rs_gap_val,
                similarity=sim_f,
                trend_score=trend,
                total_score=total,
                leader_rs_value=leader_rs_value,
                is_leader=False,
                is_laggard_candidate=is_laggard,
                notes=item_notes,
            )
        )

    return RSGroupResult(
        group_key=group_key,
        leader_code=leader_code,
        leader_name=leader_name,
        items=items,
        notes=group_notes,
    )


def compute_rs_groups(
    price_map: dict[str, pd.DataFrame],
    meta_map: dict[str, SymbolMeta],
    config: LaggardConfig | None = None,
) -> list[RSGroupResult]:
    cfg = config or LaggardConfig()

    groups: dict[str, list[str]] = {}
    for code in price_map:
        meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
        gk = _resolve_group_key(meta)
        groups.setdefault(gk, []).append(code)

    results: list[RSGroupResult] = []
    for gk, codes in groups.items():
        try:
            gr = _score_rs_group(gk, codes, price_map, meta_map, cfg)
        except Exception as exc:
            meta_lookup = {c: meta_map.get(c) or SymbolMeta(code=c, name=c) for c in codes}
            items = [
                RSItem(
                    code=c,
                    name=meta_lookup[c].name,
                    group_key=gk,
                    leader_code=None,
                    leader_name=None,
                    rs_value=None,
                    rs_gap=None,
                    similarity=None,
                    trend_score=None,
                    total_score=None,
                    is_leader=False,
                    is_laggard_candidate=False,
                    notes=[f"group_error:{exc}"],
                )
                for c in codes
            ]
            gr = RSGroupResult(group_key=gk, leader_code=None, leader_name=None, items=items, notes=[f"group_error:{exc}"])
        results.append(gr)
    return results
