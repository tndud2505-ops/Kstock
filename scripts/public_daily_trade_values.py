"""Supplement exported display values from local daily caches, never score inputs.

All projection functions modify only their supplied public in-memory payloads.
They neither collect data nor write longterm/anomaly authorities back to disk.
"""

from __future__ import annotations

import math
import pickle
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any


# Additive public observation, never an alias for the scorer's legacy input.
OBSERVED_SHORT_TRADE_VALUE_RATIO_FIELD = "observed_short_trade_value_ratio_pct"


# Kiwoom's official ka10081 response defines trde_prica in KRW millions.
# kiwoom_rest_client._normalize_daily_rows retains it unchanged as trade_value.
# The older trading_value / 거래대금 cache columns already contain won.
DAILY_TRADE_VALUE_UNITS_KRW = (
    ("trading_value", 1),
    ("거래대금", 1),
    ("trade_value", 1_000_000),
)


def _session(value: Any) -> str | None:
    text = str(value).strip()
    compact = text if len(text) == 8 and text.isdigit() else text[:10].replace("-", "")
    if len(compact) != 8 or not compact.isdigit():
        return None
    try:
        datetime.strptime(compact, "%Y%m%d")
    except ValueError:
        return None
    return compact


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def daily_trade_values_krw(frame: Any) -> list[float | None]:
    """Preserve row alignment/nulls; prefer existing won values in mixed caches."""

    columns = [
        (frame[name].tolist(), unit)
        for name, unit in DAILY_TRADE_VALUE_UNITS_KRW
        if name in frame.columns
    ]
    if not columns:
        return []
    result: list[float | None] = []
    for index in range(len(columns[0][0])):
        value = None
        for values, unit in columns:
            raw = values[index]
            if isinstance(raw, bool):
                continue
            try:
                parsed = abs(float(str(raw).strip().replace(",", ""))) * unit
            except (TypeError, ValueError, OverflowError):
                continue
            if math.isfinite(parsed):
                value = parsed
                break
        result.append(value)
    return result


def _cached_values(cache_dir: Path, code: str) -> dict[str, float | None]:
    if len(code) != 6 or not code.isdigit():
        return {}
    # Use the trusted existing local pickle cache. get_daily() is deliberately
    # absent: that provider method can perform network collection on a miss.
    try:
        import pandas as pd

        frame = pd.read_pickle(cache_dir / f"{code}.pkl")
        if not isinstance(frame, pd.DataFrame):
            return {}
        date_col = next((name for name in ("date", "일자") if name in frame.columns), None)
        if date_col is None:
            return {}
        values: dict[str, float | None] = {}
        conflicts: set[str] = set()
        for raw_date, value in zip(frame[date_col].tolist(), daily_trade_values_krw(frame)):
            session = _session(raw_date)
            if session is None:
                continue
            if session in values and values[session] != value:
                conflicts.add(session)
            # Conflicting duplicates are unavailable regardless of file order.
            values[session] = None if session in conflicts else value
        return values
    except (OSError, ValueError, TypeError, AttributeError, ImportError, EOFError, pickle.UnpicklingError):
        return {}


def enrich_public_longterm_trade_values(
    summary: Any, *, source_by_code: dict[str, dict[str, Any]], daily_cache_dir: Path,
) -> dict[str, Any]:
    """Repair only avg_trading_value_20, ending on the saved price session."""

    observed = missing = 0
    for candidate in summary.get("candidates", []) if isinstance(summary, dict) else []:
        if not isinstance(candidate, dict):
            continue
        code = str(candidate.get("code") or "")
        source = source_by_code.get(code, {})
        as_of = _session(source.get("price_as_of_date") or candidate.get("price_as_of_date"))
        values = _cached_values(daily_cache_dir, code) if as_of else {}
        dates = sorted(session for session in values if session <= as_of) if as_of else []
        window = [values[session] for session in dates[-20:]]
        average = None
        if as_of in values and len(window) == 20 and all(value is not None for value in window):
            average = round(mean(window), 0)
        candidate["avg_trading_value_20"] = average
        observed += average is not None
        missing += average is None
    return {"observed": observed, "missing": missing}


def enrich_public_anomaly_trade_values(
    summary: Any, *, scoring_snapshot: Any, daily_cache_dir: Path,
) -> dict[str, Any]:
    """Add display-only ratios from saved KRW numerators and exact-day turnover.

    Risk scores/coverage and their original source metadata identify the stored
    risk snapshot. Supplemental denominator provenance is returned to the export
    receipt separately. Keep short_trade_value_ratio itself unchanged: browser
    risk/penalty functions also consume that field and would recompute scores.
    """

    if not isinstance(summary, dict):
        return {"observed": 0, "missing": 0, "matched_scoring_snapshot": False}
    snapshot = summary.get("snapshot") or {}
    scoring_meta = scoring_snapshot.get("snapshot", {}) if isinstance(scoring_snapshot, dict) else {}
    matched = all(
        snapshot.get(key) and snapshot.get(key) == scoring_meta.get(key)
        for key in ("snapshot_id", "universe_fingerprint", "as_of_date")
    )
    history_by_code = {
        str(row.get("code") or ""): row.get("history") or []
        for row in scoring_snapshot.get("rows", []) if isinstance(row, dict)
    } if matched else {}
    rows_by_code: dict[str, list[dict[str, Any]]] = {}
    for section in ("short_pressure", "risk_pressure", "loan_pressure"):
        for row in summary.get(section, []):
            if isinstance(row, dict):
                rows_by_code.setdefault(str(row.get("code") or ""), []).append(row)
    observed = missing = 0
    as_of = _session(snapshot.get("as_of_date"))
    for code, rows in rows_by_code.items():
        values = _cached_values(daily_cache_dir, code)
        saved_history = [
            item for item in history_by_code.get(code, [])
            if isinstance(item, dict) and (day := _session(item.get("date"))) is not None
            and as_of is not None and day <= as_of
        ]
        latest = max(saved_history, key=lambda item: _session(item.get("date"))) if saved_history else {}

        def supplement(row: dict[str, Any], session: str | None) -> None:
            nonlocal observed, missing
            if "short_trade_value_krw" not in row:
                return  # Keep legacy payload schemas intact.
            numerator = _number(row.get("short_trade_value_krw"))
            denominator = values.get(session)
            ratio = None
            if numerator is not None and numerator >= 0 and denominator is not None and denominator > 0:
                calculated = numerator / denominator * 100.0
                if 0 <= calculated <= 100:
                    ratio = round(calculated, 2)
            row[OBSERVED_SHORT_TRADE_VALUE_RATIO_FIELD] = ratio
            observed += ratio is not None
            missing += ratio is None

        for row in rows:
            # Public summary rows omit their individual source date. Recover it
            # only from the same sealed scoring snapshot and identical numerator.
            session = _session(row.get("date"))
            if session is None and latest and row.get("short_trade_value_krw") == latest.get("short_trade_value_krw"):
                session = _session(latest.get("date"))
            if session is not None and (as_of is None or session > as_of):
                session = None
            supplement(row, session)
            for item in row.get("history", []):
                if isinstance(item, dict):
                    day = _session(item.get("date"))
                    supplement(item, day if day and as_of and day <= as_of else None)
    return {"observed": observed, "missing": missing, "matched_scoring_snapshot": bool(matched)}
