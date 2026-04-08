from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass
class ChartPayload:
    code: str
    name: str
    title: str
    meta: Any
    daily_df: pd.DataFrame | None
    feature_dict: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    message: str = ""
    valid: bool = False
    row_count: int = 0
    last_date: str | None = None
    last_close: float | None = None
    trade_plan: Any = None
