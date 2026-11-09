"""Validate the complete public static data contract.

This checker is intentionally Python-only so it can run in the Linux Docker
image as well as on the Windows operator machine.  It never calls broker
account, order, cancel, or autotrade paths; it only reads the generated public
JSON files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.public_partial_release_policy import (
    DEFAULT_MINIMUM_COVERAGE_RATIO,
    PartialReleaseBlocked,
    assess_partial_release,
)
from domains.recommendation.scoring_logic_domain import resolve_lead_lag_score


CODE_RE = re.compile(r"^[0-9]{6}$")
KST = ZoneInfo("Asia/Seoul")
ANOMALY_PRODUCTION_CALCULATION_VERSION = "kiwoom-rest-anomaly-v3"
ANOMALY_PRODUCTION_RISK_POLICY_VERSION = "short-value-loan-composite-risk-v3"
ANOMALY_LEGACY_CALCULATION_VERSION = "kiwoom-rest-anomaly-v1"
ANOMALY_V2_CALCULATION_VERSION = "kiwoom-rest-anomaly-v2"
ANOMALY_SOURCE_API_IDS_BY_VERSION = {
    ANOMALY_LEGACY_CALCULATION_VERSION: ["ka90012", "ka20068", "ka10014"],
    ANOMALY_V2_CALCULATION_VERSION: ["ka90012", "ka20068", "ka10014"],
    ANOMALY_PRODUCTION_CALCULATION_VERSION: ["ka90012", "ka20068", "ka10014", "ka10015"],
}
ANOMALY_RISK_POLICY_BY_VERSION = {
    ANOMALY_V2_CALCULATION_VERSION: "short-loan-composite-risk-v2",
    ANOMALY_PRODUCTION_CALCULATION_VERSION: ANOMALY_PRODUCTION_RISK_POLICY_VERSION,
}
SUPPORTED_ANOMALY_HISTORY_MODES = {
    "unavailable_not_scored",
    "derived_unverified_scored",
}
# https://developers.cloudflare.com/pages/platform/limits/#file-size
PUBLIC_ARTIFACT_MAX_BYTES = 25 * 1024 * 1024
ANOMALY_V3_PROJECTED_FIELDS = (
    "anomaly_risk_score",
    "anomaly_risk_coverage_ratio",
    "anomaly_risk_confidence",
    "short_trade_ratio",
    "short_trade_ratio_5d",
    "short_trade_ratio_20d",
    "short_trade_qty",
    "short_trade_qty_5d",
    "short_trade_qty_20d",
    "short_trade_value_krw",
    "short_trade_value_ratio",
    "short_trade_value_40d_avg_krw",
    "short_trade_value_40d_multiple",
    "short_avg_price_krw",
    "net_short_balance_ratio",
    "net_short_balance_change_5d_pct",
    "net_short_as_of_date",
    "loan_balance",
    "loan_change_5d_pct",
    "short_component_status",
    "net_short_component_status",
    "loan_component_status",
    "short_overheat_component_status",
    "short_overheat_designated",
    "short_overheat_restriction_start_date",
    "short_overheat_restriction_end_date",
    "anomaly_as_of_date",
    "anomaly_risk_scoring_version",
)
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
    "lead_lag_score",
    "chart_type_score",
    "trend_structure_score",
    "rs_scoring_version",
    "lead_lag_status",
    "lead_lag_days",
    "quality_score",
    "pattern_score",
    "signal_reasons",
    "rs_gap",
    "similarity",
    "leader_code",
    "leader_name",
    "leader_rs_value",
}
FORBIDDEN_PUBLIC_TRADING_FIELDS = {
    "entry_evidence_id",
    "entry_evidence_ids",
    "entry_decision_id",
    "entry_intent_id",
    "entry_context",
    "holding_episode_id",
    "access_token",
    "account_no",
    "account_number",
    "available_cash",
    "broker_account",
    "buying_power",
    "trade_plan",
    "risk_reasons",
    "preclose_entry_score",
    "candidate_preclose_inputs",
    "candidate_preclose_context_source",
    "context_weakening_score",
    "credential",
    "execution_id",
    "filled_quantity",
    "group_breadth_weakness_score",
    "group_leader_weakness_score",
    "market_risk_off_score",
    "order_id",
    "order_no",
    "position_quantity",
    "refresh_token",
    "secret",
}
FORBIDDEN_PUBLIC_TRADING_FIELD_PATTERN = re.compile(
    r'"(?:'
    + "|".join(re.escape(field) for field in sorted(FORBIDDEN_PUBLIC_TRADING_FIELDS))
    + r')"\s*:'
)
EXACT_PROHIBITED_PLACEHOLDER_PATTERN = re.compile(
    r"^(?:--|미정|임시|준비\s*중|확인\s*중|tbd|todo|placeholder|temporary|sample\s+data|not\s+ready)$",
    re.IGNORECASE,
)
EMBEDDED_PROHIBITED_PLACEHOLDER_PATTERN = re.compile(
    r"(?:준비\s*안됨|준비되지\s*않음|coming\s+soon|under\s+construction)",
    re.IGNORECASE,
)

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
    "lead_lag_score",
    "chart_type_score",
    "trend_structure_score",
    "quality_score",
    "pattern_score",
    "reason",
    "signal_reasons",
    "rank",
}


class QualityError(RuntimeError):
    pass


def _find_prohibited_placeholder(value: Any, json_path: str = "$") -> str | None:
    if isinstance(value, dict):
        for key, item in value.items():
            found = _find_prohibited_placeholder(item, f"{json_path}.{key}")
            if found:
                return found
        return None
    if isinstance(value, list):
        for index, item in enumerate(value):
            found = _find_prohibited_placeholder(item, f"{json_path}[{index}]")
            if found:
                return found
        return None
    if isinstance(value, str):
        text = value.strip()
        if EXACT_PROHIBITED_PLACEHOLDER_PATTERN.fullmatch(text) or EMBEDDED_PROHIBITED_PLACEHOLDER_PATTERN.search(text):
            return json_path
    return None


def _load_json(path: Path) -> Any:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise QualityError(f"missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise QualityError(f"invalid JSON: {path}: {exc}") from exc
    placeholder_path = _find_prohibited_placeholder(payload)
    if placeholder_path:
        raise QualityError(f"prohibited placeholder value in static JSON: {path} path={placeholder_path}")
    return payload


def _validate_private_field_boundary(data_root: Path) -> int:
    checked_json_count = 0
    for path in sorted(data_root.rglob("*.json")):
        try:
            raw = path.read_text(encoding="utf-8-sig")
        except UnicodeError as exc:
            if path.parent != data_root / "disclosures":
                raise QualityError(f"public JSON is not valid UTF-8: {path}") from exc
            # Still scan private field names before optional-file quarantine.
            raw = path.read_text(encoding="utf-8-sig", errors="replace")
        checked_json_count += 1
        match = FORBIDDEN_PUBLIC_TRADING_FIELD_PATTERN.search(raw)
        if match:
            raise QualityError(
                f"public JSON contains private trading field {match.group(0).split(':', 1)[0]}: {path}"
            )
    return checked_json_count


def validate_public_release_fast_gate(
    data_root: Path,
    *,
    minimum_stock_coverage_ratio: float = DEFAULT_MINIMUM_COVERAGE_RATIO,
) -> dict[str, Any]:
    """Run only immutable public-boundary checks for byte-identical UI releases."""

    data_root = data_root.resolve()
    manifest = _load_json(data_root / "manifest.json")
    scan = _load_json(data_root / "scan-snapshot.json")
    if not isinstance(manifest, dict):
        raise QualityError("manifest.json must be an object")
    if not isinstance(scan, dict) or not isinstance(scan.get("rows"), list):
        raise QualityError("scan-snapshot.json must contain a rows list")
    source_codes = _codes_from_rows(scan["rows"], "scan.rows")
    if not source_codes:
        raise QualityError("public release has zero scanner rows")

    exports = manifest.get("stock_exports")
    if not isinstance(exports, list):
        raise QualityError("manifest stock_exports must be a list")
    accepted_codes = _codes_from_rows(exports, "manifest.stock_exports")
    try:
        decision = assess_partial_release(
            source_codes,
            accepted_codes,
            minimum_coverage_ratio=minimum_stock_coverage_ratio,
        )
    except PartialReleaseBlocked as exc:
        raise QualityError(str(exc)) from exc

    checked_json_count = _validate_private_field_boundary(data_root)

    contract = manifest.get("deployment_contract")
    if not isinstance(contract, dict):
        raise QualityError("manifest deployment_contract is missing")
    parameter_profile = contract.get("parameter_profile")
    if not isinstance(parameter_profile, dict):
        raise QualityError("deployment_contract.parameter_profile is missing")
    if parameter_profile.get("account_values_included") is not False:
        raise QualityError("public parameter profile includes account values")
    if parameter_profile.get("live_order_controls_included") is not False:
        raise QualityError("public parameter profile includes live order controls")

    return {
        "ok": True,
        "profile": "ui-fast",
        "data_root": str(data_root),
        "scan_rows": len(source_codes),
        "checked_json_count": checked_json_count,
        "partial_release": decision.to_manifest(include_codes=True),
    }


def _validate_parameter_defaults(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        raise QualityError("parameter-defaults.json must be an object")
    try:
        from scripts.export_trading_parameter_defaults import (
            validate_public_parameter_defaults,
        )

        validate_public_parameter_defaults(payload)
        return None
    except (ImportError, TypeError, ValueError) as exc:
        try:
            outer = payload["shortterm"]["score"]["outer"]
            weights = [float(outer[field]) for field in ("lead_lag", "chart_type", "trend_structure", "quality")]
            selection = payload["selection"]
        except (KeyError, TypeError, ValueError) as shape_exc:
            raise QualityError(f"parameter-defaults.json is not parse-compatible: {shape_exc}") from exc
        if any(not math.isfinite(value) or value < 0 or value > 100 for value in weights):
            raise QualityError("parameter-defaults.json score weights are invalid") from exc
        if abs(sum(weights) - 100.0) > 0.001 or not isinstance(selection, dict):
            raise QualityError("parameter-defaults.json required score profile is invalid") from exc
        return f"parameter-defaults metadata differs but required fields are parse-compatible: {exc}"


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




def _expected_reason(row: dict[str, Any]) -> str:
    parts = [str(row.get("signal_state") or ""), str(row.get("pattern_name") or "")]
    if float(row.get("lead_lag_score") or row.get("rs_score") or 0.0):
        parts.append(f"선행·후행 {float(row.get('lead_lag_score') or row.get('rs_score') or 0.0):.0f}")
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
    if strict_freshness and metadata.get("snapshot_is_stale") is True:
        raise QualityError("scanner snapshot is marked stale")
    scanned_at = _assert_fresh(metadata.get("scanned_at"), "scan.snapshot.scanned_at", 72, strict=strict_freshness)
    total_scanned = int(_finite_number(metadata.get("total_scanned"), "scan.snapshot.total_scanned"))
    if total_scanned != len(rows):
        raise QualityError(f"scan total_scanned mismatch: {total_scanned} != {len(rows)}")
    codes = _codes_from_rows(rows, "scan.rows")
    from scripts.market_data_lifecycle import latest_completed_session_date
    chart_session = latest_completed_session_date(scanned_at)
    for index, row in enumerate(rows):
        forbidden = sorted(FORBIDDEN_PUBLIC_TRADING_FIELDS.intersection(row))
        if forbidden:
            raise QualityError(
                f"scan.rows[{index}] contains private trading fields: {', '.join(forbidden)}"
            )
        missing = sorted(REQUIRED_SCAN_FIELDS - set(row))
        if missing:
            raise QualityError(f"scan.rows[{index}] missing fields: {', '.join(missing)}")
        if row.get("score_model_version") == "candidate-four-factor-v2":
            evidence = row.get("chart_factor_evidence")
            if not isinstance(evidence, dict):
                raise QualityError(f"scan.rows[{index}] missing chart provenance")
            if row.get("chart_type_score") is not None or row.get("trend_structure_score") is not None:
                if (evidence.get("status") != "ok"
                    or str(evidence.get("asOf") or "").replace("-", "") != chart_session
                    or not re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("calculation_id") or ""))
                    or not re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("input_id") or ""))):
                    raise QualityError(f"scan.rows[{index}] invalid chart provenance")
                for field, source in (("chart_type_score", "chartScore"), ("trend_structure_score", "trendScore")):
                    if abs(_finite_number(row.get(field), field) - _finite_number(evidence.get(source), source)) > 0.0001:
                        raise QualityError(f"scan.rows[{index}] chart evidence score mismatch")
        for field in ("total_score", "rs_score", "lead_lag_score", "chart_type_score", "trend_structure_score", "quality_score", "pattern_score"):
            if field in {"total_score", "chart_type_score", "trend_structure_score"} and row[field] is None:
                if row.get("score_model_version") != "candidate-four-factor-v2" or not isinstance(row.get("chart_factor_evidence"), dict):
                    raise QualityError(f"scan.rows[{index}] missing score provenance")
                continue
            score = _finite_number(row[field], f"scan.rows[{index}].{field}")
            if score < 0 or score > 100:
                raise QualityError(f"scan.rows[{index}].{field} is outside 0..100")
        if row.get("rs_scoring_version") != "industry-lead-lag-daily-role-max-v1":
            raise QualityError(f"scan.rows[{index}].rs_scoring_version is incompatible; rebuild scan")
        if any(row.get(field) is not None for field in ("rs_gap", "similarity", "rs_value", "leader_rs_value")):
            raise QualityError(f"scan.rows[{index}] contains legacy RS components; rebuild scan")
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
    rows_by_code = {str(row["code"]): row for row in rows}
    for row in rows:
        # Each member may have a different temporal reference; a leader can be
        # absent from the coherent public subset after independent quarantine.
        reference_code = str(row.get("leader_code") or "")
        if bool(reference_code) != bool(row.get("leader_name")):
            raise QualityError(f"scan lead/lag reference is incomplete: {row['code']}")
        reference = rows_by_code.get(reference_code)
        if reference is not None and (
            reference.get("rs_group_key") != row.get("rs_group_key")
            or reference.get("name") != row.get("leader_name")
        ):
            raise QualityError(f"scan lead/lag reference identity mismatch: {row['code']}")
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
    for field in ("name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at", "rs_scoring_version", "lead_lag_status", "lead_lag_days"):
        if str(payload.get(field)) != str(scan_row.get(field)):
            raise QualityError(f"stock detail mismatch code={code} field={field}")
    for field in ("total_score", "rs_score", "lead_lag_score", "chart_type_score", "trend_structure_score", "quality_score", "pattern_score"):
        if field in {"total_score", "chart_type_score", "trend_structure_score"} and scan_row.get(field) is None:
            if payload.get(field) is not None:
                raise QualityError(f"stock detail missing-score mismatch code={code} field={field}")
            continue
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
        if field in payload and payload.get(field) != scan_row.get(field):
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
    history = payload.get("indicator_history", [])
    if not isinstance(history, list) or len(history) > 300:
        raise QualityError(f"invalid indicator calculation history: {path}")
    dates: list[date] = []
    for index, candle in enumerate(history + candles):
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
    minimum_coverage_ratio: float = DEFAULT_MINIMUM_COVERAGE_RATIO,
) -> list[str]:
    warnings: list[str] = []
    if not isinstance(payload, dict):
        raise QualityError("anomaly summary must be an object")
    unsupported_root_fields = sorted({"news"}.intersection(payload))
    if unsupported_root_fields:
        raise QualityError(f"anomaly summary contains unsupported root fields: {', '.join(unsupported_root_fields)}")
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        raise QualityError("anomaly snapshot is missing")
    if snapshot.get("source") != "kiwoom_rest" or snapshot.get("freshness_status") != "fresh":
        raise QualityError("anomaly source/freshness contract failed")
    calculation_version = snapshot.get("calculation_version")
    if calculation_version not in ANOMALY_SOURCE_API_IDS_BY_VERSION:
        raise QualityError("anomaly calculation version is unsupported")
    if not allow_legacy and calculation_version not in {
        ANOMALY_V2_CALCULATION_VERSION,
        ANOMALY_PRODUCTION_CALCULATION_VERSION,
    }:
        raise QualityError("production requires anomaly v2 or v3 full-universe risk_pressure")
    if [str(item) for item in snapshot.get("source_api_ids") or []] != ANOMALY_SOURCE_API_IDS_BY_VERSION[calculation_version]:
        raise QualityError("anomaly source API ids are not the verified REST set")
    if int(_finite_number(snapshot.get("universe_count"), "anomaly.universe_count")) != expected_universe_count:
        raise QualityError(
            "anomaly universe count does not match the common scanner universe: "
            f"{snapshot.get('universe_count')} != {expected_universe_count}"
        )
    universe = int(snapshot["universe_count"])
    collected = int(_finite_number(snapshot.get("collected_count"), "anomaly.collected_count"))
    excluded = int(_finite_number(snapshot.get("excluded_count"), "anomaly.excluded_count"))
    coverage_ratio = collected / universe if universe else 0.0
    if collected < 0 or excluded < 0 or collected + excluded != universe:
        raise QualityError("anomaly coverage/reconciliation failed")
    if minimum_coverage_ratio > 0 and coverage_ratio + 1e-12 < minimum_coverage_ratio:
        raise QualityError(
            "anomaly coverage is below the explicitly requested floor: "
            f"coverage={coverage_ratio:.6f} minimum={minimum_coverage_ratio:.6f}"
        )
    if excluded:
        warnings.append(
            "anomaly published a reconciled partial source set: "
            f"collected={collected} excluded={excluded} coverage={coverage_ratio:.2%}"
        )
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
    is_v2 = calculation_version == ANOMALY_V2_CALCULATION_VERSION
    is_v3 = calculation_version == ANOMALY_PRODUCTION_CALCULATION_VERSION
    is_full_risk = is_v2 or is_v3
    short_value_fields = (
        "short_trade_value_krw",
        "short_trade_value_ratio",
        "short_trade_value_40d_avg_krw",
        "short_trade_value_40d_multiple",
        "short_avg_price_krw",
    )
    short_v3_fields = ("short_trade_qty_5d", "short_trade_qty_20d", *short_value_fields)
    for name in ("loan_pressure", "short_pressure"):
        rows = payload.get(name)
        if not isinstance(rows, list):
            raise QualityError(f"anomaly {name} must be a list")
        if not rows and not (name == "short_pressure" and collected == 0):
            raise QualityError(f"anomaly {name} is empty")
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or not CODE_RE.fullmatch(str(row.get("code") or "")):
                raise QualityError(f"anomaly {name}[{index}] has invalid code")
            unsupported_row_fields = sorted({"short_balance_ratio"}.intersection(row))
            if unsupported_row_fields:
                raise QualityError(
                    f"anomaly {name}[{index}] contains unsupported fields: {', '.join(unsupported_row_fields)}"
                )
            missing = sorted(set(anomaly_fields[name]) - set(row))
            if name == "short_pressure" and is_v3:
                missing.extend(sorted(set(short_v3_fields) - set(row)))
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
                else ("volume_ratio", "short_trade_qty_5d", "short_trade_qty_20d")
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
                    # Balance growth has no upper bound when the prior balance is small.
                    if loan_change < -100:
                        raise QualityError(f"anomaly.{name}[{index}].loan_change_5d_pct is below -100")
            raw_price_change = row.get("price_change_5d_pct")
            if raw_price_change is not None:
                price_change = _finite_number(raw_price_change, f"anomaly.{name}[{index}].price_change_5d_pct")
                if price_change < -100 or price_change > 1000:
                    raise QualityError(f"anomaly.{name}[{index}].price_change_5d_pct is outside -100..1000")
            if name == "short_pressure" and _finite_number(row.get("short_trade_ratio"), f"anomaly.{name}[{index}].short_trade_ratio") > 100:
                raise QualityError(f"anomaly.{name}[{index}].short_trade_ratio is above 100")
            if is_v3:
                if row.get("risk_policy_version") != ANOMALY_PRODUCTION_RISK_POLICY_VERSION:
                    raise QualityError(
                        f"anomaly {name}[{index}] risk policy must be "
                        f"{ANOMALY_PRODUCTION_RISK_POLICY_VERSION}"
                    )
                if row.get("net_short_component_status") != "not_collected":
                    raise QualityError(
                        f"anomaly {name}[{index}] net short status must be not_collected"
                    )
            if name == "short_pressure" and is_v3:
                for field in (
                    "short_trade_value_krw",
                    "short_trade_value_40d_avg_krw",
                    "short_trade_value_40d_multiple",
                    "short_avg_price_krw",
                ):
                    raw_value = row.get(field)
                    if raw_value is not None and _finite_number(
                        raw_value,
                        f"anomaly.{name}[{index}].{field}",
                    ) < 0:
                        raise QualityError(f"anomaly.{name}[{index}].{field} is negative")
                raw_ratio = row.get("short_trade_value_ratio")
                if raw_ratio is not None:
                    value_ratio = _finite_number(
                        raw_ratio,
                        f"anomaly.{name}[{index}].short_trade_value_ratio",
                    )
                    if not 0 <= value_ratio <= 100:
                        raise QualityError(
                            f"anomaly.{name}[{index}].short_trade_value_ratio is outside 0..100"
                        )
    risk_rows = payload.get("risk_pressure")
    if is_full_risk and risk_rows is None:
        raise QualityError("anomaly full-universe risk_pressure is required")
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
            if is_full_risk:
                short_status = row.get("short_component_status")
                if short_status not in {"observed", "missing"}:
                    raise QualityError(f"anomaly risk_pressure[{index}] short status is invalid")
                if (score is None) != (short_status == "missing"):
                    raise QualityError(f"anomaly risk_pressure[{index}] null score/status mismatch")
                if row.get("loan_component_status") not in {"observed", "not_collected"}:
                    raise QualityError(f"anomaly risk_pressure[{index}] loan status is invalid")
                if row.get("net_short_component_status") not in {"observed", "not_collected"}:
                    raise QualityError(f"anomaly risk_pressure[{index}] net short status is invalid")
                expected_risk_policy = ANOMALY_RISK_POLICY_BY_VERSION[calculation_version]
                if row.get("risk_policy_version") != expected_risk_policy:
                    raise QualityError(
                        f"anomaly risk_pressure[{index}] risk policy must be "
                        f"{expected_risk_policy}"
                    )
                if is_v3:
                    if row.get("net_short_component_status") != "not_collected":
                        raise QualityError(
                            f"anomaly risk_pressure[{index}] net short status must be not_collected"
                        )
                    v3_risk_required_fields = {
                        "short_trade_qty",
                        "short_trade_qty_5d",
                        "short_trade_qty_20d",
                        "loan_balance",
                        "loan_change_5d_pct",
                        "net_short_balance_ratio",
                        "net_short_balance_change_5d_pct",
                        *short_value_fields,
                    }
                    missing_value_fields = sorted(v3_risk_required_fields - set(row))
                    if missing_value_fields:
                        raise QualityError(
                            f"anomaly risk_pressure[{index}] missing fields: "
                            + ", ".join(missing_value_fields)
                        )
                    if (
                        row.get("net_short_balance_ratio") is not None
                        or row.get("net_short_balance_change_5d_pct") is not None
                    ):
                        raise QualityError(
                            f"anomaly risk_pressure[{index}] uncollected net short values must be null"
                        )
                    for field in (
                        "short_trade_value_krw",
                        "short_trade_value_40d_avg_krw",
                        "short_trade_value_40d_multiple",
                        "short_avg_price_krw",
                    ):
                        raw_value = row.get(field)
                        if raw_value is not None and _finite_number(
                            raw_value,
                            f"anomaly.risk_pressure[{index}].{field}",
                        ) < 0:
                            raise QualityError(
                                f"anomaly.risk_pressure[{index}].{field} is negative"
                            )
                    raw_ratio = row.get("short_trade_value_ratio")
                    if raw_ratio is not None:
                        value_ratio = _finite_number(
                            raw_ratio,
                            f"anomaly.risk_pressure[{index}].short_trade_value_ratio",
                        )
                        if not 0 <= value_ratio <= 100:
                            raise QualityError(
                                f"anomaly.risk_pressure[{index}].short_trade_value_ratio is outside 0..100"
                            )
            for field in ("short_trade_qty", "short_trade_qty_5d", "short_trade_qty_20d"):
                raw_quantity = row.get(field)
                if raw_quantity is None:
                    continue
                quantity = _finite_number(
                    raw_quantity,
                    f"anomaly.risk_pressure[{index}].{field}",
                )
                if quantity < 0:
                    raise QualityError(f"anomaly.risk_pressure[{index}].{field} is negative")
        if len(risk_codes) != len(set(risk_codes)):
            raise QualityError("anomaly risk_pressure contains duplicate codes")
        if is_full_risk and (len(risk_codes) != expected_universe_count or set(risk_codes) != expected_codes):
            raise QualityError("anomaly risk_pressure does not match the common scanner universe")
        if is_full_risk and sum(row.get("short_component_status") == "observed" for row in risk_rows) != collected:
            raise QualityError("anomaly collected count does not match observed risk rows")
    return warnings


def _same_public_value(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return (
            math.isfinite(float(left))
            and math.isfinite(float(right))
            and abs(float(left) - float(right)) <= 1e-9
        )
    return left == right


def _validate_v3_anomaly_projection(
    *,
    data_root: Path,
    scan: dict[str, Any],
    anomaly: dict[str, Any],
    detail_codes: set[str],
) -> None:
    snapshot = anomaly.get("snapshot") if isinstance(anomaly.get("snapshot"), dict) else {}
    if snapshot.get("calculation_version") != ANOMALY_PRODUCTION_CALCULATION_VERSION:
        return
    risk_rows = anomaly.get("risk_pressure")
    if not isinstance(risk_rows, list):
        raise QualityError("v3 anomaly risk_pressure is missing for scanner projection")
    risk_by_code = {
        str(row.get("code") or ""): row
        for row in risk_rows
        if isinstance(row, dict)
    }
    rows = scan.get("rows")
    if not isinstance(rows, list):
        raise QualityError("scan rows are missing for v3 anomaly projection")
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise QualityError(f"scan.rows[{index}] is invalid for v3 anomaly projection")
        code = str(row.get("code") or "")
        risk = risk_by_code.get(code)
        if not isinstance(risk, dict):
            raise QualityError(f"scan[{code}] has no matching v3 anomaly risk row")
        missing = sorted(set(ANOMALY_V3_PROJECTED_FIELDS).difference(row))
        if missing:
            raise QualityError(
                f"scan[{code}] missing v3 anomaly fields: {', '.join(missing)}"
            )
        for field_name in ANOMALY_V3_PROJECTED_FIELDS:
            if field_name == "short_overheat_component_status":
                expected = "not_collected"
            elif field_name in {
                "net_short_as_of_date",
                "short_overheat_designated",
                "short_overheat_restriction_start_date",
                "short_overheat_restriction_end_date",
            }:
                expected = None
            elif field_name == "anomaly_as_of_date":
                expected = snapshot.get("as_of_date")
            elif field_name == "anomaly_risk_scoring_version":
                expected = risk.get("risk_policy_version")
            else:
                expected = risk.get(field_name)
            if not _same_public_value(row.get(field_name), expected):
                raise QualityError(
                    f"scan[{code}] v3 anomaly projection mismatch: {field_name}"
                )
        if code not in detail_codes:
            continue
        detail_path = data_root / "stocks" / f"{code}.json"
        detail = _load_json(detail_path)
        if not isinstance(detail, dict):
            raise QualityError(f"stock detail is invalid for v3 anomaly projection: {detail_path}")
        missing_detail = sorted(set(ANOMALY_V3_PROJECTED_FIELDS).difference(detail))
        if missing_detail:
            raise QualityError(
                f"stock detail {code} missing v3 anomaly fields: {', '.join(missing_detail)}"
            )
        for field_name in ANOMALY_V3_PROJECTED_FIELDS:
            if not _same_public_value(detail.get(field_name), row.get(field_name)):
                raise QualityError(
                    f"stock detail {code} v3 anomaly mismatch: {field_name}"
                )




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








def _validate_scan_weight_application(
    scan: dict[str, Any],
    *,
    parameter_defaults: dict[str, Any],
    expected_universe_codes: set[str],
) -> list[str]:
    warnings: list[str] = []
    try:
        outer = parameter_defaults["shortterm"]["score"]["outer"]
        normalized_weights = {
            "lead_lag": float(outer["lead_lag"]),
            "chart_type": float(outer["chart_type"]),
            "trend_structure": float(outer["trend_structure"]),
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
    artifact_weights = metadata.get("weights")
    if not isinstance(artifact_weights, dict) or set(artifact_weights) != {"lead_lag", "chart_type", "trend_structure", "quality"}:
        raise QualityError("scan.snapshot.weights is invalid")
    applied_weights = {
        field: _finite_number(artifact_weights.get(field), f"scan.snapshot.weights.{field}")
        for field in ("lead_lag", "chart_type", "trend_structure", "quality")
    }
    if any(value < 0 or value > 100 for value in applied_weights.values()) or abs(sum(applied_weights.values()) - 100.0) > 0.001:
        raise QualityError("scan.snapshot.weights must be a 0..100 profile summing to 100")
    if applied_weights != normalized_weights:
        raise QualityError("scan.snapshot.weights does not match the effective runtime profile")
    score_profile_weights = metadata.get("score_profile_weights")
    if score_profile_weights != applied_weights:
        raise QualityError("scan.snapshot.score_profile_weights differs from its applied weights")
    advisory_metadata = {
        "score_profile_source": "sealed_trading_parameter_profile",
        "score_profile_id": expected_profile_id,
        "membership_fingerprint": expected_fingerprint,
    }
    for field, expected in advisory_metadata.items():
        actual = metadata.get(field)
        if not isinstance(actual, str) or not actual.strip():
            raise QualityError(f"scan.snapshot.{field} is missing")
        if actual != expected:
            warnings.append(f"scan.snapshot.{field} differs from the current profile identity")
    _required_text(metadata.get("score_profile_applied_at"), "scan.snapshot.score_profile_applied_at")
    legacy_candidate_fields = {
        "candidate_score_weights",
        "candidate_score_weights_applied_at",
        "candidate_score_source",
        "candidate_weight_policy_id",
        "candidate_weight_window",
    }
    if legacy_candidate_fields.intersection(metadata):
        warnings.append("scan snapshot contains legacy research-candidate profile metadata")

    rows = scan.get("rows") or []
    totals: list[float] = []
    row_warning_counts: dict[str, int] = {}
    weight_total = sum(applied_weights.values())
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise QualityError(f"scan.rows[{index}] must be an object")
        row_profile_weights = row.get("score_profile_weights")
        if row_profile_weights != applied_weights:
            raise QualityError(f"scan.rows[{index}].score_profile_weights differs from the applied weights")
        advisory_row_metadata = {
            "score_profile_source": "sealed_trading_parameter_profile",
            "score_profile_id": expected_profile_id,
        }
        for field, expected in advisory_row_metadata.items():
            actual = row.get(field)
            if not isinstance(actual, str) or not actual.strip():
                raise QualityError(f"scan.rows[{index}].{field} is missing")
            if actual != expected:
                key = f"{field}_different"
                row_warning_counts[key] = row_warning_counts.get(key, 0) + 1
        if legacy_candidate_fields.intersection(row):
            row_warning_counts["legacy_candidate_metadata"] = row_warning_counts.get("legacy_candidate_metadata", 0) + 1

        anomaly_penalty = max(0.0, min(10.0, float(row.get("anomaly_risk_penalty") or 0.0)))
        expected_total = round(
            max(
                0.0,
                min(
                    100.0,
                    applied_weights["lead_lag"] / weight_total
                    * float(
                        resolve_lead_lag_score(
                            row.get("lead_lag_score"),
                            row.get("lead_lag_status"),
                        )
                        or 0.0
                    )
                    + applied_weights["chart_type"] / weight_total * float(row.get("chart_type_score") or 0.0)
                    + applied_weights["trend_structure"] / weight_total * float(row.get("trend_structure_score") or 0.0)
                    + applied_weights["quality"] / weight_total * float(row.get("quality_score") or 0.0)
                    - anomaly_penalty,
                ),
            ),
            2,
        )
        actual_total = float(row.get("total_score") or 0.0)
        missing_chart = row.get("chart_type_score") is None or row.get("trend_structure_score") is None
        if missing_chart and row.get("total_score") is not None:
            raise QualityError(f"scan.rows[{index}] fabricated a total for missing chart factors")
        if not missing_chart and abs(actual_total - expected_total) > 0.001:
            raise QualityError(f"scan.rows[{index}].total_score does not use the effective runtime profile")

        expected_reason = _expected_reason(row)
        if row.get("reason") != expected_reason or row.get("signal_reasons") != expected_reason.split(" / "):
            raise QualityError(f"scan.rows[{index}].reason does not match the recommendation service")
        if int(row.get("rank") or 0) != index + 1:
            raise QualityError(f"scan.rows[{index}].rank is not contiguous")
        totals.append(actual_total)
    if totals != sorted(totals, reverse=True):
        raise QualityError("scan rows are not ranked by the effective runtime-profile total score")
    warnings.extend(
        f"scan rows have compatible legacy profile metadata: {kind}={count}"
        for kind, count in sorted(row_warning_counts.items())
    )
    return warnings


def _validate_longterm(
    payload: Any,
    *,
    strict_freshness: bool,
    expected_count: int,
    min_return_coverage: int,
    expected_codes: set[str],
    minimum_coverage_ratio: float = DEFAULT_MINIMUM_COVERAGE_RATIO,
) -> list[str]:
    warnings: list[str] = []
    if not isinstance(payload, dict):
        raise QualityError("longterm summary must be an object")
    if payload.get("research_only") is not True or payload.get("autotrade_eligible") is not False:
        raise QualityError("longterm public payload is not research-only")
    if "order_enabled" in payload and payload.get("order_enabled") is not False:
        raise QualityError("longterm public payload enables orders")
    if strict_freshness and payload.get("freshness_status") != "fresh":
        raise QualityError("longterm summary must have freshness_status=fresh")
    _assert_fresh(payload.get("snapshot_scanned_at"), "longterm.snapshot_scanned_at", 7 * 24, strict=strict_freshness)
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        raise QualityError("longterm candidates must be a list")
    candidate_codes = set(_codes_from_rows(candidates, "longterm.candidates"))
    accepted_candidate_codes = candidate_codes.intersection(expected_codes)
    coverage_ratio = len(accepted_candidate_codes) / len(expected_codes) if expected_codes else 0.0
    if coverage_ratio < minimum_coverage_ratio or candidate_codes - expected_codes:
        raise QualityError("longterm candidate coverage is below the partial-release floor")
    if len(candidates) != expected_count:
        warnings.append(f"longterm candidate count differs: actual={len(candidates)} expected={expected_count}")
    if candidate_codes != expected_codes:
        warnings.append(
            "longterm candidate universe does not match the common scanner universe: "
            f"missing={len(expected_codes - candidate_codes)} extra={len(candidate_codes - expected_codes)}"
        )
    for field in ("return_3m_pct", "return_6m_pct"):
        coverage = sum(1 for item in candidates if isinstance(item, dict) and item.get(field) is not None)
        if coverage < min_return_coverage:
            raise QualityError(f"longterm {field} coverage is incomplete: {coverage} < {min_return_coverage}")
    return warnings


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
    minimum_stock_coverage_ratio: float = DEFAULT_MINIMUM_COVERAGE_RATIO,
) -> dict[str, Any]:
    data_root = data_root.resolve()
    _validate_private_field_boundary(data_root)
    scan = _load_json(data_root / "scan-snapshot.json")
    scan_rows = scan.get("rows") if isinstance(scan, dict) else None
    active_count = len(scan_rows) if isinstance(scan_rows, list) else 0
    if expected_count <= 0:
        expected_count = active_count
    if min_scan_rows <= 0:
        min_scan_rows = active_count
    codes, scanner_time = _validate_scan(scan, expected_count, min_scan_rows, strict_freshness=strict_freshness)
    manifest_path = data_root / "manifest.json"
    manifest = _load_json(manifest_path)
    if not isinstance(manifest, dict):
        raise QualityError("manifest.json must be an object")
    declared_stock_exports = manifest.get("stock_exports")
    if not isinstance(declared_stock_exports, list):
        raise QualityError("manifest stock_exports must be a list")
    declared_codes: list[str] = []
    for index, export in enumerate(declared_stock_exports):
        if not isinstance(export, dict):
            raise QualityError(f"manifest stock_exports[{index}] must be an object")
        code = str(export.get("code") or "").strip()
        if not CODE_RE.fullmatch(code) or code not in set(codes) or code in declared_codes:
            raise QualityError(f"manifest stock export code is invalid: {code}")
        declared_codes.append(code)
    scanner_date = scanner_time.astimezone(KST).date()
    latest_chart_session: date | None = None
    detail_count = 0
    chart_count = 0
    synthetic_chart_count = 0
    scan_by_code = {str(row.get("code")): row for row in scan["rows"]}
    quality_issues: list[dict[str, Any]] = []
    quality_warnings: list[dict[str, Any]] = []
    quarantined_stocks: list[dict[str, str]] = []
    accepted_codes: list[str] = []
    for code in declared_codes:
        row = scan_by_code[code]
        try:
            _validate_detail(data_root / "stocks" / f"{code}.json", row, scanner_time)
            chart_metrics = _validate_chart(
                data_root / "stocks" / f"{code}-chart.json",
                code,
                scanner_date,
                chart_period,
                allow_synthetic=allow_synthetic,
            )
        except QualityError as exc:
            if "private trading fields" in str(exc):
                raise
            quarantined_stocks.append(
                {"code": code, "reason": f"{type(exc).__name__}: {str(exc)[:400]}"}
            )
            continue
        accepted_codes.append(code)
        detail_count += 1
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
    from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, inspect_disclosure_artifacts
    disclosures = inspect_disclosure_artifacts(data_root, manifest, accepted_codes)
    quality_warnings.extend(disclosures["quarantined"])
    try:
        partial_release = assess_partial_release(
            codes,
            accepted_codes,
            rejected=quarantined_stocks,
            minimum_coverage_ratio=minimum_stock_coverage_ratio,
        )
    except PartialReleaseBlocked as exc:
        raise QualityError(str(exc)) from exc
    anomaly_payload = _load_json(data_root / "anomaly-summary.json")
    anomaly_warnings = _validate_anomaly(
        anomaly_payload,
        strict_freshness=strict_freshness,
        expected_universe_count=len(codes),
        expected_codes=set(codes),
        allow_legacy=allow_legacy_anomaly,
        minimum_coverage_ratio=minimum_stock_coverage_ratio,
    )
    _validate_v3_anomaly_projection(
        data_root=data_root,
        scan=scan,
        anomaly=anomaly_payload,
        detail_codes=set(accepted_codes),
    )
    quality_warnings.extend(
        {"artifact": "anomaly-summary.json", "reason": warning}
        for warning in anomaly_warnings
    )
    resolved_longterm_count = expected_longterm_count if expected_longterm_count > 0 else len(codes)
    resolved_return_coverage = (
        min_longterm_return_coverage
        if min_longterm_return_coverage > 0
        else max(1, math.ceil(resolved_longterm_count * minimum_stock_coverage_ratio))
    )
    resolved_return_coverage = min(
        resolved_return_coverage,
        max(1, math.ceil(resolved_longterm_count * minimum_stock_coverage_ratio)),
    )
    longterm_payload = _load_json(data_root / "longterm-summary.json")
    longterm_warnings = _validate_longterm(
        longterm_payload,
        strict_freshness=strict_freshness,
        expected_count=resolved_longterm_count,
        min_return_coverage=resolved_return_coverage,
        expected_codes=set(codes),
        minimum_coverage_ratio=minimum_stock_coverage_ratio,
    )
    quality_warnings.extend(
        {"artifact": "longterm-summary.json", "reason": warning}
        for warning in longterm_warnings
    )
    parameter_defaults = _load_json(data_root / "parameter-defaults.json")
    parameter_defaults_warning = _validate_parameter_defaults(parameter_defaults)
    if parameter_defaults_warning:
        quality_warnings.append({"artifact": "parameter-defaults.json", "reason": parameter_defaults_warning})
    scan_profile_warnings = _validate_scan_weight_application(
        scan,
        parameter_defaults=parameter_defaults,
        expected_universe_codes=set(codes),
    )
    quality_warnings.extend(
        {"artifact": "scan-snapshot.json", "reason": warning}
        for warning in scan_profile_warnings
    )
    for name in ("longterm-taxonomy.json", "longterm-theme-map.json", "longterm-evidence.json"):
        payload = _load_json(data_root / name)
        if not isinstance(payload, (dict, list)):
            raise QualityError(f"public payload must be object/list: {name}")
    expected_core = {
        "scan-snapshot.json",
        "anomaly-summary.json",
        "parameter-defaults.json",
        "longterm-summary.json",
        "longterm-taxonomy.json",
        "longterm-theme-map.json",
        "longterm-evidence.json",
        "manifest.json",
    }
    actual_core = {path.name for path in data_root.glob("*.json")}
    retired_files = actual_core & {"shortterm-simulation-summary.json", "candidate-weight-policy.json"}
    if retired_files or (data_root / "simulation").exists():
        raise QualityError("retired public simulation artifacts must not be published")
    missing_core = expected_core - actual_core
    if missing_core:
        raise QualityError(f"public core JSON inventory is missing required files: {sorted(missing_core)}")
    for extra in sorted(actual_core - expected_core):
        quality_warnings.append({"artifact": extra, "reason": "optional_core_artifact_ignored"})
    stock_files = {path.name for path in (data_root / "stocks").glob("*.json")}
    declared_stock_files = {f"{code}.json" for code in declared_codes} | {f"{code}-chart.json" for code in declared_codes}
    for extra in sorted(stock_files - declared_stock_files):
        quality_warnings.append({"artifact": f"stocks/{extra}", "reason": "unreferenced_stock_artifact_ignored"})
    if manifest_path.is_file():
        retired_keys = {"simulation_replay", "simulation_feature_tape_set", "simulation_policy",
                        "candidate_weight_policy"}
        def retired_reference(value: Any) -> bool:
            if isinstance(value, dict):
                return bool(retired_keys & value.keys()) or any(
                    retired_reference(key) or retired_reference(item) for key, item in value.items())
            if isinstance(value, list):
                return any(retired_reference(item) for item in value)
            return isinstance(value, str) and any(token in value for token in (
                "data/simulation/", "/api/simulation/", "shortterm-simulation-summary.json",
                "candidate-weight-policy.json"))
        if retired_reference(manifest):
            raise QualityError("manifest still references retired public simulation artifacts")
        simulation_delivery = {
            "mode": "removed",
            "raw_replay_published": False,
            "public_route_enabled": False,
        }
        artifact_hashes = manifest.get("artifact_hashes")
        hash_contract_present = isinstance(artifact_hashes, dict)
        if not hash_contract_present:
            raise QualityError("manifest artifact_hashes inventory is missing")
        expected_hashed_artifacts = {
            "data/scan-snapshot.json",
            "data/anomaly-summary.json",
            "data/parameter-defaults.json",
            "data/longterm-summary.json",
            "data/longterm-taxonomy.json",
            "data/longterm-theme-map.json",
            "data/longterm-evidence.json",
        }
        if DISCLOSURE_INDEX_PATH in artifact_hashes:
            expected_hashed_artifacts.add(DISCLOSURE_INDEX_PATH)
        else:
            # Older cached bundles used direct descriptors before the index.
            expected_hashed_artifacts.update(path for path in artifact_hashes if path.startswith("data/disclosures/"))
        if manifest.get("chart_analysis") is not None:
            expected_hashed_artifacts.add("data/chart-analysis.json")
            if manifest["chart_analysis"].get("search_history"):
                expected_hashed_artifacts.add(manifest["chart_analysis"]["search_history"]["path"])
            from scripts.verify_chart_analysis import validate_chart_analysis
            try:
                validate_chart_analysis(data_root)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                raise QualityError(f"Saved chart analysis contract failed: {exc}") from exc
        from domains.market_data.public_chart_history import validate_exported_histories
        try:
            validate_exported_histories(data_root, manifest)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise QualityError(f"Public chart history integrity failed: {exc}") from exc
        missing_hashed_artifacts = expected_hashed_artifacts - set(artifact_hashes)
        if "data/company-fundamentals.json" in artifact_hashes:
            expected_hashed_artifacts.add("data/company-fundamentals.json")
            from domains.market_data.public_company_fundamentals import validate_public_company_fundamentals
            try:
                company_payload = json.loads((data_root / "company-fundamentals.json").read_text(encoding="utf-8-sig"))
                validate_public_company_fundamentals(company_payload, [str(row.get("code") or "") for row in manifest.get("stock_exports", [])])
            except (ValueError, TypeError, KeyError, OSError) as exc:
                raise QualityError(f"Public company information contract failed: {exc}") from exc
        if "data/company-financials.json" in artifact_hashes:
            expected_hashed_artifacts.add("data/company-financials.json")
            from domains.market_data.public_company_financials import validate_public_company_financials
            try:
                company_payload = json.loads((data_root / "company-financials.json").read_text(encoding="utf-8-sig"))
                validate_public_company_financials(company_payload, [str(row.get("code") or "") for row in manifest.get("stock_exports", [])])
            except (ValueError, TypeError, KeyError, OSError) as exc:
                raise QualityError(f"Public company financials contract failed: {exc}") from exc
        if hash_contract_present and missing_hashed_artifacts:
            raise QualityError(
                f"manifest artifact_hashes is missing required artifacts: {sorted(missing_hashed_artifacts)}"
            )
        for extra in sorted(set(artifact_hashes) - expected_hashed_artifacts):
            quality_warnings.append({"artifact": extra, "reason": "optional_hashed_artifact_ignored"})
        for public_path, descriptor in artifact_hashes.items():
            _validate_artifact_descriptor(
                data_root,
                descriptor,
                expected_public_path=public_path,
            )
        if manifest.get("common_universe_id") != "public_scan_common_equity_v1":
            raise QualityError("manifest common_universe_id is unsupported")
        if int(manifest.get("common_universe_count") or 0) != len(codes):
            quality_warnings.append({"field": "manifest.common_universe_count", "reason": "declared_count_differs_from_parsed_rows"})
        stock_exports = manifest.get("stock_exports")
        if not isinstance(stock_exports, list):
            raise QualityError("manifest stock_exports is not a list")
        stock_export_codes: set[str] = set()
        legacy_stock_descriptor_count = 0
        for export in stock_exports:
            if not isinstance(export, dict):
                raise QualityError("manifest stock_exports contains a non-object row")
            code = str(export.get("code") or "")
            if code not in set(codes) or code in stock_export_codes:
                raise QualityError(f"manifest stock export code is invalid: {code}")
            stock_export_codes.add(code)
            if code not in set(accepted_codes):
                quality_warnings.append(
                    {"code": code, "reason": "quarantined_stock_descriptor_not_promoted"}
                )
                continue
            for kind, suffix in (("detail", ".json"), ("chart", "-chart.json")):
                public_path = f"data/stocks/{code}{suffix}"
                if export.get(f"{kind}_bytes") is None or export.get(f"{kind}_sha256") is None:
                    legacy_stock_descriptor_count += 1
                    continue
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
        if legacy_stock_descriptor_count:
            quality_warnings.append(
                {"artifact": "stock_exports", "reason": f"legacy_descriptor_hash_missing_count={legacy_stock_descriptor_count}"}
            )
        try:
            manifest_release = assess_partial_release(
                codes,
                accepted_codes,
                rejected=quarantined_stocks,
                minimum_coverage_ratio=minimum_stock_coverage_ratio,
            )
        except PartialReleaseBlocked as exc:
            raise QualityError(str(exc)) from exc
        contract = manifest.get("deployment_contract")
        if not isinstance(contract, dict):
            raise QualityError("manifest deployment_contract is missing")
        expected_contract = {
            "common_universe_id": "public_scan_common_equity_v1",
            "common_universe_count": len(codes),
            "expected_stock_count": len(codes),
            "max_stock_count": expected_count,
            "stock_detail_limit": len(codes),
        }
        for field, expected in expected_contract.items():
            if contract.get(field) != expected:
                if field == "common_universe_id":
                    raise QualityError(f"deployment_contract.{field} is not parse-compatible")
                quality_warnings.append(
                    {"field": f"deployment_contract.{field}", "reason": f"declared={contract.get(field)} observed={expected}"}
                )
        if contract.get("expected_stock_count_mode") not in {"coverage", "maximum", "exact"}:
            raise QualityError("deployment_contract.expected_stock_count_mode is not parse-compatible")
        if contract.get("expected_stock_count_mode") == "exact" and manifest_release.status == "partial":
            quality_warnings.append(
                {"field": "deployment_contract.expected_stock_count_mode", "reason": "legacy_exact_mode_ignored"}
            )
        if contract.get("version") != 2:
            quality_warnings.append(
                {"field": "deployment_contract.version", "reason": "compatible_version_difference"}
            )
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
            "public_artifact_sha256": (artifact_hashes.get("data/parameter-defaults.json") or {}).get("sha256"),
            "account_values_included": False,
            "live_order_controls_included": False,
        }
        if not isinstance(parameter_profile, dict):
            raise QualityError("deployment_contract.parameter_profile is missing")
        for field in ("account_values_included", "live_order_controls_included"):
            if parameter_profile.get(field) is not False:
                raise QualityError(f"deployment_contract.parameter_profile.{field} must be false")
        for field, expected in expected_parameter_profile.items():
            if field in {"account_values_included", "live_order_controls_included"}:
                continue
            if parameter_profile.get(field) != expected:
                quality_warnings.append(
                    {"field": f"deployment_contract.parameter_profile.{field}", "reason": "compatible_metadata_difference"}
                )
        source_count = len(codes)
        # The source manifest describes the complete scanner universe. Isolated
        # detail/chart failures are removed from dist after this report is
        # written, so those declared counts remain source_count here.
        manifest_counts = (
            ("total_stock_count", source_count),
            ("successful_detail_count", source_count),
            ("chart_count", source_count),
        )
        for field, actual in manifest_counts:
            declared = int(manifest.get(field, -1))
            if declared < 0:
                raise QualityError(f"manifest.{field} must be a non-negative integer")
            if declared != actual:
                quality_warnings.append(
                    {"field": f"manifest.{field}", "reason": f"declared={declared} validated={actual}"}
                )
        declared_scan_rows = int(manifest.get("scan_rows", -1))
        declared_chart_period = int(manifest.get("chart_period", -1))
        if declared_scan_rows < 0 or declared_chart_period <= 0:
            raise QualityError("manifest scan_rows/chart_period must be parse-compatible non-negative integers")
        if declared_scan_rows != len(codes):
            quality_warnings.append(
                {"field": "manifest.scan_rows", "reason": f"declared={declared_scan_rows} validated={len(codes)}"}
            )
        if declared_chart_period != chart_period:
            quality_warnings.append(
                {"field": "manifest.chart_period", "reason": f"declared={declared_chart_period} validated={chart_period}"}
            )
        manifest_as_of = manifest.get("data_as_of") or {}
        scan_as_of = (scan.get("snapshot") or {}).get("scanned_at")
        longterm_as_of = (_load_json(data_root / "longterm-summary.json") or {}).get("snapshot_scanned_at")
        anomaly_as_of = (_load_json(data_root / "anomaly-summary.json") or {}).get("snapshot", {}).get("collected_at")
        if manifest_as_of.get("scanner") != scan_as_of or manifest_as_of.get("longterm") != longterm_as_of or manifest_as_of.get("anomaly") != anomaly_as_of:
            raise QualityError("manifest data_as_of does not match exported anomaly timestamp or companion snapshots")
    else:
        raise QualityError("manifest.json is missing")
    mojibake_file_count = 0
    for path in data_root.rglob("*.json"):
        if path.parent == data_root / "disclosures":
            # Invalid optional text/schema is reported and removed from dist;
            # it must not turn one filing artifact into a whole-release failure.
            continue
        raw = path.read_text(encoding="utf-8-sig")
        if any(marker in raw for marker in MOJIBAKE_MARKERS) or "???" in raw:
            mojibake_file_count += 1
            if not allow_mojibake:
                if path.parent == data_root / "stocks":
                    quality_warnings.append(
                        {"artifact": str(path.relative_to(data_root)), "reason": "stock_text_encoding_warning"}
                    )
                else:
                    raise QualityError(f"public core JSON contains mojibake/replacement characters: {path}")
    for code in accepted_codes:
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
        quality_warnings.extend(quality_issues)
    return {
        "ok": True,
        "data_root": str(data_root),
        "scan_rows": len(codes),
        "detail_count": detail_count,
        "chart_count": chart_count,
        "partial_release": partial_release.to_manifest(include_codes=True),
        "quarantined_stock_count": len(quarantined_stocks),
        "quarantined_stocks": quarantined_stocks,
        "disclosures": disclosures,
        "anomaly_checked": True,
        "longterm_checked": True,
        "simulation_delivery": simulation_delivery,
        "public_simulation_removed": True,
        "strict_freshness": strict_freshness,
        "strict_quality": strict_quality,
        "allow_synthetic": allow_synthetic,
        "allow_mojibake": allow_mojibake,
        "anomaly_contract_mode": (
            "legacy_audit" if allow_legacy_anomaly else ANOMALY_PRODUCTION_CALCULATION_VERSION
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
        "--release-profile",
        choices=("ui-fast", "full"),
        default="full",
        help="Use ui-fast only after the caller proves public data is byte-identical.",
    )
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
        "--minimum-stock-coverage-ratio",
        type=float,
        default=DEFAULT_MINIMUM_COVERAGE_RATIO,
        help="Optional explicit accepted-coverage floor; default 0 publishes any nonzero coherent subset.",
    )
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
    parser.add_argument(
        "--report-path",
        type=Path,
        default=None,
        help="Optionally write the machine-readable validation result for sealed-dist quarantine.",
    )
    args = parser.parse_args()
    try:
        if args.release_profile == "ui-fast":
            result = validate_public_release_fast_gate(
                args.data_root,
                minimum_stock_coverage_ratio=args.minimum_stock_coverage_ratio,
            )
        else:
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
                minimum_stock_coverage_ratio=args.minimum_stock_coverage_ratio,
            )
    except QualityError as exc:
        failure = {"ok": False, "error": str(exc)}
        if args.report_path is not None:
            args.report_path.parent.mkdir(parents=True, exist_ok=True)
            args.report_path.write_text(json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(failure, ensure_ascii=False))
        return 1
    if args.report_path is not None:
        args.report_path.parent.mkdir(parents=True, exist_ok=True)
        args.report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
