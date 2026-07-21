from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SYMBOL_EXCLUSION_PATH = ROOT / "config" / "symbol_exclusions.json"


@dataclass(frozen=True)
class SymbolExclusion:
    code: str
    name: str
    public_data_excluded: bool
    autotrade_blocked: bool
    reason: str


def _normalize_code(value: Any) -> str:
    code = str(value or "").strip().upper()
    if code.startswith("A") and len(code) == 7:
        code = code[1:]
    if len(code) != 6 or not code.isdigit():
        raise ValueError(f"symbol exclusion code must be a six-digit KRX code: {value!r}")
    return code


@lru_cache(maxsize=8)
def load_symbol_exclusions(path: str = str(DEFAULT_SYMBOL_EXCLUSION_PATH)) -> tuple[SymbolExclusion, ...]:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"symbol exclusion policy was not found: {source}")
    payload = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError(f"unsupported symbol exclusion policy: {source}")
    rows = payload.get("symbols")
    if not isinstance(rows, list):
        raise ValueError(f"symbol exclusion policy symbols must be a list: {source}")
    result: list[SymbolExclusion] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"symbol exclusion policy row must be an object: {source}")
        code = _normalize_code(row.get("code"))
        if code in seen:
            raise ValueError(f"duplicate symbol exclusion code: {code}")
        seen.add(code)
        result.append(
            SymbolExclusion(
                code=code,
                name=str(row.get("name") or code).strip(),
                public_data_excluded=bool(row.get("public_data_excluded")),
                autotrade_blocked=bool(row.get("autotrade_blocked")),
                reason=str(row.get("reason") or "explicit symbol exclusion").strip(),
            )
        )
    return tuple(result)


def public_data_exclusion_codes() -> frozenset[str]:
    return frozenset(item.code for item in load_symbol_exclusions() if item.public_data_excluded)


def autotrade_blocked_codes() -> frozenset[str]:
    return frozenset(item.code for item in load_symbol_exclusions() if item.autotrade_blocked)


def is_autotrade_entry_blocked(code: Any) -> bool:
    return _normalize_code(code) in autotrade_blocked_codes()


def filter_public_codes(codes: list[str] | tuple[str, ...]) -> list[str]:
    excluded = public_data_exclusion_codes()
    return [code for code in codes if _normalize_code(code) not in excluded]


def filter_public_rows(rows: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> list[dict[str, Any]]:
    excluded = public_data_exclusion_codes()
    return [row for row in rows if _normalize_code(row.get("code")) not in excluded]


__all__ = [
    "DEFAULT_SYMBOL_EXCLUSION_PATH",
    "SymbolExclusion",
    "autotrade_blocked_codes",
    "filter_public_codes",
    "filter_public_rows",
    "is_autotrade_entry_blocked",
    "load_symbol_exclusions",
    "public_data_exclusion_codes",
]
