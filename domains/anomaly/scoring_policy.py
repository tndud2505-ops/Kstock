from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


KST = timezone(timedelta(hours=9))
ANOMALY_RISK_SCORING_VERSION = "short-loan-risk-overlay-v1"
DEFAULT_ANOMALY_SUMMARY_PATH = Path("cache/public_anomaly_summary.json")
MAX_ANOMALY_AGE_DAYS = 7


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _normalize_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def _parse_date(value: Any) -> date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value)))


def _short_risk_score(short_trade_ratio: Any) -> float:
    ratio = _number(short_trade_ratio)
    if ratio is None:
        return 0.0
    return round(_clamp((ratio - 10.0) / 30.0 * 100.0), 2)


def _loan_risk_score(loan_change_5d_pct: Any) -> float:
    change = _number(loan_change_5d_pct)
    if change is None:
        return 0.0
    return round(_clamp((change - 10.0) / 40.0 * 100.0), 2)


def _risk_penalty(short_risk_score: float, loan_risk_score: float) -> float:
    primary = max(short_risk_score, loan_risk_score) * 0.08
    secondary = min(short_risk_score, loan_risk_score) * 0.02
    return round(_clamp(primary + secondary, high=10.0), 2)


def _validated_snapshot(
    payload: dict[str, Any],
    *,
    expected_codes: set[str],
    today: date,
) -> dict[str, Any] | None:
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        return None
    if str(snapshot.get("freshness_status") or "").strip().lower() != "fresh":
        return None
    if int(snapshot.get("universe_count") or 0) != len(expected_codes):
        return None
    collected_count = int(snapshot.get("collected_count") or 0)
    if collected_count < max(1, math.ceil(len(expected_codes) * 0.90)):
        return None
    as_of_date = _parse_date(snapshot.get("as_of_date"))
    if as_of_date is None:
        return None
    age_days = (today - as_of_date).days
    if age_days < 0 or age_days > MAX_ANOMALY_AGE_DAYS:
        return None
    return snapshot


def build_anomaly_risk_by_code(
    payload: dict[str, Any],
    *,
    expected_codes: Iterable[str],
    today: date | None = None,
) -> dict[str, dict[str, Any]]:
    code_set = {
        code
        for raw_code in expected_codes
        if (code := _normalize_code(raw_code))
    }
    if not code_set:
        return {}
    observed_date = today or datetime.now(KST).date()
    snapshot = _validated_snapshot(payload, expected_codes=code_set, today=observed_date)
    if snapshot is None:
        return {}

    combined: dict[str, dict[str, Any]] = {}
    for item in payload.get("short_pressure") or []:
        if not isinstance(item, dict):
            continue
        code = _normalize_code(item.get("code"))
        if code not in code_set:
            continue
        combined.setdefault(code, {})["short_trade_ratio"] = _number(item.get("short_trade_ratio"))
    for item in payload.get("loan_pressure") or []:
        if not isinstance(item, dict):
            continue
        code = _normalize_code(item.get("code"))
        if code not in code_set:
            continue
        combined.setdefault(code, {})["loan_change_5d_pct"] = _number(item.get("loan_change_5d_pct"))

    result: dict[str, dict[str, Any]] = {}
    for code, metrics in combined.items():
        short_score = _short_risk_score(metrics.get("short_trade_ratio"))
        loan_score = _loan_risk_score(metrics.get("loan_change_5d_pct"))
        flags: list[str] = []
        if short_score > 0:
            flags.append("short_sale_pressure")
        if loan_score > 0:
            flags.append("loan_balance_pressure")
        penalty = _risk_penalty(short_score, loan_score)
        if penalty <= 0:
            continue
        result[code] = {
            "short_sale_risk_score": short_score,
            "loan_risk_score": loan_score,
            "anomaly_risk_penalty": penalty,
            "anomaly_risk_flags": flags,
            "short_trade_ratio": metrics.get("short_trade_ratio"),
            "loan_change_5d_pct": metrics.get("loan_change_5d_pct"),
            "anomaly_as_of_date": snapshot.get("as_of_date"),
            "anomaly_risk_scoring_version": ANOMALY_RISK_SCORING_VERSION,
        }
    return result


def load_anomaly_risk_by_code(
    *,
    expected_codes: Iterable[str],
    path: str | Path = DEFAULT_ANOMALY_SUMMARY_PATH,
    today: date | None = None,
) -> dict[str, dict[str, Any]]:
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return build_anomaly_risk_by_code(payload, expected_codes=expected_codes, today=today)
