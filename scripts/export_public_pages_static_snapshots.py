"""Export a Linux-compatible, atomic Cloudflare Pages data bundle.

The public API is used only as a loopback build-time source.  The resulting
JSON is validated one stock at a time before replacing ``public-web/public/data``.
"""

from __future__ import annotations

import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
import errno
import json
import math
import re
import shutil
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domains.recommendation.scoring_logic_domain import build_reason, compute_total_score  # noqa: E402
from domains.anomaly.scoring_policy import compute_anomaly_risk_penalty  # noqa: E402
from scripts.public_partial_release_policy import (  # noqa: E402
    DEFAULT_MINIMUM_COVERAGE_RATIO,
    assess_partial_release,
)
from scripts.verify_public_data_quality import (  # noqa: E402
    QualityError,
    _parse_timestamp,
    _validate_chart,
    _validate_detail,
    validate_public_data,
)
from scripts.export_trading_parameter_defaults import export_parameter_defaults  # noqa: E402
from shared.models import RecommendationWeights  # noqa: E402
from shared.analysis.chart_factors import SCORE_MODEL_VERSION
from scripts.public_chart_history import INDICATOR_HISTORY_BARS, with_indicator_history
from scripts.public_daily_trade_values import (
    OBSERVED_SHORT_TRADE_VALUE_RATIO_FIELD,
    enrich_public_anomaly_trade_values,
    enrich_public_longterm_trade_values,
)


_PRESERVED_PUBLIC_EVENT_FIELDS = (
    "last_event_summary",
    "event_direction",
    "event_severity",
    "event_signal_level",
    "event_updated_at",
    "top_risks",
    "top_catalysts",
    "event_payload",
)
_RUNTIME_PROFILE_SCORE_SOURCE = "sealed_trading_parameter_profile"
_KST = ZoneInfo("Asia/Seoul")
_PUBLIC_PRICE_CHANGE_MIN_PCT = -100.0
_PUBLIC_PRICE_CHANGE_MAX_PCT = 1000.0
_STOCK_EXPORT_CHECKPOINT_VERSION = "public-stock-export-checkpoint-v1"
_STOCK_EXPORT_CONTRACT_VERSION = "public-stock-detail-chart-history-box-status-v3"
_STOCK_EXPORT_CHECKPOINT_NAME = ".stock-export-checkpoint"


def _export_company_fundamentals(project_root: Path, staging: Path, previous_root: Path, accepted_codes: list[str]) -> dict[str, Any]:
    """Publish only whitelisted company metrics; missing optional data stays explicit."""
    from domains.market_data.public_company_fundamentals import project_public_company_fundamentals

    payload = None
    for path in (project_root / "cache" / "public_company_fundamentals.json", previous_root / "company-fundamentals.json"):
        if not path.is_file():
            continue
        try:
            candidate = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(candidate, dict) and isinstance(candidate.get("stocks"), dict):
                payload = candidate
                break
        except (OSError, ValueError):
            print(json.dumps({"warning": "company_fundamentals_cache_unreadable", "file": path.name}), flush=True)
    projected = project_public_company_fundamentals(payload, accepted_codes)
    path = staging / "company-fundamentals.json"
    path.write_text(json.dumps(projected, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return _artifact_descriptor(path, public_path="data/company-fundamentals.json")

def _export_company_financials(project_root: Path, staging: Path, previous_root: Path, accepted_codes: list[str]) -> dict[str, Any]:
    """Publish only whitelisted company metrics; missing optional data stays explicit."""
    from domains.market_data.public_company_financials import project_public_company_financials

    payload = None
    for path in (project_root / "cache" / "public_company_financials.json", previous_root / "company-financials.json"):
        if not path.is_file():
            continue
        try:
            candidate = json.loads(path.read_text(encoding="utf-8-sig"))
            if (isinstance(candidate, dict) and candidate.get("schema_version") == 1
                    and candidate.get("source") == "opendart_fnlttMultiAcnt" and isinstance(candidate.get("stocks"), dict)):
                payload = candidate
                break
        except (OSError, ValueError):
            print(json.dumps({"warning": "company_financials_cache_unreadable", "file": path.name}), flush=True)
    projected = project_public_company_financials(payload, accepted_codes)
    path = staging / "company-financials.json"
    path.write_text(json.dumps(projected, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return _artifact_descriptor(path, public_path="data/company-financials.json")

def _export_stock_disclosures(project_root: Path, staging: Path, previous_root: Path,
                              accepted_codes: list[str]) -> dict[str, Any]:
    """Project the optional private raw window into the existing per-stock API."""
    from scripts.export_public_stock_disclosures import (
        build_public_disclosure_payload, merge_disclosure_rows, validate_public_disclosure_payload, write_disclosure_index,
    )

    warnings: list[dict[str, str]] = []
    cache_path = project_root / "cache/public_stock_disclosures/raw-window.json"
    cached = None
    if cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8-sig"))
            if (not isinstance(cached, dict) or cached.get("schema_version") != 1
                    or cached.get("source") != "OpenDART" or not isinstance(cached.get("rows"), list)
                    or not isinstance(cached.get("names"), dict)):
                raise ValueError()
        except (OSError, ValueError):
            cached = None
            warnings.append({"artifact": "disclosures", "reason": "disclosure_cache_unreadable"})
    today = datetime.now(_KST).date()
    rows_by_code: dict[str, list[dict[str, str]]] = {}
    if cached is not None:
        for row in merge_disclosure_rows(cached["rows"], [], codes=set(accepted_codes), today=today):
            rows_by_code.setdefault(row["stock_code"], []).append(row)
    public_paths = []
    for code in accepted_codes:
        public_path = f"data/disclosures/{code}.json"
        destination = staging / "disclosures" / f"{code}.json"
        try:
            if cached is not None:
                payload = build_public_disclosure_payload(code=code, name=str(cached["names"].get(code) or ""),
                    rows=rows_by_code.get(code, []), updated_at=cached.get("updated_at"))
            else:
                previous_path = previous_root / "disclosures" / f"{code}.json"
                if not previous_path.is_file():
                    continue
                payload = json.loads(previous_path.read_text(encoding="utf-8-sig"))
                validate_public_disclosure_payload(payload, code)
                cutoff = (today - timedelta(days=90)).isoformat()
                payload["disclosures"] = [row for row in payload["disclosures"] if cutoff <= row["received_at"] <= today.isoformat()]
            validate_public_disclosure_payload(payload, code)
            # Absence retains the UI's existing 404/no-data behavior.
            if not payload["disclosures"]:
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
            public_paths.append(public_path)
        except (OSError, ValueError, TypeError):
            destination.unlink(missing_ok=True)
            warnings.append({"artifact": public_path, "reason": "invalid_optional_disclosure_artifact"})
    for warning in warnings:
        print(json.dumps({"warning": warning}), flush=True)
    descriptor = write_disclosure_index(staging, public_paths)
    return {"descriptors": {descriptor["path"]: descriptor}, "warnings": warnings}


_ANOMALY_SCAN_PROJECTION_FIELDS = (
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
    OBSERVED_SHORT_TRADE_VALUE_RATIO_FIELD,
    "short_trade_value_40d_avg_krw",
    "short_trade_value_40d_multiple",
    "short_avg_price_krw",
    "net_short_balance_ratio",
    "net_short_balance_change_5d_pct",
    "loan_balance",
    "loan_change_5d_pct",
    "short_component_status",
    "net_short_component_status",
    "loan_component_status",
)

_ANOMALY_UNCOLLECTED_PROJECTION_FIELDS = {
    "short_overheat_component_status": "not_collected",
    "short_overheat_designated": None,
    "short_overheat_restriction_start_date": None,
    "short_overheat_restriction_end_date": None,
}


def _project_anomaly_evidence_into_scan(scan: Any, anomaly: Any) -> dict[str, Any]:
    """Keep static list/detail evidence identical to the sealed anomaly rows."""

    if not isinstance(scan, dict) or not isinstance(scan.get("rows"), list):
        raise RuntimeError("scan snapshot is invalid for anomaly projection")
    if not isinstance(anomaly, dict):
        raise RuntimeError("anomaly summary is invalid for scan projection")
    snapshot = anomaly.get("snapshot")
    risk_rows = anomaly.get("risk_pressure")
    calculation_version = str(snapshot.get("calculation_version") or "") if isinstance(snapshot, dict) else ""
    if calculation_version not in {"kiwoom-rest-anomaly-v2", "kiwoom-rest-anomaly-v3"}:
        return scan
    if not isinstance(risk_rows, list):
        raise RuntimeError("full-universe anomaly risk rows are required for scan projection")
    risk_by_code = {
        str(row.get("code") or ""): row
        for row in risk_rows
        if isinstance(row, dict) and str(row.get("code") or "")
    }
    for row in scan["rows"]:
        if not isinstance(row, dict):
            raise RuntimeError("scan row is invalid for anomaly projection")
        code = str(row.get("code") or "")
        risk = risk_by_code.get(code)
        if risk is None:
            raise RuntimeError(f"anomaly risk row is missing for scan code: {code}")
        for field_name in _ANOMALY_SCAN_PROJECTION_FIELDS:
            row[field_name] = risk.get(field_name)
        row.update(_ANOMALY_UNCOLLECTED_PROJECTION_FIELDS)
        row["net_short_as_of_date"] = None
        row["anomaly_as_of_date"] = snapshot.get("as_of_date")
        row["anomaly_risk_scoring_version"] = risk.get("risk_policy_version")
    return scan


def _sanitize_public_anomaly_price_changes(payload: Any) -> Any:
    """Drop unverified corporate-action price jumps from public anomaly rows."""

    if not isinstance(payload, dict):
        return payload
    for section in ("loan_pressure", "short_pressure"):
        rows = payload.get(section)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            value = row.get("price_change_5d_pct")
            if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            if value < _PUBLIC_PRICE_CHANGE_MIN_PCT or value > _PUBLIC_PRICE_CHANGE_MAX_PCT:
                row["price_change_5d_pct"] = None
    return payload


def _stock_export_checkpoint_fingerprint(
    *,
    scan: dict[str, Any],
    longterm_summary_path: Path,
    chart_period: int,
    legacy_application_time: bool = False,
) -> str:
    if not legacy_application_time:
        # Application time is regenerated on every retry, while the sealed scan
        # and profile still identify the same stock inputs.
        scan = {**scan, "snapshot": dict(scan.get("snapshot") or {})}
        scan["snapshot"].pop("score_profile_applied_at", None)
    identity = {
        "version": _STOCK_EXPORT_CHECKPOINT_VERSION,
        "stock_export_contract": _STOCK_EXPORT_CONTRACT_VERSION,
        "chart_period": int(chart_period),
        "scan_sha256": hashlib.sha256(
            json.dumps(scan, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
        "longterm_summary_sha256": hashlib.sha256(longterm_summary_path.read_bytes()).hexdigest(),
    }
    return hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _load_matching_stock_checkpoint(
    *,
    public_root: Path,
    current_staging: Path,
    fingerprint: str,
    chart_period: int = 120,
) -> Path | None:
    matches: list[tuple[int, Path]] = []
    for candidate in public_root.glob(".data-staging-*"):
        if candidate == current_staging or candidate.is_symlink() or not candidate.is_dir():
            continue
        marker = candidate / _STOCK_EXPORT_CHECKPOINT_NAME
        try:
            payload = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        expected = {
            "version": _STOCK_EXPORT_CHECKPOINT_VERSION,
            "fingerprint": fingerprint,
        }
        if payload != expected:
            # Recover an existing pre-fix checkpoint only after verifying its
            # original identity, then compare all semantic inputs again.
            try:
                saved_scan = json.loads((candidate / "scan-snapshot.json").read_text(encoding="utf-8"))
                inputs = dict(scan=saved_scan, longterm_summary_path=candidate / "longterm-summary.json",
                              chart_period=chart_period)
                legacy = _stock_export_checkpoint_fingerprint(**inputs, legacy_application_time=True)
                if payload != {"version": _STOCK_EXPORT_CHECKPOINT_VERSION, "fingerprint": legacy}:
                    continue
                if _stock_export_checkpoint_fingerprint(**inputs) != fingerprint:
                    continue
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        stocks = candidate / "stocks"
        if stocks.is_symlink() or not stocks.is_dir():
            continue
        matches.append((sum(1 for path in stocks.glob("*.json") if path.is_file() and not path.is_symlink()), candidate))
    return max(matches, default=(0, None), key=lambda item: item[0])[1]


def _reuse_checkpoint_stock_files(
    *,
    checkpoint: Path | None,
    staging: Path,
    code: str,
) -> dict[str, Any] | None:
    if checkpoint is None:
        return None
    source_detail = checkpoint / "stocks" / f"{code}.json"
    source_chart = checkpoint / "stocks" / f"{code}-chart.json"
    if any(path.is_symlink() or not path.is_file() for path in (source_detail, source_chart)):
        return None
    try:
        detail = json.loads(source_detail.read_text(encoding="utf-8"))
        chart = json.loads(source_chart.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(detail, dict) or str(detail.get("code") or "") != code:
        return None
    if not isinstance(chart, dict) or str(chart.get("code") or "") != code:
        return None
    detail_path = staging / "stocks" / source_detail.name
    chart_path = staging / "stocks" / source_chart.name
    detail_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_detail, detail_path)
    shutil.copyfile(source_chart, chart_path)
    detail_descriptor = _artifact_descriptor(detail_path, public_path=f"data/stocks/{code}.json")
    chart_descriptor = _artifact_descriptor(chart_path, public_path=f"data/stocks/{code}-chart.json")
    return {
        "code": code,
        "detail": detail_descriptor["path"],
        "detail_bytes": detail_descriptor["bytes"],
        "detail_sha256": detail_descriptor["sha256"],
        "chart": chart_descriptor["path"],
        "chart_bytes": chart_descriptor["bytes"],
        "chart_sha256": chart_descriptor["sha256"],
        "_detail_source": "reused_existing",
    }


def _remove_matching_stock_checkpoints(*, public_root: Path, fingerprint: str, keep: Path | None = None) -> None:
    for candidate in public_root.glob(".data-staging-*"):
        if candidate == keep or candidate.is_symlink() or not candidate.is_dir():
            continue
        marker = candidate / _STOCK_EXPORT_CHECKPOINT_NAME
        try:
            payload = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if payload == {
            "version": _STOCK_EXPORT_CHECKPOINT_VERSION,
            "fingerprint": fingerprint,
        }:
            shutil.rmtree(candidate, ignore_errors=True)





























def _reuse_existing_public_detail(path: Path, scan_row: dict[str, Any]) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        existing = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    code = str(scan_row.get("code") or "").strip()
    if not isinstance(existing, dict) or str(existing.get("code") or "").strip() != code:
        return None
    detail = dict(scan_row)
    for field in _PRESERVED_PUBLIC_EVENT_FIELDS:
        if field in existing:
            detail[field] = existing[field]
    return detail


def _membership_fingerprint(codes: set[str]) -> str:
    return hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()






def _runtime_profile_weights(parameter_defaults: dict[str, Any]) -> dict[str, float]:
    try:
        outer = parameter_defaults["shortterm"]["score"]["outer"]
        weights = {
            "lead_lag": float(outer["lead_lag"]),
            "chart_type": float(outer["chart_type"]),
            "trend_structure": float(outer["trend_structure"]),
            "quality": float(outer["quality"]),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("parameter defaults runtime score weights are invalid") from exc
    if any(not math.isfinite(value) or value < 0 or value > 100 for value in weights.values()):
        raise RuntimeError("parameter defaults runtime score weights are outside 0..100")
    if abs(sum(weights.values()) - 100.0) > 0.001:
        raise RuntimeError("parameter defaults runtime score weights must sum to 100")
    return weights


def _bridge_verified_lead_lag_correlation(scan: dict[str, Any], project_root: Path) -> dict[str, Any]:
    """Recover optional selected-pair R when an older API reader drops it."""
    from scripts.public_scan_snapshot_release import public_scan_snapshot_paths, verify_public_scan_snapshot_release

    try:
        release_root, pointer_path = public_scan_snapshot_paths(project_root)
        release = verify_public_scan_snapshot_release(release_root=release_root, pointer_path=pointer_path)
        raw = Path(release["snapshot_path"]).read_bytes()
        # Bind the bytes read here to the seal, even if the file changed after verification.
        if hashlib.sha256(raw).hexdigest() != release["snapshot_sha256"]:
            return scan
        payload = json.loads(raw.decode("utf-8-sig"))
    except (OSError, RuntimeError, ValueError):
        return scan
    meta = scan.get("snapshot") if isinstance(scan.get("snapshot"), dict) else {}
    scanned_at = payload["scanned_at"]
    if meta.get("scanned_at") != scanned_at or any(
        meta.get(field) is not None and meta[field] != release[sealed_field]
        for field, sealed_field in (
            ("public_release_id", "release_id"), ("public_release_sha256", "snapshot_sha256"),
        )
    ):
        return scan
    by_code = {item["code"]: item for item in payload["items"]}

    def valid_correlation(value: Any) -> bool:
        return type(value) in (int, float) and -1.0 <= value <= 1.0 and math.isfinite(value)

    rows = []
    for row in scan["rows"]:
        source = by_code.get(row.get("code")) if isinstance(row, dict) else None
        if not source or valid_correlation(row.get("lead_lag_correlation")):
            rows.append(row)
            continue
        correlation = source.get("lead_lag_correlation")
        group = source.get("rs_group_key")
        same_pair = (
            source.get("leader_code") and source["leader_code"] != source["code"]
            and source.get("lead_lag_status") and source["lead_lag_status"] != "leader"
            and source.get("lead_lag_days") is not None
            and group and group == row.get("rs_group_key")
            and row.get("scanned_at") == scanned_at
            and all(row.get(field) == source.get(field) for field in (
                "code", "leader_code", "lead_lag_days", "lead_lag_status",
            ))
        )
        if same_pair and source.get("lead_lag_score") is not None and row.get("lead_lag_score") is not None:
            try:
                # Permit serialization rounding without accepting a different pair score.
                same_pair = math.isclose(float(source["lead_lag_score"]), float(row["lead_lag_score"]),
                                         rel_tol=0.0, abs_tol=0.01)
            except (TypeError, ValueError, OverflowError):
                same_pair = False
        rows.append({**row, "lead_lag_correlation": correlation}
                    if same_pair and valid_correlation(correlation) else row)
    return {**scan, "rows": rows}


def _apply_runtime_profile_to_scan(
    scan: dict[str, Any],
    parameter_defaults: dict[str, Any],
) -> dict[str, Any]:
    rows = scan.get("rows")
    if not isinstance(rows, list):
        raise RuntimeError("scan snapshot has no rows list")
    weights = _runtime_profile_weights(parameter_defaults)
    weights_model = RecommendationWeights(**weights)
    selection = parameter_defaults.get("selection")
    if not isinstance(selection, dict):
        raise RuntimeError("parameter defaults selection is missing")
    profile_id = str(selection.get("effective_profile_id") or "")
    if not profile_id.strip():
        raise RuntimeError("parameter defaults effective runtime profile ID is invalid")
    applied_at = datetime.now(timezone.utc).isoformat()
    applied_rows: list[dict[str, Any]] = []
    for raw_row in rows:
        if not isinstance(raw_row, dict):
            raise RuntimeError("scan snapshot contains a non-object row")
        row = dict(raw_row)
        row["anomaly_risk_penalty"] = compute_anomaly_risk_penalty(
            row.get("short_sale_risk_score"), row.get("loan_risk_score"),
            anomaly_risk_score=row.get("anomaly_risk_score"),
            weights={"max_penalty": parameter_defaults["shortterm"]["score"]["anomaly_max_penalty"]},
        )
        row["total_score"] = compute_total_score(
            lead_lag_score=row.get("lead_lag_score", row.get("rs_score")),
            chart_type_score=row.get("chart_type_score"),
            trend_structure_score=row.get("trend_structure_score"),
            quality_score=row.get("quality_score"),
            weights=weights_model,
            anomaly_risk_penalty=row.get("anomaly_risk_penalty"),
            lead_lag_status=row.get("lead_lag_status"),
        )
        row["reason"] = build_reason(
            SimpleNamespace(
                signal_state=str(row.get("signal_state") or ""),
                pattern_name=str(row.get("pattern_name") or ""),
                rs_score=float(row.get("rs_score") or 0.0),
                lead_lag_score=float(row.get("lead_lag_score", row.get("rs_score")) or 0.0),
                gap20=row.get("gap20"),
                atr=row.get("atr"),
                bullish_score=float(row.get("bullish_score") or 0.0),
                bearish_score=float(row.get("bearish_score") or 0.0),
                breakdown_score=float(row.get("breakdown_score") or 0.0),
                anomaly_risk_penalty=float(row.get("anomaly_risk_penalty") or 0.0),
            )
        )
        row["signal_reasons"] = row["reason"].split(" / ")
        for stale_field in (
            "candidate_score_weights",
            "candidate_score_source",
            "candidate_weight_policy_id",
            "candidate_weight_window",
        ):
            row.pop(stale_field, None)
        row["score_profile_weights"] = dict(weights)
        row["score_profile_source"] = _RUNTIME_PROFILE_SCORE_SOURCE
        row["score_profile_id"] = profile_id
        applied_rows.append(row)
    applied_rows.sort(key=lambda row: float(row.get("total_score") or 0.0), reverse=True)
    for rank, row in enumerate(applied_rows, start=1):
        row["rank"] = rank

    applied_scan = dict(scan)
    applied_scan["rows"] = applied_rows
    snapshot = dict(scan.get("snapshot") or {})
    for runtime_field in (
        "snapshot_is_stale",
        "snapshot_age_minutes",
        "snapshot_stale_delta_minutes",
        "snapshot_stale_guard_active",
        "candidate_score_weights",
        "candidate_score_weights_applied_at",
        "candidate_score_source",
        "candidate_weight_policy_id",
        "candidate_weight_window",
    ):
        snapshot.pop(runtime_field, None)
    snapshot.update(
        {
            "weights": dict(weights),
            "score_profile_weights": dict(weights),
            "score_profile_applied_at": applied_at,
            "score_profile_source": _RUNTIME_PROFILE_SCORE_SOURCE,
            "score_profile_id": profile_id,
            "membership_fingerprint": _membership_fingerprint(
                {str(row.get("code") or "") for row in applied_rows}
            ),
        }
    )
    applied_scan["snapshot"] = snapshot
    return applied_scan






def _json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(path)




def _artifact_descriptor(path: Path, *, public_path: str) -> dict[str, Any]:
    content = path.read_bytes()
    return {
        "path": public_path,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }




def _unwrap(payload: Any, endpoint: str) -> Any:
    if isinstance(payload, dict) and payload.get("ok") is False:
        raise RuntimeError(f"public API returned failure for {endpoint}: {payload.get('message') or payload.get('error')}")
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def _fetch_json(base: str, path: str, timeout: int) -> Any:
    url = base.rstrip("/") + path
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "kiwom-static-export/1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f"HTTP {response.status} for {path}")
            return _unwrap(json.loads(response.read().decode("utf-8")), path)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} for {path}") from exc
    except URLError as exc:
        raise RuntimeError(f"request failed for {path}: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"invalid JSON for {path}") from exc


def _merge_research_metrics(project_root: Path, summary: Any) -> dict[str, Any]:
    if not isinstance(summary, dict):
        return {"applied": False, "reason": "summary_not_object", "enriched_candidates": 0}
    research_path = project_root / "cache" / "longterm_research.json"
    if not research_path.is_file():
        return {"applied": False, "reason": "research_cache_missing", "enriched_candidates": 0}
    try:
        research = json.loads(research_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"invalid longterm research cache: {research_path}") from exc
    if str(research.get("freshness_status") or "").lower() != "fresh":
        raise RuntimeError("longterm research cache must be fresh before public export")
    if str(summary.get("snapshot_scanned_at") or "") != str(research.get("snapshot_scanned_at") or ""):
        raise RuntimeError("longterm research and public summary timestamps differ")
    source_by_code = {
        str(item.get("code")): item
        for item in research.get("candidates") or []
        if isinstance(item, dict) and str(item.get("code") or "").strip()
    }
    changed = 0
    for candidate in summary.get("candidates") or []:
        if not isinstance(candidate, dict):
            continue
        source = source_by_code.get(str(candidate.get("code") or ""))
        if not source:
            continue
        before = tuple(candidate.get(field) for field in ("return_3m_pct", "return_6m_pct", "return_12m_pct", "recommendation_group", "data_quality"))
        for field in ("return_3m_pct", "return_6m_pct", "return_12m_pct", "recommendation_group", "data_quality", "risk_flags", "score_entry_blockers"):
            if field in source and source[field] is not None:
                candidate[field] = source[field]
        after = tuple(candidate.get(field) for field in ("return_3m_pct", "return_6m_pct", "return_12m_pct", "recommendation_group", "data_quality"))
        changed += int(before != after)
    trade_values = enrich_public_longterm_trade_values(
        summary, source_by_code=source_by_code, daily_cache_dir=project_root / "cache" / "daily",
    )
    return {"applied": True, "reason": "research_cache_merge", "enriched_candidates": changed,
            "source": str(research_path), "public_daily_trade_values": trade_values}


def _fetch_longterm_summary_with_stable_research(
    *,
    project_root: Path,
    api_base: str,
    timeout: int,
    attempts: int = 3,
) -> tuple[Any, dict[str, Any]]:
    if attempts < 1:
        raise ValueError("longterm research snapshot attempts must be positive")
    for attempt in range(attempts):
        payload = _fetch_json(api_base, "/api/longterm/summary", timeout)
        try:
            return payload, _merge_research_metrics(project_root, payload)
        except RuntimeError as exc:
            if (
                str(exc) != "longterm research and public summary timestamps differ"
                or attempt + 1 >= attempts
            ):
                raise
            time.sleep(0.25 * (attempt + 1))
    raise RuntimeError("longterm research snapshot did not stabilize")


def export_bundle(
    *,
    project_root: Path,
    api_base: str,
    deployment_mode: str,
    stock_detail_limit: int,
    chart_period: int,
    min_scan_rows: int,
    expected_stock_count: int,
    timeout: int,
    max_workers: int,
    progress_every: int,
    allow_in_place_fallback: bool,
    minimum_coverage_ratio: float = DEFAULT_MINIMUM_COVERAGE_RATIO,
    require_sealed_scan_release: bool = False,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc).isoformat()
    data_root = project_root / "public-web" / "public" / "data"
    staging = data_root.parent / f".data-staging-{uuid.uuid4().hex}"
    backup = data_root.parent / f".data-backup-{uuid.uuid4().hex}"
    staging.mkdir(parents=True, exist_ok=False)
    swapped = False
    retain_staging = False
    checkpoint_fingerprint: str | None = None
    checkpoint_source: Path | None = None
    try:
        health = _fetch_json(api_base, "/health", timeout)
        if isinstance(health, dict) and health.get("ok") is False:
            raise RuntimeError("public API health returned ok=false")

        scan = _fetch_json(api_base, "/api/scan/snapshot", timeout)
        if not isinstance(scan, dict) or not isinstance(scan.get("rows"), list):
            raise RuntimeError("scan snapshot has no rows list")
        scan_meta = scan.get("snapshot") if isinstance(scan.get("snapshot"), dict) else {}
        if require_sealed_scan_release and scan_meta.get("public_release_verified") is not True:
            raise RuntimeError("verified public scan release is required")
        scan = _bridge_verified_lead_lag_correlation(scan, project_root)
        rows = scan["rows"]
        if len(rows) > expected_stock_count or len(rows) < min_scan_rows:
            raise RuntimeError(
                f"scan row count mismatch: actual={len(rows)} expected_max={expected_stock_count} min={min_scan_rows}"
            )
        expected_universe_codes = {str(row.get("code") or "") for row in rows}
        parameter_defaults_path = staging / "parameter-defaults.json"
        parameter_defaults = export_parameter_defaults(
            parameter_defaults_path,
            runtime_profile_path=(
                project_root / "cache" / "active_trading_parameter_profile.json"
            ),
            harness_report_path=(
                project_root / "cache" / "trading_parameter_harness_latest.json"
            ),
            promotion_artifact_path=(
                project_root / "cache" / "trading_parameter_promotion_latest.json"
            ),
            harness_input_path=(
                project_root / "cache" / "trading_parameter_harness_input.json"
            ),
            deployment_profile_path=(project_root / "cache" / "candidate_score_deployment_profile.json"),
        )
        scan = _apply_runtime_profile_to_scan(scan, parameter_defaults)
        rows = scan["rows"]
        _json_write(staging / "scan-snapshot.json", scan)

        endpoint_files = {
            "/api/anomaly/summary": "anomaly-summary.json",
            "/api/longterm/summary": "longterm-summary.json",
            "/api/longterm/taxonomy": "longterm-taxonomy.json",
            "/api/longterm/theme-map": "longterm-theme-map.json",
            "/api/longterm/evidence": "longterm-evidence.json",
        }
        exported: list[dict[str, Any]] = [
            {
                "path": "config/premarket_parameter_policy.json",
                "output": "data/parameter-defaults.json",
                "bytes": parameter_defaults_path.stat().st_size,
            },
        ]
        longterm_metrics: dict[str, Any] = {"applied": False, "reason": "not_longterm_summary"}
        anomaly_payload: dict[str, Any] | None = None
        anomaly_trade_values: dict[str, Any] = {}
        for endpoint, filename in endpoint_files.items():
            if endpoint == "/api/longterm/summary":
                payload, longterm_metrics = _fetch_longterm_summary_with_stable_research(
                    project_root=project_root,
                    api_base=api_base,
                    timeout=timeout,
                )
            else:
                payload = _fetch_json(api_base, endpoint, timeout)
            if endpoint == "/api/anomaly/summary":
                payload = _sanitize_public_anomaly_price_changes(payload)
                try:
                    scoring = json.loads((project_root / "cache" / "anomaly_scoring_latest.json").read_text(encoding="utf-8-sig"))
                except (OSError, ValueError):
                    scoring = None
                anomaly_trade_values = enrich_public_anomaly_trade_values(
                    payload, scoring_snapshot=scoring, daily_cache_dir=project_root / "cache" / "daily",
                )
                anomaly_payload = payload if isinstance(payload, dict) else None
            if endpoint == "/api/longterm/summary" and isinstance(payload, dict) and anomaly_payload:
                # Display the same supplemental ratio in public candidate/detail
                # views only when their saved numerator and anomaly date agree.
                risk_by_code = {str(row.get("code") or ""): row for row in anomaly_payload.get("risk_pressure", [])}
                for candidate in payload.get("candidates", []):
                    risk = risk_by_code.get(str(candidate.get("code") or ""), {})
                    if "short_trade_value_krw" in candidate:
                        candidate[OBSERVED_SHORT_TRADE_VALUE_RATIO_FIELD] = (
                            risk.get(OBSERVED_SHORT_TRADE_VALUE_RATIO_FIELD)
                            if candidate.get("anomaly_as_of_date") == anomaly_payload["snapshot"].get("as_of_date")
                            and candidate.get("short_trade_value_krw") == risk.get("short_trade_value_krw")
                            else None
                        )
            _json_write(staging / filename, payload)
            exported.append({"path": endpoint, "output": f"data/{filename}", "bytes": (staging / filename).stat().st_size})

        if anomaly_payload is None:
            raise RuntimeError("public anomaly summary was not exported")
        scan = _project_anomaly_evidence_into_scan(scan, anomaly_payload)
        rows = scan["rows"]
        _json_write(staging / "scan-snapshot.json", scan)
        if stock_detail_limit < 1:
            stock_detail_limit = len(rows)
        checkpoint_fingerprint = _stock_export_checkpoint_fingerprint(
            scan=scan,
            longterm_summary_path=staging / "longterm-summary.json",
            chart_period=chart_period,
        )
        checkpoint_source = _load_matching_stock_checkpoint(
            public_root=data_root.parent,
            current_staging=staging,
            fingerprint=checkpoint_fingerprint,
            chart_period=chart_period,
        )
        if checkpoint_source is not None:
            print(
                json.dumps(
                    {
                        "progress": True,
                        "stage": "stock_static_export_checkpoint",
                        "source": str(checkpoint_source),
                        "available_files": sum(1 for path in (checkpoint_source / "stocks").glob("*.json") if path.is_file()),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
        _json_write(
            staging / _STOCK_EXPORT_CHECKPOINT_NAME,
            {
                "version": _STOCK_EXPORT_CHECKPOINT_VERSION,
                "fingerprint": checkpoint_fingerprint,
            },
        )

        scanner_time = _parse_timestamp(
            (scan.get("snapshot") or {}).get("scanned_at"),
            "scan.snapshot.scanned_at",
        )
        scanner_date = scanner_time.astimezone(_KST).date()

        def export_stock(index: int, row: Any) -> tuple[int, dict[str, Any]]:
            code = str(row.get("code") or "").strip() if isinstance(row, dict) else ""
            if not code.isdigit() or len(code) != 6:
                raise RuntimeError(f"invalid scanner code at row {index}: {code!r}")
            detail_path = staging / "stocks" / f"{code}.json"
            chart_path = staging / "stocks" / f"{code}-chart.json"
            try:
                checkpoint_export = _reuse_checkpoint_stock_files(
                    checkpoint=checkpoint_source,
                    staging=staging,
                    code=code,
                )
                if checkpoint_export is not None:
                    return index, checkpoint_export
                detail = _reuse_existing_public_detail(data_root / "stocks" / f"{code}.json", row)
                detail_source = "reused_existing"
                if detail is None:
                    api_detail = _fetch_json(api_base, f"/api/stocks/{code}", timeout)
                    detail = {**api_detail, **row} if isinstance(api_detail, dict) else dict(row)
                    detail_source = "api_refreshed"
                history_period = min(3000, chart_period + INDICATOR_HISTORY_BARS)
                chart = with_indicator_history(
                    _fetch_json(api_base, f"/api/stocks/{code}/chart?period={history_period}", timeout), chart_period)
                _json_write(detail_path, detail)
                _json_write(chart_path, chart)
                detail_descriptor = _artifact_descriptor(
                    detail_path,
                    public_path=f"data/stocks/{code}.json",
                )
                chart_descriptor = _artifact_descriptor(
                    chart_path,
                    public_path=f"data/stocks/{code}-chart.json",
                )
                return index, {
                    "code": code,
                    "detail": detail_descriptor["path"],
                    "detail_bytes": detail_descriptor["bytes"],
                    "detail_sha256": detail_descriptor["sha256"],
                    "chart": chart_descriptor["path"],
                    "chart_bytes": chart_descriptor["bytes"],
                    "chart_sha256": chart_descriptor["sha256"],
                    "_detail_source": detail_source,
                }
            except Exception:
                detail_path.unlink(missing_ok=True)
                chart_path.unlink(missing_ok=True)
                raise

        stock_exports: list[dict[str, Any] | None] = [None] * len(rows)
        worker_count = max(1, min(int(max_workers), len(rows)))
        progress_interval = max(1, int(progress_every))
        completed_count = 0
        failed_count = 0
        rejected_stocks: list[dict[str, str]] = []
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="static-export") as executor:
            futures = {
                executor.submit(export_stock, index, row): (
                    index,
                    str(row.get("code") or "").strip() if isinstance(row, dict) else "",
                )
                for index, row in enumerate(rows, start=1)
            }
            for future in as_completed(futures):
                index, failed_code = futures[future]
                try:
                    index, export = future.result()
                except Exception as exc:
                    failed_count += 1
                    rejected_stocks.append(
                        {
                            "code": failed_code,
                            "reason": f"{type(exc).__name__}: {str(exc)[:400]}",
                        }
                    )
                    export = None
                if export is not None:
                    stock_exports[index - 1] = export
                    completed_count += 1
                if completed_count % progress_interval == 0 or completed_count == len(rows):
                    print(
                        json.dumps(
                            {
                                "progress": True,
                                "stage": "stock_static_export",
                                "processed": completed_count,
                                "total": len(rows),
                                "completed": completed_count,
                                "failed": failed_count,
                                "last_code": export["code"] if export is not None else failed_code,
                            },
                            ensure_ascii=False,
                        ),
                        flush=True,
                    )
        stock_exports = [export for export in stock_exports if export is not None]
        partial_release = assess_partial_release(
            [str(row.get("code") or "").strip() for row in rows],
            [str(export["code"]) for export in stock_exports],
            rejected=rejected_stocks,
            minimum_coverage_ratio=minimum_coverage_ratio,
        )
        release_report = partial_release.to_manifest(include_codes=False)
        reused_detail_count = sum(1 for export in stock_exports if export.pop("_detail_source", None) == "reused_existing")
        api_detail_count = len(stock_exports) - reused_detail_count

        from scripts.precompute_public_chart_analysis import precompute_chart_analysis
        chart_analysis = precompute_chart_analysis(
            staging, previous_root=data_root,
            accepted_codes=[str(export["code"]) for export in stock_exports],
            daily_cache_root=project_root / "cache" / "daily",
        )
        generated_at = datetime.now(timezone.utc).isoformat()
        from domains.market_data.public_chart_history import export_histories
        chart_history = export_histories(staging, project_root / "cache" / "public-chart-history",
                                         [str(export["code"]) for export in stock_exports])
        from scripts.precompute_public_period_patterns import attach_period_patterns
        period_patterns = attach_period_patterns(staging, chart_history)
        chart_analysis["descriptor"] = period_patterns["descriptor"]
        chart_analysis["period_patterns"] = period_patterns["receipt"]
        scan_meta = scan.get("snapshot") if isinstance(scan.get("snapshot"), dict) else {}
        longterm = json.loads((staging / "longterm-summary.json").read_text(encoding="utf-8"))
        data_as_of = {
            "scanner": scan_meta.get("scanned_at"),
            "longterm": longterm.get("snapshot_scanned_at"),
            "anomaly": json.loads((staging / "anomaly-summary.json").read_text(encoding="utf-8"))["snapshot"].get("collected_at"),
        }
        artifact_hashes = {
            public_path: _artifact_descriptor(staging / filename, public_path=public_path)
            for filename, public_path in (
                ("scan-snapshot.json", "data/scan-snapshot.json"),
                ("anomaly-summary.json", "data/anomaly-summary.json"),
                ("parameter-defaults.json", "data/parameter-defaults.json"),
                ("longterm-summary.json", "data/longterm-summary.json"),
                ("longterm-taxonomy.json", "data/longterm-taxonomy.json"),
                ("longterm-theme-map.json", "data/longterm-theme-map.json"),
                ("longterm-evidence.json", "data/longterm-evidence.json"),
            )
        }
        artifact_hashes["data/chart-analysis.json"] = chart_analysis["descriptor"]
        artifact_hashes["data/company-fundamentals.json"] = _export_company_fundamentals(
            project_root, staging, data_root, [str(export["code"]) for export in stock_exports],
        )
        artifact_hashes["data/company-financials.json"] = _export_company_financials(
            project_root, staging, data_root, [str(export["code"]) for export in stock_exports],
        )
        disclosures = _export_stock_disclosures(
            project_root, staging, data_root, [str(export["code"]) for export in stock_exports],
        )
        artifact_hashes.update(disclosures["descriptors"])
        if chart_analysis.get("search_history"):
            artifact_hashes[chart_analysis["search_history"]["path"]] = chart_analysis["search_history"]
        manifest = {
            "schema_version": 2,
            "score_model_version": SCORE_MODEL_VERSION,
            "public_simulation_removed": True,
            "common_universe_id": "public_scan_common_equity_v1",
            "common_universe_count": len(rows),
            "artifact_hashes": artifact_hashes,
            "generated_at": generated_at,
            "data_as_of": data_as_of,
            "total_stock_count": len(stock_exports),
            "successful_detail_count": len(stock_exports),
            "chart_count": len(stock_exports),
            "warning_count": partial_release.rejected_count + len(disclosures["warnings"]),
            "api_base": "local-public-api",
            "mode": "public-api-export",
            "deployment_mode": deployment_mode,
            "scan_rows": len(rows),
            "scan_excluded_missing_data_count": int(scan.get("excluded_missing_data_count") or 0),
            "scan_excluded_missing_data_codes": scan.get("excluded_missing_data_codes") or [],
            "min_scan_rows": min_scan_rows,
            "stock_detail_limit": len(rows),
            "stock_detail_source": {
                "mode": "reuse_existing_public_events_then_api_fallback",
                "reused_existing": reused_detail_count,
                "api_refreshed": api_detail_count,
            },
            "chart_period": chart_period,
            "chart_analysis": chart_analysis,
            "chart_history": chart_history,
            "scan_snapshot_scanned_at": data_as_of["scanner"],
            "longterm_snapshot_scanned_at": data_as_of["longterm"],
            "scan_snapshot_is_stale": False,
            "exports": exported,
            "longterm_summary_metrics": longterm_metrics,
            "public_daily_trade_values": {
                "source": "existing_local_daily_cache",
                "rest_source_api_id": "ka10081",
                "rest_trade_value_unit_krw": 1_000_000,
                "legacy_trading_value_unit_krw": 1,
                "risk_scores": "stored_snapshot_unchanged",
                "display_only_field": OBSERVED_SHORT_TRADE_VALUE_RATIO_FIELD,
                "anomaly": anomaly_trade_values,
            },
            "stock_exports": stock_exports,
            "warnings": [*partial_release.rejected, *disclosures["warnings"]],
            "partial_release": release_report,
            "preserved_files": [],
            "deployment_contract": {
                "version": 2,
                "common_universe_id": "public_scan_common_equity_v1",
                "common_universe_count": len(rows),
                "expected_stock_count": len(rows),
                "expected_stock_count_mode": "coverage",
                "max_stock_count": expected_stock_count,
                "min_scan_rows": min_scan_rows,
                "stock_detail_limit": len(rows),
                "allow_partial_stock_details": True,
                "minimum_stock_coverage_ratio": minimum_coverage_ratio,
                "accepted_stock_count": len(stock_exports),
                "rejected_stock_count": partial_release.rejected_count,
                "scanner_max_age_hours": 72,
                "longterm_max_age_days": 7,
                "anomaly_max_age_hours": 96,
                "anomaly_max_as_of_age_days": 10,
                "total_stock_count": len(stock_exports),
                "successful_detail_count": len(stock_exports),
                "chart_count": len(stock_exports),
                "generated_at": generated_at,
                "data_as_of": data_as_of,
                "warning_count": partial_release.rejected_count + len(disclosures["warnings"]),
                "parameter_profile": {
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
                    "deployment_reference_date": parameter_defaults["selection"].get(
                        "deployment_reference_date"
                    ),
                    "selection_status": parameter_defaults["selection"]["status"],
                    "public_artifact": "data/parameter-defaults.json",
                    "public_artifact_sha256": artifact_hashes[
                        "data/parameter-defaults.json"
                    ]["sha256"],
                    "account_values_included": False,
                    "live_order_controls_included": False,
                },
            },
        }
        _json_write(staging / "manifest.json", manifest)
        expected_longterm_count = len(rows)
        quality = validate_public_data(
            staging,
            expected_count=expected_stock_count,
            min_scan_rows=min_scan_rows,
            strict_freshness=True,
            expected_longterm_count=expected_longterm_count,
            min_longterm_return_coverage=max(1, expected_longterm_count - 10),
            minimum_stock_coverage_ratio=minimum_coverage_ratio,
        )
        (staging / _STOCK_EXPORT_CHECKPOINT_NAME).unlink(missing_ok=True)

        swap_mode = "atomic_directory_rename"
        try:
            if data_root.exists():
                data_root.rename(backup)
            staging.rename(data_root)
            swapped = True
        except OSError as exc:
            if not allow_in_place_fallback or not data_root.exists() or exc.errno not in {
                errno.EACCES,
                errno.EBUSY,
                errno.EXDEV,
                errno.EPERM,
            }:
                raise
            # Open Windows handles and Linux bind-mount roots may prohibit a
            # directory rename while allowing atomic per-file replacement.
            # Keep this fallback explicit and remove obsolete empty directories
            # as well as files so retired public routes cannot leave artifacts.
            source_files = {path.relative_to(staging) for path in staging.rglob("*") if path.is_file()}
            for source in sorted(source_files):
                destination = data_root / source
                destination.parent.mkdir(parents=True, exist_ok=True)
                # Docker Desktop bind mounts can reject copy/metadata syscalls
                # with EINVAL even when a direct file write works. The
                # generated JSON only needs its contents promoted.
                temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
                try:
                    temporary.write_bytes((staging / source).read_bytes())
                    temporary.replace(destination)
                except OSError as exc:
                    raise OSError(
                        exc.errno,
                        f"in-place promotion copy failed: source={source} destination={destination}: {exc}",
                    ) from exc
                finally:
                    temporary.unlink(missing_ok=True)
            for destination in sorted(
                (path for path in data_root.rglob("*") if path.is_file()),
                key=lambda path: len(path.parts),
                reverse=True,
            ):
                if destination.relative_to(data_root) not in source_files:
                    try:
                        destination.unlink()
                    except OSError as exc:
                        raise OSError(
                            exc.errno,
                            f"in-place promotion delete failed: destination={destination}: {exc}",
                        ) from exc
            for directory in sorted(
                (path for path in data_root.rglob("*") if path.is_dir() and not path.is_symlink()),
                key=lambda path: len(path.parts),
                reverse=True,
            ):
                if not directory.resolve().is_relative_to(data_root.resolve()):
                    raise RuntimeError("in-place promotion directory escaped the public data root")
                try:
                    directory.rmdir()  # Empty-only: never recursively delete retained data.
                except OSError as exc:
                    if exc.errno not in {errno.ENOTEMPTY, errno.EEXIST}:
                        raise
            swap_mode = "in_place_windows_fallback"
            swapped = True
        refresh_status = {
            "ok": True,
            "status": "ok",
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "api_base": api_base,
            "deployment_mode": deployment_mode,
            "project_root": str(project_root),
            "script_path": str(Path(__file__).resolve()),
            "source": "python-fast-atomic-export",
            "scan_rows": len(rows),
            "min_scan_rows": min_scan_rows,
            "common_universe_id": "public_scan_common_equity_v1",
            "common_universe_count": len(rows),
            "accepted_stock_count": len(stock_exports),
            "rejected_stock_count": partial_release.rejected_count,
            "stock_coverage_ratio": partial_release.coverage_ratio,
            "swap_mode": swap_mode,
        }
        _json_write(project_root / "tmp" / "public_web_refresh.last.json", refresh_status)
        if backup.exists():
            try:
                shutil.rmtree(backup)
            except OSError:
                # Keep the backup for manual recovery if cleanup is blocked.
                pass
        if checkpoint_fingerprint is not None:
            _remove_matching_stock_checkpoints(
                public_root=data_root.parent,
                fingerprint=checkpoint_fingerprint,
            )
        return {"ok": True, "quality": quality, "manifest": manifest, "swap_mode": swap_mode}
    except Exception:
        marker = staging / _STOCK_EXPORT_CHECKPOINT_NAME
        stocks = staging / "stocks"
        retain_staging = marker.is_file() and stocks.is_dir() and any(stocks.glob("*.json"))
        if retain_staging and checkpoint_fingerprint is not None:
            _remove_matching_stock_checkpoints(
                public_root=data_root.parent,
                fingerprint=checkpoint_fingerprint,
                keep=staging,
            )
        if swapped and backup.exists() and data_root.exists():
            failed_new = data_root.parent / f".data-failed-{uuid.uuid4().hex}"
            data_root.rename(failed_new)
            backup.rename(data_root)
            shutil.rmtree(failed_new, ignore_errors=True)
        elif not data_root.exists() and backup.exists():
            backup.rename(data_root)
        raise
    finally:
        if staging.exists() and not retain_staging:
            shutil.rmtree(staging, ignore_errors=True)
        if backup.exists() and data_root.exists():
            shutil.rmtree(backup, ignore_errors=True)


def _is_transient_snapshot_consistency_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return any(
        marker in message
        for marker in (
            "stock detail mismatch",
            "stock detail score mismatch",
            "stock detail timestamp diverges",
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--api-base", default="http://127.0.0.1:8100")
    parser.add_argument("--deployment-mode", choices=("preview", "production"), default="production")
    parser.add_argument("--stock-detail-limit", type=int, default=0)
    parser.add_argument("--chart-period", type=int, default=120)
    parser.add_argument(
        "--min-scan-rows",
        type=int,
        default=0,
        help="Minimum rows; zero derives the exact current expected stock count.",
    )
    parser.add_argument("--expected-stock-count", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--max-workers", type=int, default=8)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument(
        "--minimum-coverage-ratio",
        type=float,
        default=DEFAULT_MINIMUM_COVERAGE_RATIO,
        help="Publish healthy stock detail/chart pairs when accepted coverage stays at or above this ratio.",
    )
    parser.add_argument(
        "--snapshot-retries",
        type=int,
        default=1,
        help="Retry the static-only export when the live scan snapshot changes during the export.",
    )
    parser.add_argument(
        "--allow-in-place-fallback",
        action="store_true",
        help="Allow a Windows-only file-by-file promotion when directory rename is locked.",
    )
    parser.add_argument(
        "--require-sealed-scan-release",
        action="store_true",
        help="Fail closed unless the public API serves the verified immutable full-scan release.",
    )
    args = parser.parse_args()
    if int(args.expected_stock_count) <= 0:
        parser.error("--expected-stock-count must be the positive count resolved from the active scanner snapshot")
    if int(args.stock_detail_limit) <= 0:
        args.stock_detail_limit = int(args.expected_stock_count)
    if int(args.min_scan_rows) <= 0:
        args.min_scan_rows = max(
            1,
            math.ceil(int(args.expected_stock_count) * float(args.minimum_coverage_ratio)),
        )
    if not 0 <= float(args.minimum_coverage_ratio) <= 1:
        parser.error("--minimum-coverage-ratio must be within [0, 1]")
    snapshot_retries = max(0, int(args.snapshot_retries))
    retry_count = 0
    while True:
        try:
            result = export_bundle(
                project_root=args.project_root.resolve(),
                api_base=args.api_base,
                deployment_mode=args.deployment_mode,
                stock_detail_limit=args.stock_detail_limit,
                chart_period=args.chart_period,
                min_scan_rows=args.min_scan_rows,
                expected_stock_count=args.expected_stock_count,
                timeout=args.timeout,
                max_workers=args.max_workers,
                progress_every=args.progress_every,
                allow_in_place_fallback=args.allow_in_place_fallback,
                minimum_coverage_ratio=args.minimum_coverage_ratio,
                require_sealed_scan_release=args.require_sealed_scan_release,
            )
            break
        except (QualityError, RuntimeError, OSError) as exc:
            if retry_count < snapshot_retries and _is_transient_snapshot_consistency_error(exc):
                retry_count += 1
                print(
                    json.dumps(
                        {
                            "progress": True,
                            "stage": "public_static_export",
                            "reason": "scan_snapshot_changed_during_export",
                            "retry": retry_count,
                            "max_retries": snapshot_retries,
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                continue
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
