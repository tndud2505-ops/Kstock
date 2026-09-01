from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from statistics import median
from typing import Any, Callable

import numpy as np
import pandas as pd

from domains.anomaly.scoring_policy import (
    ANOMALY_RISK_SCORING_VERSION,
    compute_anomaly_risk_penalty,
    compute_anomaly_risk_score,
    normalize_anomaly_score_parameters,
    normalize_anomaly_risk_weights,
)
from domains.recommendation.scoring_logic_domain import compute_quality_score
from domains.rs.rs_logic_domain import (
    INDUSTRY_MOMENTUM_MODEL_VERSION,
    LEGACY_RS_MODEL_VERSION,
    compute_rs_follow_score,
)
from domains.rs.rs_model_policy import load_rs_model_policy
from shared.testing.strategy_replay import ReplayResult, ReplayRow, replay_dataframe


WINDOW_BARS: dict[str, int] = {
    "1m": 21,
    "3m": 63,
    "6m": 126,
    "1y": 252,
}

WINDOW_LABELS: dict[str, str] = {
    "1m": "1개월",
    "3m": "3개월",
    "6m": "6개월",
    "1y": "1년",
}

SCORE_PRESET_WEIGHTS: dict[str, dict[str, float]] = {
    "default": {"rs": 50.0, "chart": 35.0, "quality": 15.0},
    "rs_focus": {"rs": 65.0, "chart": 25.0, "quality": 10.0},
    "chart_focus": {"rs": 35.0, "chart": 50.0, "quality": 15.0},
    "stability": {"rs": 40.0, "chart": 30.0, "quality": 30.0},
}
DEFAULT_QUALITY_WEIGHTS: dict[str, float] = {
    "atr": 25.0,
    "gap20": 25.0,
    "gap60": 25.0,
    "vol_ratio": 25.0,
}
DEFAULT_RS_SCORE_PARAMETERS: dict[str, float] = {
    "gap_weight": 70.0,
    "similarity_weight": 30.0,
    "score_max": 100.0,
}
DEFAULT_SCORE_PRESET = "default"
ACTIONABLE_MIN_TOTAL_SCORE = 55.0
MIN_TOTAL_SCORE_LOWER_BOUND = 50.0
MIN_TOTAL_SCORE_UPPER_BOUND = 70.0

_ACTIONABLE_SETUPS = {"pullback", "breakout", "rebound"}
_TOP_N_MIN = 1
_TOP_N_MAX = 30
_DEFAULT_TOP_N = 5
_BASE_SCHEMA_VERSION = 6
_SIMULATION_LOGIC_VERSION = "shortterm-pit-next-open-v1"
_RS_SCORING_VERSION = LEGACY_RS_MODEL_VERSION
_RS_CANDIDATE_SCORING_VERSION = INDUSTRY_MOMENTUM_MODEL_VERSION
_UNIVERSE_ID = "public_scan_common_equity_v1"
_SIMULATION_WARMUP_BARS = 120


@dataclass(frozen=True)
class _SymbolMeta:
    code: str
    name: str
    group_key: str
    rs_score: float
    rs_industry_key: str = "other"


@dataclass(frozen=True)
class _SignalCandidate:
    code: str
    name: str
    group_key: str
    date: str
    entry_score: float
    trade_setup: str
    close: float
    high: float
    low: float
    stop_loss: float | None
    target_1: float | None


@dataclass(frozen=True)
class _OpenTrade:
    code: str
    name: str
    group_key: str
    setup: str
    signal_date: str
    entry_date: str
    entry_index: int
    entry_price: float
    entry_score: float
    stop_loss: float | None
    target_1: float | None


@dataclass(frozen=True)
class _Trade:
    model: str
    code: str
    name: str
    group_key: str
    setup: str
    signal_date: str
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    return_pct: float
    hold_days: int
    exit_reason: str
    entry_score: float
    entry_index: int
    exit_index: int


@dataclass(frozen=True)
class _ScoreConfig:
    preset: str
    main_weights: dict[str, float]
    quality_weights: dict[str, float]
    rs_score_parameters: dict[str, float]


def _safe_float(value: Any) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not pd.notna(numeric):
        return None
    return float(numeric)


def _bar_high(row: ReplayRow) -> float:
    return float(row.high if row.high is not None else row.close)


def _bar_low(row: ReplayRow) -> float:
    return float(row.low if row.low is not None else row.close)


def _normalize_top_n(value: int | None) -> int:
    try:
        parsed = int(value or _DEFAULT_TOP_N)
    except (TypeError, ValueError):
        parsed = _DEFAULT_TOP_N
    return max(_TOP_N_MIN, min(_TOP_N_MAX, parsed))


def _normalize_min_total_score(value: float | None) -> float:
    if value is None:
        return ACTIONABLE_MIN_TOTAL_SCORE
    return round(
        _clamp_score(
            value,
            min_value=MIN_TOTAL_SCORE_LOWER_BOUND,
            max_value=MIN_TOTAL_SCORE_UPPER_BOUND,
        ),
        2,
    )


def _normalize_window(value: str | None) -> str:
    text = str(value or "1m").strip().lower()
    return text if text in WINDOW_BARS else "1m"


def _normalize_industry(value: str | None) -> str:
    text = str(value or "all").strip()
    return text or "all"


def _normalize_date_token(value: str | None) -> str:
    text = str(value or "").strip()
    return text if len(text) == 8 and text.isdigit() else ""


def _clamp_score(value: Any, *, min_value: float = 0.0, max_value: float = 100.0) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = min_value
    return max(min_value, min(max_value, numeric))


def _normalize_weight_map(weights: dict[str, float]) -> dict[str, float]:
    cleaned = {key: max(0.0, float(value)) for key, value in weights.items()}
    total = sum(cleaned.values())
    if total <= 0.0:
        even = 100.0 / max(len(cleaned), 1)
        return {key: even for key in cleaned}
    return {key: (value / total) * 100.0 for key, value in cleaned.items()}


def _normalize_weight_fractions(weights: dict[str, float]) -> dict[str, float]:
    normalized = _normalize_weight_map(weights)
    return {key: value / 100.0 for key, value in normalized.items()}


def _normalize_score_preset(value: str | None) -> str:
    text = str(value or DEFAULT_SCORE_PRESET).strip().lower()
    return text if text in (set(SCORE_PRESET_WEIGHTS) | {"custom"}) else DEFAULT_SCORE_PRESET


def _resolve_score_config(
    *,
    score_preset: str | None,
    main_weights: dict[str, Any] | None = None,
    quality_weights: dict[str, Any] | None = None,
    rs_score_parameters: dict[str, Any] | None = None,
) -> _ScoreConfig:
    safe_preset = _normalize_score_preset(score_preset)
    preset_weights = SCORE_PRESET_WEIGHTS.get(safe_preset, SCORE_PRESET_WEIGHTS[DEFAULT_SCORE_PRESET])
    resolved_main = {
        "rs": _clamp_score((main_weights or {}).get("rs", preset_weights["rs"])),
        "chart": _clamp_score((main_weights or {}).get("chart", preset_weights["chart"])),
        "quality": _clamp_score((main_weights or {}).get("quality", preset_weights["quality"])),
    }
    resolved_quality = {
        "atr": _clamp_score((quality_weights or {}).get("atr", DEFAULT_QUALITY_WEIGHTS["atr"])),
        "gap20": _clamp_score((quality_weights or {}).get("gap20", DEFAULT_QUALITY_WEIGHTS["gap20"])),
        "gap60": _clamp_score((quality_weights or {}).get("gap60", DEFAULT_QUALITY_WEIGHTS["gap60"])),
        "vol_ratio": _clamp_score((quality_weights or {}).get("vol_ratio", DEFAULT_QUALITY_WEIGHTS["vol_ratio"])),
    }
    resolved_rs = {
        "gap_weight": _clamp_score(
            (rs_score_parameters or {}).get("gap_weight", DEFAULT_RS_SCORE_PARAMETERS["gap_weight"])
        ),
        "similarity_weight": _clamp_score(
            (rs_score_parameters or {}).get(
                "similarity_weight",
                DEFAULT_RS_SCORE_PARAMETERS["similarity_weight"],
            )
        ),
    }
    normalized_rs = _normalize_weight_map(resolved_rs)
    normalized_rs["score_max"] = _clamp_score(
        (rs_score_parameters or {}).get("score_max", DEFAULT_RS_SCORE_PARAMETERS["score_max"])
    )
    return _ScoreConfig(
        preset=safe_preset,
        main_weights=_normalize_weight_map(resolved_main),
        quality_weights=_normalize_weight_map(resolved_quality),
        rs_score_parameters=normalized_rs,
    )


def _is_recommendation_signal(row: ReplayRow) -> bool:
    if row.trade_side != "long":
        return False
    if row.trade_setup not in _ACTIONABLE_SETUPS:
        return False
    return True


def _build_symbol_meta(snapshot_rows: list[dict[str, Any]]) -> dict[str, _SymbolMeta]:
    by_code: dict[str, _SymbolMeta] = {}
    for raw in snapshot_rows:
        code = str(raw.get("code") or "").strip()
        if not code:
            continue
        raw_rs_score = _safe_float(raw.get("rs_score"))
        by_code[code] = _SymbolMeta(
            code=code,
            name=str(raw.get("name") or code),
            group_key=str(raw.get("group_key") or "other"),
            rs_score=float(raw_rs_score if raw_rs_score is not None else 60.0),
            rs_industry_key=str(raw.get("rs_industry_key") or raw.get("group_key") or "other"),
        )
    return by_code


def _normalized_close_series(df: pd.DataFrame) -> pd.Series:
    if not isinstance(df, pd.DataFrame) or df.empty or "date" not in df.columns or "close" not in df.columns:
        return pd.Series(dtype=float)
    normalized = pd.DataFrame(
        {
            "date": pd.to_datetime(df["date"].astype(str).str.strip(), format="%Y%m%d", errors="coerce"),
            "close": pd.to_numeric(df["close"], errors="coerce").abs(),
        }
    )
    normalized = normalized.dropna(subset=["date", "close"])
    normalized = normalized[normalized["close"] > 0].drop_duplicates(subset=["date"], keep="last")
    if normalized.empty:
        return pd.Series(dtype=float)
    return normalized.sort_values("date").set_index("date")["close"]


def _point_in_time_rs_components(
    *,
    daily_frames: dict[str, pd.DataFrame],
    symbol_meta: dict[str, _SymbolMeta],
    rs_window: int = 20,
    corr_lookback: int = 60,
) -> dict[str, dict[str, dict[str, float | None]]]:
    """Rebuild the existing group/laggard RS score at every historical close."""
    groups: dict[str, list[str]] = {}
    for code in daily_frames:
        meta = symbol_meta.get(code)
        if meta is None:
            continue
        groups.setdefault(meta.group_key or "other", []).append(code)

    components_by_code: dict[str, dict[str, dict[str, float | None]]] = {code: {} for code in daily_frames}
    for codes in groups.values():
        if len(codes) < 2:
            continue
        close_columns = {
            code: series
            for code in codes
            if not (series := _normalized_close_series(daily_frames[code])).empty
        }
        if len(close_columns) < 2:
            continue
        closes = pd.concat(close_columns, axis=1, join="outer").sort_index()
        for date_value in closes.index:
            eligible_codes = [
                str(code)
                for code in closes.columns
                if pd.notna(closes.at[date_value, code])
                and int(closes.loc[:date_value, code].notna().sum()) >= rs_window + 2
            ]
            if len(eligible_codes) < 2:
                continue
            aligned = closes.loc[:date_value, eligible_codes].dropna(how="any").tail(corr_lookback + 5)
            if len(aligned) < rs_window + 2:
                continue
            day_momentum = aligned.iloc[-1].divide(aligned.iloc[-(rs_window + 1)]).subtract(1.0).dropna()
            if day_momentum.empty:
                continue
            leader_code = max(
                (str(code) for code in day_momentum.index),
                key=lambda code: (float(day_momentum[code]), code),
            )
            leader_rs = float(day_momentum[leader_code])
            history = aligned.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
            date_token = date_value.strftime("%Y%m%d")

            # ``aligned`` contains only complete positive close rows, so every
            # return after the first row is finite. Compute all correlations
            # against the selected leader in one matrix operation instead of
            # rebuilding a two-column DataFrame for every symbol and date.
            # This keeps the point-in-time formula unchanged while avoiding
            # the dominant full-universe replay cost.
            history_values = history.iloc[1:].to_numpy(dtype=float, copy=False)
            column_codes = [str(code) for code in history.columns]
            leader_index = column_codes.index(leader_code)
            similarities = np.full(len(column_codes), np.nan, dtype=float)
            similarities[leader_index] = 1.0
            if history_values.shape[0] >= 8:
                centered = history_values - history_values.mean(axis=0, keepdims=True)
                leader_centered = centered[:, leader_index]
                leader_energy = float(np.dot(leader_centered, leader_centered))
                column_energy = np.sum(centered * centered, axis=0)
                denominator = np.sqrt(column_energy * leader_energy)
                numerator = np.sum(centered * leader_centered[:, None], axis=0)
                valid = denominator > 0.0
                np.divide(numerator, denominator, out=similarities, where=valid)
                similarities[leader_index] = 1.0

            for code_index, code in enumerate(day_momentum.index):
                safe_code = str(code)
                is_leader = safe_code == leader_code
                if is_leader:
                    similarity = 1.0
                    gap = 0.0
                else:
                    similarity_value = similarities[code_index]
                    similarity = (
                        float(similarity_value)
                        if np.isfinite(similarity_value)
                        else None
                    )
                    gap = float((leader_rs - float(day_momentum[safe_code])) * 100.0)
                score = compute_rs_follow_score(
                    rs_gap=gap,
                    similarity=similarity,
                    is_leader=is_leader,
                )
                components_by_code.setdefault(safe_code, {})[date_token] = {
                    "score": score,
                    "rs_gap": gap,
                    "similarity": similarity,
                }
    return components_by_code


def _point_in_time_rs_scores(
    *,
    daily_frames: dict[str, pd.DataFrame],
    symbol_meta: dict[str, _SymbolMeta],
    rs_window: int = 20,
    corr_lookback: int = 60,
) -> dict[str, dict[str, float]]:
    components = _point_in_time_rs_components(
        daily_frames=daily_frames,
        symbol_meta=symbol_meta,
        rs_window=rs_window,
        corr_lookback=corr_lookback,
    )
    return {
        code: {
            date: float(values.get("score") or 0.0)
            for date, values in rows.items()
        }
        for code, rows in components.items()
    }


def _slice_window_rows(rows: list[ReplayRow], *, bars: int) -> list[ReplayRow]:
    if len(rows) <= bars:
        return list(rows)
    return list(rows[-bars:])


def _slice_daily_history(
    df: pd.DataFrame,
    *,
    bars: int,
    warmup_bars: int = _SIMULATION_WARMUP_BARS,
    buffer_bars: int = 16,
) -> pd.DataFrame:
    if df is None or len(df) == 0:
        return df
    needed = max(int(bars) + int(warmup_bars) + int(buffer_bars), int(warmup_bars) + 20)
    if len(df) <= needed:
        return df.copy()
    return df.iloc[-needed:].copy()


def _load_replays(
    *,
    snapshot_rows: list[dict[str, Any]],
    load_daily_df: Callable[[str], pd.DataFrame],
    bars: int,
    active_rs_model_version: str = LEGACY_RS_MODEL_VERSION,
) -> tuple[dict[str, _SymbolMeta], dict[str, ReplayResult]]:
    symbol_meta = _build_symbol_meta(snapshot_rows)
    daily_frames: dict[str, pd.DataFrame] = {}
    for code in symbol_meta:
        df = load_daily_df(code)
        if df is None or len(df) == 0:
            continue
        daily_frames[code] = _slice_daily_history(df, bars=bars)
    rs_components_by_code = _point_in_time_rs_components(
        daily_frames=daily_frames,
        symbol_meta=symbol_meta,
    )
    industry_components_by_code = _point_in_time_industry_momentum_components(
        daily_frames=daily_frames,
        symbol_meta=symbol_meta,
    )
    replays: dict[str, ReplayResult] = {}
    for code, meta in symbol_meta.items():
        sliced_df = daily_frames.get(code)
        if sliced_df is None or len(sliced_df) == 0:
            continue
        components_by_date = rs_components_by_code.get(code, {})
        replay = replay_dataframe(
            df=sliced_df,
            code=code,
            name=meta.name,
            group_key=meta.group_key,
            rs_score=meta.rs_score,
            rs_scores_by_date={
                date: values.get("score")
                for date, values in components_by_date.items()
            },
            rs_gaps_by_date={
                date: values.get("rs_gap")
                for date, values in components_by_date.items()
            },
            rs_similarities_by_date={
                date: values.get("similarity")
                for date, values in components_by_date.items()
            },
            industry_components_by_date=industry_components_by_code.get(code, {}),
            active_rs_model_version=active_rs_model_version,
            warmup_bars=_SIMULATION_WARMUP_BARS,
        )
        window_rows = _slice_window_rows(list(replay.rows), bars=bars)
        if not window_rows:
            continue
        replays[code] = ReplayResult(code=replay.code, name=replay.name, rows=window_rows)
    return symbol_meta, replays


def _iter_dates(replays: dict[str, ReplayResult]) -> list[str]:
    dates = sorted({row.date for replay in replays.values() for row in replay.rows})
    return dates


def _build_row_maps(replays: dict[str, ReplayResult]) -> dict[str, dict[str, ReplayRow]]:
    return {
        code: {row.date: row for row in replay.rows}
        for code, replay in replays.items()
    }


def _normalized_industry_metrics(df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty or "date" not in df.columns or "close" not in df.columns:
        return pd.DataFrame(columns=["return_20d", "return_60d", "volume_ratio"])
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(df["date"].astype(str).str.strip(), format="%Y%m%d", errors="coerce"),
            "close": pd.to_numeric(df["close"], errors="coerce").abs(),
            "volume": pd.to_numeric(
                df["volume"] if "volume" in df.columns else pd.Series(index=df.index, dtype=float),
                errors="coerce",
            ).abs(),
        }
    )
    frame = frame.dropna(subset=["date", "close"])
    frame = frame[frame["close"] > 0].drop_duplicates(subset=["date"], keep="last").sort_values("date")
    if frame.empty:
        return pd.DataFrame(columns=["return_20d", "return_60d", "volume_ratio"])
    frame = frame.set_index("date")
    return pd.DataFrame(
        {
            "return_20d": frame["close"].divide(frame["close"].shift(20)).subtract(1.0).multiply(100.0),
            "return_60d": frame["close"].divide(frame["close"].shift(60)).subtract(1.0).multiply(100.0),
            "volume_ratio": frame["volume"].rolling(5, min_periods=5).mean().divide(
                frame["volume"].rolling(20, min_periods=20).mean()
            ),
        }
    ).replace([np.inf, -np.inf], np.nan)


def _volume_confirmation_frame(values: pd.DataFrame) -> pd.DataFrame:
    lower_distance = 1.2 - 0.5
    upper_distance = 3.0 - 1.2
    score = pd.DataFrame(0.0, index=values.index, columns=values.columns)
    lower = values.ge(0.5) & values.le(1.2)
    upper = values.gt(1.2) & values.le(3.0)
    score = score.mask(lower, (1.0 - values.sub(1.2).abs().divide(lower_distance)) * 100.0)
    score = score.mask(upper, (1.0 - values.sub(1.2).abs().divide(upper_distance)) * 100.0)
    return score.clip(lower=0.0, upper=100.0).round(4)


def _point_in_time_industry_momentum_components(
    *,
    daily_frames: dict[str, pd.DataFrame],
    symbol_meta: dict[str, _SymbolMeta],
    min_group_size: int = 3,
) -> dict[str, dict[str, dict[str, float | str | None]]]:
    """Build lookahead-free candidate scores from date-local industry cross-sections."""
    metrics_by_code = {
        code: _normalized_industry_metrics(frame)
        for code, frame in daily_frames.items()
        if code in symbol_meta
    }
    groups: dict[str, list[str]] = {}
    for code in metrics_by_code:
        groups.setdefault(symbol_meta[code].rs_industry_key or "other", []).append(code)

    group_frames: dict[str, dict[str, pd.DataFrame | pd.Series]] = {}
    industry_short_raw: dict[str, pd.Series] = {}
    industry_long_raw: dict[str, pd.Series] = {}
    industry_breadth_raw: dict[str, pd.Series] = {}
    for group_key, codes in groups.items():
        if len(codes) < min_group_size:
            continue
        r20 = pd.concat(
            {code: metrics_by_code[code]["return_20d"] for code in codes},
            axis=1,
            join="outer",
        ).sort_index()
        r60 = pd.concat(
            {code: metrics_by_code[code]["return_60d"] for code in codes},
            axis=1,
            join="outer",
        ).reindex(r20.index)
        vol = pd.concat(
            {code: metrics_by_code[code]["volume_ratio"] for code in codes},
            axis=1,
            join="outer",
        ).reindex(r20.index)
        valid = (r20.notna().sum(axis=1) >= min_group_size) & (r60.notna().sum(axis=1) >= min_group_size)
        short_median = r20.median(axis=1).where(valid)
        long_median = r60.median(axis=1).where(valid)
        breadth = r20.gt(0).sum(axis=1).divide(r20.notna().sum(axis=1)).multiply(100.0).where(valid)
        group_frames[group_key] = {"r20": r20, "r60": r60, "vol": vol, "valid": valid}
        industry_short_raw[group_key] = short_median
        industry_long_raw[group_key] = long_median
        industry_breadth_raw[group_key] = breadth

    if not group_frames:
        return {code: {} for code in daily_frames}
    industry_short = pd.concat(industry_short_raw, axis=1).rank(axis=1, method="average", pct=True).multiply(100.0).round(1)
    industry_long = pd.concat(industry_long_raw, axis=1).rank(axis=1, method="average", pct=True).multiply(100.0).round(1)
    breadth_rank = pd.concat(industry_breadth_raw, axis=1).rank(axis=1, method="average", pct=True).multiply(100.0).round(1)
    industry_score = industry_short.multiply(0.5).add(industry_long.multiply(0.3), fill_value=0.0).add(
        breadth_rank.multiply(0.2), fill_value=0.0
    ).round(1)

    output: dict[str, dict[str, dict[str, float | str | None]]] = {code: {} for code in daily_frames}
    for group_key, frames in group_frames.items():
        r20 = frames["r20"]
        r60 = frames["r60"]
        vol = frames["vol"]
        assert isinstance(r20, pd.DataFrame) and isinstance(r60, pd.DataFrame) and isinstance(vol, pd.DataFrame)
        short_rank = r20.rank(axis=1, method="average", pct=True).multiply(100.0).round(1)
        long_rank = r60.rank(axis=1, method="average", pct=True).multiply(100.0).round(1)
        volume_score = _volume_confirmation_frame(vol).round(1)
        leadership = short_rank.multiply(0.60).add(long_rank.multiply(0.25), fill_value=0.0).add(
            volume_score.multiply(0.15), fill_value=0.0
        ).round(1)
        leader_confidence = leadership.apply(
            lambda values: (
                round(
                    min(100.0, int(values.notna().sum()) / 8.0 * 100.0) * 0.4
                    + min(
                        100.0,
                        max(
                            0.0,
                            float(values.dropna().nlargest(2).iloc[0])
                            - float(values.dropna().nlargest(2).iloc[1]),
                        ) * 5.0,
                    ) * 0.6,
                    1,
                )
                if int(values.notna().sum()) >= 2
                else np.nan
            ),
            axis=1,
        )
        group_score = industry_score[group_key].reindex(leadership.index)
        final_score = leadership.multiply(0.40).add(group_score.multiply(0.60), axis=0).round(1)
        breadth = industry_breadth_raw[group_key].reindex(leadership.index)
        for code in leadership.columns:
            for date_value, score_value in final_score[code].dropna().items():
                r20_value = _safe_float(r20.at[date_value, code])
                r60_value = _safe_float(r60.at[date_value, code])
                if r20_value is None or r60_value is None:
                    continue
                volume_value = _safe_float(volume_score.at[date_value, code]) or 0.0
                breadth_value = _safe_float(breadth.at[date_value])
                output.setdefault(str(code), {})[date_value.strftime("%Y%m%d")] = {
                    "rs_model_version": _RS_CANDIDATE_SCORING_VERSION,
                    "rs_industry_key": group_key,
                    "score": round(float(score_value), 4),
                    "industry_momentum_score": round(float(group_score.at[date_value]), 4),
                    "stock_leadership_score": round(float(leadership.at[date_value, code]), 4),
                    "industry_return_20d": _safe_float(industry_short_raw[group_key].at[date_value]),
                    "industry_return_60d": _safe_float(industry_long_raw[group_key].at[date_value]),
                    "stock_return_20d": r20_value,
                    "stock_return_60d": r60_value,
                    "industry_breadth_20d": breadth_value,
                    "volume_confirmation_score": volume_value,
                    "leader_confidence": _safe_float(leader_confidence.at[date_value]),
                }
    return output


def _custom_quality_score(row: ReplayRow, weights: dict[str, float]) -> float:
    volume_weight = (
        0.0
        if row.rs_model_version == INDUSTRY_MOMENTUM_MODEL_VERSION
        else float(weights.get("vol_ratio", 0.0))
    )
    return compute_quality_score(
        atr=_safe_float(row.atr),
        gap20=_safe_float(row.gap20),
        gap60=_safe_float(row.gap60),
        vol_ratio=_safe_float(row.vol_ratio),
        parameters={
            "atr_weight": float(weights.get("atr", 0.0)),
            "gap20_weight": float(weights.get("gap20", 0.0)),
            "gap60_weight": float(weights.get("gap60", 0.0)),
            "volume_weight": volume_weight,
        },
    )


def _simulation_entry_score(row: ReplayRow, meta: _SymbolMeta, score_config: _ScoreConfig) -> float:
    fractions = _normalize_weight_fractions(score_config.main_weights)
    rs_gap = _safe_float(row.rs_gap)
    similarity = _safe_float(row.similarity)
    rs_score = (
        _safe_float(row.rs_score)
        if row.rs_model_version == INDUSTRY_MOMENTUM_MODEL_VERSION
        else
        compute_rs_follow_score(
            rs_gap=rs_gap,
            similarity=similarity,
            gap_weight=score_config.rs_score_parameters["gap_weight"],
            similarity_weight=score_config.rs_score_parameters["similarity_weight"],
            score_max=score_config.rs_score_parameters["score_max"],
        )
        if rs_gap is not None and similarity is not None
        else _safe_float(row.rs_score)
    )
    quality_score = _safe_float(row.quality_score)
    resolved_quality_score = (
        quality_score
        if quality_score is not None and score_config.preset == DEFAULT_SCORE_PRESET
        else _custom_quality_score(row, score_config.quality_weights)
    )
    return round(
        float(rs_score if rs_score is not None else 0.0) * fractions["rs"]
        + float(row.pattern_score or 0.0) * fractions["chart"]
        + float(resolved_quality_score or 0.0) * fractions["quality"],
        4,
    )


def _normalized_anomaly_history_by_code(
    value: dict[str, list[dict[str, Any]]] | None,
) -> dict[str, dict[str, dict[str, Any]]]:
    normalized: dict[str, dict[str, dict[str, Any]]] = {}
    for raw_code, rows in (value or {}).items():
        code = str(raw_code or "").strip()
        if not code or not isinstance(rows, list):
            continue
        by_date: dict[str, dict[str, Any]] = {}
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            date = _normalize_date_token(str(raw.get("date") or "").replace("-", ""))
            if not date:
                continue
            by_date[date] = dict(raw)
        if by_date:
            normalized[code] = by_date
    return normalized


def _anomaly_penalty_for_signal(
    *,
    code: str,
    date: str,
    anomaly_history: dict[str, dict[str, dict[str, Any]]],
    anomaly_risk_weights: dict[str, float],
    anomaly_score_parameters: dict[str, Any],
) -> float:
    observation = anomaly_history.get(code, {}).get(date)
    if not observation:
        return 0.0
    integrated = compute_anomaly_risk_score(
        short_trade_ratio=observation.get("short_trade_ratio"),
        short_trade_ratio_5d=observation.get("short_trade_ratio_5d"),
        short_trade_ratio_20d=observation.get("short_trade_ratio_20d"),
        loan_change_5d_pct=observation.get("loan_change_5d_pct"),
        parameters=anomaly_score_parameters,
    )
    return compute_anomaly_risk_penalty(
        anomaly_risk_score=integrated.get("anomaly_risk_score"),
        weights=anomaly_risk_weights,
        horizon="shortterm",
    )


def _resolve_date_range(
    dates: list[str],
    *,
    window: str,
    start_date: str | None,
    end_date: str | None,
) -> tuple[str, str]:
    if not dates:
        return "", ""
    safe_window = _normalize_window(window)
    default_start = dates[max(0, len(dates) - WINDOW_BARS[safe_window])]
    default_end = dates[-1]
    requested_start = _normalize_date_token(start_date) or default_start
    requested_end = _normalize_date_token(end_date) or default_end
    if requested_start > requested_end:
        requested_start, requested_end = requested_end, requested_start

    start_index = next((index for index, date in enumerate(dates) if date >= requested_start), 0)
    end_index = next((index for index in range(len(dates) - 1, -1, -1) if dates[index] <= requested_end), len(dates) - 1)
    if start_index > end_index:
        start_index, end_index = end_index, start_index
    return dates[start_index], dates[end_index]


def _slice_replays_by_date_range(
    replays: dict[str, ReplayResult],
    *,
    start_date: str,
    end_date: str,
) -> dict[str, ReplayResult]:
    sliced: dict[str, ReplayResult] = {}
    for code, replay in replays.items():
        rows = [row for row in replay.rows if start_date <= row.date <= end_date]
        if not rows:
            continue
        sliced[code] = ReplayResult(code=replay.code, name=replay.name, rows=rows)
    return sliced


def _build_selected_candidates(
    *,
    replays: dict[str, ReplayResult],
    symbol_meta: dict[str, _SymbolMeta],
    top_n: int,
    industry: str,
    score_config: _ScoreConfig,
    min_total_score: float,
    anomaly_history: dict[str, dict[str, dict[str, Any]]] | None = None,
    anomaly_risk_weights: dict[str, float] | None = None,
    anomaly_score_parameters: dict[str, Any] | None = None,
) -> dict[str, dict[str, _SignalCandidate]]:
    resolved_anomaly_history = anomaly_history or {}
    resolved_anomaly_weights = normalize_anomaly_risk_weights(anomaly_risk_weights)
    resolved_anomaly_parameters = normalize_anomaly_score_parameters(anomaly_score_parameters)
    selected_by_date: dict[str, dict[str, _SignalCandidate]] = {}
    for code, replay in replays.items():
        meta = symbol_meta.get(code)
        if meta is None:
            continue
        if industry != "all" and meta.group_key != industry:
            continue
        for row in replay.rows:
            if not _is_recommendation_signal(row):
                continue
            day_candidates = selected_by_date.setdefault(row.date, {})
            entry_score = round(
                _simulation_entry_score(row, meta, score_config)
                - _anomaly_penalty_for_signal(
                    code=code,
                    date=row.date,
                    anomaly_history=resolved_anomaly_history,
                    anomaly_risk_weights=resolved_anomaly_weights,
                    anomaly_score_parameters=resolved_anomaly_parameters,
                ),
                4,
            )
            if entry_score < min_total_score:
                continue
            day_candidates[code] = _SignalCandidate(
                code=code,
                name=meta.name,
                group_key=meta.group_key,
                date=row.date,
                entry_score=entry_score,
                trade_setup=str(row.trade_setup or "none"),
                close=float(row.close),
                high=_bar_high(row),
                low=_bar_low(row),
                stop_loss=_safe_float(row.stop_loss),
                target_1=_safe_float(row.target_1),
            )

    trimmed: dict[str, dict[str, _SignalCandidate]] = {}
    for date, candidates in selected_by_date.items():
        ranked = sorted(
            candidates.values(),
            key=lambda item: (-item.entry_score, item.code),
        )[:top_n]
        trimmed[date] = {item.code: item for item in ranked}
    return trimmed


def _close_trade(
    *,
    model: str,
    open_trade: _OpenTrade,
    exit_date: str,
    exit_index: int,
    exit_price: float,
    exit_reason: str,
) -> _Trade:
    hold_days = max(1, exit_index - open_trade.entry_index)
    return_pct = ((float(exit_price) / float(open_trade.entry_price)) - 1.0) * 100.0 if open_trade.entry_price else 0.0
    return _Trade(
        model=model,
        code=open_trade.code,
        name=open_trade.name,
        group_key=open_trade.group_key,
        setup=open_trade.setup,
        signal_date=open_trade.signal_date,
        entry_date=open_trade.entry_date,
        exit_date=exit_date,
        entry_price=round(float(open_trade.entry_price), 4),
        exit_price=round(float(exit_price), 4),
        return_pct=round(return_pct, 4),
        hold_days=hold_days,
        exit_reason=exit_reason,
        entry_score=round(float(open_trade.entry_score), 4),
        entry_index=open_trade.entry_index,
        exit_index=exit_index,
    )


def _simulate_lifecycle_trades(
    *,
    dates: list[str],
    row_maps: dict[str, dict[str, ReplayRow]],
    selected_by_date: dict[str, dict[str, _SignalCandidate]],
) -> list[_Trade]:
    trades: list[_Trade] = []
    active: dict[str, _OpenTrade] = {}
    pending_entries: dict[str, _SignalCandidate] = {}
    pending_exits: set[str] = set()
    for date_index, date in enumerate(dates):
        for code in sorted(list(pending_exits)):
            open_trade = active.get(code)
            row = row_maps.get(code, {}).get(date)
            if open_trade is None:
                pending_exits.discard(code)
                continue
            if row is None:
                continue
            trades.append(
                _close_trade(
                    model="recommendation_lifecycle",
                    open_trade=active.pop(code),
                    exit_date=date,
                    exit_index=date_index,
                    exit_price=float(row.open if row.open is not None else row.close),
                    exit_reason="signal_clear",
                )
            )
            pending_exits.discard(code)

        entries_for_today = pending_entries
        pending_entries = {}
        for code, candidate in entries_for_today.items():
            if code in active:
                continue
            row = row_maps.get(code, {}).get(date)
            if row is None or row.open is None or float(row.open) <= 0.0:
                pending_entries[code] = candidate
                continue
            active[code] = _OpenTrade(
                code=candidate.code,
                name=candidate.name,
                group_key=candidate.group_key,
                setup=candidate.trade_setup,
                signal_date=candidate.date,
                entry_date=date,
                entry_index=date_index,
                entry_price=float(row.open),
                entry_score=float(candidate.entry_score),
                stop_loss=candidate.stop_loss,
                target_1=candidate.target_1,
            )

        selected = selected_by_date.get(date, {})
        selected_codes = set(selected)

        for code in sorted(active):
            if code in selected_codes:
                continue
            pending_exits.add(code)

        for code, candidate in selected.items():
            if code in active:
                continue
            pending_entries[code] = candidate

    if dates:
        last_date = dates[-1]
        last_index = len(dates) - 1
        for code in sorted(list(active)):
            row = row_maps.get(code, {}).get(last_date)
            if row is None:
                continue
            trades.append(
                _close_trade(
                    model="recommendation_lifecycle",
                    open_trade=active.pop(code),
                    exit_date=last_date,
                    exit_index=last_index,
                    exit_price=float(row.close),
                    exit_reason="window_end",
                )
            )
    return trades


def _simulate_plan_guard_trades(
    *,
    dates: list[str],
    row_maps: dict[str, dict[str, ReplayRow]],
    selected_by_date: dict[str, dict[str, _SignalCandidate]],
) -> list[_Trade]:
    trades: list[_Trade] = []
    active: dict[str, _OpenTrade] = {}
    awaiting_reset: set[str] = set()
    pending_entries: dict[str, _SignalCandidate] = {}
    pending_exits: set[str] = set()

    for date_index, date in enumerate(dates):
        for code in sorted(list(pending_exits)):
            open_trade = active.get(code)
            row = row_maps.get(code, {}).get(date)
            if open_trade is None:
                pending_exits.discard(code)
                continue
            if row is None:
                continue
            trades.append(
                _close_trade(
                    model="recommendation_plan_guard",
                    open_trade=active.pop(code),
                    exit_date=date,
                    exit_index=date_index,
                    exit_price=float(row.open if row.open is not None else row.close),
                    exit_reason="signal_clear",
                )
            )
            pending_exits.discard(code)

        entries_for_today = pending_entries
        pending_entries = {}
        for code, candidate in entries_for_today.items():
            if code in active or code in awaiting_reset:
                continue
            row = row_maps.get(code, {}).get(date)
            if row is None or row.open is None or float(row.open) <= 0.0:
                pending_entries[code] = candidate
                continue
            active[code] = _OpenTrade(
                code=candidate.code,
                name=candidate.name,
                group_key=candidate.group_key,
                setup=candidate.trade_setup,
                signal_date=candidate.date,
                entry_date=date,
                entry_index=date_index,
                entry_price=float(row.open),
                entry_score=float(candidate.entry_score),
                stop_loss=candidate.stop_loss,
                target_1=candidate.target_1,
            )

        selected = selected_by_date.get(date, {})
        selected_codes = set(selected)

        for code in sorted(list(active)):
            row = row_maps.get(code, {}).get(date)
            if row is None:
                continue
            open_trade = active.get(code)
            if open_trade is None:
                continue
            if open_trade.stop_loss is not None and _bar_low(row) <= float(open_trade.stop_loss):
                stop_price = float(open_trade.stop_loss)
                if row.open is not None and float(row.open) < stop_price:
                    stop_price = float(row.open)
                trades.append(
                    _close_trade(
                        model="recommendation_plan_guard",
                        open_trade=active.pop(code),
                        exit_date=date,
                        exit_index=date_index,
                        exit_price=stop_price,
                        exit_reason="stop_loss",
                    )
                )
                awaiting_reset.add(code)
                continue
            if open_trade.target_1 is not None and _bar_high(row) >= float(open_trade.target_1):
                target_price = float(open_trade.target_1)
                if row.open is not None and float(row.open) > target_price:
                    target_price = float(row.open)
                trades.append(
                    _close_trade(
                        model="recommendation_plan_guard",
                        open_trade=active.pop(code),
                        exit_date=date,
                        exit_index=date_index,
                        exit_price=target_price,
                        exit_reason="target_1",
                    )
                )
                awaiting_reset.add(code)

        for code in list(awaiting_reset):
            if code not in selected_codes:
                awaiting_reset.remove(code)

        for code in sorted(active):
            if code in selected_codes:
                continue
            pending_exits.add(code)

        for code, candidate in selected.items():
            if code in active or code in awaiting_reset:
                continue
            pending_entries[code] = candidate

    if dates:
        last_date = dates[-1]
        last_index = len(dates) - 1
        for code in sorted(list(active)):
            row = row_maps.get(code, {}).get(last_date)
            if row is None:
                continue
            trades.append(
                _close_trade(
                    model="recommendation_plan_guard",
                    open_trade=active.pop(code),
                    exit_date=last_date,
                    exit_index=last_index,
                    exit_price=float(row.close),
                    exit_reason="window_end",
                )
            )
    return trades


def _build_equity_curve(
    *,
    trades: list[_Trade],
    dates: list[str],
    row_maps: dict[str, dict[str, ReplayRow]],
) -> tuple[list[dict[str, Any]], float]:
    if not trades or not dates:
        return [], 0.0

    equity = 1.0
    peak = 1.0
    max_drawdown_pct = 0.0
    curve: list[dict[str, Any]] = []
    previous_closes: dict[str, float] = {}

    for date_index, date in enumerate(dates):
        active_returns: list[float] = []
        for trade in trades:
            if not (trade.entry_index <= date_index <= trade.exit_index):
                continue
            current_row = row_maps.get(trade.code, {}).get(date)
            if current_row is None:
                continue
            start_price = (
                float(trade.entry_price)
                if date_index == trade.entry_index
                else previous_closes.get(trade.code)
            )
            if start_price is None or start_price <= 0.0:
                continue
            end_price = (
                float(trade.exit_price)
                if date_index == trade.exit_index
                else float(current_row.close)
            )
            active_returns.append((end_price / start_price) - 1.0)

        daily_return = (sum(active_returns) / len(active_returns)) if active_returns else 0.0
        equity *= 1.0 + daily_return
        peak = max(peak, equity)
        drawdown_pct = ((equity / peak) - 1.0) * 100.0 if peak else 0.0
        max_drawdown_pct = min(max_drawdown_pct, drawdown_pct)
        curve.append(
            {
                "date": date,
                "daily_return_pct": round(daily_return * 100.0, 4),
                "cumulative_return_pct": round((equity - 1.0) * 100.0, 4),
                "open_position_count": len(active_returns),
            }
        )
        for code, rows_by_date in row_maps.items():
            row = rows_by_date.get(date)
            if row is not None:
                previous_closes[code] = float(row.close)

    return curve, round(max_drawdown_pct, 4)


def _summarize_model(
    *,
    trades: list[_Trade],
    dates: list[str],
    row_maps: dict[str, dict[str, ReplayRow]],
) -> dict[str, Any]:
    trade_rows = [_trade_payload(trade) for trade in trades]
    if not trades:
        return {
            "cumulative_return_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "win_rate_pct": 0.0,
            "average_trade_return_pct": 0.0,
            "median_hold_days": 0,
            "trade_count": 0,
            "equity_curve": [],
            "trade_rows": trade_rows,
        }

    returns = [trade.return_pct for trade in trades]
    hold_days = [trade.hold_days for trade in trades]
    wins = sum(1 for trade in trades if trade.return_pct > 0.0)
    curve, max_drawdown_pct = _build_equity_curve(trades=trades, dates=dates, row_maps=row_maps)
    cumulative_return_pct = curve[-1]["cumulative_return_pct"] if curve else round(sum(returns), 4)
    return {
        "cumulative_return_pct": round(float(cumulative_return_pct), 4),
        "max_drawdown_pct": round(max_drawdown_pct, 4),
        "win_rate_pct": round((wins / len(trades)) * 100.0, 2),
        "average_trade_return_pct": round(sum(returns) / len(returns), 4),
        "median_hold_days": int(median(hold_days)),
        "trade_count": len(trades),
        "equity_curve": curve,
        "trade_rows": trade_rows,
    }


def _trade_payload(trade: _Trade) -> dict[str, Any]:
    return {
        "model": trade.model,
        "code": trade.code,
        "name": trade.name,
        "group_key": trade.group_key,
        "setup": trade.setup,
        "signal_date": trade.signal_date,
        "entry_date": trade.entry_date,
        "exit_date": trade.exit_date,
        "entry_price": trade.entry_price,
        "exit_price": trade.exit_price,
        "return_pct": trade.return_pct,
        "hold_days": trade.hold_days,
        "exit_reason": trade.exit_reason,
        "entry_score": trade.entry_score,
    }


def _industry_options(symbol_meta: dict[str, _SymbolMeta]) -> list[dict[str, str]]:
    options = [{"key": "all", "label": "전체 산업군"}]
    seen = set()
    for item in sorted(symbol_meta.values(), key=lambda meta: (meta.group_key, meta.code)):
        group_key = str(item.group_key or "").strip()
        if not group_key or group_key in seen:
            continue
        seen.add(group_key)
        options.append({"key": group_key, "label": group_key})
    return options


def _methodology_payload(*, window: str, anomaly_history_mode: str) -> dict[str, Any]:
    return {
        "entry_rule": "각 거래일 종가로 추천을 계산하고 다음 거래일 시가에 진입합니다.",
        "exit_rule": "추천 해제는 다음 거래일 시가에 반영합니다. 비교 모델은 보유 중 stop_loss와 target_1도 확인합니다.",
        "reentry_rule": "new_trade_after_signal_returns",
        "portfolio_rule": "top_n_per_day_equal_weight",
        "price_basis": "next_session_open",
        "fees_slippage_included": False,
        "window_label": WINDOW_LABELS[window],
        "research_note": "현재 공통 종목군을 과거 일봉에 적용한 재생 결과라 편입·상장 생존편향이 남습니다.",
        "selection_mode": "date_local_full_universe",
        "membership_mode": "current_core_replayed",
        "anomaly_history_mode": anomaly_history_mode,
        "anomaly_research_note": (
            "공매도·대차 과거 조회값을 날짜별로 재계산한 참고 결과이며 공개시각 검증 전에는 자동 승격에 쓰지 않습니다."
            if anomaly_history_mode == "derived_unverified_scored"
            else "날짜별 공매도·대차 이력이 없어 위험 감점을 적용하지 않았습니다."
        ),
    }


def _replay_row_payload(row: ReplayRow) -> dict[str, Any]:
    close = float(row.close)
    return {
        "date": str(row.date),
        "close": round(close, 4),
        "open": round(float(row.open if row.open is not None else close), 4),
        "high": round(float(row.high if row.high is not None else close), 4),
        "low": round(float(row.low if row.low is not None else close), 4),
        "trade_setup": str(row.trade_setup or "none"),
        "trade_side": str(row.trade_side or ""),
        "total_score": round(float(row.total_score or 0.0), 4),
        "pattern_score": round(float(row.pattern_score or 0.0), 4),
        "rs_score": _safe_float(row.rs_score),
        "rs_gap": _safe_float(row.rs_gap),
        "similarity": _safe_float(row.similarity),
        "quality_score": _safe_float(row.quality_score),
        "gap20": _safe_float(row.gap20),
        "gap60": _safe_float(row.gap60),
        "atr": _safe_float(row.atr),
        "vol_ratio": _safe_float(row.vol_ratio),
        "stop_loss": _safe_float(row.stop_loss),
        "target_1": _safe_float(row.target_1),
        "rs_model_version": row.rs_model_version,
        "candidate_rs_model_version": row.candidate_rs_model_version,
        "legacy_rs_score": _safe_float(row.legacy_rs_score),
        "candidate_rs_score": _safe_float(row.candidate_rs_score),
        "rs_industry_key": row.rs_industry_key,
        "industry_momentum_score": _safe_float(row.industry_momentum_score),
        "stock_leadership_score": _safe_float(row.stock_leadership_score),
        "industry_return_20d": _safe_float(row.industry_return_20d),
        "industry_return_60d": _safe_float(row.industry_return_60d),
        "stock_return_20d": _safe_float(row.stock_return_20d),
        "stock_return_60d": _safe_float(row.stock_return_60d),
        "industry_breadth_20d": _safe_float(row.industry_breadth_20d),
        "volume_confirmation_score": _safe_float(row.volume_confirmation_score),
        "leader_confidence": row.leader_confidence,
    }


def _simulation_base_id(payload: dict[str, Any]) -> str:
    digest = hashlib.sha256()
    digest.update(
        json.dumps(
            {
                "schema_version": payload.get("schema_version"),
                "max_window": payload.get("max_window"),
                "simulation_logic_version": _SIMULATION_LOGIC_VERSION,
                "rs_scoring_version": payload.get("meta", {}).get("rs_scoring_version", _RS_SCORING_VERSION),
                "candidate_rs_scoring_version": _RS_CANDIDATE_SCORING_VERSION,
                "formula_fingerprint": payload.get("meta", {}).get("formula_fingerprint"),
                "taxonomy_fingerprint": payload.get("meta", {}).get("taxonomy_fingerprint"),
                "universe_id": _UNIVERSE_ID,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )
    for replay in payload.get("replays") or []:
        digest.update(str(replay.get("code") or "").encode("ascii", errors="ignore"))
        for row in replay.get("rows") or []:
            digest.update(
                json.dumps(
                    row,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                ).encode("utf-8")
            )
    for history in payload.get("anomaly_history") or []:
        digest.update(
            json.dumps(
                history,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        )
    return digest.hexdigest()


def _replay_row_from_payload(payload: dict[str, Any]) -> ReplayRow:
    close = float(payload.get("close") or 0.0)
    return ReplayRow(
        date=str(payload.get("date") or ""),
        close=close,
        open=_safe_float(payload.get("open")) or close,
        high=_safe_float(payload.get("high")) or close,
        low=_safe_float(payload.get("low")) or close,
        signal_state="",
        pattern_name="",
        trade_setup=str(payload.get("trade_setup") or "none"),
        trade_side=str(payload.get("trade_side") or ""),
        execution_status="",
        total_score=float(payload.get("total_score") or 0.0),
        pattern_score=float(payload.get("pattern_score") or 0.0),
        bullish_score=0.0,
        bearish_score=0.0,
        breakdown_score=0.0,
        rs_score=_safe_float(payload.get("rs_score")),
        rs_gap=_safe_float(payload.get("rs_gap")),
        similarity=_safe_float(payload.get("similarity")),
        quality_score=_safe_float(payload.get("quality_score")),
        gap20=_safe_float(payload.get("gap20")),
        gap60=_safe_float(payload.get("gap60")),
        atr=_safe_float(payload.get("atr")),
        vol_ratio=_safe_float(payload.get("vol_ratio")),
        stop_loss=_safe_float(payload.get("stop_loss")),
        target_1=_safe_float(payload.get("target_1")),
        rs_model_version=str(payload.get("rs_model_version") or "") or None,
        candidate_rs_model_version=str(payload.get("candidate_rs_model_version") or "") or None,
        legacy_rs_score=_safe_float(payload.get("legacy_rs_score")),
        candidate_rs_score=_safe_float(payload.get("candidate_rs_score")),
        rs_industry_key=str(payload.get("rs_industry_key") or "") or None,
        industry_momentum_score=_safe_float(payload.get("industry_momentum_score")),
        stock_leadership_score=_safe_float(payload.get("stock_leadership_score")),
        industry_return_20d=_safe_float(payload.get("industry_return_20d")),
        industry_return_60d=_safe_float(payload.get("industry_return_60d")),
        stock_return_20d=_safe_float(payload.get("stock_return_20d")),
        stock_return_60d=_safe_float(payload.get("stock_return_60d")),
        industry_breadth_20d=_safe_float(payload.get("industry_breadth_20d")),
        volume_confirmation_score=_safe_float(payload.get("volume_confirmation_score")),
        leader_confidence=_safe_float(payload.get("leader_confidence")),
    )


def build_shortterm_simulation_base(
    *,
    snapshot_rows: list[dict[str, Any]],
    load_daily_df: Callable[[str], pd.DataFrame],
    max_window: str = "1y",
    anomaly_history_by_code: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    safe_window = _normalize_window(max_window)
    active_rs_model_version = load_rs_model_policy().active_model
    symbol_meta, replays = _load_replays(
        snapshot_rows=snapshot_rows,
        load_daily_df=load_daily_df,
        bars=WINDOW_BARS[safe_window],
        active_rs_model_version=active_rs_model_version,
    )
    normalized_anomaly_history = _normalized_anomaly_history_by_code(
        anomaly_history_by_code
    )
    anomaly_history_payload = [
        {
            "code": code,
            "rows": [
                {
                    "date": date,
                    **{
                        key: raw.get(key)
                        for key in (
                            "short_trade_ratio",
                            "short_trade_ratio_5d",
                            "short_trade_ratio_20d",
                            "net_short_balance_ratio",
                            "net_short_balance_change_5d_pct",
                            "net_short_as_of_date",
                            "loan_change_5d_pct",
                            "availability_status",
                        )
                    },
                }
                for date, raw in sorted(rows.items())
            ],
        }
        for code, rows in sorted(normalized_anomaly_history.items())
        if code in symbol_meta
    ]
    anomaly_history_mode = (
        "derived_unverified_scored"
        if anomaly_history_payload
        else "unavailable_not_scored"
    )
    replay_row_count = sum(len(replay.rows) for replay in replays.values())
    rs_component_row_count = sum(
        1
        for replay in replays.values()
        for row in replay.rows
        if row.rs_gap is not None and row.similarity is not None
    )
    formula_fingerprint = hashlib.sha256(
        b"industry=20d_rank:50,60d_rank:30,breadth_rank:20;stock=20d_rank:60,60d_rank:25,volume:15;final=industry:60,stock:40;volume_ideal=1.2"
    ).hexdigest()
    taxonomy_fingerprint = hashlib.sha256(
        "\n".join(
            f"{code}:{meta.rs_industry_key}"
            for code, meta in sorted(symbol_meta.items())
        ).encode("utf-8")
    ).hexdigest()
    payload = {
        "schema_version": _BASE_SCHEMA_VERSION,
        "max_window": safe_window,
        "symbol_meta": [
            {
                "code": meta.code,
                "name": meta.name,
                "group_key": meta.group_key,
                "rs_industry_key": meta.rs_industry_key,
                "rs_score": round(float(meta.rs_score), 4),
            }
            for meta in sorted(symbol_meta.values(), key=lambda item: item.code)
        ],
        "replays": [
            {
                "code": code,
                "name": replay.name,
                "rows": [_replay_row_payload(row) for row in replay.rows],
            }
            for code, replay in sorted(replays.items())
        ],
        "anomaly_history": anomaly_history_payload,
        "meta": {
            "simulation_logic_version": _SIMULATION_LOGIC_VERSION,
            "rs_scoring_version": active_rs_model_version,
            "candidate_rs_scoring_version": _RS_CANDIDATE_SCORING_VERSION,
            "formula_fingerprint": formula_fingerprint,
            "taxonomy_fingerprint": taxonomy_fingerprint,
            "universe_id": _UNIVERSE_ID,
            "universe_count": len(symbol_meta),
            "membership_fingerprint": hashlib.sha256(
                "\n".join(sorted(symbol_meta)).encode("ascii")
            ).hexdigest(),
            "membership_mode": "current_core_replayed",
            "selection_mode": "date_local_full_universe",
            "signal_price_cutoff": "close",
            "execution_price_basis": "next_session_open",
            "anomaly_history_mode": anomaly_history_mode,
            "anomaly_scoring_version": ANOMALY_RISK_SCORING_VERSION,
            "anomaly_history_row_count": sum(
                len(item["rows"]) for item in anomaly_history_payload
            ),
            "replay_row_count": replay_row_count,
            "rs_component_row_count": rs_component_row_count,
            "rs_component_coverage_ratio": round(
                rs_component_row_count / replay_row_count,
                6,
            ) if replay_row_count else 0.0,
        },
    }
    payload["base_id"] = _simulation_base_id(payload)
    payload["meta"]["base_id"] = payload["base_id"]
    return payload


def _load_replays_from_base(
    base_payload: dict[str, Any],
    *,
    window: str,
) -> tuple[dict[str, _SymbolMeta], dict[str, ReplayResult]]:
    safe_window = _normalize_window(window)
    bars = WINDOW_BARS[safe_window]
    symbol_meta: dict[str, _SymbolMeta] = {}
    for raw in base_payload.get("symbol_meta") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not code:
            continue
        symbol_meta[code] = _SymbolMeta(
            code=code,
            name=str(raw.get("name") or code),
            group_key=str(raw.get("group_key") or "other"),
            rs_score=float(60.0 if raw.get("rs_score") is None else raw.get("rs_score")),
            rs_industry_key=str(
                raw.get("rs_industry_key") or raw.get("group_key") or "other"
            ),
        )

    replays: dict[str, ReplayResult] = {}
    for raw in base_payload.get("replays") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not code:
            continue
        row_payloads = raw.get("rows") or []
        rows = [_replay_row_from_payload(item) for item in row_payloads if isinstance(item, dict)]
        window_rows = _slice_window_rows(rows, bars=bars)
        if not window_rows:
            continue
        replays[code] = ReplayResult(
            code=code,
            name=str(raw.get("name") or symbol_meta.get(code, _SymbolMeta(code, code, "other", 60.0)).name),
            rows=window_rows,
        )
    return symbol_meta, replays


def _load_anomaly_history_from_base(
    base_payload: dict[str, Any],
) -> dict[str, dict[str, dict[str, Any]]]:
    source: dict[str, list[dict[str, Any]]] = {}
    for raw in base_payload.get("anomaly_history") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        rows = raw.get("rows")
        if code and isinstance(rows, list):
            source[code] = [item for item in rows if isinstance(item, dict)]
    return _normalized_anomaly_history_by_code(source)


def _build_shortterm_simulation_summary_from_replays(
    *,
    symbol_meta: dict[str, _SymbolMeta],
    replays: dict[str, ReplayResult],
    window: str,
    industry: str,
    top_n: int,
    start_date: str | None = None,
    end_date: str | None = None,
    score_preset: str = DEFAULT_SCORE_PRESET,
    score_weights: dict[str, Any] | None = None,
    quality_weights: dict[str, Any] | None = None,
    rs_score_parameters: dict[str, Any] | None = None,
    min_total_score: float = ACTIONABLE_MIN_TOTAL_SCORE,
    anomaly_risk_weights: dict[str, Any] | None = None,
    anomaly_score_parameters: dict[str, Any] | None = None,
    anomaly_history: dict[str, dict[str, dict[str, Any]]] | None = None,
    anomaly_history_mode: str = "unavailable_not_scored",
) -> dict[str, Any]:
    safe_window = _normalize_window(window)
    safe_industry = _normalize_industry(industry)
    safe_top_n = _normalize_top_n(top_n)
    safe_min_total_score = _normalize_min_total_score(min_total_score)
    score_config = _resolve_score_config(
        score_preset=score_preset,
        main_weights=score_weights,
        quality_weights=quality_weights,
        rs_score_parameters=rs_score_parameters,
    )
    normalized_anomaly_weights = normalize_anomaly_risk_weights(
        anomaly_risk_weights
    )
    normalized_anomaly_parameters = normalize_anomaly_score_parameters(
        anomaly_score_parameters
    )
    all_dates = _iter_dates(replays)
    resolved_start_date, resolved_end_date = _resolve_date_range(
        all_dates,
        window=safe_window,
        start_date=start_date,
        end_date=end_date,
    )
    scoped_replays = _slice_replays_by_date_range(
        replays,
        start_date=resolved_start_date,
        end_date=resolved_end_date,
    )
    dates = _iter_dates(scoped_replays)
    row_maps = _build_row_maps(scoped_replays)
    selected_by_date = _build_selected_candidates(
        replays=scoped_replays,
        symbol_meta=symbol_meta,
        top_n=safe_top_n,
        industry=safe_industry,
        score_config=score_config,
        min_total_score=safe_min_total_score,
        anomaly_history=anomaly_history,
        anomaly_risk_weights=normalized_anomaly_weights,
        anomaly_score_parameters=normalized_anomaly_parameters,
    )

    lifecycle_trades = _simulate_lifecycle_trades(
        dates=dates,
        row_maps=row_maps,
        selected_by_date=selected_by_date,
    )
    plan_guard_trades = _simulate_plan_guard_trades(
        dates=dates,
        row_maps=row_maps,
        selected_by_date=selected_by_date,
    )

    lifecycle_summary = _summarize_model(trades=lifecycle_trades, dates=dates, row_maps=row_maps)
    plan_guard_summary = _summarize_model(trades=plan_guard_trades, dates=dates, row_maps=row_maps)
    scoped_replay_row_count = sum(len(replay.rows) for replay in scoped_replays.values())
    scoped_rs_component_row_count = sum(
        1
        for replay in scoped_replays.values()
        for row in replay.rows
        if row.rs_gap is not None and row.similarity is not None
    )

    return {
        "filters": {
            "window": safe_window,
            "industry": safe_industry,
            "top_n": safe_top_n,
            "min_total_score": safe_min_total_score,
            "start_date": resolved_start_date,
            "end_date": resolved_end_date,
            "available_start_date": all_dates[0] if all_dates else "",
            "available_end_date": all_dates[-1] if all_dates else "",
            "date_options": all_dates,
            "score_preset": score_config.preset,
            "score_weights": {key: round(value, 4) for key, value in score_config.main_weights.items()},
            "quality_weights": {key: round(value, 4) for key, value in score_config.quality_weights.items()},
            "rs_score_parameters": {
                key: round(value, 4)
                for key, value in score_config.rs_score_parameters.items()
            },
            "anomaly_risk_weights": normalized_anomaly_weights,
            "anomaly_score_parameters": normalized_anomaly_parameters,
            "window_options": [{"key": key, "label": WINDOW_LABELS[key]} for key in WINDOW_BARS],
            "industry_options": _industry_options(symbol_meta),
            "top_n_min": _TOP_N_MIN,
            "top_n_max": _TOP_N_MAX,
            "min_total_score_min": MIN_TOTAL_SCORE_LOWER_BOUND,
            "min_total_score_max": MIN_TOTAL_SCORE_UPPER_BOUND,
        },
        "coverage": {
            "source_symbols": len(symbol_meta),
            "simulated_symbols": len(replays),
            "recommendation_episodes": len(lifecycle_trades),
            "completed_trades": len(lifecycle_trades),
            "replay_rows": scoped_replay_row_count,
            "rs_component_rows": scoped_rs_component_row_count,
            "rs_component_coverage_ratio": round(
                scoped_rs_component_row_count / scoped_replay_row_count,
                6,
            ) if scoped_replay_row_count else 0.0,
            "anomaly_history_rows": sum(
                len(rows) for rows in (anomaly_history or {}).values()
            ),
        },
        "models": {
            "recommendation_lifecycle": lifecycle_summary,
            "recommendation_plan_guard": plan_guard_summary,
        },
        "trade_rows": lifecycle_summary["trade_rows"],
        "methodology": _methodology_payload(
            window=safe_window,
            anomaly_history_mode=anomaly_history_mode,
        ),
    }


def summarize_shortterm_simulation_base(
    base_payload: dict[str, Any],
    *,
    window: str = "1m",
    industry: str = "all",
    top_n: int = _DEFAULT_TOP_N,
    start_date: str | None = None,
    end_date: str | None = None,
    score_preset: str = DEFAULT_SCORE_PRESET,
    score_weights: dict[str, Any] | None = None,
    quality_weights: dict[str, Any] | None = None,
    rs_score_parameters: dict[str, Any] | None = None,
    min_total_score: float = ACTIONABLE_MIN_TOTAL_SCORE,
    anomaly_risk_weights: dict[str, Any] | None = None,
    anomaly_score_parameters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    symbol_meta, replays = _load_replays_from_base(base_payload, window=window)
    anomaly_history = _load_anomaly_history_from_base(base_payload)
    anomaly_history_mode = str(
        (base_payload.get("meta") or {}).get("anomaly_history_mode")
        or "unavailable_not_scored"
    )
    return _build_shortterm_simulation_summary_from_replays(
        symbol_meta=symbol_meta,
        replays=replays,
        window=window,
        industry=industry,
        top_n=top_n,
        start_date=start_date,
        end_date=end_date,
        score_preset=score_preset,
        score_weights=score_weights,
        quality_weights=quality_weights,
        rs_score_parameters=rs_score_parameters,
        min_total_score=min_total_score,
        anomaly_risk_weights=anomaly_risk_weights,
        anomaly_score_parameters=anomaly_score_parameters,
        anomaly_history=anomaly_history,
        anomaly_history_mode=anomaly_history_mode,
    )


def build_shortterm_simulation_summary(
    *,
    snapshot_rows: list[dict[str, Any]],
    load_daily_df: Callable[[str], pd.DataFrame],
    window: str = "1m",
    industry: str = "all",
    top_n: int = _DEFAULT_TOP_N,
    start_date: str | None = None,
    end_date: str | None = None,
    score_preset: str = DEFAULT_SCORE_PRESET,
    score_weights: dict[str, Any] | None = None,
    quality_weights: dict[str, Any] | None = None,
    rs_score_parameters: dict[str, Any] | None = None,
    min_total_score: float = ACTIONABLE_MIN_TOTAL_SCORE,
    anomaly_risk_weights: dict[str, Any] | None = None,
    anomaly_score_parameters: dict[str, Any] | None = None,
    anomaly_history_by_code: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    base_payload = build_shortterm_simulation_base(
        snapshot_rows=snapshot_rows,
        load_daily_df=load_daily_df,
        max_window=window,
        anomaly_history_by_code=anomaly_history_by_code,
    )
    return summarize_shortterm_simulation_base(
        base_payload,
        window=window,
        industry=industry,
        top_n=top_n,
        start_date=start_date,
        end_date=end_date,
        score_preset=score_preset,
        score_weights=score_weights,
        quality_weights=quality_weights,
        rs_score_parameters=rs_score_parameters,
        min_total_score=min_total_score,
        anomaly_risk_weights=anomaly_risk_weights,
        anomaly_score_parameters=anomaly_score_parameters,
    )
