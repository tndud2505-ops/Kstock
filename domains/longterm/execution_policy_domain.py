from __future__ import annotations

from typing import Any


LONGTERM_STRATEGY_SCOPE = "longterm"
SHORTTERM_STRATEGY_SCOPE = "shortterm"


def normalize_strategy_scope(value: Any, *, default: str = "") -> str:
    text = str(value or "").strip().lower()
    return text or str(default or "").strip().lower()


def is_longterm_owned(row: dict[str, Any] | None) -> bool:
    if not isinstance(row, dict):
        return False
    return normalize_strategy_scope(row.get("strategy_scope")) == LONGTERM_STRATEGY_SCOPE


def is_shortterm_owned(row: dict[str, Any] | None, *, include_unscoped: bool = True) -> bool:
    if not isinstance(row, dict):
        return False
    scope = normalize_strategy_scope(row.get("strategy_scope"))
    if scope == SHORTTERM_STRATEGY_SCOPE:
        return True
    return include_unscoped and not scope


def clamp_target_weight(weight_pct: float, *, max_single_weight_pct: float) -> float:
    return max(0.0, min(float(weight_pct), float(max_single_weight_pct)))


def current_holding_qty(row: dict[str, Any] | None) -> int:
    if not isinstance(row, dict):
        return 0
    try:
        return max(0, int(float(row.get("qty") or 0)))
    except (TypeError, ValueError):
        return 0


def price_or_none(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None
