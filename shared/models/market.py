from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SymbolMeta:
    code: str
    name: str
    market: str | None = None
    industry: str | None = None
    sub_industry: str | None = None
    is_etf: bool = False
    group_key: str | None = None


@dataclass
class CollectedSymbolData:
    code: str
    name: str
    meta: SymbolMeta
    daily_df: Any
    ok: bool
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    debug_info: dict[str, Any] = field(default_factory=dict)
