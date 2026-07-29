from __future__ import annotations

import json
import math
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from typing import TYPE_CHECKING, Any, Callable, Iterable

from domains.universe.tradable_core import tradable_core_count

if TYPE_CHECKING:
    from shared.models import SymbolMeta


KST = timezone(timedelta(hours=9))
CALCULATION_VERSION = "kiwoom-rest-anomaly-v1"
SOURCE_API_IDS = ["ka90012", "ka20068", "ka10014"]
EXPECTED_PRODUCTION_UNIVERSE_COUNT = tradable_core_count()
MIN_PRODUCTION_LOAN_CANDIDATE_COUNT = 200
MIN_PUBLISHABLE_SHORT_COVERAGE_RATIO = 0.90


@dataclass(frozen=True)
class AnomalyCollectionPolicy:
    top_n: int = 20
    loan_candidate_limit: int = 200
    minimum_loan_candidate_count: int = MIN_PRODUCTION_LOAN_CANDIDATE_COUNT
    expected_universe_count: int | None = EXPECTED_PRODUCTION_UNIVERSE_COUNT
    max_lookback_calendar_days: int = 10
    history_calendar_days: int = 35
    max_source_row_age_calendar_days: int = 4
    min_short_coverage_ratio: float = 0.90
    min_loan_coverage_ratio: float = 0.90

    def __post_init__(self) -> None:
        if self.top_n <= 0 or self.loan_candidate_limit <= 0:
            raise ValueError("top_n and loan_candidate_limit must be positive")
        if not 0 < self.minimum_loan_candidate_count <= self.loan_candidate_limit:
            raise ValueError("minimum_loan_candidate_count must be positive and no larger than loan_candidate_limit")
        if self.expected_universe_count is not None and self.expected_universe_count <= 0:
            raise ValueError("expected_universe_count must be positive when configured")
        if self.max_lookback_calendar_days <= 0 or self.history_calendar_days < 7:
            raise ValueError("anomaly history windows are invalid")
        if self.max_source_row_age_calendar_days < 0:
            raise ValueError("max_source_row_age_calendar_days must be zero or positive")
        if not MIN_PUBLISHABLE_SHORT_COVERAGE_RATIO <= self.min_short_coverage_ratio <= 1:
            raise ValueError("min_short_coverage_ratio must be in [0.90, 1]")
        if not MIN_PUBLISHABLE_SHORT_COVERAGE_RATIO <= self.min_loan_coverage_ratio <= 1:
            raise ValueError("min_loan_coverage_ratio must be in [0.90, 1]")


def _number(value: Any, *, absolute: bool = False) -> float | None:
    text = str(value or "").strip().replace(",", "").replace(" ", "")
    if not text:
        return None
    try:
        result = float(text)
    except ValueError:
        return None
    return abs(result) if absolute else result


def _integer(value: Any, *, absolute: bool = False) -> int | None:
    number = _number(value, absolute=absolute)
    return int(number) if number is not None else None


def _round(value: float | None, digits: int = 2) -> float | None:
    return round(value, digits) if value is not None else None


def _percent_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous == 0:
        return None
    return _round(((current / previous) - 1.0) * 100.0)


def _iso_date(compact: str) -> str:
    parsed = datetime.strptime(compact, "%Y%m%d")
    return parsed.strftime("%Y-%m-%d")


def _normalize_code(value: Any) -> str | None:
    text = str(value or "").strip()[:6]
    return text if len(text) == 6 and text.isdigit() else None


def _parse_compact_date(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if len(text) != 8 or not text.isdigit():
        return None
    try:
        return datetime.strptime(text, "%Y%m%d")
    except ValueError:
        return None


def _latest_and_fifth(rows: Iterable[dict[str, Any]]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    dated = [
        (parsed, row)
        for row in rows
        if (parsed := _parse_compact_date(row.get("dt"))) is not None
    ]
    dated.sort(key=lambda item: item[0], reverse=True)
    if not dated:
        return None, None
    return dated[0][1], dated[5][1] if len(dated) >= 6 else None


def _source_row_is_recent(row: dict[str, Any], *, as_of_compact: str, max_age_days: int) -> bool:
    row_date = _parse_compact_date(row.get("dt"))
    as_of_date = _parse_compact_date(as_of_compact)
    if row_date is None or as_of_date is None:
        return False
    age_days = (as_of_date.date() - row_date.date()).days
    return 0 <= age_days <= max_age_days


def _retry_total(client: Any) -> int:
    getter = getattr(client, "retry_metrics", None)
    if not callable(getter):
        return 0
    try:
        return max(0, int((getter() or {}).get("total") or 0))
    except (AttributeError, TypeError, ValueError):
        return 0


def _safe_failure_reason(exc: Exception, client: Any) -> str:
    message = str(exc or exc.__class__.__name__)[:500]
    transport = getattr(client, "transport", None)
    config = getattr(transport, "config", None)
    for value in (
        getattr(config, "app_key", ""),
        getattr(config, "app_secret", ""),
        getattr(transport, "_token", ""),
    ):
        secret = str(value or "")
        if secret:
            message = message.replace(secret, "[redacted]")
    return message or exc.__class__.__name__


def _resolve_lending_snapshot(client: Any, end_date: str, max_days: int) -> tuple[str, list[dict[str, Any]]]:
    end = datetime.strptime(end_date, "%Y%m%d").date()
    for offset in range(max_days):
        candidate = (end - timedelta(days=offset)).strftime("%Y%m%d")
        kospi = client.get_lending_market_snapshot(candidate, "001")
        kosdaq = client.get_lending_market_snapshot(candidate, "101")
        if kospi and kosdaq:
            return candidate, [*kospi, *kosdaq]
    raise RuntimeError(f"No complete ka90012 lending snapshot was available within {max_days} days")


def _loan_status(change_pct: float | None) -> str:
    if change_pct is None:
        return "변화 미집계"
    if change_pct >= 10:
        return "대차 증가"
    if change_pct <= -10:
        return "대차 감소"
    return "대차 보합"


def _short_status(trade_ratio: float | None) -> str:
    if trade_ratio is None:
        return "비중 미집계"
    if trade_ratio >= 10:
        return "거래 비중 높음"
    if trade_ratio >= 5:
        return "거래 비중 중간"
    return "거래 비중 낮음"


def _signed_percent(value: float | None) -> str:
    if value is None:
        return "미집계"
    return f"{value:+.1f}%"


def build_rest_anomaly_summary(
    client: Any,
    symbols: Iterable[SymbolMeta],
    *,
    end_date: str,
    policy: AnomalyCollectionPolicy | None = None,
    collected_at: datetime | None = None,
    progress_callback: Callable[[str, int, int, int], None] | None = None,
    diagnostic_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    active_policy = policy or AnomalyCollectionPolicy()
    symbol_list = list(symbols)
    symbol_codes = [str(symbol.code).strip() for symbol in symbol_list]
    if (
        len(symbol_codes) != len(set(symbol_codes))
        or any(len(code) != 6 or not code.isdigit() for code in symbol_codes)
    ):
        raise RuntimeError("Anomaly universe must contain unique six-digit domestic stock codes")
    if (
        active_policy.expected_universe_count is not None
        and len(symbol_codes) != active_policy.expected_universe_count
    ):
        raise RuntimeError(
            f"Expected {active_policy.expected_universe_count} anomaly universe codes, got {len(symbol_codes)}"
        )
    symbol_by_code = dict(zip(symbol_codes, symbol_list, strict=True))
    as_of_compact, lending_snapshot = _resolve_lending_snapshot(
        client,
        end_date,
        active_policy.max_lookback_calendar_days,
    )
    start_date = (
        datetime.strptime(as_of_compact, "%Y%m%d").date() - timedelta(days=active_policy.history_calendar_days)
    ).strftime("%Y%m%d")

    lending_by_code: dict[str, dict[str, Any]] = {}
    for row in lending_snapshot:
        code = _normalize_code(row.get("stk_cd"))
        if code and code in symbol_by_code:
            lending_by_code[code] = dict(row)
    if len(lending_by_code) < active_policy.minimum_loan_candidate_count:
        raise RuntimeError(
            "ka90012 candidate coverage below minimum: "
            f"collected={len(lending_by_code)} required={active_policy.minimum_loan_candidate_count}"
        )
    loan_candidates = sorted(
        lending_by_code.items(),
        key=lambda item: _number(item[1].get("rmnd"), absolute=True) or 0.0,
        reverse=True,
    )[: active_policy.loan_candidate_limit]

    short_metrics_by_code: dict[str, dict[str, Any]] = {}
    short_rows: list[dict[str, Any]] = []
    short_failures = 0
    for index, symbol in enumerate(symbol_list, start=1):
        code = str(symbol.code).strip()
        retries_before = _retry_total(client)
        try:
            history = client.get_short_sale_trend(code, start_date, as_of_compact)
            latest, fifth = _latest_and_fifth(history)
            if latest is None or not _source_row_is_recent(
                latest,
                as_of_compact=as_of_compact,
                max_age_days=active_policy.max_source_row_age_calendar_days,
            ):
                short_failures += 1
                if diagnostic_callback is not None:
                    diagnostic_callback(
                        {
                            "code": code,
                            "api_id": "ka10014",
                            "reason": "missing_or_stale_short_history",
                            "retry_count": max(0, _retry_total(client) - retries_before),
                        }
                    )
                continue
            latest_volume = _number(latest.get("trde_qty"), absolute=True)
            prior_volumes = [
                value
                for value in (_number(row.get("trde_qty"), absolute=True) for row in sorted(history, key=lambda row: str(row.get("dt") or ""), reverse=True)[1:6])
                if value is not None
            ]
            average_volume = mean(prior_volumes) if prior_volumes else None
            volume_ratio = latest_volume / average_volume if latest_volume is not None and average_volume not in (None, 0) else None
            latest_close = _number(latest.get("close_pric"), absolute=True)
            fifth_close = _number(fifth.get("close_pric"), absolute=True) if fifth else None
            price_change = _percent_change(latest_close, fifth_close)
            trade_ratio = _number(latest.get("trde_wght"), absolute=True)
            short_trade_qty = _integer(latest.get("shrts_qty"), absolute=True)
            if short_trade_qty is None or trade_ratio is None:
                short_failures += 1
                if diagnostic_callback is not None:
                    diagnostic_callback(
                        {
                            "code": code,
                            "api_id": "ka10014",
                            "reason": "invalid_short_metrics",
                            "retry_count": max(0, _retry_total(client) - retries_before),
                        }
                    )
                continue
            metrics = {
                "price_change_5d_pct": price_change,
                "short_trade_qty": short_trade_qty,
                "short_trade_ratio": _round(trade_ratio),
                "volume_ratio": _round(volume_ratio),
            }
            short_metrics_by_code[code] = metrics
            summary_parts = []
            if short_trade_qty is not None:
                summary_parts.append(f"공매도 {short_trade_qty:,}주")
            if trade_ratio is not None:
                summary_parts.append(f"거래 비중 {trade_ratio:.1f}%")
            if volume_ratio is not None:
                summary_parts.append(f"거래배수 {volume_ratio:.1f}")
            short_rows.append(
                {
                    "code": code,
                    "name": str(symbol.name or code),
                    "short_trade_qty": short_trade_qty,
                    "short_trade_ratio": _round(trade_ratio),
                    "volume_ratio": _round(volume_ratio),
                    "price_change_5d_pct": price_change,
                    "status": _short_status(trade_ratio),
                    "summary_line": " · ".join(summary_parts) or "공매도 집계값 미집계",
                }
            )
        except Exception as exc:
            short_failures += 1
            if diagnostic_callback is not None:
                diagnostic_callback(
                    {
                        "code": code,
                        "api_id": "ka10014",
                        "reason": _safe_failure_reason(exc, client),
                        "retry_count": max(0, _retry_total(client) - retries_before),
                    }
                )
        if progress_callback is not None:
            progress_callback("short_sale", index, len(symbol_list), short_failures)

    collected_count = len(short_metrics_by_code)
    coverage_ratio = collected_count / len(symbol_list) if symbol_list else 0.0
    if coverage_ratio < active_policy.min_short_coverage_ratio:
        raise RuntimeError(
            f"ka10014 coverage below threshold: collected={collected_count} universe={len(symbol_list)} "
            f"required={active_policy.min_short_coverage_ratio:.2f}"
        )

    loan_rows: list[dict[str, Any]] = []
    loan_failures = 0
    for index, (code, snapshot_row) in enumerate(loan_candidates, start=1):
        retries_before = _retry_total(client)
        try:
            history = client.get_lending_trend(code, start_date, as_of_compact)
            latest, fifth = _latest_and_fifth(history)
            if latest is None or fifth is None:
                raise RuntimeError("ka20068 returned insufficient five-day history")
            if not _source_row_is_recent(
                latest,
                as_of_compact=as_of_compact,
                max_age_days=active_policy.max_source_row_age_calendar_days,
            ):
                raise RuntimeError("ka20068 latest row is outside the resolved as-of window")
            current_balance = _number(latest.get("rmnd"), absolute=True)
            previous_balance = _number(fifth.get("rmnd"), absolute=True)
            if current_balance is None or previous_balance is None:
                raise RuntimeError("ka20068 returned an invalid lending balance")
            change_pct = _percent_change(current_balance, previous_balance)
            repayment_qty = _integer(latest.get("dbrt_trde_rpy"), absolute=True)
            symbol = symbol_by_code[code]
            summary_parts = []
            if current_balance is not None:
                summary_parts.append(f"대차잔고 {int(current_balance):,}주")
            if change_pct is not None:
                summary_parts.append(f"5일 {_signed_percent(change_pct)}")
            if repayment_qty is not None:
                summary_parts.append(f"당일 상환 {repayment_qty:,}주")
            loan_rows.append(
                {
                    "code": code,
                    "name": str(symbol.name or code),
                    "loan_balance": int(current_balance) if current_balance is not None else None,
                    "loan_change_5d_pct": change_pct,
                    "loan_repayment_qty": repayment_qty,
                    "price_change_5d_pct": short_metrics_by_code.get(code, {}).get("price_change_5d_pct"),
                    "status": _loan_status(change_pct),
                    "summary_line": " · ".join(summary_parts) or "대차 집계값 미집계",
                }
            )
        except Exception as exc:
            loan_failures += 1
            if diagnostic_callback is not None:
                diagnostic_callback(
                    {
                        "code": code,
                        "api_id": "ka20068",
                        "reason": _safe_failure_reason(exc, client),
                        "retry_count": max(0, _retry_total(client) - retries_before),
                    }
                )
        if progress_callback is not None:
            progress_callback("stock_lending", index, len(loan_candidates), loan_failures)

    loan_coverage_ratio = len(loan_rows) / len(loan_candidates) if loan_candidates else 0.0
    if loan_coverage_ratio < active_policy.min_loan_coverage_ratio:
        raise RuntimeError(
            f"ka20068 coverage below threshold: collected={len(loan_rows)} candidates={len(loan_candidates)} "
            f"required={active_policy.min_loan_coverage_ratio:.2f}"
        )

    loan_rows.sort(
        key=lambda row: (
            row.get("loan_change_5d_pct") is not None,
            float(row.get("loan_change_5d_pct") or 0.0),
            int(row.get("loan_balance") or 0),
        ),
        reverse=True,
    )
    short_rows.sort(
        key=lambda row: (
            row.get("short_trade_ratio") is not None,
            float(row.get("short_trade_ratio") or 0.0),
            int(row.get("short_trade_qty") or 0),
        ),
        reverse=True,
    )
    generated_at = (collected_at or datetime.now(KST)).astimezone(KST)
    summary = {
        "snapshot": {
            "as_of_date": _iso_date(as_of_compact),
            "collected_at": generated_at.isoformat(),
            "source_note": "키움 REST 전일 기준",
            "source": "kiwoom_rest",
            "source_api_ids": list(SOURCE_API_IDS),
            "freshness_status": "fresh",
            "universe_count": len(symbol_list),
            "collected_count": collected_count,
            "excluded_count": short_failures,
            "calculation_version": CALCULATION_VERSION,
        },
        "loan_pressure": loan_rows[: active_policy.top_n],
        "short_pressure": short_rows[: active_policy.top_n],
    }
    validate_anomaly_summary(
        summary,
        expected_universe_count=active_policy.expected_universe_count,
        min_short_coverage_ratio=active_policy.min_short_coverage_ratio,
    )
    return summary


def validate_anomaly_summary(
    payload: dict[str, Any],
    *,
    expected_universe_count: int | None = None,
    min_short_coverage_ratio: float = MIN_PUBLISHABLE_SHORT_COVERAGE_RATIO,
) -> None:
    if not isinstance(payload, dict):
        raise ValueError("anomaly summary must be an object")
    if set(payload) != {"snapshot", "loan_pressure", "short_pressure"}:
        raise ValueError("anomaly summary contains unsupported top-level fields")
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        raise ValueError("anomaly summary snapshot is required")
    required_snapshot_fields = {
        "as_of_date",
        "collected_at",
        "source_note",
        "source",
        "source_api_ids",
        "freshness_status",
        "universe_count",
        "collected_count",
        "excluded_count",
        "calculation_version",
    }
    missing = sorted(required_snapshot_fields.difference(snapshot))
    if missing:
        raise ValueError(f"anomaly snapshot is missing fields: {', '.join(missing)}")
    unsupported_snapshot_fields = sorted(set(snapshot).difference(required_snapshot_fields))
    if unsupported_snapshot_fields:
        raise ValueError(
            f"anomaly snapshot contains unsupported fields: {', '.join(unsupported_snapshot_fields)}"
        )
    if snapshot.get("source") != "kiwoom_rest" or snapshot.get("freshness_status") != "fresh":
        raise ValueError("anomaly snapshot must be a fresh kiwoom_rest payload")
    if snapshot.get("source_api_ids") != SOURCE_API_IDS:
        raise ValueError("anomaly snapshot source_api_ids do not match the verified collector")
    if snapshot.get("calculation_version") != CALCULATION_VERSION:
        raise ValueError("anomaly snapshot calculation_version is unsupported")
    try:
        datetime.strptime(str(snapshot.get("as_of_date")), "%Y-%m-%d")
        collected_at = datetime.fromisoformat(str(snapshot.get("collected_at")))
        if collected_at.tzinfo is None or collected_at.utcoffset() is None:
            raise ValueError("collected_at must include a timezone")
    except ValueError as exc:
        raise ValueError("anomaly snapshot dates are invalid") from exc
    for count_key in ("universe_count", "collected_count", "excluded_count"):
        value = snapshot.get(count_key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"anomaly snapshot {count_key} must be a non-negative integer")
    if snapshot["universe_count"] <= 0 or snapshot["collected_count"] + snapshot["excluded_count"] != snapshot["universe_count"]:
        raise ValueError("anomaly snapshot coverage counts are inconsistent")
    if expected_universe_count is not None and snapshot["universe_count"] != expected_universe_count:
        raise ValueError(
            "anomaly snapshot universe_count is inconsistent: "
            f"expected={expected_universe_count} actual={snapshot['universe_count']}"
        )
    short_coverage_ratio = snapshot["collected_count"] / snapshot["universe_count"]
    if short_coverage_ratio < min_short_coverage_ratio:
        raise ValueError(
            "anomaly snapshot short-sale coverage below threshold: "
            f"actual={short_coverage_ratio:.4f} required={min_short_coverage_ratio:.4f}"
        )
    allowed_fields = {
        "loan_pressure": {
            "code",
            "name",
            "loan_balance",
            "loan_change_5d_pct",
            "loan_repayment_qty",
            "price_change_5d_pct",
            "status",
            "summary_line",
        },
        "short_pressure": {
            "code",
            "name",
            "short_trade_qty",
            "short_trade_ratio",
            "volume_ratio",
            "price_change_5d_pct",
            "status",
            "summary_line",
        },
    }
    required_row_fields = {
        "loan_pressure": {"code", "name", "loan_balance", "loan_change_5d_pct", "status", "summary_line"},
        "short_pressure": {"code", "name", "short_trade_qty", "short_trade_ratio", "status", "summary_line"},
    }
    numeric_fields = {
        "loan_pressure": {"loan_balance", "loan_change_5d_pct", "loan_repayment_qty", "price_change_5d_pct"},
        "short_pressure": {"short_trade_qty", "short_trade_ratio", "volume_ratio", "price_change_5d_pct"},
    }
    banned_summary_tokens = ("숏커버", "잔고율", "공매도 잔고", "뉴스", "가능성")
    empty_sections: list[str] = []
    for section in ("loan_pressure", "short_pressure"):
        rows = payload.get(section)
        if not isinstance(rows, list):
            raise ValueError(f"anomaly summary {section} must be a list")
        if not rows:
            empty_sections.append(section)
        seen_codes: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"anomaly summary {section} rows must be objects")
            code = str(row.get("code") or "")
            if len(code) != 6 or not code.isdigit() or not str(row.get("name") or "").strip():
                raise ValueError(f"anomaly summary {section} contains an invalid stock identity")
            if code in seen_codes:
                raise ValueError(f"anomaly summary {section} contains a duplicate stock code: {code}")
            seen_codes.add(code)
            unsupported = sorted(set(row).difference(allowed_fields[section]))
            if unsupported:
                raise ValueError(f"anomaly summary {section} contains unsupported fields: {', '.join(unsupported)}")
            missing_row_fields = sorted(required_row_fields[section].difference(row))
            if missing_row_fields:
                raise ValueError(f"anomaly summary {section} is missing fields: {', '.join(missing_row_fields)}")
            for field_name in numeric_fields[section]:
                value = row.get(field_name)
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                    raise ValueError(f"anomaly summary {section}.{field_name} must be numeric or null")
                if value is not None and not math.isfinite(float(value)):
                    raise ValueError(f"anomaly summary {section}.{field_name} must be finite")
            if section == "loan_pressure" and (row.get("loan_balance") is None or row["loan_balance"] < 0):
                raise ValueError("anomaly summary loan_balance must be non-negative")
            if section == "short_pressure":
                if row.get("short_trade_qty") is None or row["short_trade_qty"] < 0:
                    raise ValueError("anomaly summary short_trade_qty must be non-negative")
                if row.get("short_trade_ratio") is None or not 0 <= row["short_trade_ratio"] <= 100:
                    raise ValueError("anomaly summary short_trade_ratio must be between 0 and 100")
            if not str(row.get("status") or "").strip() or not str(row.get("summary_line") or "").strip():
                raise ValueError(f"anomaly summary {section} status and summary_line are required")
            if any(token in str(row.get("summary_line") or "") for token in banned_summary_tokens):
                raise ValueError(f"anomaly summary {section} contains an unsupported interpretation")
    if empty_sections:
        raise ValueError(f"anomaly summary sections must contain real rows: {', '.join(empty_sections)}")


def write_anomaly_summary_atomic(path: Path, payload: dict[str, Any]) -> Path:
    validate_anomaly_summary(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target
