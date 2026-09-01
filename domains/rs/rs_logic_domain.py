from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from shared.analysis.signal_helpers import safe_float
from shared.models import RSGroupResult, RSItem, SymbolMeta


LEGACY_RS_MODEL_VERSION = "group-laggard-follow-pit-v1"
INDUSTRY_MOMENTUM_MODEL_VERSION = "industry_momentum_leadership_v1"


@dataclass(frozen=True)
class IndustryMomentumConfig:
    return_window_short: int = 20
    return_window_long: int = 60
    volume_short_window: int = 5
    volume_base_window: int = 20
    min_group_size: int = 3
    industry_short_weight: float = 50.0
    industry_long_weight: float = 30.0
    industry_breadth_weight: float = 20.0
    stock_short_weight: float = 60.0
    stock_long_weight: float = 25.0
    stock_volume_weight: float = 15.0
    final_industry_weight: float = 60.0
    final_stock_weight: float = 40.0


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


def _prep_industry_frame(
    df: pd.DataFrame,
    *,
    as_of_date: object | None = None,
) -> pd.DataFrame:
    d = df.copy()
    if "date" not in d.columns or "close" not in d.columns:
        return pd.DataFrame(columns=["date", "close", "volume"])
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d["close"] = pd.to_numeric(d["close"], errors="coerce").abs()
    if "volume" in d.columns:
        d["volume"] = pd.to_numeric(d["volume"], errors="coerce").abs()
    else:
        d["volume"] = np.nan
    d = d.dropna(subset=["date", "close"])
    d = d[d["close"] > 0].sort_values("date")
    d = d.drop_duplicates(subset=["date"], keep="last")
    if as_of_date is not None:
        cutoff = pd.to_datetime(as_of_date, errors="coerce")
        if not pd.isna(cutoff):
            d = d[d["date"] <= cutoff]
    return d.reset_index(drop=True)


def _period_return_pct(frame: pd.DataFrame, window: int) -> float | None:
    if window <= 0 or len(frame) < window + 1:
        return None
    base = safe_float(frame["close"].iloc[-(window + 1)])
    latest = safe_float(frame["close"].iloc[-1])
    if base is None or latest is None or base <= 0:
        return None
    return float((latest / base - 1.0) * 100.0)


def _relative_volume_ratio(
    frame: pd.DataFrame,
    *,
    short_window: int,
    base_window: int,
) -> float | None:
    if short_window <= 0 or base_window <= 0 or len(frame) < base_window:
        return None
    volumes = pd.to_numeric(frame["volume"], errors="coerce").tail(base_window)
    if int(volumes.notna().sum()) < base_window:
        return None
    base = safe_float(volumes.mean())
    recent = safe_float(volumes.tail(short_window).mean())
    if base is None or recent is None or base <= 0:
        return None
    return float(recent / base)


def compute_volume_confirmation_score(volume_ratio: float | None) -> float:
    """Return the existing quality-shaped 0..100 volume confirmation score."""
    ratio = safe_float(volume_ratio)
    if ratio is None or ratio < 0.5 or ratio > 3.0:
        return 0.0
    ideal = 1.2
    distance = ideal - 0.5 if ratio <= ideal else 3.0 - ideal
    if distance <= 0:
        return 0.0
    return round(_clamp_score((1.0 - abs(ratio - ideal) / distance) * 100.0), 1)


def compute_leader_confidence_score(
    leadership_scores: dict[str, float | None],
) -> float | None:
    """Score leader separation and usable industry sample; it is not a probability."""
    ranked = sorted(
        (float(score) for score in leadership_scores.values() if safe_float(score) is not None),
        reverse=True,
    )
    if len(ranked) < 2:
        return None
    sample_score = min(100.0, len(ranked) / 8.0 * 100.0)
    separation_score = min(100.0, max(0.0, ranked[0] - ranked[1]) * 5.0)
    return round(sample_score * 0.4 + separation_score * 0.6, 1)


def _percentile_scores(values: dict[str, float | None]) -> dict[str, float | None]:
    valid = {key: float(value) for key, value in values.items() if safe_float(value) is not None}
    if not valid:
        return {key: None for key in values}
    series = pd.Series(valid, dtype=float)
    ranked = series.rank(method="average", pct=True) * 100.0
    return {
        key: (round(float(ranked[key]), 1) if key in ranked.index else None)
        for key in values
    }


def _weighted_score(parts: list[tuple[float | None, float]]) -> float | None:
    observed = [
        (float(value), max(0.0, float(weight)))
        for value, weight in parts
        if safe_float(value) is not None and float(weight) > 0
    ]
    total_weight = sum(weight for _, weight in observed)
    if total_weight <= 0:
        return None
    return round(
        _clamp_score(sum(value * weight for value, weight in observed) / total_weight),
        1,
    )


def _default_industry_assignment(meta: SymbolMeta) -> tuple[str, str]:
    try:
        from domains.rs.rs_industry_taxonomy import resolve_rs_industry

        assignment = resolve_rs_industry(meta)
        key = str(getattr(assignment, "key", "") or getattr(assignment, "rs_industry_key", "")).strip()
        label = str(getattr(assignment, "label", "") or getattr(assignment, "rs_industry_label", "")).strip()
        if key:
            return key, label or key
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        pass
    industry = str(meta.industry or "").strip()
    return (industry or "unclassified", industry or "미분류")


def compute_industry_momentum_groups(
    price_map: dict[str, pd.DataFrame],
    meta_map: dict[str, SymbolMeta],
    *,
    assignments: dict[str, tuple[str, str]] | None = None,
    config: IndustryMomentumConfig | None = None,
    as_of_date: object | None = None,
) -> list[RSGroupResult]:
    cfg = config or IndustryMomentumConfig()
    assignment_map: dict[str, tuple[str, str]] = {}
    grouped_codes: dict[str, list[str]] = {}
    group_labels: dict[str, str] = {}
    prepared: dict[str, pd.DataFrame] = {}
    stock_return_20d: dict[str, float | None] = {}
    stock_return_60d: dict[str, float | None] = {}
    volume_ratio: dict[str, float | None] = {}

    for code, raw_frame in price_map.items():
        meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
        key, label = (assignments or {}).get(code, _default_industry_assignment(meta))
        key = str(key or "unclassified").strip() or "unclassified"
        label = str(label or key).strip() or key
        assignment_map[code] = (key, label)
        grouped_codes.setdefault(key, []).append(code)
        group_labels[key] = label
        frame = _prep_industry_frame(raw_frame, as_of_date=as_of_date)
        prepared[code] = frame
        stock_return_20d[code] = _period_return_pct(frame, cfg.return_window_short)
        stock_return_60d[code] = _period_return_pct(frame, cfg.return_window_long)
        volume_ratio[code] = _relative_volume_ratio(
            frame,
            short_window=cfg.volume_short_window,
            base_window=cfg.volume_base_window,
        )

    eligible_groups: set[str] = set()
    industry_return_20d: dict[str, float | None] = {}
    industry_return_60d: dict[str, float | None] = {}
    industry_breadth_20d: dict[str, float | None] = {}
    for group_key, codes in grouped_codes.items():
        valid_20 = [stock_return_20d[code] for code in codes if stock_return_20d[code] is not None]
        valid_60 = [stock_return_60d[code] for code in codes if stock_return_60d[code] is not None]
        if len(codes) >= cfg.min_group_size and len(valid_20) >= cfg.min_group_size and len(valid_60) >= cfg.min_group_size:
            eligible_groups.add(group_key)
            industry_return_20d[group_key] = float(np.median(valid_20))
            industry_return_60d[group_key] = float(np.median(valid_60))
            industry_breadth_20d[group_key] = float(sum(value > 0 for value in valid_20) / len(valid_20) * 100.0)
        else:
            industry_return_20d[group_key] = None
            industry_return_60d[group_key] = None
            industry_breadth_20d[group_key] = None

    industry_short_rank = _percentile_scores(industry_return_20d)
    industry_long_rank = _percentile_scores(industry_return_60d)
    breadth_rank = _percentile_scores(industry_breadth_20d)
    industry_scores = {
        group_key: _weighted_score(
            [
                (industry_short_rank[group_key], cfg.industry_short_weight),
                (industry_long_rank[group_key], cfg.industry_long_weight),
                (breadth_rank[group_key], cfg.industry_breadth_weight),
            ]
        )
        if group_key in eligible_groups
        else None
        for group_key in grouped_codes
    }

    results: list[RSGroupResult] = []
    for group_key in sorted(grouped_codes):
        codes = sorted(grouped_codes[group_key])
        label = group_labels[group_key]
        if group_key not in eligible_groups:
            notes = [f"group_too_small({len(codes)})"] if len(codes) < cfg.min_group_size else ["insufficient_rows"]
            items = [
                RSItem(
                    code=code,
                    name=(meta_map.get(code) or SymbolMeta(code=code, name=code)).name,
                    group_key=group_key,
                    leader_code=None,
                    leader_name=None,
                    rs_value=stock_return_20d[code],
                    rs_gap=None,
                    similarity=None,
                    trend_score=None,
                    total_score=None,
                    rs_model_version=INDUSTRY_MOMENTUM_MODEL_VERSION,
                    rs_industry_key=group_key,
                    rs_industry_label=label,
                    stock_return_20d=stock_return_20d[code],
                    stock_return_60d=stock_return_60d[code],
                    volume_ratio_5_20=volume_ratio[code],
                    volume_confirmation_score=compute_volume_confirmation_score(volume_ratio[code]),
                    notes=notes,
                )
                for code in codes
            ]
            results.append(RSGroupResult(group_key=group_key, leader_code=None, leader_name=None, items=items, notes=notes))
            continue

        short_ranks = _percentile_scores({code: stock_return_20d[code] for code in codes})
        long_ranks = _percentile_scores({code: stock_return_60d[code] for code in codes})
        leadership_scores: dict[str, float | None] = {}
        for code in codes:
            leadership_scores[code] = _weighted_score(
                [
                    (short_ranks[code], cfg.stock_short_weight),
                    (long_ranks[code], cfg.stock_long_weight),
                    (compute_volume_confirmation_score(volume_ratio[code]), cfg.stock_volume_weight),
                ]
            )
        valid_leadership = {code: score for code, score in leadership_scores.items() if score is not None}
        leader_confidence = compute_leader_confidence_score(leadership_scores)
        leader_code = max(
            valid_leadership,
            key=lambda code: (
                float(valid_leadership[code] or 0.0),
                float(stock_return_20d[code] or float("-inf")),
                code,
            ),
        )
        leader_name = (meta_map.get(leader_code) or SymbolMeta(code=leader_code, name=leader_code)).name
        items: list[RSItem] = []
        for code in codes:
            meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
            leadership = leadership_scores[code]
            final_score = _weighted_score(
                [
                    (industry_scores[group_key], cfg.final_industry_weight),
                    (leadership, cfg.final_stock_weight),
                ]
            )
            breadth = industry_breadth_20d[group_key]
            volume_score = compute_volume_confirmation_score(volume_ratio[code])
            items.append(
                RSItem(
                    code=code,
                    name=meta.name,
                    group_key=group_key,
                    leader_code=leader_code,
                    leader_name=leader_name,
                    rs_value=stock_return_20d[code],
                    rs_gap=None,
                    similarity=None,
                    trend_score=None,
                    total_score=final_score,
                    is_leader=code == leader_code,
                    is_laggard_candidate=False,
                    rs_model_version=INDUSTRY_MOMENTUM_MODEL_VERSION,
                    rs_industry_key=group_key,
                    rs_industry_label=label,
                    industry_momentum_score=industry_scores[group_key],
                    stock_leadership_score=leadership,
                    industry_return_20d=industry_return_20d[group_key],
                    industry_return_60d=industry_return_60d[group_key],
                    stock_return_20d=stock_return_20d[code],
                    stock_return_60d=stock_return_60d[code],
                    industry_breadth_20d=industry_breadth_20d[group_key],
                    volume_ratio_5_20=volume_ratio[code],
                    volume_confirmation_score=volume_score,
                    leader_confidence=leader_confidence,
                    notes=["leader"] if code == leader_code else [],
                )
            )
        results.append(RSGroupResult(group_key=group_key, leader_code=leader_code, leader_name=leader_name, items=items))
    return results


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


def _compute_legacy_rs_groups(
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


def compute_rs_groups(
    price_map: dict[str, pd.DataFrame],
    meta_map: dict[str, SymbolMeta],
    config: LaggardConfig | None = None,
    *,
    model_version: str = LEGACY_RS_MODEL_VERSION,
    industry_config: IndustryMomentumConfig | None = None,
    as_of_date: object | None = None,
) -> list[RSGroupResult]:
    if model_version == INDUSTRY_MOMENTUM_MODEL_VERSION:
        return compute_industry_momentum_groups(
            price_map,
            meta_map,
            config=industry_config,
            as_of_date=as_of_date,
        )
    return _compute_legacy_rs_groups(price_map, meta_map, config=config)
