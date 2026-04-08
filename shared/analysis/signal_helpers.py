from __future__ import annotations

from typing import Any


def is_nan(v: float) -> bool:
    return v != v


def safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        return None if is_nan(f) else f
    except (TypeError, ValueError):
        return None
