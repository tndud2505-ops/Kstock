"""Validate the complete public static data contract.

This checker is intentionally Python-only so it can run in the Linux Docker
image as well as on the Windows operator machine.  It never calls broker
account, order, cancel, or autotrade paths; it only reads the generated public
JSON files.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
)


CODE_RE = re.compile(r"^[0-9]{6}$")
KST = ZoneInfo("Asia/Seoul")
ANOMALY_PRODUCTION_CALCULATION_VERSION = "kiwoom-rest-anomaly-v2"
ANOMALY_PRODUCTION_RISK_POLICY_VERSION = "short-loan-composite-risk-v2"
ANOMALY_LEGACY_CALCULATION_VERSION = "kiwoom-rest-anomaly-v1"
SUPPORTED_ANOMALY_HISTORY_MODES = {
    "unavailable_not_scored",
    "derived_unverified_scored",
}
PUBLIC_ARTIFACT_MAX_BYTES = 24 * 1024 * 1024
MOJIBAKE_MARKERS = ("\ufffd", "???", chr(0x80), chr(0xC3), chr(0xC2), chr(0xE2), chr(0xF0), chr(0x17D))
REQUIRED_SCAN_FIELDS = {
    "code",
    "name",
    "group_key",
    "signal_state",
    "pattern_name",
    "primary_chart_state",
    "scanned_at",
    "total_score",
    "rs_score",
    "quality_score",
    "pattern_score",
    "signal_reasons",
    "rs_gap",
    "similarity",
}
FORBIDDEN_PUBLIC_TRADING_FIELDS = {
    "trade_plan",
    "risk_reasons",
    "preclose_entry_score",
    "candidate_preclose_inputs",
    "candidate_preclose_context_source",
    "context_weakening_score",
    "group_breadth_weakness_score",
    "group_leader_weakness_score",
    "market_risk_off_score",
}

REQUIRED_DETAIL_FIELDS = {
    "code",
    "name",
    "group_key",
    "signal_state",
    "pattern_name",
    "primary_chart_state",
    "scanned_at",
    "total_score",
    "rs_score",
    "quality_score",
    "pattern_score",
    "reason",
    "signal_reasons",
    "score_profile_weights",
    "score_profile_source",
    "score_profile_id",
    "rank",
}


class QualityError(RuntimeError):
    pass


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise QualityError(f"missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise QualityError(f"invalid JSON: {path}: {exc}") from exc


def _validate_parameter_defaults(payload: Any) -> None:
    if not isinstance(payload, dict):
        raise QualityError("parameter-defaults.json must be an object")
    try:
        from scripts.export_trading_parameter_defaults import (
            validate_public_parameter_defaults,
        )

        validate_public_parameter_defaults(payload)
    except (ImportError, TypeError, ValueError) as exc:
        raise QualityError(f"parameter-defaults.json is invalid: {exc}") from exc


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise QualityError(f"{label} must be numeric, got boolean")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise QualityError(f"{label} must be numeric") from exc
    if not math.isfinite(number):
        raise QualityError(f"{label} must be finite")
    return number


def _required_text(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise QualityError(f"{label} is empty")
    return text


def _parse_timestamp(value: Any, label: str) -> datetime:
    text = _required_text(value, label)
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise QualityError(f"{label} is not ISO-8601: {text}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _assert_fresh(value: Any, label: str, max_age_hours: float, *, strict: bool = True) -> datetime:
    parsed = _parse_timestamp(value, label)
    age_hours = (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds() / 3600
    if age_hours < -0.1:
        raise QualityError(f"{label} is in the future: {parsed.isoformat()}")
    if strict and age_hours > max_age_hours:
        raise QualityError(f"{label} is stale: age_hours={age_hours:.2f} max={max_age_hours}")
    return parsed


def _codes_from_rows(rows: Iterable[Any], label: str) -> list[str]:
    codes: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise QualityError(f"{label}[{index}] must be an object")
        code = _required_text(row.get("code"), f"{label}[{index}].code")
        if not CODE_RE.fullmatch(code):
            raise QualityError(f"{label}[{index}].code is not a six-digit domestic code: {code}")
        codes.append(code)
    if len(codes) != len(set(codes)):
        raise QualityError(f"{label} contains duplicate codes")
    return codes


def _expected_candidate_weight_grid() -> list[dict[str, float]]:
    combinations: list[dict[str, float]] = []
    seen: set[tuple[float, float, float]] = set()

    def add(rs: float, pattern: float, quality: float) -> None:
        weights = {"rs": round(rs, 4), "pattern": round(pattern, 4), "quality": round(quality, 4)}
        key = (weights["rs"], weights["pattern"], weights["quality"])
        if key not in seen:
            seen.add(key)
            combinations.append(weights)

    add(50.0, 35.0, 15.0)
    for quality in (10.0, 15.0, 20.0):
        for rs in range(30, 75, 5):
            pattern = 100.0 - float(rs) - quality
            if 15.0 <= pattern <= 60.0:
                add(float(rs), pattern, quality)
    return combinations


def _expected_reason(row: dict[str, Any]) -> str:
    parts = [str(row.get("signal_state") or ""), str(row.get("pattern_name") or "")]
    if float(row.get("rs_score") or 0.0):
        parts.append(f"RS 점수 {float(row.get('rs_score') or 0.0):.0f}")
    if row.get("gap20") is not None:
        parts.append(f"gap20 {float(row['gap20']):.1f}")
    if row.get("atr") is not None:
        parts.append(f"ATR {float(row['atr']):.1f}")
    if float(row.get("bullish_score") or 0.0) > 0:
        parts.append(f"B{float(row.get('bullish_score') or 0.0):.0f}")
    if float(row.get("bearish_score") or 0.0) > 0:
        parts.append(f"Be{float(row.get('bearish_score') or 0.0):.0f}")
    if float(row.get("breakdown_score") or 0.0) > 0:
        parts.append(f"Bd{float(row.get('breakdown_score') or 0.0):.0f}")
    if float(row.get("anomaly_risk_penalty") or 0.0) > 0:
        parts.append(f"short/loan risk -{float(row.get('anomaly_risk_penalty') or 0.0):.1f}")
    return " / ".join(parts)


def _validate_scan(scan: Any, expected_count: int, min_rows: int, *, strict_freshness: bool) -> tuple[list[str], datetime]:
    if not isinstance(scan, dict):
        raise QualityError("scan-snapshot.json must be an object")
    rows = scan.get("rows")
    if not isinstance(rows, list):
        raise QualityError("scan snapshot rows must be a list")
    if len(rows) > expected_count or len(rows) < min_rows:
        raise QualityError(f"scan row count mismatch: actual={len(rows)} expected_max={expected_count} min={min_rows}")
    metadata = scan.get("snapshot")
    if not isinstance(metadata, dict):
        raise QualityError("scan snapshot metadata is missing")
    scanned_at = _assert_fresh(metadata.get("scanned_at"), "scan.snapshot.scanned_at", 72, strict=strict_freshness)
    total_scanned = int(_finite_number(metadata.get("total_scanned"), "scan.snapshot.total_scanned"))
    if total_scanned != len(rows):
        raise QualityError(f"scan total_scanned mismatch: {total_scanned} != {len(rows)}")
    codes = _codes_from_rows(rows, "scan.rows")
    for index, row in enumerate(rows):
        forbidden = sorted(FORBIDDEN_PUBLIC_TRADING_FIELDS.intersection(row))
        if forbidden:
            raise QualityError(
                f"scan.rows[{index}] contains private trading fields: {', '.join(forbidden)}"
            )
        missing = sorted(REQUIRED_SCAN_FIELDS - set(row))
        if missing:
            raise QualityError(f"scan.rows[{index}] missing fields: {', '.join(missing)}")
        for field in ("total_score", "rs_score", "quality_score", "pattern_score"):
            score = _finite_number(row[field], f"scan.rows[{index}].{field}")
            if score < 0 or score > 100:
                raise QualityError(f"scan.rows[{index}].{field} is outside 0..100")
        for field in ("rs_gap", "similarity"):
            if row.get(field) is not None:
                value = _finite_number(row[field], f"scan.rows[{index}].{field}")
                if field == "similarity" and (value < -1 or value > 1):
                    raise QualityError(f"scan.rows[{index}].similarity is outside -1..1")
        anomaly_penalty = _finite_number(
            row.get("anomaly_risk_penalty", 0.0),
            f"scan.rows[{index}].anomaly_risk_penalty",
        )
        if anomaly_penalty < 0 or anomaly_penalty > 10:
            raise QualityError(f"scan.rows[{index}].anomaly_risk_penalty is outside 0..10")

        if row.get("vol_ratio") is not None and _finite_number(row["vol_ratio"], f"scan.rows[{index}].vol_ratio") < 0:
            raise QualityError(f"scan.rows[{index}].vol_ratio is negative")
        reasons = row.get("signal_reasons")
        if not isinstance(reasons, list) or not any(str(item).strip() for item in reasons):
            raise QualityError(f"scan.rows[{index}].signal_reasons is empty")
        row_time = _parse_timestamp(row.get("scanned_at"), f"scan.rows[{index}].scanned_at")
        if abs((row_time - scanned_at).total_seconds()) > 300:
            raise QualityError(f"scan row timestamp diverges from snapshot: code={row['code']}")
    return codes, scanned_at


def _validate_detail(path: Path, scan_row: dict[str, Any], scanner_time: datetime) -> None:
    payload = _load_json(path)
    if not isinstance(payload, dict):
        raise QualityError(f"stock detail is not an object: {path}")
    forbidden = sorted(FORBIDDEN_PUBLIC_TRADING_FIELDS.intersection(payload))
    if forbidden:
        raise QualityError(
            f"{path} contains private trading fields: {', '.join(forbidden)}"
        )
    missing = sorted(REQUIRED_DETAIL_FIELDS - set(payload))
    if missing:
        raise QualityError(f"{path} missing fields: {', '.join(missing)}")
    code = str(scan_row["code"])
    if str(payload.get("code")) != code:
        raise QualityError(f"stock detail code mismatch: {path}")
    for field in ("name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at"):
        if str(payload.get(field)) != str(scan_row.get(field)):
            raise QualityError(f"stock detail mismatch code={code} field={field}")
    for field in ("total_score", "rs_score", "quality_score", "pattern_score"):
        left = _finite_number(payload.get(field), f"{path}.{field}")
        right = _finite_number(scan_row.get(field), f"scan[{code}].{field}")
        if abs(left - right) > 1e-6:
            raise QualityError(f"stock detail score mismatch code={code} field={field}")
    for field in (
        "reason",
        "score_profile_weights",
        "score_profile_source",
        "score_profile_id",
        "rank",
    ):
        if payload.get(field) != scan_row.get(field):
            raise QualityError(f"stock detail policy mismatch code={code} field={field}")
    reasons = payload.get("signal_reasons")
    if not isinstance(reasons, list) or not any(str(item).strip() for item in reasons):
        raise QualityError(f"stock detail signal_reasons is empty: {path}")
    detail_time = _parse_timestamp(payload.get("scanned_at"), f"{path}.scanned_at")
    if abs((detail_time - scanner_time).total_seconds()) > 300:
        raise QualityError(f"stock detail timestamp diverges from scanner: {path}")


def _parse_candle_date(value: Any, label: str) -> date:
    text = _required_text(value, label)
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(text[:10] if fmt == "%Y-%m-%d" else text, fmt).date()
        except ValueError:
            continue
    raise QualityError(f"invalid chart candle date: {label}={text}")


def _validate_chart(
    path: Path,
    code: str,
    scanner_date: date,
    expected_period: int,
    *,
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    payload = _load_json(path)
    if not isinstance(payload, dict):
        raise QualityError(f"stock chart is not an object: {path}")
    if str(payload.get("code")) != code:
        raise QualityError(f"stock chart code mismatch: {path}")
    if not _required_text(payload.get("name"), f"{path}.name"):
        raise QualityError(f"stock chart name is empty: {path}")
    if payload.get("period") is not None and int(_finite_number(payload.get("period"), f"{path}.period")) != expected_period:
        raise QualityError(f"stock chart period mismatch: {path}")
    if payload.get("period") is None:
        raise QualityError(f"stock chart period is missing: {path}")
    foreign_source = str(payload.get("foreign_avg_source") or "").strip()
    if foreign_source not in {"scan_snapshot", "unavailable"} and not allow_synthetic:
        raise QualityError(f"stock chart foreign_avg source is unsupported or synthetic: {path}")
    if foreign_source == "unavailable":
        foreign_avg = payload.get("foreign_avg")
        if foreign_avg not in (None, {"5d": None, "20d": None, "40d": None}):
            raise QualityError(f"unavailable foreign_avg must contain null levels: {path}")
    synthetic_foreign_avg = foreign_source not in {"scan_snapshot", "unavailable"}
    candles = payload.get("candles")
    if not isinstance(candles, list) or len(candles) < 20:
        raise QualityError(f"stock chart needs at least 20 candles: {path}")
    dates: list[date] = []
    for index, candle in enumerate(candles):
        if not isinstance(candle, dict):
            raise QualityError(f"chart candle is not an object: {path} index={index}")
        candle_date = _parse_candle_date(candle.get("date"), f"{path}.candles[{index}].date")
        dates.append(candle_date)
        values = {field: _finite_number(candle.get(field), f"{path}.candles[{index}].{field}") for field in ("open", "high", "low", "close", "volume")}
        if min(values[field] for field in ("open", "high", "low", "close")) <= 0 or values["volume"] < 0:
            raise QualityError(f"non-positive OHLC or negative volume: {path} index={index}")
        if values["high"] < max(values["open"], values["close"]) or values["low"] > min(values["open"], values["close"]) or values["high"] < values["low"]:
            raise QualityError(f"invalid OHLC bounds: {path} index={index}")
    if len(dates) != len(set(dates)) or dates != sorted(dates):
        raise QualityError(f"chart candles are not unique and ascending: {path}")
    age_days = (scanner_date - dates[-1]).days
    if age_days > 7 or age_days < -1:
        raise QualityError(f"chart latest candle diverges from scanner: {path} age_days={age_days}")
    traded_candles = [candle for candle in candles if _finite_number(candle.get("volume"), f"{path}.volume") > 0]
    latest_volume = (
        _finite_number(traded_candles[-1].get("volume"), f"{path}.candles[-1].volume")
        if traded_candles
        else 0.0
    )
    return {
        "latest_volume": latest_volume,
        "latest_candle_date": dates[-1],
        "zero_volume_days_5": sum(1 for candle in candles[-5:] if _finite_number(candle.get("volume"), f"{path}.volume") <= 0),
        "synthetic_foreign_avg": synthetic_foreign_avg,
    }


def _validate_anomaly(
    payload: Any,
    *,
    strict_freshness: bool,
    expected_universe_count: int,
    expected_codes: set[str],
    allow_legacy: bool = False,
) -> None:
    if not isinstance(payload, dict):
        raise QualityError("anomaly summary must be an object")
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        raise QualityError("anomaly snapshot is missing")
    if snapshot.get("source") != "kiwoom_rest" or snapshot.get("freshness_status") != "fresh":
        raise QualityError("anomaly source/freshness contract failed")
    calculation_version = snapshot.get("calculation_version")
    if calculation_version not in {
        ANOMALY_LEGACY_CALCULATION_VERSION,
        ANOMALY_PRODUCTION_CALCULATION_VERSION,
    }:
        raise QualityError("anomaly calculation version is unsupported")
    if not allow_legacy and calculation_version != ANOMALY_PRODUCTION_CALCULATION_VERSION:
        raise QualityError("production requires anomaly v2 full-universe risk_pressure")
    if [str(item) for item in snapshot.get("source_api_ids") or []] != ["ka90012", "ka20068", "ka10014"]:
        raise QualityError("anomaly source API ids are not the verified REST set")
    if int(_finite_number(snapshot.get("universe_count"), "anomaly.universe_count")) != expected_universe_count:
        raise QualityError(
            "anomaly universe count does not match the common scanner universe: "
            f"{snapshot.get('universe_count')} != {expected_universe_count}"
        )
    universe = int(snapshot["universe_count"])
    collected = int(_finite_number(snapshot.get("collected_count"), "anomaly.collected_count"))
    excluded = int(_finite_number(snapshot.get("excluded_count"), "anomaly.excluded_count"))
    if collected <= 0 or excluded < 0 or collected + excluded != universe or collected / universe < 0.90:
        raise QualityError("anomaly coverage/reconciliation failed")
    _assert_fresh(snapshot.get("collected_at"), "anomaly.snapshot.collected_at", 96, strict=strict_freshness)
    try:
        as_of = date.fromisoformat(_required_text(snapshot.get("as_of_date"), "anomaly.snapshot.as_of_date"))
    except ValueError as exc:
        raise QualityError("anomaly as_of_date is invalid") from exc
    if strict_freshness and (date.today() - as_of).days > 10:
        raise QualityError("anomaly as_of_date is stale")
    anomaly_fields = {
        "loan_pressure": ("code", "name", "loan_balance", "loan_change_5d_pct", "loan_repayment_qty", "price_change_5d_pct", "status", "summary_line"),
        "short_pressure": ("code", "name", "short_trade_qty", "short_trade_ratio", "volume_ratio", "price_change_5d_pct", "status", "summary_line"),
    }
    for name in ("loan_pressure", "short_pressure"):
        rows = payload.get(name)
        if not isinstance(rows, list):
            raise QualityError(f"anomaly {name} must be a list")
        if not rows:
            raise QualityError(f"anomaly {name} is empty")
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or not CODE_RE.fullmatch(str(row.get("code") or "")):
                raise QualityError(f"anomaly {name}[{index}] has invalid code")
            missing = sorted(set(anomaly_fields[name]) - set(row))
            if missing:
                raise QualityError(f"anomaly {name}[{index}] missing fields: {', '.join(missing)}")
            required_non_negative_fields = (
                ("loan_balance",)
                if name == "loan_pressure"
                else ("short_trade_qty", "short_trade_ratio")
            )
            optional_non_negative_fields = (
                ("loan_repayment_qty",)
                if name == "loan_pressure"
                else ("volume_ratio",)
            )
            for field in required_non_negative_fields:
                value = _finite_number(row.get(field), f"anomaly.{name}[{index}].{field}")
                if value < 0:
                    raise QualityError(f"anomaly.{name}[{index}].{field} is negative")
            for field in optional_non_negative_fields:
                raw_value = row.get(field)
                if raw_value is None:
                    continue
                value = _finite_number(raw_value, f"anomaly.{name}[{index}].{field}")
                if value < 0:
                    raise QualityError(f"anomaly.{name}[{index}].{field} is negative")
            if name == "loan_pressure":
                raw_loan_change = row.get("loan_change_5d_pct")
                if raw_loan_change is not None:
                    loan_change = _finite_number(raw_loan_change, f"anomaly.{name}[{index}].loan_change_5d_pct")
                    if loan_change < -100 or loan_change > 1000:
                        raise QualityError(f"anomaly.{name}[{index}].loan_change_5d_pct is outside -100..1000")
            raw_price_change = row.get("price_change_5d_pct")
            if raw_price_change is not None:
                price_change = _finite_number(raw_price_change, f"anomaly.{name}[{index}].price_change_5d_pct")
                if price_change < -100 or price_change > 1000:
                    raise QualityError(f"anomaly.{name}[{index}].price_change_5d_pct is outside -100..1000")
            if name == "short_pressure" and _finite_number(row.get("short_trade_ratio"), f"anomaly.{name}[{index}].short_trade_ratio") > 100:
                raise QualityError(f"anomaly.{name}[{index}].short_trade_ratio is above 100")
    risk_rows = payload.get("risk_pressure")
    is_v2 = calculation_version == ANOMALY_PRODUCTION_CALCULATION_VERSION
    if is_v2 and risk_rows is None:
        raise QualityError("anomaly v2 risk_pressure is required")
    if risk_rows is not None:
        if not isinstance(risk_rows, list) or not risk_rows:
            raise QualityError("anomaly risk_pressure must be a non-empty list")
        risk_codes: list[str] = []
        for index, row in enumerate(risk_rows):
            if not isinstance(row, dict) or not CODE_RE.fullmatch(str(row.get("code") or "")):
                raise QualityError(f"anomaly risk_pressure[{index}] has invalid code")
            risk_codes.append(str(row["code"]))
            raw_score = row.get("anomaly_risk_score")
            score = (
                _finite_number(
                    raw_score,
                    f"anomaly.risk_pressure[{index}].anomaly_risk_score",
                )
                if raw_score is not None
                else None
            )
            coverage = _finite_number(
                row.get("anomaly_risk_coverage_ratio"),
                f"anomaly.risk_pressure[{index}].anomaly_risk_coverage_ratio",
            )
            if (score is not None and not 0 <= score <= 100) or not 0 <= coverage <= 1:
                raise QualityError(f"anomaly risk_pressure[{index}] score contract failed")
            if is_v2:
                short_status = row.get("short_component_status")
                if short_status not in {"observed", "missing"}:
                    raise QualityError(f"anomaly risk_pressure[{index}] short status is invalid")
                if (score is None) != (short_status == "missing"):
                    raise QualityError(f"anomaly risk_pressure[{index}] null score/status mismatch")
                if row.get("loan_component_status") not in {"observed", "not_collected"}:
                    raise QualityError(f"anomaly risk_pressure[{index}] loan status is invalid")
                if row.get("net_short_component_status") not in {"observed", "not_collected"}:
                    raise QualityError(f"anomaly risk_pressure[{index}] net short status is invalid")
                if row.get("risk_policy_version") != ANOMALY_PRODUCTION_RISK_POLICY_VERSION:
                    raise QualityError(
                        f"anomaly risk_pressure[{index}] risk policy must be "
                        f"{ANOMALY_PRODUCTION_RISK_POLICY_VERSION}"
                    )
        if len(risk_codes) != len(set(risk_codes)):
            raise QualityError("anomaly risk_pressure contains duplicate codes")
        if is_v2 and (len(risk_codes) != expected_universe_count or set(risk_codes) != expected_codes):
            raise QualityError("anomaly v2 risk_pressure does not match the common scanner universe")


def _validate_simulation(
    payload: Any,
    *,
    strict_freshness: bool,
    expected_universe_codes: set[str],
    expected_snapshot_scanned_at: str,
    expected_latest_session: date,
    expected_weights: dict[str, float],
) -> None:
    """Validate simulation reconciliation and arithmetic without treating it as live trading."""
    if not isinstance(payload, dict):
        raise QualityError("short-term simulation summary must be an object")
    required = {"filters", "coverage", "models", "trade_rows", "methodology", "meta"}
    missing = sorted(required - set(payload))
    if missing:
        raise QualityError(f"short-term simulation missing fields: {', '.join(missing)}")
    filters = payload["filters"]
    coverage = payload["coverage"]
    methodology = payload["methodology"]
    meta = payload["meta"]
    expected_universe_count = len(expected_universe_codes)
    if not all(isinstance(item, dict) for item in (filters, coverage, methodology, meta)):
        raise QualityError("short-term simulation metadata sections must be objects")
    if filters.get("window") != "1m":
        raise QualityError("short-term simulation default window must be 1m")
    date_options = filters.get("date_options")
    if not isinstance(date_options, list) or not date_options or len(date_options) > 21:
        raise QualityError("short-term simulation default window must contain 1..21 trading dates")
    if methodology.get("fees_slippage_included") is not False:
        raise QualityError("short-term simulation must disclose fees_slippage_included=false")
    if methodology.get("price_basis") != "next_session_open":
        raise QualityError("short-term simulation price_basis is unsupported")
    if methodology.get("selection_mode") != "date_local_full_universe":
        raise QualityError("short-term simulation must rerank the full common universe on each date")
    if methodology.get("membership_mode") != "current_core_replayed":
        raise QualityError("short-term simulation must disclose current-core survivorship bias")
    anomaly_history_mode = str(meta.get("anomaly_history_mode") or "")
    if anomaly_history_mode not in SUPPORTED_ANOMALY_HISTORY_MODES:
        raise QualityError("simulation.meta.anomaly_history_mode mismatch")
    if methodology.get("anomaly_history_mode") != anomaly_history_mode:
        raise QualityError("simulation methodology and meta anomaly_history_mode differ")
    anomaly_scoring_version = str(meta.get("anomaly_scoring_version") or "")
    if anomaly_scoring_version != "short-loan-composite-risk-v2":
        raise QualityError("simulation.meta.anomaly_scoring_version mismatch")
    anomaly_history_row_count = meta.get("anomaly_history_row_count")
    if (
        isinstance(anomaly_history_row_count, bool)
        or not isinstance(anomaly_history_row_count, int)
        or anomaly_history_row_count < 0
        or (anomaly_history_mode == "derived_unverified_scored")
        != (anomaly_history_row_count > 0)
    ):
        raise QualityError("simulation.meta.anomaly_history_row_count mismatch")
    expected_meta = {
        "universe_id": "public_scan_common_equity_v1",
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "execution_price_basis": "next_session_open",
        "anomaly_history_mode": anomaly_history_mode,
        "anomaly_scoring_version": anomaly_scoring_version,
        "anomaly_history_row_count": anomaly_history_row_count,
        "simulation_logic_version": "shortterm-pit-next-open-v1",
        "rs_scoring_version": "group-laggard-follow-pit-v1",
    }
    for field, expected in expected_meta.items():
        if meta.get(field) != expected:
            raise QualityError(
                f"simulation.meta.{field} mismatch: actual={meta.get(field)!r} expected={expected!r}"
            )
    if not re.fullmatch(r"[0-9a-f]{64}", str(meta.get("base_id") or "")):
        raise QualityError("simulation.meta.base_id must be a SHA-256 identifier")
    if int(_finite_number(meta.get("universe_count"), "simulation.meta.universe_count")) != expected_universe_count:
        raise QualityError("simulation.meta.universe_count does not match the common scanner universe")
    if not re.fullmatch(r"[0-9a-f]{64}", str(meta.get("membership_fingerprint") or "")):
        raise QualityError("simulation.meta.membership_fingerprint must be a SHA-256 identifier")
    expected_fingerprint = hashlib.sha256(
        "\n".join(sorted(expected_universe_codes)).encode("ascii")
    ).hexdigest()
    if meta.get("membership_fingerprint") != expected_fingerprint:
        raise QualityError("simulation.meta.membership_fingerprint does not match the common scanner universe")
    simulation_snapshot_time = _parse_timestamp(
        meta.get("snapshot_scanned_at"),
        "simulation.meta.snapshot_scanned_at",
    )
    scanner_snapshot_time = _parse_timestamp(
        expected_snapshot_scanned_at,
        "scan.snapshot.scanned_at",
    )
    if simulation_snapshot_time > scanner_snapshot_time + timedelta(minutes=5):
        raise QualityError("simulation snapshot is newer than the scanner snapshot")
    expected_latest_session_text = expected_latest_session.strftime("%Y%m%d")
    if (
        simulation_snapshot_time != scanner_snapshot_time
        and str(filters.get("available_end_date") or "")
        != expected_latest_session_text
    ):
        raise QualityError(
            "simulation latest session does not match the scanner chart session"
        )
    score_weights = filters.get("score_weights")
    expected_summary_weights = {
        "rs": expected_weights["rs"],
        "chart": expected_weights["pattern"],
        "quality": expected_weights["quality"],
    }
    if filters.get("score_preset") != "custom" or score_weights != expected_summary_weights:
        raise QualityError("short-term simulation static summary weights do not match the effective runtime profile")
    for field in ("start_date", "end_date", "available_start_date", "available_end_date"):
        value = _required_text(filters.get(field), f"simulation.filters.{field}")
        if not re.fullmatch(r"\d{8}", value):
            raise QualityError(f"simulation.filters.{field} is not YYYYMMDD")
    if filters["start_date"] > filters["end_date"] or filters["available_start_date"] > filters["available_end_date"]:
        raise QualityError("simulation date range is reversed")
    top_n = int(_finite_number(filters.get("top_n"), "simulation.filters.top_n"))
    if top_n < 1 or top_n > 30:
        raise QualityError("simulation top_n is outside 1..30")
    for field in ("source_symbols", "simulated_symbols", "recommendation_episodes", "completed_trades", "excluded_symbols"):
        value = int(_finite_number(coverage.get(field), f"simulation.coverage.{field}"))
        if value < 0:
            raise QualityError(f"simulation.coverage.{field} is negative")
    if int(coverage["source_symbols"]) != expected_universe_count:
        raise QualityError(
            "simulation source universe does not match the common scanner universe: "
            f"{coverage['source_symbols']} != {expected_universe_count}"
        )
    if int(_finite_number(meta.get("included_row_count"), "simulation.meta.included_row_count")) != expected_universe_count:
        raise QualityError("simulation metadata does not include the full common scanner universe")
    if coverage["source_symbols"] != coverage["simulated_symbols"] or coverage["recommendation_episodes"] != coverage["completed_trades"]:
        raise QualityError("simulation coverage reconciliation failed")
    trade_rows = payload["trade_rows"]
    if not isinstance(trade_rows, list) or len(trade_rows) != int(coverage["completed_trades"]):
        raise QualityError("simulation top-level trade_rows count mismatch")
    for index, trade in enumerate(trade_rows):
        if not isinstance(trade, dict) or not CODE_RE.fullmatch(str(trade.get("code") or "")):
            raise QualityError(f"simulation.trade_rows[{index}] has invalid code")
        if str(trade["code"]) not in expected_universe_codes:
            raise QualityError(f"simulation.trade_rows[{index}] is outside the common scanner universe")
        for field in ("signal_date", "entry_date", "exit_date"):
            value = _required_text(trade.get(field), f"simulation.trade_rows[{index}].{field}")
            if not re.fullmatch(r"\d{8}", value):
                raise QualityError(f"simulation.trade_rows[{index}].{field} is not YYYYMMDD")
        if trade["signal_date"] >= trade["entry_date"]:
            raise QualityError(f"simulation.trade_rows[{index}] is not entered after its signal date")
        if trade["exit_date"] < trade["entry_date"]:
            raise QualityError(f"simulation.trade_rows[{index}] exits before entry")
        entry = _finite_number(trade.get("entry_price"), f"simulation.trade_rows[{index}].entry_price")
        exit_price = _finite_number(trade.get("exit_price"), f"simulation.trade_rows[{index}].exit_price")
        if entry <= 0 or exit_price <= 0:
            raise QualityError(f"simulation.trade_rows[{index}] has non-positive price")
        if _finite_number(trade.get("hold_days"), f"simulation.trade_rows[{index}].hold_days") < 1:
            raise QualityError(f"simulation.trade_rows[{index}] has invalid hold_days")
        _finite_number(trade.get("return_pct"), f"simulation.trade_rows[{index}].return_pct")
    models = payload["models"]
    if not isinstance(models, dict) or set(models) != {"recommendation_lifecycle", "recommendation_plan_guard"}:
        raise QualityError("simulation model set is incomplete")
    for model_name, model in models.items():
        if not isinstance(model, dict):
            raise QualityError(f"simulation model is not an object: {model_name}")
        model_trades = model.get("trade_rows")
        equity_curve = model.get("equity_curve")
        trade_count = int(_finite_number(model.get("trade_count"), f"simulation.models.{model_name}.trade_count"))
        if not isinstance(model_trades, list) or len(model_trades) != trade_count or trade_count != len(trade_rows):
            raise QualityError(f"simulation model trade count mismatch: {model_name}")
        if not isinstance(equity_curve, list) or not equity_curve:
            raise QualityError(f"simulation model equity curve is empty: {model_name}")
        dates: list[str] = []
        for point_index, point in enumerate(equity_curve):
            if not isinstance(point, dict):
                raise QualityError(f"simulation equity point is not an object: {model_name}[{point_index}]")
            value = _required_text(point.get("date"), f"simulation.models.{model_name}.equity_curve[{point_index}].date")
            if not re.fullmatch(r"\d{8}", value):
                raise QualityError(f"simulation equity date is invalid: {model_name}[{point_index}]")
            dates.append(value)
            for field in ("daily_return_pct", "cumulative_return_pct", "open_position_count"):
                if _finite_number(point.get(field), f"simulation.models.{model_name}.equity_curve[{point_index}].{field}") < 0 and field == "open_position_count":
                    raise QualityError(f"simulation open_position_count is negative: {model_name}[{point_index}]")
        if dates != sorted(dates) or len(dates) != len(set(dates)):
            raise QualityError(f"simulation equity dates are not unique and ascending: {model_name}")


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_artifact_descriptor(
    data_root: Path,
    descriptor: Any,
    *,
    expected_public_path: str | None = None,
) -> Path:
    if not isinstance(descriptor, dict):
        raise QualityError("public artifact descriptor is missing")
    public_path = _required_text(descriptor.get("path"), "artifact.path")
    if expected_public_path is not None and public_path != expected_public_path:
        raise QualityError(f"public artifact path mismatch: {public_path} != {expected_public_path}")
    if not public_path.startswith("data/") or ".." in Path(public_path).parts:
        raise QualityError(f"public artifact path is invalid: {public_path}")
    path = data_root / public_path.removeprefix("data/")
    if not path.is_file():
        raise QualityError(f"public artifact is missing: {public_path}")
    expected_bytes = int(_finite_number(descriptor.get("bytes"), f"{public_path}.bytes"))
    if path.stat().st_size != expected_bytes:
        raise QualityError(f"public artifact byte count mismatch: {public_path}")
    if expected_bytes > PUBLIC_ARTIFACT_MAX_BYTES:
        raise QualityError(
            f"public artifact exceeds the Cloudflare Pages per-file limit: "
            f"{public_path}={expected_bytes}>{PUBLIC_ARTIFACT_MAX_BYTES}"
        )
    expected_hash = _required_text(descriptor.get("sha256"), f"{public_path}.sha256")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_hash) or _sha256_path(path) != expected_hash:
        raise QualityError(f"public artifact SHA-256 mismatch: {public_path}")
    return path


def _validate_simulation_replay_base(
    data_root: Path,
    manifest: Any,
    summary: Any,
    *,
    expected_codes: set[str],
) -> dict[str, Any]:
    if not isinstance(manifest, dict) or not isinstance(summary, dict):
        raise QualityError("simulation replay manifest/summary is invalid")
    descriptor = manifest.get("simulation_replay")
    if not isinstance(descriptor, dict):
        raise QualityError("manifest simulation_replay is missing")
    public_path = _required_text(descriptor.get("path"), "manifest.simulation_replay.path")
    if not re.fullmatch(r"data/simulation/shortterm-replay-[0-9a-f]{16}\.json(?:\.gz)?", public_path):
        raise QualityError("manifest simulation replay path is invalid")
    base_path = _validate_artifact_descriptor(data_root, descriptor)
    encoding = str(descriptor.get("encoding") or "identity")
    if encoding == "gzip":
        if not public_path.endswith(".json.gz"):
            raise QualityError("gzip simulation replay path must end with .json.gz")
        try:
            raw_payload = gzip.decompress(base_path.read_bytes())
        except (OSError, EOFError) as exc:
            raise QualityError("gzip simulation replay could not be decompressed") from exc
        if int(descriptor.get("uncompressed_bytes") or -1) != len(raw_payload):
            raise QualityError("gzip simulation replay uncompressed byte count mismatch")
        try:
            payload = json.loads(raw_payload.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise QualityError("gzip simulation replay contains invalid JSON") from exc
    elif encoding == "identity":
        if public_path.endswith(".gz"):
            raise QualityError("compressed simulation replay is missing gzip encoding metadata")
        payload = _load_json(base_path)
    else:
        raise QualityError(f"simulation replay encoding is unsupported: {encoding}")
    if not isinstance(payload, dict) or payload.get("schema_version") != 5 or payload.get("max_window") != "1y":
        raise QualityError("simulation replay base schema/window is unsupported")
    base_id = _required_text(payload.get("base_id"), "simulation_replay.base_id")
    if not re.fullmatch(r"[0-9a-f]{64}", base_id) or descriptor.get("base_id") != base_id:
        raise QualityError("simulation replay base_id mismatch")
    meta = payload.get("meta")
    symbols = payload.get("symbol_meta")
    replays = payload.get("replays")
    anomaly_history = payload.get("anomaly_history")
    if not isinstance(meta, dict) or not isinstance(symbols, list) or not isinstance(replays, list) or not isinstance(anomaly_history, list):
        raise QualityError("simulation replay base sections are invalid")
    summary_meta = summary.get("meta") if isinstance(summary.get("meta"), dict) else {}
    for field in (
        "base_id",
        "membership_fingerprint",
        "universe_count",
        "snapshot_scanned_at",
        "simulation_logic_version",
        "rs_scoring_version",
        "anomaly_history_mode",
        "anomaly_scoring_version",
        "anomaly_history_row_count",
        "replay_row_count",
        "rs_component_row_count",
        "rs_component_coverage_ratio",
    ):
        if meta.get(field) != summary_meta.get(field):
            raise QualityError(f"simulation replay/summary metadata mismatch: {field}")
    for field in ("schema_version", "membership_fingerprint", "universe_count", "snapshot_scanned_at"):
        source_value = payload.get(field) if field == "schema_version" else meta.get(field)
        if descriptor.get(field) != source_value:
            raise QualityError(f"simulation replay descriptor mismatch: {field}")

    symbol_codes = _codes_from_rows(symbols, "simulation_replay.symbol_meta")
    if set(symbol_codes) != expected_codes or len(replays) != len(symbol_codes):
        raise QualityError("simulation replay does not match the common scanner universe")
    replay_codes: set[str] = set()
    replay_row_count = 0
    rs_component_row_count = 0
    for replay_index, replay in enumerate(replays):
        if not isinstance(replay, dict):
            raise QualityError(f"simulation replay row is invalid: {replay_index}")
        code = str(replay.get("code") or "")
        rows = replay.get("rows")
        if code not in expected_codes or code in replay_codes or not isinstance(rows, list) or not rows or len(rows) > 252:
            raise QualityError(f"simulation replay metadata is invalid: {replay_index}")
        replay_codes.add(code)
        previous_date = ""
        for row_index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise QualityError(f"simulation replay bar is invalid: {replay_index}:{row_index}")
            date_value = str(row.get("date") or "")
            if not re.fullmatch(r"\d{8}", date_value) or date_value <= previous_date:
                raise QualityError(f"simulation replay date is invalid: {replay_index}:{row_index}")
            previous_date = date_value
            prices = [
                _finite_number(row.get(field), f"simulation_replay[{replay_index}:{row_index}].{field}")
                for field in ("open", "high", "low", "close")
            ]
            if min(prices) <= 0 or prices[2] > prices[1]:
                raise QualityError(f"simulation replay price is invalid: {replay_index}:{row_index}")
            for field in ("rs_gap", "similarity"):
                if field not in row:
                    raise QualityError(
                        f"simulation replay raw RS field is missing: {replay_index}:{row_index}:{field}"
                    )
            rs_gap = row.get("rs_gap")
            similarity = row.get("similarity")
            if rs_gap is not None:
                _finite_number(rs_gap, f"simulation_replay[{replay_index}:{row_index}].rs_gap")
            if similarity is not None:
                similarity_value = _finite_number(
                    similarity,
                    f"simulation_replay[{replay_index}:{row_index}].similarity",
                )
                if not -1.000001 <= similarity_value <= 1.000001:
                    raise QualityError(
                        f"simulation replay similarity is invalid: {replay_index}:{row_index}"
                    )
            if rs_gap is not None and similarity is not None:
                rs_component_row_count += 1
            replay_row_count += 1
    if int(meta.get("replay_row_count") or -1) != replay_row_count:
        raise QualityError("simulation replay metadata row count mismatch")
    if int(meta.get("rs_component_row_count") or -1) != rs_component_row_count:
        raise QualityError("simulation replay metadata RS component count mismatch")
    expected_rs_coverage = round(rs_component_row_count / replay_row_count, 6) if replay_row_count else 0.0
    if abs(float(meta.get("rs_component_coverage_ratio") or 0.0) - expected_rs_coverage) > 0.000001:
        raise QualityError("simulation replay metadata RS component coverage mismatch")
    if int(descriptor.get("rs_component_row_count") or -1) != rs_component_row_count:
        raise QualityError("simulation replay descriptor RS component count mismatch")
    if abs(float(descriptor.get("rs_component_coverage_ratio") or 0.0) - expected_rs_coverage) > 0.000001:
        raise QualityError("simulation replay descriptor RS component coverage mismatch")
    if replay_codes != expected_codes:
        raise QualityError("simulation replay code coverage is incomplete")

    anomaly_row_count = 0
    anomaly_codes: set[str] = set()
    for history_index, history in enumerate(anomaly_history):
        if not isinstance(history, dict):
            raise QualityError(f"simulation anomaly history is invalid: {history_index}")
        code = str(history.get("code") or "")
        rows = history.get("rows")
        if code not in expected_codes or code in anomaly_codes or not isinstance(rows, list):
            raise QualityError(f"simulation anomaly history metadata is invalid: {history_index}")
        anomaly_codes.add(code)
        anomaly_row_count += len(rows)
    if int(meta.get("anomaly_history_row_count") or 0) != anomaly_row_count:
        raise QualityError("simulation anomaly history row count mismatch")
    if int(descriptor.get("replay_count") or -1) != len(replays) or int(descriptor.get("replay_row_count") or -1) != replay_row_count:
        raise QualityError("simulation replay descriptor counts mismatch")
    if int(descriptor.get("anomaly_history_row_count", -1)) != anomaly_row_count:
        raise QualityError("simulation anomaly descriptor row count mismatch")
    return {
        "path": str(base_path),
        "base_id": base_id,
        "encoding": encoding,
        "compressed_bytes": base_path.stat().st_size if encoding == "gzip" else None,
        "uncompressed_bytes": int(descriptor.get("uncompressed_bytes") or base_path.stat().st_size),
        "compression_ratio": descriptor.get("compression_ratio") if encoding == "gzip" else 1.0,
        "symbol_count": len(symbol_codes),
        "replay_row_count": replay_row_count,
        "rs_component_row_count": rs_component_row_count,
        "rs_component_coverage_ratio": expected_rs_coverage,
        "anomaly_history_row_count": anomaly_row_count,
    }


def _validate_simulation_feature_tape_set(
    data_root: Path,
    manifest: Any,
    summary: Any,
    *,
    expected_codes: set[str],
) -> dict[str, Any]:
    descriptor = manifest.get("simulation_feature_tape_set") if isinstance(manifest, dict) else None
    if not isinstance(descriptor, dict):
        raise QualityError("manifest simulation_feature_tape_set is missing")
    body = dict(descriptor)
    descriptor_id = str(body.pop("descriptor_id", ""))
    if (
        descriptor.get("schema_version") != "public-shortterm-feature-tape-set-v1"
        or descriptor.get("delivery") != "pages-feature-tape-set-v1"
        or descriptor.get("public_simulation_only") is not True
        or descriptor.get("orders_authorized") is not False
        or descriptor.get("partition_semantics")
        != "storage_only_global_session_reducer_required"
        or descriptor_id
        != hashlib.sha256(
            json.dumps(
                body,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
    ):
        raise QualityError("simulation feature-tape descriptor identity mismatch")
    objects = descriptor.get("objects")
    if not isinstance(objects, list) or not objects:
        raise QualityError("simulation feature-tape object inventory is missing")
    observed_paths: set[str] = set()
    set_manifest_path: Path | None = None
    for row in objects:
        if not isinstance(row, dict):
            raise QualityError("simulation feature-tape object is invalid")
        public_path = str(row.get("path") or "")
        if (
            not public_path.startswith("data/simulation/feature-tape-sets/")
            or public_path in observed_paths
        ):
            raise QualityError("simulation feature-tape object path is invalid")
        observed_paths.add(public_path)
        path = _validate_artifact_descriptor(data_root, row)
        if row.get("relative_path") == "manifest.json":
            set_manifest_path = path
    if set_manifest_path is None:
        raise QualityError("simulation feature-tape set manifest is missing")
    try:
        set_manifest = read_feature_tape_set_manifest(
            set_manifest_path,
            expected_set_id=str(descriptor.get("set_id") or ""),
        )
        replay_row_count = 0
        replay_codes: set[str] = set()
        for row in iter_feature_tape_set_rows(set_manifest_path):
            replay_row_count += 1
            replay_codes.add(str(row.get("code") or ""))
    except ValueError as exc:
        raise QualityError("simulation feature-tape set verification failed") from exc
    expected_membership = hashlib.sha256(
        "\n".join(sorted(expected_codes)).encode("ascii")
    ).hexdigest()
    summary_meta = summary.get("meta") if isinstance(summary, dict) else None
    if (
        replay_codes != expected_codes
        or replay_row_count != int(set_manifest.get("row_count") or -1)
        or int(descriptor.get("universe_count") or 0) != len(expected_codes)
        or int(set_manifest.get("universe_count") or 0) != len(expected_codes)
        or descriptor.get("membership_fingerprint") != expected_membership
        or set_manifest.get("ordered_codes_sha256") != expected_membership
        or int(descriptor.get("partition_count") or 0)
        != len(set_manifest.get("partitions") or [])
        or not isinstance(summary_meta, dict)
        or int(summary_meta.get("universe_count") or 0) != len(expected_codes)
        or summary_meta.get("membership_fingerprint") != expected_membership
    ):
        raise QualityError("simulation feature-tape set does not match the public universe")
    return {
        "path": str(set_manifest_path),
        "set_id": set_manifest["set_id"],
        "encoding": "partitioned_binary_gzip",
        "symbol_count": len(replay_codes),
        "replay_row_count": replay_row_count,
        "partition_count": len(set_manifest["partitions"]),
        "object_count": len(objects),
    }


def _validate_candidate_weight_policy(
    payload: Any,
    *,
    expected_universe_codes: set[str] | None = None,
    simulation_summary: dict[str, Any] | None = None,
    max_age_hours: float = 192.0,
) -> None:
    if not isinstance(payload, dict):
        raise QualityError("candidate weight policy must be an object")
    if int(payload.get("schema_version") or 0) != 2:
        raise QualityError("candidate weight policy schema_version must be 2")
    allowed_fields = {
        "schema_version",
        "policy_id",
        "window",
        "generated_at",
        "session_date",
        "display_performance_window",
        "research_only",
        "live_authority",
        "candidate_score_source",
        "selection_objective",
        "selected_weights",
        "selected_metrics",
        "evaluated_count",
        "research_timing",
        "promotion_eligible",
        "evidence_status",
        "limitations",
        "meta",
    }
    if set(payload) != allowed_fields:
        raise QualityError("candidate weight policy fields do not match the research-only schema")
    if not re.fullmatch(r"[0-9a-f]{64}", str(payload.get("policy_id") or "")):
        raise QualityError("candidate weight policy_id must be a SHA-256 identifier")
    expected_policy = {
        "window": "3m",
        "display_performance_window": "1m",
        "research_only": True,
        "live_authority": False,
        "candidate_score_source": "public_3m_research_replay",
        "selection_objective": "max_recommendation_plan_guard_cumulative_return_pct",
        "promotion_eligible": False,
        "evidence_status": "needs_evidence",
    }
    for field, expected in expected_policy.items():
        if payload.get(field) != expected:
            raise QualityError(f"candidate weight policy {field} mismatch")
    expected_grid = _expected_candidate_weight_grid()
    if int(_finite_number(payload.get("evaluated_count"), "candidate_weight_policy.evaluated_count")) != len(expected_grid):
        raise QualityError("candidate weight policy evaluated_count does not match the public research grid")
    research_timing = payload.get("research_timing")
    timing_fields = {
        "status",
        "clock",
        "combination_count",
        "completed_count",
        "attempt_count",
        "total_duration_seconds",
        "sum_combination_duration_seconds",
        "average_combination_duration_seconds",
        "min_combination_duration_seconds",
        "max_combination_duration_seconds",
        "projected_total_duration_seconds",
        "combinations",
    }
    if not isinstance(research_timing, dict) or set(research_timing) != timing_fields:
        raise QualityError("candidate weight policy research_timing is invalid")
    if int(_finite_number(research_timing.get("combination_count"), "candidate_weight_policy.research_timing.combination_count")) != len(expected_grid):
        raise QualityError("candidate weight policy research_timing combination_count mismatch")
    timing_status = str(research_timing.get("status") or "")
    if timing_status == "not_recorded_legacy_artifact":
        if (
            research_timing.get("clock") != "not_recorded"
            or int(_finite_number(research_timing.get("completed_count"), "candidate_weight_policy.research_timing.completed_count")) != 0
            or int(_finite_number(research_timing.get("attempt_count"), "candidate_weight_policy.research_timing.attempt_count")) != 0
            or research_timing.get("combinations") != []
        ):
            raise QualityError("candidate weight policy legacy research_timing is invalid")
        for field in (
            "total_duration_seconds",
            "sum_combination_duration_seconds",
            "average_combination_duration_seconds",
            "min_combination_duration_seconds",
            "max_combination_duration_seconds",
            "projected_total_duration_seconds",
        ):
            if research_timing.get(field) is not None:
                raise QualityError("candidate weight policy legacy research_timing durations must be null")
    elif timing_status == "complete":
        if research_timing.get("clock") != "monotonic":
            raise QualityError("candidate weight policy research_timing clock mismatch")
        if int(_finite_number(research_timing.get("completed_count"), "candidate_weight_policy.research_timing.completed_count")) != len(expected_grid):
            raise QualityError("candidate weight policy research_timing completed_count mismatch")
        if int(_finite_number(research_timing.get("attempt_count"), "candidate_weight_policy.research_timing.attempt_count")) < 1:
            raise QualityError("candidate weight policy research_timing attempt_count is invalid")
        combinations = research_timing.get("combinations")
        if not isinstance(combinations, list) or len(combinations) != len(expected_grid):
            raise QualityError("candidate weight policy research_timing combinations are incomplete")
        durations: list[float] = []
        for index, (combination, expected_weights) in enumerate(zip(combinations, expected_grid, strict=True), start=1):
            if not isinstance(combination, dict) or set(combination) != {"combination_index", "weights", "duration_seconds"}:
                raise QualityError("candidate weight policy research_timing combination is invalid")
            if int(_finite_number(combination.get("combination_index"), "candidate_weight_policy.research_timing.combination_index")) != index:
                raise QualityError("candidate weight policy research_timing combination_index mismatch")
            if combination.get("weights") != expected_weights:
                raise QualityError("candidate weight policy research_timing weights mismatch")
            duration = _finite_number(
                combination.get("duration_seconds"),
                "candidate_weight_policy.research_timing.duration_seconds",
            )
            if duration < 0.0:
                raise QualityError("candidate weight policy research_timing duration is negative")
            durations.append(duration)
        duration_sum = sum(durations)
        average_duration = duration_sum / len(durations)
        expected_aggregates = {
            "sum_combination_duration_seconds": duration_sum,
            "average_combination_duration_seconds": average_duration,
            "min_combination_duration_seconds": min(durations),
            "max_combination_duration_seconds": max(durations),
            "projected_total_duration_seconds": average_duration * len(expected_grid),
        }
        for field, expected in expected_aggregates.items():
            actual = _finite_number(research_timing.get(field), f"candidate_weight_policy.research_timing.{field}")
            if abs(actual - expected) > 0.01:
                raise QualityError(f"candidate weight policy research_timing {field} mismatch")
        total_duration = _finite_number(
            research_timing.get("total_duration_seconds"),
            "candidate_weight_policy.research_timing.total_duration_seconds",
        )
        if total_duration < 0.0 or total_duration + 0.01 < duration_sum:
            raise QualityError("candidate weight policy research_timing total_duration_seconds mismatch")
    else:
        raise QualityError("candidate weight policy research_timing status mismatch")
    generated_at = _parse_timestamp(payload.get("generated_at"), "candidate_weight_policy.generated_at")
    if generated_at.utcoffset() != timezone.utc.utcoffset(generated_at):
        raise QualityError("candidate weight policy generated_at must use UTC")
    now = datetime.now(timezone.utc)
    age_seconds = (now - generated_at.astimezone(timezone.utc)).total_seconds()
    if age_seconds < -300 or age_seconds > max_age_hours * 60 * 60:
        raise QualityError("candidate weight policy artifact is older than the research retention window")
    session_date = _required_text(payload.get("session_date"), "candidate_weight_policy.session_date")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", session_date):
        raise QualityError("candidate weight policy session_date is invalid")
    if session_date != generated_at.astimezone(KST).date().isoformat():
        raise QualityError("candidate weight policy session_date does not match artifact generation time")
    weights = payload.get("selected_weights")
    if not isinstance(weights, dict) or set(weights) != {"rs", "pattern", "quality"}:
        raise QualityError("candidate weight policy selected_weights is invalid")
    normalized_weights = {
        field: _finite_number(weights.get(field), f"candidate_weight_policy.selected_weights.{field}")
        for field in ("rs", "pattern", "quality")
    }
    if any(value < 0 or value > 100 for value in normalized_weights.values()):
        raise QualityError("candidate weight policy selected_weights is outside 0..100")
    if abs(sum(normalized_weights.values()) - 100.0) > 0.001:
        raise QualityError("candidate weight policy selected_weights must sum to 100")
    expected_weight_keys = {
        tuple(item[field] for field in ("rs", "pattern", "quality"))
        for item in expected_grid
    }
    selected_weight_key = tuple(normalized_weights[field] for field in ("rs", "pattern", "quality"))
    if selected_weight_key not in expected_weight_keys:
        raise QualityError("candidate weight policy selected_weights is outside the public research grid")
    metrics = payload.get("selected_metrics")
    metric_fields = {
        "cumulative_return_pct",
        "max_drawdown_pct",
        "average_trade_return_pct",
        "win_rate_pct",
        "trade_count",
    }
    if not isinstance(metrics, dict) or set(metrics) != metric_fields:
        raise QualityError("candidate weight policy selected_metrics is invalid")
    for field in metric_fields:
        _finite_number(metrics.get(field), f"candidate_weight_policy.selected_metrics.{field}")
    if float(metrics["trade_count"]) < 0:
        raise QualityError("candidate weight policy trade_count is negative")
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        raise QualityError("candidate weight policy meta is missing")
    anomaly_history_mode = str(meta.get("anomaly_history_mode") or "")
    if anomaly_history_mode not in SUPPORTED_ANOMALY_HISTORY_MODES:
        raise QualityError("candidate weight policy meta.anomaly_history_mode mismatch")
    anomaly_scoring_version = str(meta.get("anomaly_scoring_version") or "")
    if anomaly_scoring_version != "short-loan-composite-risk-v2":
        raise QualityError("candidate weight policy meta.anomaly_scoring_version mismatch")
    anomaly_history_row_count = meta.get("anomaly_history_row_count")
    if (
        isinstance(anomaly_history_row_count, bool)
        or not isinstance(anomaly_history_row_count, int)
        or anomaly_history_row_count < 0
        or (anomaly_history_mode == "derived_unverified_scored")
        != (anomaly_history_row_count > 0)
    ):
        raise QualityError("candidate weight policy meta.anomaly_history_row_count mismatch")
    expected_limitations = {
        "point_in_time_membership_included": False,
        "fees_slippage_included": False,
        "historical_anomaly_scoring_included": (
            anomaly_history_mode == "derived_unverified_scored"
        ),
    }
    if payload.get("limitations") != expected_limitations:
        raise QualityError("candidate weight policy limitations mismatch")
    meta_universe_count = meta.get("universe_count")
    if isinstance(meta_universe_count, bool) or not isinstance(meta_universe_count, int) or meta_universe_count <= 0:
        raise QualityError("candidate weight policy meta.universe_count is invalid")
    expected_meta = {
        "universe_id": "public_scan_common_equity_v1",
        "universe_count": meta_universe_count,
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "simulation_logic_version": "shortterm-pit-next-open-v1",
        "rs_scoring_version": "group-laggard-follow-pit-v1",
        "anomaly_history_mode": anomaly_history_mode,
        "anomaly_scoring_version": anomaly_scoring_version,
        "anomaly_history_row_count": anomaly_history_row_count,
        "price_basis": "next_session_open",
        "fees_slippage_included": False,
    }
    for field, expected in expected_meta.items():
        if meta.get(field) != expected:
            raise QualityError(f"candidate weight policy meta.{field} mismatch")
    for field in ("base_id", "membership_fingerprint"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(meta.get(field) or "")):
            raise QualityError(f"candidate weight policy meta.{field} must be SHA-256")
    if (
        expected_universe_codes is not None
        and meta.get("membership_fingerprint") != hashlib.sha256(
            "\n".join(sorted(expected_universe_codes)).encode("ascii")
        ).hexdigest()
    ):
        raise QualityError("candidate weight policy fingerprint does not match its requested evidence universe")
    _parse_timestamp(meta.get("snapshot_scanned_at"), "candidate_weight_policy.meta.snapshot_scanned_at")
    identity = {
        "window": "3m",
        "base_id": meta["base_id"],
        "membership_fingerprint": meta["membership_fingerprint"],
        "selected_weights": normalized_weights,
    }
    expected_policy_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if payload.get("policy_id") != expected_policy_id:
        raise QualityError("candidate weight policy_id does not match its contents")


def _validate_scan_weight_application(
    scan: dict[str, Any],
    *,
    parameter_defaults: dict[str, Any],
    expected_universe_codes: set[str],
) -> None:
    try:
        outer = parameter_defaults["shortterm"]["score"]["outer"]
        normalized_weights = {
            "rs": float(outer["rs"]),
            "pattern": float(outer["pattern"]),
            "quality": float(outer["quality"]),
        }
        selection = parameter_defaults["selection"]
        expected_profile_id = str(selection["effective_profile_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise QualityError("parameter defaults runtime score profile is invalid") from exc
    if abs(sum(normalized_weights.values()) - 100.0) > 0.001:
        raise QualityError("parameter defaults runtime score weights must sum to 100")
    if not expected_profile_id.strip():
        raise QualityError("parameter defaults effective runtime profile ID is invalid")
    expected_fingerprint = hashlib.sha256(
        "\n".join(sorted(expected_universe_codes)).encode("ascii")
    ).hexdigest()
    metadata = scan.get("snapshot")
    if not isinstance(metadata, dict):
        raise QualityError("scan snapshot metadata is missing")
    expected_metadata = {
        "weights": normalized_weights,
        "score_profile_weights": normalized_weights,
        "score_profile_source": "sealed_trading_parameter_profile",
        "score_profile_id": expected_profile_id,
        "membership_fingerprint": expected_fingerprint,
    }
    for field, expected in expected_metadata.items():
        if metadata.get(field) != expected:
            raise QualityError(f"scan.snapshot.{field} does not match the effective runtime profile")
    _required_text(
        metadata.get("score_profile_applied_at"),
        "scan.snapshot.score_profile_applied_at",
    )
    legacy_candidate_fields = {
        "candidate_score_weights",
        "candidate_score_weights_applied_at",
        "candidate_score_source",
        "candidate_weight_policy_id",
        "candidate_weight_window",
    }
    if legacy_candidate_fields.intersection(metadata):
        raise QualityError("scan snapshot still exposes research-candidate weights as the active profile")

    rows = scan.get("rows") or []
    totals: list[float] = []
    weight_total = sum(normalized_weights.values())
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise QualityError(f"scan.rows[{index}] must be an object")
        expected_row_metadata = {
            "score_profile_weights": normalized_weights,
            "score_profile_source": "sealed_trading_parameter_profile",
            "score_profile_id": expected_profile_id,
        }
        for field, expected in expected_row_metadata.items():
            if row.get(field) != expected:
                raise QualityError(f"scan.rows[{index}].{field} does not match the effective runtime profile")
        if legacy_candidate_fields.intersection(row):
            raise QualityError(f"scan.rows[{index}] still exposes research-candidate weights as active")

        anomaly_penalty = max(0.0, min(10.0, float(row.get("anomaly_risk_penalty") or 0.0)))
        expected_total = round(
            max(
                0.0,
                min(
                    100.0,
                    normalized_weights["rs"] / weight_total * float(row.get("rs_score") or 0.0)
                    + normalized_weights["pattern"] / weight_total * float(row.get("pattern_score") or 0.0)
                    + normalized_weights["quality"] / weight_total * float(row.get("quality_score") or 0.0)
                    - anomaly_penalty,
                ),
            ),
            2,
        )
        actual_total = float(row.get("total_score") or 0.0)
        if abs(actual_total - expected_total) > 0.001:
            raise QualityError(f"scan.rows[{index}].total_score does not use the effective runtime profile")

        expected_reason = _expected_reason(row)
        if row.get("reason") != expected_reason or row.get("signal_reasons") != expected_reason.split(" / "):
            raise QualityError(f"scan.rows[{index}].reason does not match the recommendation service")
        if int(row.get("rank") or 0) != index + 1:
            raise QualityError(f"scan.rows[{index}].rank is not contiguous")
        totals.append(actual_total)
    if totals != sorted(totals, reverse=True):
        raise QualityError("scan rows are not ranked by the effective runtime-profile total score")


def _validate_longterm(
    payload: Any,
    *,
    strict_freshness: bool,
    expected_count: int,
    min_return_coverage: int,
    expected_codes: set[str],
) -> None:
    if not isinstance(payload, dict):
        raise QualityError("longterm summary must be an object")
    if payload.get("research_only") is not True or payload.get("autotrade_eligible") is not False:
        raise QualityError("longterm public payload is not research-only")
    if "order_enabled" in payload and payload.get("order_enabled") is not False:
        raise QualityError("longterm public payload enables orders")
    _assert_fresh(payload.get("snapshot_scanned_at"), "longterm.snapshot_scanned_at", 7 * 24, strict=strict_freshness)
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or len(candidates) != expected_count:
        raise QualityError(f"longterm candidate count mismatch: actual={len(candidates) if isinstance(candidates, list) else 0} expected={expected_count}")
    candidate_codes = set(_codes_from_rows(candidates, "longterm.candidates"))
    if candidate_codes != expected_codes:
        raise QualityError(
            "longterm candidate universe does not match the common scanner universe: "
            f"missing={len(expected_codes - candidate_codes)} extra={len(candidate_codes - expected_codes)}"
        )
    for field in ("return_3m_pct", "return_6m_pct"):
        coverage = sum(1 for item in candidates if isinstance(item, dict) and item.get(field) is not None)
        if coverage < min_return_coverage:
            raise QualityError(f"longterm {field} coverage is incomplete: {coverage} < {min_return_coverage}")


def validate_public_data(
    data_root: Path,
    *,
    expected_count: int = 0,
    min_scan_rows: int = 0,
    strict_freshness: bool = True,
    strict_quality: bool = True,
    expected_longterm_count: int = 0,
    min_longterm_return_coverage: int = 0,
    chart_period: int = 120,
    allow_synthetic: bool = False,
    allow_mojibake: bool = False,
    allow_legacy_anomaly: bool = False,
) -> dict[str, Any]:
    data_root = data_root.resolve()
    scan = _load_json(data_root / "scan-snapshot.json")
    scan_rows = scan.get("rows") if isinstance(scan, dict) else None
    active_count = len(scan_rows) if isinstance(scan_rows, list) else 0
    if expected_count <= 0:
        expected_count = active_count
    if min_scan_rows <= 0:
        min_scan_rows = active_count
    codes, scanner_time = _validate_scan(scan, expected_count, min_scan_rows, strict_freshness=strict_freshness)
    scanner_date = scanner_time.astimezone(KST).date()
    latest_chart_session: date | None = None
    detail_count = 0
    chart_count = 0
    synthetic_chart_count = 0
    scan_by_code = {str(row.get("code")): row for row in scan["rows"]}
    quality_issues: list[dict[str, Any]] = []
    quality_warnings: list[dict[str, Any]] = []
    for code in codes:
        row = scan_by_code[code]
        _validate_detail(data_root / "stocks" / f"{code}.json", row, scanner_time)
        detail_count += 1
        chart_metrics = _validate_chart(
            data_root / "stocks" / f"{code}-chart.json",
            code,
            scanner_date,
            chart_period,
            allow_synthetic=allow_synthetic,
        )
        chart_session = chart_metrics["latest_candle_date"]
        if latest_chart_session is None or chart_session > latest_chart_session:
            latest_chart_session = chart_session
        synthetic_chart_count += int(chart_metrics["synthetic_foreign_avg"])
        state = str(row.get("signal_state") or "").upper()
        if "BULLISH" in state or state in {"ACTIONABLE", "BUY"}:
            if chart_metrics["latest_volume"] <= 0:
                quality_issues.append({"code": code, "reason": "actionable_latest_volume_zero"})
            if _finite_number(row.get("atr"), f"scan[{code}].atr") <= 0:
                quality_issues.append({"code": code, "reason": "actionable_atr_non_positive"})
            if row.get("vol_ratio") is None or _finite_number(row.get("vol_ratio"), f"scan[{code}].vol_ratio") <= 0:
                quality_issues.append({"code": code, "reason": "actionable_volume_ratio_invalid"})
        chart_count += 1
    _validate_anomaly(
        _load_json(data_root / "anomaly-summary.json"),
        strict_freshness=strict_freshness,
        expected_universe_count=len(codes),
        expected_codes=set(codes),
        allow_legacy=allow_legacy_anomaly,
    )
    resolved_longterm_count = expected_longterm_count if expected_longterm_count > 0 else len(codes)
    resolved_return_coverage = (
        min_longterm_return_coverage
        if min_longterm_return_coverage > 0
        else max(1, resolved_longterm_count - 10)
    )
    _validate_longterm(
        _load_json(data_root / "longterm-summary.json"),
        strict_freshness=strict_freshness,
        expected_count=resolved_longterm_count,
        min_return_coverage=resolved_return_coverage,
        expected_codes=set(codes),
    )
    simulation_summary = _load_json(data_root / "shortterm-simulation-summary.json")
    candidate_weight_policy = _load_json(data_root / "candidate-weight-policy.json")
    parameter_defaults = _load_json(data_root / "parameter-defaults.json")
    _validate_parameter_defaults(parameter_defaults)
    _validate_candidate_weight_policy(candidate_weight_policy)
    _validate_scan_weight_application(
        scan,
        parameter_defaults=parameter_defaults,
        expected_universe_codes=set(codes),
    )
    effective_weights = {
        "rs": float(parameter_defaults["shortterm"]["score"]["outer"]["rs"]),
        "pattern": float(parameter_defaults["shortterm"]["score"]["outer"]["pattern"]),
        "quality": float(parameter_defaults["shortterm"]["score"]["outer"]["quality"]),
    }
    _validate_simulation(
        simulation_summary,
        strict_freshness=strict_freshness,
        expected_universe_codes=set(codes),
        expected_snapshot_scanned_at=str((scan.get("snapshot") or {}).get("scanned_at") or ""),
        expected_latest_session=(latest_chart_session or scanner_date),
        expected_weights=effective_weights,
    )
    for name in ("longterm-taxonomy.json", "longterm-theme-map.json", "longterm-evidence.json"):
        payload = _load_json(data_root / name)
        if not isinstance(payload, (dict, list)):
            raise QualityError(f"public payload must be object/list: {name}")
    expected_core = {
        "scan-snapshot.json",
        "anomaly-summary.json",
        "shortterm-simulation-summary.json",
        "candidate-weight-policy.json",
        "parameter-defaults.json",
        "longterm-summary.json",
        "longterm-taxonomy.json",
        "longterm-theme-map.json",
        "longterm-evidence.json",
        "manifest.json",
    }
    actual_core = {path.name for path in data_root.glob("*.json")}
    if actual_core != expected_core:
        raise QualityError(f"public core JSON inventory mismatch: extra={sorted(actual_core - expected_core)} missing={sorted(expected_core - actual_core)}")
    stock_files = {path.name for path in (data_root / "stocks").glob("*.json")}
    expected_stock_files = {f"{code}.json" for code in codes} | {f"{code}-chart.json" for code in codes}
    if stock_files != expected_stock_files:
        raise QualityError(f"public stock JSON inventory mismatch: extra={len(stock_files - expected_stock_files)} missing={len(expected_stock_files - stock_files)}")
    manifest_path = data_root / "manifest.json"
    if manifest_path.is_file():
        manifest = _load_json(manifest_path)
        feature_objects: set[str] = set()
        if isinstance(manifest.get("simulation_feature_tape_set"), dict):
            simulation_replay = _validate_simulation_feature_tape_set(
                data_root,
                manifest,
                simulation_summary,
                expected_codes=set(codes),
            )
            feature_objects = {
                str(row.get("path") or "")
                for row in manifest["simulation_feature_tape_set"].get("objects") or []
                if isinstance(row, dict)
            }
        else:
            simulation_replay = _validate_simulation_replay_base(
                data_root,
                manifest,
                simulation_summary,
                expected_codes=set(codes),
            )
        simulation_delivery = {
            "mode": "browser_worker_replay",
            "raw_replay_published": True,
            **simulation_replay,
        }
        artifact_hashes = manifest.get("artifact_hashes")
        if not isinstance(artifact_hashes, dict):
            raise QualityError("manifest artifact_hashes is missing")
        expected_hashed_artifacts = {
            "data/scan-snapshot.json",
            "data/anomaly-summary.json",
            "data/shortterm-simulation-summary.json",
            "data/candidate-weight-policy.json",
            "data/parameter-defaults.json",
            "data/longterm-summary.json",
            "data/longterm-taxonomy.json",
            "data/longterm-theme-map.json",
            "data/longterm-evidence.json",
            *(
                feature_objects
                or {str((manifest.get("simulation_replay") or {}).get("path") or "")}
            ),
        }
        if set(artifact_hashes) != expected_hashed_artifacts:
            raise QualityError("manifest artifact_hashes inventory mismatch")
        for public_path, descriptor in artifact_hashes.items():
            _validate_artifact_descriptor(
                data_root,
                descriptor,
                expected_public_path=public_path,
            )
        if manifest.get("common_universe_id") != "public_scan_common_equity_v1":
            raise QualityError("manifest common_universe_id is unsupported")
        if int(manifest.get("common_universe_count") or 0) != len(codes):
            raise QualityError("manifest common_universe_count does not match scanner rows")
        provenance = manifest.get("simulation_provenance")
        if not isinstance(provenance, dict):
            raise QualityError("manifest simulation_provenance is missing")
        simulation_meta = simulation_summary["meta"]
        for field in (
            "base_id",
            "simulation_logic_version",
            "rs_scoring_version",
            "universe_id",
            "universe_count",
            "membership_fingerprint",
            "membership_mode",
            "selection_mode",
            "anomaly_history_mode",
            "anomaly_scoring_version",
            "anomaly_history_row_count",
            "snapshot_scanned_at",
        ):
            if provenance.get(field) != simulation_meta.get(field):
                raise QualityError(f"manifest simulation_provenance.{field} mismatch")
        if provenance.get("window") != simulation_summary["filters"].get("window"):
            raise QualityError("manifest simulation_provenance.window mismatch")
        if provenance.get("score_weights") != simulation_summary["filters"].get("score_weights"):
            raise QualityError("manifest simulation_provenance.score_weights mismatch")
        if manifest.get("candidate_weight_policy") != candidate_weight_policy:
            raise QualityError("manifest candidate_weight_policy mismatch")
        stock_exports = manifest.get("stock_exports")
        if not isinstance(stock_exports, list) or len(stock_exports) != len(codes):
            raise QualityError("manifest stock_exports does not match scanner rows")
        stock_export_codes: set[str] = set()
        for export in stock_exports:
            if not isinstance(export, dict):
                raise QualityError("manifest stock_exports contains a non-object row")
            code = str(export.get("code") or "")
            if code not in set(codes) or code in stock_export_codes:
                raise QualityError(f"manifest stock export code is invalid: {code}")
            stock_export_codes.add(code)
            for kind, suffix in (("detail", ".json"), ("chart", "-chart.json")):
                public_path = f"data/stocks/{code}{suffix}"
                descriptor = {
                    "path": export.get(kind),
                    "bytes": export.get(f"{kind}_bytes"),
                    "sha256": export.get(f"{kind}_sha256"),
                }
                _validate_artifact_descriptor(
                    data_root,
                    descriptor,
                    expected_public_path=public_path,
                )
        if stock_export_codes != set(codes):
            raise QualityError("manifest stock export coverage is incomplete")
        contract = manifest.get("deployment_contract")
        if not isinstance(contract, dict):
            raise QualityError("manifest deployment_contract is missing")
        expected_contract = {
            "version": 2,
            "common_universe_id": "public_scan_common_equity_v1",
            "common_universe_count": len(codes),
            "expected_stock_count": len(codes),
            "expected_stock_count_mode": "exact",
            "max_stock_count": expected_count,
            "stock_detail_limit": len(codes),
        }
        for field, expected in expected_contract.items():
            if contract.get(field) != expected:
                raise QualityError(f"deployment_contract.{field} mismatch")
        policy = contract.get("simulation_policy")
        expected_policy = {
            "window": "1m",
            "display_performance_window": "1m",
            "weight_selection_window": "3m",
            "selection_mode": "date_local_full_universe",
            "membership_mode": "current_core_replayed",
            "anomaly_history_mode": simulation_meta.get("anomaly_history_mode"),
            "anomaly_scoring_version": simulation_meta.get("anomaly_scoring_version"),
            "anomaly_history_row_count": simulation_meta.get("anomaly_history_row_count"),
            "execution_price_basis": "next_session_open",
            "fees_slippage_included": False,
            "research_only": True,
            "live_authority": False,
            "research_display_weights": candidate_weight_policy["selected_weights"],
            "research_artifact_base_id": candidate_weight_policy["meta"]["base_id"],
            "research_artifact_generated_at": candidate_weight_policy["generated_at"],
            "effective_profile_weights": {
                "rs": float(parameter_defaults["shortterm"]["score"]["outer"]["rs"]),
                "pattern": float(parameter_defaults["shortterm"]["score"]["outer"]["pattern"]),
                "quality": float(parameter_defaults["shortterm"]["score"]["outer"]["quality"]),
            },
            "candidate_score_source": "public_3m_research_replay",
            "candidate_weight_policy_id": candidate_weight_policy["policy_id"],
            "reference_weights": {"rs": 50.0, "pattern": 35.0, "quality": 15.0},
        }
        if policy != expected_policy:
            raise QualityError("deployment_contract.simulation_policy mismatch")
        parameter_profile = contract.get("parameter_profile")
        expected_parameter_profile = {
            "schema_version": parameter_defaults["schema_version"],
            "profile_id": parameter_defaults["profile_id"],
            "config_fingerprint": parameter_defaults["config_fingerprint"],
            "effective_profile_id": parameter_defaults["selection"][
                "effective_profile_id"
            ],
            "shortterm_profile_fingerprint": parameter_defaults[
                "selection"
            ].get("shortterm_profile_fingerprint"),
            "evidence_fingerprint": parameter_defaults["selection"].get(
                "evidence_fingerprint"
            ),
            "weekly_search_date": parameter_defaults["selection"].get(
                "weekly_search_date"
            ),
            "selection_status": parameter_defaults["selection"]["status"],
            "public_artifact": "data/parameter-defaults.json",
            "public_artifact_sha256": artifact_hashes[
                "data/parameter-defaults.json"
            ]["sha256"],
            "account_values_included": False,
            "live_order_controls_included": False,
        }
        if parameter_profile != expected_parameter_profile:
            raise QualityError("deployment_contract.parameter_profile mismatch")
        for field, actual in (("total_stock_count", detail_count), ("successful_detail_count", detail_count), ("chart_count", chart_count)):
            if int(manifest.get(field, -1)) != actual:
                raise QualityError(f"manifest {field} mismatch: {manifest.get(field)} != {actual}")
        if int(manifest.get("scan_rows", -1)) != len(codes) or int(manifest.get("chart_period", -1)) != chart_period:
            raise QualityError("manifest scan_rows/chart_period mismatch")
        manifest_as_of = manifest.get("data_as_of") or {}
        scan_as_of = (scan.get("snapshot") or {}).get("scanned_at")
        longterm_as_of = (_load_json(data_root / "longterm-summary.json") or {}).get("snapshot_scanned_at")
        anomaly_as_of = (_load_json(data_root / "anomaly-summary.json") or {}).get("snapshot", {}).get("collected_at")
        if manifest_as_of.get("scanner") != scan_as_of or manifest_as_of.get("longterm") != longterm_as_of or manifest_as_of.get("anomaly") != anomaly_as_of:
            raise QualityError("manifest data_as_of does not match exported payloads")
    else:
        raise QualityError("manifest.json is missing")
    mojibake_file_count = 0
    for path in data_root.rglob("*.json"):
        raw = path.read_text(encoding="utf-8-sig")
        if any(marker in raw for marker in MOJIBAKE_MARKERS) or "???" in raw:
            mojibake_file_count += 1
            if not allow_mojibake:
                raise QualityError(f"public JSON contains mojibake/replacement characters: {path}")
    for code in codes:
        chart = _load_json(data_root / "stocks" / f"{code}-chart.json")
        candles = chart.get("candles") or []
        zero_volume_days_5 = sum(1 for candle in candles[-5:] if float(candle.get("volume") or 0) <= 0)
        traded_candles = [candle for candle in candles if float(candle.get("volume") or 0) > 0]
        latest_volume = float(traded_candles[-1].get("volume") or 0) if traded_candles else 0
        if latest_volume <= 0 or zero_volume_days_5 >= 5:
            state = str(scan_by_code[code].get("signal_state") or "").upper()
            issue = {"code": code, "reason": "no_trade_recent_candles"}
            if "BULLISH" in state or state in {"ACTIONABLE", "BUY"}:
                quality_issues.append(issue)
            else:
                quality_warnings.append(issue)
    if quality_issues and strict_quality:
        sample = ", ".join(f"{item['code']}:{item['reason']}" for item in quality_issues[:10])
        raise QualityError(f"actionable data-quality issues={len(quality_issues)} sample={sample}")
    return {
        "ok": True,
        "data_root": str(data_root),
        "scan_rows": len(codes),
        "detail_count": detail_count,
        "chart_count": chart_count,
        "anomaly_checked": True,
        "longterm_checked": True,
        "simulation_delivery": simulation_delivery,
        "candidate_weight_policy": {
            "window": candidate_weight_policy["window"],
            "policy_id": candidate_weight_policy["policy_id"],
            "selected_weights": candidate_weight_policy["selected_weights"],
        },
        "strict_freshness": strict_freshness,
        "strict_quality": strict_quality,
        "allow_synthetic": allow_synthetic,
        "allow_mojibake": allow_mojibake,
        "anomaly_contract_mode": (
            "legacy_audit" if allow_legacy_anomaly else "production_v2"
        ),
        "synthetic_chart_count": synthetic_chart_count,
        "mojibake_file_count": mojibake_file_count,
        "quality_issue_count": len(quality_issues),
        "quality_issues": quality_issues[:100],
        "quality_warning_count": len(quality_warnings),
        "quality_warnings": quality_warnings[:100],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("public-web/public/data"))
    parser.add_argument(
        "--max-stock-count",
        "--expected-count",
        dest="max_stock_count",
        type=int,
        default=0,
        help="Optional safety cap; zero resolves the exact count from the active scanner snapshot.",
    )
    parser.add_argument("--min-scan-rows", type=int, default=0)
    parser.add_argument("--expected-longterm-count", type=int, default=0)
    parser.add_argument("--min-longterm-return-coverage", type=int, default=0)
    parser.add_argument("--chart-period", type=int, default=120)
    parser.add_argument(
        "--ignore-freshness",
        action="store_true",
        help="Audit structure and value consistency without applying production age gates.",
    )
    parser.add_argument(
        "--allow-quality-issues",
        action="store_true",
        help="Report actionable liquidity issues without failing; production must not use this.",
    )
    parser.add_argument(
        "--audit-all",
        action="store_true",
        help="Audit stale/synthetic/malformed checked-in data and report all findings; never use for production promotion.",
    )
    args = parser.parse_args()
    try:
        result = validate_public_data(
            args.data_root,
            expected_count=args.max_stock_count,
            min_scan_rows=args.min_scan_rows,
            strict_freshness=not args.ignore_freshness and not args.audit_all,
            strict_quality=not args.allow_quality_issues and not args.audit_all,
            expected_longterm_count=args.expected_longterm_count,
            min_longterm_return_coverage=args.min_longterm_return_coverage,
            chart_period=args.chart_period,
            allow_synthetic=args.audit_all,
            allow_mojibake=args.audit_all,
            allow_legacy_anomaly=args.ignore_freshness or args.audit_all,
        )
    except QualityError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
