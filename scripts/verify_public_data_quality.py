"""Validate the complete public static data contract.

This checker is intentionally Python-only so it can run in the Linux Docker
image as well as on the Windows operator machine.  It never calls broker
account, order, cancel, or autotrade paths; it only reads the generated public
JSON files.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


CODE_RE = re.compile(r"^[0-9]{6}$")
KST = ZoneInfo("Asia/Seoul")
MOJIBAKE_MARKERS = ("\ufffd", "챙", "챘", "챠", "챗", "횂", "횄")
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
    "signal_reasons",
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
        missing = sorted(REQUIRED_SCAN_FIELDS - set(row))
        if missing:
            raise QualityError(f"scan.rows[{index}] missing fields: {', '.join(missing)}")
        for field in ("total_score", "rs_score", "quality_score", "pattern_score"):
            score = _finite_number(row[field], f"scan.rows[{index}].{field}")
            if score < 0 or score > 100:
                raise QualityError(f"scan.rows[{index}].{field} is outside 0..100")
        expected_total = 0.50 * float(row["rs_score"]) + 0.35 * float(row["pattern_score"]) + 0.15 * float(row["quality_score"])
        if abs(float(row["total_score"]) - expected_total) > 0.05:
            raise QualityError(f"scan.rows[{index}].total_score formula mismatch")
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
        "zero_volume_days_5": sum(1 for candle in candles[-5:] if _finite_number(candle.get("volume"), f"{path}.volume") <= 0),
        "synthetic_foreign_avg": synthetic_foreign_avg,
    }


def _validate_anomaly(payload: Any, *, strict_freshness: bool) -> None:
    if not isinstance(payload, dict):
        raise QualityError("anomaly summary must be an object")
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        raise QualityError("anomaly snapshot is missing")
    if snapshot.get("source") != "kiwoom_rest" or snapshot.get("freshness_status") != "fresh":
        raise QualityError("anomaly source/freshness contract failed")
    if snapshot.get("calculation_version") != "kiwoom-rest-anomaly-v1":
        raise QualityError("anomaly calculation version is unsupported")
    if [str(item) for item in snapshot.get("source_api_ids") or []] != ["ka90012", "ka20068", "ka10014"]:
        raise QualityError("anomaly source API ids are not the verified REST set")
    if int(_finite_number(snapshot.get("universe_count"), "anomaly.universe_count")) != 2000:
        raise QualityError("anomaly universe count is not 2000")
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
            non_negative_fields = (
                ("loan_balance", "loan_repayment_qty")
                if name == "loan_pressure"
                else ("short_trade_qty", "short_trade_ratio", "volume_ratio")
            )
            for field in non_negative_fields:
                value = _finite_number(row.get(field), f"anomaly.{name}[{index}].{field}")
                if value < 0:
                    raise QualityError(f"anomaly.{name}[{index}].{field} is negative")
            if name == "loan_pressure":
                loan_change = _finite_number(row.get("loan_change_5d_pct"), f"anomaly.{name}[{index}].loan_change_5d_pct")
                if loan_change < -100 or loan_change > 1000:
                    raise QualityError(f"anomaly.{name}[{index}].loan_change_5d_pct is outside -100..1000")
            price_change = _finite_number(row.get("price_change_5d_pct"), f"anomaly.{name}[{index}].price_change_5d_pct")
            if price_change < -100 or price_change > 1000:
                raise QualityError(f"anomaly.{name}[{index}].price_change_5d_pct is outside -100..1000")
            if name == "short_pressure" and _finite_number(row.get("short_trade_ratio"), f"anomaly.{name}[{index}].short_trade_ratio") > 100:
                raise QualityError(f"anomaly.{name}[{index}].short_trade_ratio is above 100")


def _validate_simulation(payload: Any, *, strict_freshness: bool) -> None:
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
    if not all(isinstance(item, dict) for item in (filters, coverage, methodology, meta)):
        raise QualityError("short-term simulation metadata sections must be objects")
    if methodology.get("fees_slippage_included") is not False:
        raise QualityError("short-term simulation must disclose fees_slippage_included=false")
    if methodology.get("price_basis") != "same_day_close":
        raise QualityError("short-term simulation price_basis is unsupported")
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
    if coverage["source_symbols"] != coverage["simulated_symbols"] or coverage["recommendation_episodes"] != coverage["completed_trades"]:
        raise QualityError("simulation coverage reconciliation failed")
    trade_rows = payload["trade_rows"]
    if not isinstance(trade_rows, list) or len(trade_rows) != int(coverage["completed_trades"]):
        raise QualityError("simulation top-level trade_rows count mismatch")
    for index, trade in enumerate(trade_rows):
        if not isinstance(trade, dict) or not CODE_RE.fullmatch(str(trade.get("code") or "")):
            raise QualityError(f"simulation.trade_rows[{index}] has invalid code")
        for field in ("entry_date", "exit_date"):
            value = _required_text(trade.get(field), f"simulation.trade_rows[{index}].{field}")
            if not re.fullmatch(r"\d{8}", value):
                raise QualityError(f"simulation.trade_rows[{index}].{field} is not YYYYMMDD")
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


def _validate_simulation_replay_base(data_root: Path, manifest: Any, summary: Any) -> dict[str, Any]:
    if not isinstance(manifest, dict) or not isinstance(summary, dict):
        raise QualityError("simulation replay manifest/summary is invalid")
    replay_manifest = manifest.get("simulation_replay")
    if not isinstance(replay_manifest, dict):
        raise QualityError("manifest simulation_replay is missing")
    relative_path = _required_text(replay_manifest.get("path"), "manifest.simulation_replay.path")
    if not re.fullmatch(r"data/simulation/shortterm-replay-[A-Za-z0-9_-]+\.json", relative_path):
        raise QualityError("manifest simulation replay path is invalid")
    base_path = data_root / relative_path.removeprefix("data/")
    if not base_path.is_file():
        raise QualityError("manifest simulation replay file is missing")
    payload = _load_json(base_path)
    if not isinstance(payload, dict):
        raise QualityError("simulation replay base must be an object")
    if payload.get("schema_version") != 2 or payload.get("max_window") != "1y":
        raise QualityError("simulation replay base schema/window is unsupported")
    meta = payload.get("meta")
    symbols = payload.get("symbol_meta")
    replays = payload.get("replays")
    if not isinstance(meta, dict) or not isinstance(symbols, list) or not isinstance(replays, list):
        raise QualityError("simulation replay base sections are invalid")
    summary_meta = summary.get("meta") if isinstance(summary.get("meta"), dict) else {}
    for field in ("snapshot_scanned_at", "simulation_filter_version", "included_bullish_count"):
        if meta.get(field) != summary_meta.get(field) or replay_manifest.get(field) != meta.get(field):
            raise QualityError(f"simulation replay {field} does not match summary/manifest")
    if replay_manifest.get("schema_version") != payload.get("schema_version"):
        raise QualityError("simulation replay schema version does not match manifest")
    if replay_manifest.get("bytes") != base_path.stat().st_size:
        raise QualityError("simulation replay byte count does not match manifest")
    source_count = int(_finite_number(meta.get("included_bullish_count"), "simulation_replay.meta.included_bullish_count"))
    if len(symbols) != source_count or len(replays) != source_count:
        raise QualityError("simulation replay coverage does not match included bullish symbols")
    if replay_manifest.get("symbol_count") != len(symbols) or replay_manifest.get("replay_count") != len(replays):
        raise QualityError("simulation replay counts do not match manifest")

    symbol_codes: set[str] = set()
    for index, symbol in enumerate(symbols):
        if not isinstance(symbol, dict) or set(symbol) != {"code", "name", "group_key", "rs_score"}:
            raise QualityError(f"simulation replay symbol fields are invalid: {index}")
        code = str(symbol.get("code") or "")
        if not CODE_RE.fullmatch(code) or code in symbol_codes:
            raise QualityError(f"simulation replay symbol code is invalid: {index}")
        if not str(symbol.get("name") or "").strip() or not str(symbol.get("group_key") or "").strip():
            raise QualityError(f"simulation replay symbol metadata is invalid: {index}")
        _finite_number(symbol.get("rs_score"), f"simulation_replay.symbols[{index}].rs_score")
        symbol_codes.add(code)

    allowed_row_fields = {
        "date",
        "close",
        "open",
        "high",
        "low",
        "trade_setup",
        "trade_side",
        "total_score",
        "pattern_score",
        "rs_score",
        "quality_score",
        "gap20",
        "gap60",
        "atr",
        "vol_ratio",
        "stop_loss",
        "target_1",
    }
    replay_codes: set[str] = set()
    replay_row_count = 0
    for replay_index, replay in enumerate(replays):
        if not isinstance(replay, dict) or set(replay) != {"code", "name", "rows"}:
            raise QualityError(f"simulation replay fields are invalid: {replay_index}")
        code = str(replay.get("code") or "")
        rows = replay.get("rows")
        if code not in symbol_codes or code in replay_codes or not str(replay.get("name") or "").strip() or not isinstance(rows, list):
            raise QualityError(f"simulation replay metadata is invalid: {replay_index}")
        if not rows or len(rows) > 252:
            raise QualityError(f"simulation replay row count is invalid: {replay_index}")
        replay_codes.add(code)
        previous_date = ""
        for row_index, row in enumerate(rows):
            if not isinstance(row, dict) or set(row) != allowed_row_fields:
                raise QualityError(f"simulation replay row fields are invalid: {replay_index}:{row_index}")
            date = str(row.get("date") or "")
            if not re.fullmatch(r"\d{8}", date) or date <= previous_date:
                raise QualityError(f"simulation replay date is invalid: {replay_index}:{row_index}")
            previous_date = date
            prices = {
                field: _finite_number(row.get(field), f"simulation_replay.rows[{replay_index}:{row_index}].{field}")
                for field in ("open", "high", "low", "close")
            }
            if min(prices.values()) <= 0 or prices["low"] > prices["high"] or prices["close"] < prices["low"] or prices["close"] > prices["high"]:
                raise QualityError(f"simulation replay prices are invalid: {replay_index}:{row_index}")
            for field in ("total_score", "pattern_score"):
                _finite_number(row.get(field), f"simulation_replay.rows[{replay_index}:{row_index}].{field}")
            for field in ("rs_score", "quality_score", "gap20", "gap60", "atr", "vol_ratio", "stop_loss", "target_1"):
                if row.get(field) is not None:
                    _finite_number(row.get(field), f"simulation_replay.rows[{replay_index}:{row_index}].{field}")
            replay_row_count += 1
    if replay_codes != symbol_codes:
        raise QualityError("simulation replay symbol/replay code sets differ")
    if replay_manifest.get("replay_row_count") != replay_row_count:
        raise QualityError("simulation replay row count does not match manifest")
    return {"path": str(base_path), "symbol_count": len(symbols), "replay_row_count": replay_row_count}


def _validate_longterm(payload: Any, *, strict_freshness: bool, expected_count: int, min_return_coverage: int) -> None:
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
    _codes_from_rows(candidates, "longterm.candidates")
    for field in ("return_3m_pct", "return_6m_pct"):
        coverage = sum(1 for item in candidates if isinstance(item, dict) and item.get(field) is not None)
        if coverage < min_return_coverage:
            raise QualityError(f"longterm {field} coverage is incomplete: {coverage} < {min_return_coverage}")


def validate_public_data(
    data_root: Path,
    *,
    expected_count: int = 948,
    min_scan_rows: int = 900,
    strict_freshness: bool = True,
    strict_quality: bool = True,
    expected_longterm_count: int = 2000,
    min_longterm_return_coverage: int = 1990,
    chart_period: int = 120,
    allow_synthetic: bool = False,
    allow_mojibake: bool = False,
) -> dict[str, Any]:
    data_root = data_root.resolve()
    scan = _load_json(data_root / "scan-snapshot.json")
    codes, scanner_time = _validate_scan(scan, expected_count, min_scan_rows, strict_freshness=strict_freshness)
    scanner_date = scanner_time.astimezone(KST).date()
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
    _validate_anomaly(_load_json(data_root / "anomaly-summary.json"), strict_freshness=strict_freshness)
    _validate_longterm(
        _load_json(data_root / "longterm-summary.json"),
        strict_freshness=strict_freshness,
        expected_count=expected_longterm_count,
        min_return_coverage=min_longterm_return_coverage,
    )
    simulation_summary = _load_json(data_root / "shortterm-simulation-summary.json")
    _validate_simulation(simulation_summary, strict_freshness=strict_freshness)
    for name in ("longterm-taxonomy.json", "longterm-theme-map.json", "longterm-evidence.json"):
        payload = _load_json(data_root / name)
        if not isinstance(payload, (dict, list)):
            raise QualityError(f"public payload must be object/list: {name}")
    expected_core = {
        "scan-snapshot.json",
        "anomaly-summary.json",
        "shortterm-simulation-summary.json",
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
        simulation_replay = _validate_simulation_replay_base(data_root, manifest, simulation_summary)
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
        "simulation_replay": simulation_replay,
        "strict_freshness": strict_freshness,
        "strict_quality": strict_quality,
        "allow_synthetic": allow_synthetic,
        "allow_mojibake": allow_mojibake,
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
    parser.add_argument("--expected-count", type=int, default=948)
    parser.add_argument("--min-scan-rows", type=int, default=900)
    parser.add_argument("--expected-longterm-count", type=int, default=2000)
    parser.add_argument("--min-longterm-return-coverage", type=int, default=1990)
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
            expected_count=args.expected_count,
            min_scan_rows=args.min_scan_rows,
            strict_freshness=not args.ignore_freshness and not args.audit_all,
            strict_quality=not args.allow_quality_issues and not args.audit_all,
            expected_longterm_count=args.expected_longterm_count,
            min_longterm_return_coverage=args.min_longterm_return_coverage,
            chart_period=args.chart_period,
            allow_synthetic=args.audit_all,
            allow_mojibake=args.audit_all,
        )
    except QualityError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
