from __future__ import annotations

from shared.analysis.signal_helpers import safe_float
from shared.models import ComparisonRule, FilterCriteria, MainRowData

_FIELD_ALIASES: dict[str, str] = {
    "현재가": "close",
    "close": "close",
    "MA5": "ma5",
    "MA20": "ma20",
    "MA60": "ma60",
    "MA120": "ma120",
    "5일선": "ma5",
    "20일선": "ma20",
    "60일선": "ma60",
    "120일선": "ma120",
    "5일선 이격": "gap5",
    "20일선 이격": "gap20",
    "60일선 이격": "gap60",
    "5일선 기울기": "slope5",
    "20일선 기울기": "slope20",
    "60일선 기울기": "slope60",
    "거래량 비율": "vol_ratio",
    "리더 유사도": "similarity",
    "박스폭": "box_width_pct",
    "박스 상단까지 거리": "breakout_proximity_pct",
    "최근 20일 최대 하락폭": "recent_large_drop_pct_20d",
    "최근 60일 최대 하락폭": "recent_large_drop_pct_60d",
}

_EVENT_ALIAS_MAP: dict[tuple[str, str, str], str] = {
    ("MA5", "MA20", "cross_up"): "days_since_ma5_cross_ma20",
    ("MA20", "MA60", "cross_up"): "days_since_ma20_cross_ma60",
    ("현재가", "MA5", "cross_up"): "days_since_price_cross_above_ma5",
    ("현재가", "MA20", "cross_up"): "days_since_price_cross_above_ma20",
    ("MA5", "MA20", "cross_down"): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA60", "cross_down"): "days_since_ma20_cross_down_ma60",
    ("현재가", "MA5", "cross_down"): "days_since_price_cross_below_ma5",
    ("현재가", "MA20", "cross_down"): "days_since_price_cross_below_ma20",
}

_RELATION_EVENT_ATTRS: dict[tuple[str, str, str], str] = {
    ("MA5", "MA20", ">"): "days_since_ma5_cross_ma20",
    ("MA5", "MA20", ">="): "days_since_ma5_cross_ma20",
    ("MA20", "MA5", "<"): "days_since_ma5_cross_ma20",
    ("MA20", "MA5", "<="): "days_since_ma5_cross_ma20",
    ("MA20", "MA60", ">"): "days_since_ma20_cross_ma60",
    ("MA20", "MA60", ">="): "days_since_ma20_cross_ma60",
    ("MA60", "MA20", "<"): "days_since_ma20_cross_ma60",
    ("MA60", "MA20", "<="): "days_since_ma20_cross_ma60",
    ("현재가", "MA5", ">"): "days_since_price_cross_above_ma5",
    ("현재가", "MA5", ">="): "days_since_price_cross_above_ma5",
    ("MA5", "현재가", "<"): "days_since_price_cross_above_ma5",
    ("MA5", "현재가", "<="): "days_since_price_cross_above_ma5",
    ("현재가", "MA20", ">"): "days_since_price_cross_above_ma20",
    ("현재가", "MA20", ">="): "days_since_price_cross_above_ma20",
    ("MA20", "현재가", "<"): "days_since_price_cross_above_ma20",
    ("MA20", "현재가", "<="): "days_since_price_cross_above_ma20",
    ("MA5", "MA20", "<"): "days_since_ma5_cross_down_ma20",
    ("MA5", "MA20", "<="): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA5", ">"): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA5", ">="): "days_since_ma5_cross_down_ma20",
    ("MA20", "MA60", "<"): "days_since_ma20_cross_down_ma60",
    ("MA20", "MA60", "<="): "days_since_ma20_cross_down_ma60",
    ("MA60", "MA20", ">"): "days_since_ma20_cross_down_ma60",
    ("MA60", "MA20", ">="): "days_since_ma20_cross_down_ma60",
    ("현재가", "MA5", "<"): "days_since_price_cross_below_ma5",
    ("현재가", "MA5", "<="): "days_since_price_cross_below_ma5",
    ("MA5", "현재가", ">"): "days_since_price_cross_below_ma5",
    ("MA5", "현재가", ">="): "days_since_price_cross_below_ma5",
    ("현재가", "MA20", "<"): "days_since_price_cross_below_ma20",
    ("현재가", "MA20", "<="): "days_since_price_cross_below_ma20",
    ("MA20", "현재가", ">"): "days_since_price_cross_below_ma20",
    ("MA20", "현재가", ">="): "days_since_price_cross_below_ma20",
}


def _resolve_row_value(row: MainRowData, field_name: str) -> float | None:
    key = _FIELD_ALIASES.get(str(field_name), str(field_name))
    if key == "close":
        if row.ma20 is not None and row.gap20 is not None:
            try:
                return float(row.ma20) * (1.0 + float(row.gap20) / 100.0)
            except Exception:
                return None
        return None
    return safe_float(getattr(row, key, None))


def _match_recent_event(row: MainRowData, event_name: str | None) -> bool:
    if not event_name:
        return True
    mapping = {
        "정배열 최근 5일": lambda r: r.days_since_bullish_alignment is not None and r.days_since_bullish_alignment <= 5,
        "정배열 최근 10일": lambda r: r.days_since_bullish_alignment is not None and r.days_since_bullish_alignment <= 10,
        "5일선 상향돌파 최근 5일": lambda r: r.days_since_ma5_cross_ma20 is not None and r.days_since_ma5_cross_ma20 <= 5,
        "5일선 상향돌파 최근 10일": lambda r: r.days_since_ma5_cross_ma20 is not None and r.days_since_ma5_cross_ma20 <= 10,
    }
    fn = mapping.get(event_name)
    return True if fn is None else bool(fn(row))


def _match_drop_recovery_event(row: MainRowData, event_name: str | None) -> bool:
    if not event_name:
        return True
    mapping = {
        "최근 큰하락 후 반등": lambda r: (r.recent_large_drop_pct_20d or 0) >= 12.0 and (r.rebound20 or 0) >= 5.0,
        "최근 큰하락 후 정배열": lambda r: (r.recent_large_drop_pct_60d or 0) >= 18.0 and r.ma_status == "BULLISH",
        "박스 상단 근접": lambda r: (r.breakout_proximity_pct is not None) and r.breakout_proximity_pct <= 3.0,
    }
    fn = mapping.get(event_name)
    return True if fn is None else bool(fn(row))


def _evaluate_comparison_rule(row: MainRowData, rule: ComparisonRule) -> bool:
    if not rule.enabled or not rule.left or not rule.operator:
        return True
    op = rule.operator
    left_name = str(rule.left)
    right_name = str(rule.right)

    if op in {"cross_up", "cross_down"}:
        event_attr = _EVENT_ALIAS_MAP.get((left_name, right_name, op))
        if not event_attr:
            return False
        days = getattr(row, event_attr, None)
        if days is None:
            return False
        if rule.within_days is not None and rule.within_days > 0:
            return days <= rule.within_days
        return True

    left_val = _resolve_row_value(row, left_name)
    if left_val is None:
        return False
    right_val = safe_float(rule.value) if rule.right_mode == "value" else _resolve_row_value(row, right_name)
    if right_val is None:
        return False

    matched = False
    if op == ">":
        matched = left_val > right_val
    elif op == ">=":
        matched = left_val >= right_val
    elif op == "<":
        matched = left_val < right_val
    elif op == "<=":
        matched = left_val <= right_val
    if not matched:
        return False

    if rule.within_days is not None and rule.within_days > 0 and rule.right_mode == "field":
        event_attr = _RELATION_EVENT_ATTRS.get((left_name, right_name, op))
        if event_attr:
            days = getattr(row, event_attr, None)
            if days is None:
                return False
            return days <= rule.within_days
    return True


def apply_main_filter(rows: list[MainRowData], criteria: FilterCriteria) -> list[MainRowData]:
    result: list[MainRowData] = []
    for r in rows:
        if criteria.patterns and r.pattern_name not in criteria.patterns:
            continue
        if criteria.ma_states and r.ma_status not in criteria.ma_states:
            continue
        if r.pattern_score < criteria.min_pattern_score:
            continue
        if criteria.min_rs_score > 0 and (r.rs_score is None or r.rs_score < criteria.min_rs_score):
            continue
        if criteria.min_similarity > 0 and (r.similarity is None or r.similarity < criteria.min_similarity):
            continue
        if criteria.group_keys and r.group_key not in criteria.group_keys:
            continue
        if criteria.gap20_min is not None and (r.gap20 is None or r.gap20 < criteria.gap20_min):
            continue
        if criteria.gap20_max is not None and (r.gap20 is None or r.gap20 > criteria.gap20_max):
            continue
        if criteria.atr_max is not None and (r.atr is None or r.atr > criteria.atr_max):
            continue
        if criteria.gap60_min is not None and (r.gap60 is None or r.gap60 < criteria.gap60_min):
            continue
        if criteria.gap60_max is not None and (r.gap60 is None or r.gap60 > criteria.gap60_max):
            continue
        if criteria.pullback20_min is not None and (r.pullback20 is None or r.pullback20 < criteria.pullback20_min):
            continue
        if criteria.pullback20_max is not None and (r.pullback20 is None or r.pullback20 > criteria.pullback20_max):
            continue
        if criteria.rebound20_min is not None and (r.rebound20 is None or r.rebound20 < criteria.rebound20_min):
            continue
        if criteria.rebound20_max is not None and (r.rebound20 is None or r.rebound20 > criteria.rebound20_max):
            continue
        if criteria.vol_ratio_min is not None and (r.vol_ratio is None or r.vol_ratio < criteria.vol_ratio_min):
            continue
        if criteria.vol_ratio_max is not None and (r.vol_ratio is None or r.vol_ratio > criteria.vol_ratio_max):
            continue
        if not _match_recent_event(r, criteria.recent_ma_event):
            continue
        if not _match_drop_recovery_event(r, criteria.recent_drop_recovery_event):
            continue
        if any(not _evaluate_comparison_rule(r, rule) for rule in (criteria.comparison_rules or [])):
            continue
        result.append(r)
    return result
