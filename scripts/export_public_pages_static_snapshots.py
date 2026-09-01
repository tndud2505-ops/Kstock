"""Export a Linux-compatible, atomic Cloudflare Pages data bundle.

The public API is used only as a loopback build-time source.  The resulting
JSON is validated one stock at a time before replacing ``public-web/public/data``.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
from concurrent.futures import ThreadPoolExecutor, as_completed
import errno
import gzip
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domains.recommendation.scoring_logic_domain import build_reason, compute_total_score  # noqa: E402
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
from scripts.export_public_stock_disclosures import export_public_stock_disclosures  # noqa: E402
from shared.models import RecommendationWeights  # noqa: E402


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
_PUBLIC_RESEARCH_SCORE_SOURCE = "public_3m_research_replay"
_RUNTIME_PROFILE_SCORE_SOURCE = "sealed_trading_parameter_profile"
_SUPPORTED_ANOMALY_HISTORY_MODES = {
    "unavailable_not_scored",
    "derived_unverified_scored",
}
_KST = ZoneInfo("Asia/Seoul")
_SIMULATION_REPLAY_INTERNAL_SOURCE = "internal:public_shortterm_simulation_replay_base"
_SIMULATION_REPLAY_CACHE_NAME = "public_shortterm_simulation_replay_export.json"
_SUPPORTED_SIMULATION_REPLAY_SCHEMA_VERSIONS = {5, 6}
_PUBLIC_ARTIFACT_MAX_BYTES = 24 * 1024 * 1024
_WEIGHT_GRID_VERSION = "candidate-main-v1"
_WEIGHT_SUMMARY_ENDPOINT = "/api/simulation/shortterm/summary"
_WEIGHT_GRID_CACHE_NAME = "public_shortterm_weight_grid_3m.json"
_WEIGHT_GRID_PROGRESS_NAME = "public_shortterm_weight_grid_3m.progress.json"
_WEIGHT_GRID_INTERNAL_SOURCE = "cache:public_shortterm_weight_grid_3m"
_PUBLIC_PRICE_CHANGE_MIN_PCT = -100.0
_PUBLIC_PRICE_CHANGE_MAX_PCT = 1000.0
_STOCK_EXPORT_CHECKPOINT_VERSION = "public-stock-export-checkpoint-v1"
_STOCK_EXPORT_CONTRACT_VERSION = "public-stock-detail-chart-v1"
_STOCK_EXPORT_CHECKPOINT_NAME = ".stock-export-checkpoint"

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
) -> str:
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
        if payload != {
            "version": _STOCK_EXPORT_CHECKPOINT_VERSION,
            "fingerprint": fingerprint,
        }:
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


def _compile_partitioned_summary_runtime(
    *,
    project_root: Path,
    output: Path,
    timeout: int,
) -> tuple[Path, Path]:
    public_web = project_root / "public-web"
    compiler = public_web / "node_modules" / "typescript" / "bin" / "tsc"
    if not compiler.is_file():
        raise RuntimeError("partitioned simulation runtime compiler is unavailable")
    compiled = subprocess.run(
        [
            "node",
            str(compiler),
            "-p",
            str(public_web / "tsconfig.json"),
            "--noEmit",
            "false",
            "--outDir",
            str(output),
        ],
        cwd=public_web,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=max(120, min(timeout, 600)),
    )
    if compiled.returncode != 0:
        raise RuntimeError(
            "partitioned simulation TypeScript compile failed: "
            + (compiled.stderr or compiled.stdout)[-2_000:]
        )
    loader = next(output.rglob("staticFeatureTapeSet.js"), None)
    engine = next(output.rglob("shorttermSimulationStreamingEngine.js"), None)
    if loader is None or engine is None:
        raise RuntimeError("partitioned simulation compiled modules are missing")
    return loader, engine


def _summarize_partitioned_feature_tape(
    *,
    project_root: Path,
    staged_data_root: Path,
    descriptor_path: Path,
    query: dict[str, Any],
    timeout: int,
    compiled_modules: tuple[Path, Path] | None = None,
) -> dict[str, Any]:
    runner = project_root / "scripts" / "summarize_public_partitioned_feature_tape.mjs"
    if not runner.is_file():
        raise RuntimeError("partitioned simulation summary runner is unavailable")
    if compiled_modules is None:
        temp_root = project_root / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="partitioned-summary-", dir=temp_root) as raw:
            modules = _compile_partitioned_summary_runtime(
                project_root=project_root,
                output=Path(raw),
                timeout=timeout,
            )
            return _summarize_partitioned_feature_tape(
                project_root=project_root,
                staged_data_root=staged_data_root,
                descriptor_path=descriptor_path,
                query=query,
                timeout=timeout,
                compiled_modules=modules,
            )
    loader, engine = compiled_modules
    completed = subprocess.run(
        [
            "node",
            str(runner),
            loader.as_uri(),
            engine.as_uri(),
            str(staged_data_root),
            str(descriptor_path),
        ],
        cwd=project_root,
        input=json.dumps(query, ensure_ascii=False),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=max(120, min(timeout, 1800)),
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "partitioned simulation summary failed: "
            + (completed.stderr or completed.stdout)[-2_000:]
        )
    try:
        summary = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("partitioned simulation summary is invalid JSON") from exc
    if not isinstance(summary, dict) or not isinstance(summary.get("models"), dict):
        raise RuntimeError("partitioned simulation summary contract is invalid")
    return summary


def _simulation_replay_cache_path(project_root: Path) -> Path:
    return project_root / "cache" / _SIMULATION_REPLAY_CACHE_NAME


def _load_internal_simulation_replay_base(project_root: Path) -> dict[str, Any]:
    """Load the scheduled allowlisted replay artifact without recomputing it."""
    path = _simulation_replay_cache_path(project_root)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"public simulation replay cache is missing: {path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"public simulation replay cache is invalid: {path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"public simulation replay cache is invalid: {path}")
    return payload


def prepare_simulation_replay_cache(*, project_root: Path) -> dict[str, Any]:
    """Compute the replay during the scheduled research stage, then seal it."""
    public_api_path = project_root / "platform" / "api" / "public_api.py"
    if not public_api_path.is_file():
        raise RuntimeError(f"public API module is missing: {public_api_path}")
    module_name = f"kiwom_public_replay_prepare_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, public_api_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"public API module could not be loaded: {public_api_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        loader = getattr(module, "_public_shortterm_simulation_replay_base_payload", None)
        if not callable(loader):
            raise RuntimeError("public simulation replay projector is missing")
        payload = loader()
    finally:
        sys.modules.pop(module_name, None)
    if not isinstance(payload, dict):
        raise RuntimeError("public simulation replay projector returned an invalid payload")
    path = _simulation_replay_cache_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return {"ok": True, "source": _SIMULATION_REPLAY_INTERNAL_SOURCE, "output": str(path)}


def _weight_grid_cache_path(project_root: Path) -> Path:
    return project_root / "cache" / _WEIGHT_GRID_CACHE_NAME


def _weight_grid_progress_path(project_root: Path) -> Path:
    return project_root / "tmp" / _WEIGHT_GRID_PROGRESS_NAME


def _load_cached_weight_grid(project_root: Path) -> dict[str, Any]:
    path = _weight_grid_cache_path(project_root)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"candidate weight grid cache is missing: {path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"candidate weight grid cache is invalid: {path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"candidate weight grid cache is invalid: {path}")
    return payload


def _load_weight_grid_progress(project_root: Path) -> dict[str, Any] | None:
    path = _weight_grid_progress_path(project_root)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _weight_grid_key(weights: dict[str, Any]) -> tuple[float, float, float]:
    return tuple(round(float(weights[field]), 4) for field in ("rs", "pattern", "quality"))


def _weight_grid_timing(
    results: list[dict[str, Any]],
    *,
    expected_count: int,
    attempt_count: int,
    status: str,
) -> dict[str, Any]:
    durations = [float(item["duration_seconds"]) for item in results]
    duration_sum = sum(durations)
    average = duration_sum / len(durations) if durations else 0.0
    return {
        "clock": "monotonic",
        "status": status,
        "combination_count": expected_count,
        "completed_count": len(results),
        "attempt_count": attempt_count,
        "total_duration_seconds": round(duration_sum, 6),
        "sum_combination_duration_seconds": round(duration_sum, 6),
        "average_combination_duration_seconds": round(average, 6),
        "min_combination_duration_seconds": round(min(durations), 6) if durations else 0.0,
        "max_combination_duration_seconds": round(max(durations), 6) if durations else 0.0,
        "projected_total_duration_seconds": round(average * expected_count, 6),
        "combinations": [
            {
                "combination_index": int(item["combination_index"]),
                "weights": dict(item["weights"]),
                "duration_seconds": float(item["duration_seconds"]),
            }
            for item in results
        ],
    }


def _weight_grid_row_from_summary(
    summary: dict[str, Any],
    *,
    weights: dict[str, float],
    combination_index: int,
    duration_seconds: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    plan_guard = dict((summary.get("models") or {}).get("recommendation_plan_guard") or {})
    filters = dict(summary.get("filters") or {})
    meta = dict(summary.get("meta") or {})
    methodology = dict(summary.get("methodology") or {})
    if not plan_guard or not meta or filters.get("window") != "3m":
        raise RuntimeError(f"candidate weight combination {combination_index} returned an invalid summary")
    meta["fees_slippage_included"] = bool(methodology.get("fees_slippage_included"))
    meta["price_basis"] = str(methodology.get("price_basis") or "")
    row = {
        "weights": dict(weights),
        "metrics": {
            key: plan_guard.get(key)
            for key in (
                "cumulative_return_pct",
                "max_drawdown_pct",
                "win_rate_pct",
                "average_trade_return_pct",
                "trade_count",
            )
        },
        "filters": {
            key: filters.get(key)
            for key in (
                "window",
                "start_date",
                "end_date",
                "top_n",
                "anomaly_risk_weights",
            )
        },
        "combination_index": combination_index,
        "duration_seconds": round(duration_seconds, 6),
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    return row, meta


def _resumable_weight_grid_rows(
    progress: dict[str, Any] | None,
    *,
    expected_grid: list[dict[str, float]],
    membership_fingerprint: str,
    scan_scanned_at: str,
    session_date: str,
) -> tuple[list[dict[str, Any]], dict[str, Any], int]:
    if not isinstance(progress, dict):
        return [], {}, 1
    if (
        progress.get("schema_version") != 1
        or progress.get("grid_version") != _WEIGHT_GRID_VERSION
        or progress.get("window") != "3m"
        or progress.get("membership_fingerprint") != membership_fingerprint
        or progress.get("scan_scanned_at") != scan_scanned_at
        or progress.get("session_date") != session_date
    ):
        return [], {}, 1
    expected_keys = {_weight_grid_key(weights) for weights in expected_grid}
    completed: dict[tuple[float, float, float], dict[str, Any]] = {}
    for item in progress.get("results") or []:
        try:
            key = _weight_grid_key(item["weights"])
            duration = float(item["duration_seconds"])
            combination_index = int(item["combination_index"])
        except (KeyError, TypeError, ValueError):
            return [], {}, 1
        if (
            key not in expected_keys
            or key in completed
            or not math.isfinite(duration)
            or duration < 0.0
            or combination_index < 1
            or combination_index > len(expected_grid)
        ):
            return [], {}, 1
        completed[key] = dict(item)
    ordered = [completed[_weight_grid_key(weights)] for weights in expected_grid if _weight_grid_key(weights) in completed]
    meta = progress.get("meta")
    if ordered and not isinstance(meta, dict):
        return [], {}, 1
    return ordered, dict(meta or {}), int(progress.get("attempt_count") or 0) + 1


def refresh_weight_grid_cache(*, project_root: Path, api_base: str, timeout: int) -> dict[str, Any]:
    scan = _fetch_json(api_base, "/api/scan/snapshot", max(timeout, 60))
    rows = scan.get("rows") if isinstance(scan, dict) else None
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("candidate weight grid validation scan is missing")
    expected_universe_codes = {
        str(row.get("code") or "")
        for row in rows
        if isinstance(row, dict) and str(row.get("code") or "")
    }
    if len(expected_universe_codes) != len(rows):
        raise RuntimeError("candidate weight grid validation scan codes are invalid")

    expected_grid = _expected_candidate_weight_grid()
    partitioned_descriptor_path = (
        project_root / "cache" / "public_feature_tape_set_descriptor.json"
    )
    use_partitioned_summary = (
        len(expected_universe_codes) > 1_000
        and partitioned_descriptor_path.is_file()
    )
    membership_fingerprint = _membership_fingerprint(expected_universe_codes)
    scan_meta = (
        scan.get("snapshot")
        if isinstance(scan.get("snapshot"), dict)
        else scan.get("meta")
        if isinstance(scan.get("meta"), dict)
        else {}
    )
    scan_scanned_at = str(scan.get("scanned_at") or scan_meta.get("scanned_at") or "")
    session_date = datetime.now(_KST).date().isoformat()
    progress_path = _weight_grid_progress_path(project_root)
    progress = _load_weight_grid_progress(project_root)
    results, shared_meta, attempt_count = _resumable_weight_grid_rows(
        progress,
        expected_grid=expected_grid,
        membership_fingerprint=membership_fingerprint,
        scan_scanned_at=scan_scanned_at,
        session_date=session_date,
    )
    completed_by_key = {_weight_grid_key(item["weights"]): item for item in results}
    attempt_started = time.perf_counter()
    attempt_budget_seconds = max(300.0, float(timeout) - 120.0)

    def persist_progress(status: str, *, error: str | None = None) -> dict[str, Any]:
        ordered_results = [
            completed_by_key[_weight_grid_key(weights)]
            for weights in expected_grid
            if _weight_grid_key(weights) in completed_by_key
        ]
        timing = _weight_grid_timing(
            ordered_results,
            expected_count=len(expected_grid),
            attempt_count=attempt_count,
            status=status,
        )
        payload = {
            "schema_version": 1,
            "grid_version": _WEIGHT_GRID_VERSION,
            "window": "3m",
            "status": status,
            "session_date": session_date,
            "membership_fingerprint": membership_fingerprint,
            "scan_scanned_at": scan_scanned_at,
            "attempt_count": attempt_count,
            "attempt_duration_seconds": round(time.perf_counter() - attempt_started, 6),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "results": ordered_results,
            "meta": shared_meta,
            "timing": timing,
        }
        if error:
            payload["error"] = error
        _json_write(progress_path, payload)
        return payload

    compiled_context: tempfile.TemporaryDirectory[str] | None = None
    compiled_modules: tuple[Path, Path] | None = None
    try:
        if use_partitioned_summary:
            temp_root = project_root / "tmp"
            temp_root.mkdir(parents=True, exist_ok=True)
            compiled_context = tempfile.TemporaryDirectory(
                prefix="partitioned-weight-grid-", dir=temp_root
            )
            compiled_modules = _compile_partitioned_summary_runtime(
                project_root=project_root,
                output=Path(compiled_context.name),
                timeout=timeout,
            )
        for combination_index, weights in enumerate(expected_grid, start=1):
            key = _weight_grid_key(weights)
            if key in completed_by_key:
                continue
            completed_durations = [float(item["duration_seconds"]) for item in completed_by_key.values()]
            average_duration = (
                sum(completed_durations) / len(completed_durations)
                if completed_durations
                else 0.0
            )
            remaining_budget = attempt_budget_seconds - (time.perf_counter() - attempt_started)
            if completed_durations and remaining_budget < max(60.0, average_duration * 1.25):
                persist_progress("partial_budget_reached")
                raise RuntimeError(
                    "candidate weight research attempt budget reached; progress was saved for automatic resume"
                )
            endpoint = _WEIGHT_SUMMARY_ENDPOINT + "?" + urlencode(
                {
                    "window": "3m",
                    "industry": "all",
                    "top_n": 5,
                    "score_preset": "custom",
                    "rs_weight": weights["rs"],
                    "chart_weight": weights["pattern"],
                    "quality_weight": weights["quality"],
                }
            )
            combination_started = time.perf_counter()
            if use_partitioned_summary:
                summary = _summarize_partitioned_feature_tape(
                    project_root=project_root,
                    staged_data_root=project_root / "public-web" / "public" / "data",
                    descriptor_path=partitioned_descriptor_path,
                    query={
                        "window": "3m",
                        "industry": "all",
                        "top_n": 5,
                        "min_total_score": 55,
                        "score_preset": "custom",
                        "score_weights": {
                            "rs": weights["rs"],
                            "chart": weights["pattern"],
                            "quality": weights["quality"],
                        },
                    },
                    timeout=max(600, min(timeout, 1800)),
                    compiled_modules=compiled_modules,
                )
            else:
                summary = _fetch_json(api_base, endpoint, max(600, min(timeout, 1800)))
            if not isinstance(summary, dict):
                raise RuntimeError(f"candidate weight combination {combination_index} returned an invalid payload")
            row, combination_meta = _weight_grid_row_from_summary(
                summary,
                weights=weights,
                combination_index=combination_index,
                duration_seconds=time.perf_counter() - combination_started,
            )
            if shared_meta:
                for field in ("base_id", "membership_fingerprint", "universe_count", "snapshot_scanned_at"):
                    if combination_meta.get(field) != shared_meta.get(field):
                        raise RuntimeError(
                            f"candidate weight research identity changed during combination {combination_index}: {field}"
                        )
            else:
                shared_meta = combination_meta
            completed_by_key[key] = row
            persist_progress("running")
    except Exception as exc:
        persist_progress("failed", error=f"{type(exc).__name__}: {str(exc)[:1200]}")
        raise
    finally:
        if compiled_context is not None:
            compiled_context.cleanup()

    ordered_results = [completed_by_key[_weight_grid_key(weights)] for weights in expected_grid]
    timing = _weight_grid_timing(
        ordered_results,
        expected_count=len(expected_grid),
        attempt_count=attempt_count,
        status="complete",
    )
    payload = {
        "grid_version": _WEIGHT_GRID_VERSION,
        "window": "3m",
        "results": ordered_results,
        "meta": shared_meta,
        "anomaly_risk_weights": (
            (ordered_results[0].get("filters") or {}).get("anomaly_risk_weights")
            if ordered_results
            else None
        ),
        "timing": timing,
        "promotion_eligible": False,
        "artifact_generated_at": datetime.now(timezone.utc).isoformat(),
    }
    policy = _build_candidate_weight_policy(
        payload,
        expected_universe_codes=expected_universe_codes,
    )
    path = _weight_grid_cache_path(project_root)
    _json_write(path, payload)
    persist_progress("complete")
    return {
        "ok": True,
        "source": _WEIGHT_SUMMARY_ENDPOINT,
        "output": str(path),
        "progress_output": str(progress_path),
        "policy_id": policy["policy_id"],
        "base_id": policy["meta"]["base_id"],
        "universe_count": policy["meta"]["universe_count"],
        "membership_fingerprint": policy["meta"]["membership_fingerprint"],
        "timing": timing,
    }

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


def _normalized_policy_weights(policy: dict[str, Any]) -> dict[str, float]:
    selected = policy.get("selected_weights")
    if not isinstance(selected, dict):
        raise RuntimeError("candidate weight policy selected_weights is missing")
    return {
        "rs": float(selected.get("rs") or 0.0),
        "pattern": float(selected.get("pattern") or 0.0),
        "quality": float(selected.get("quality") or 0.0),
    }


def _runtime_profile_weights(parameter_defaults: dict[str, Any]) -> dict[str, float]:
    try:
        outer = parameter_defaults["shortterm"]["score"]["outer"]
        weights = {
            "rs": float(outer["rs"]),
            "pattern": float(outer["pattern"]),
            "quality": float(outer["quality"]),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("parameter defaults runtime score weights are invalid") from exc
    if any(not math.isfinite(value) or value < 0 or value > 100 for value in weights.values()):
        raise RuntimeError("parameter defaults runtime score weights are outside 0..100")
    if abs(sum(weights.values()) - 100.0) > 0.001:
        raise RuntimeError("parameter defaults runtime score weights must sum to 100")
    return weights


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
        row["total_score"] = compute_total_score(
            rs_score=row.get("rs_score"),
            pattern_score=row.get("pattern_score"),
            quality_score=row.get("quality_score"),
            weights=weights_model,
            anomaly_risk_penalty=row.get("anomaly_risk_penalty"),
        )
        row["reason"] = build_reason(
            SimpleNamespace(
                signal_state=str(row.get("signal_state") or ""),
                pattern_name=str(row.get("pattern_name") or ""),
                rs_score=float(row.get("rs_score") or 0.0),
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


def _assert_simulation_contract(
    payload: Any,
    *,
    expected_universe_codes: set[str],
    expected_weights: dict[str, float],
    expected_anomaly_history_mode: str,
    expected_anomaly_scoring_version: str,
    expected_anomaly_history_row_count: int,
) -> None:
    if not isinstance(payload, dict):
        raise RuntimeError("public simulation summary must be an object")
    filters = payload.get("filters")
    coverage = payload.get("coverage")
    methodology = payload.get("methodology")
    meta = payload.get("meta")
    expected_universe_count = len(expected_universe_codes)
    if not all(isinstance(item, dict) for item in (filters, coverage, methodology, meta)):
        raise RuntimeError("public simulation summary metadata is missing")
    if filters.get("window") != "1m" or not 1 <= len(filters.get("date_options") or []) <= 21:
        raise RuntimeError("public simulation summary must use the 1m deployment window")
    if methodology.get("fees_slippage_included") is not False:
        raise RuntimeError("public simulation summary must disclose fees_slippage_included=false")
    expected_methodology = {
        "price_basis": "next_session_open",
        "selection_mode": "date_local_full_universe",
        "membership_mode": "current_core_replayed",
        "anomaly_history_mode": expected_anomaly_history_mode,
    }
    for field, expected in expected_methodology.items():
        if methodology.get(field) != expected:
            raise RuntimeError(f"public simulation methodology mismatch: {field}")
    expected_meta = {
        "universe_id": "public_scan_common_equity_v1",
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "execution_price_basis": "next_session_open",
        "anomaly_history_mode": expected_anomaly_history_mode,
        "anomaly_scoring_version": expected_anomaly_scoring_version,
        "anomaly_history_row_count": expected_anomaly_history_row_count,
        "simulation_logic_version": "shortterm-pit-next-open-v2",
        "rs_scoring_version": "official-industry-laggard-follow-pit-v2",
    }
    for field, expected in expected_meta.items():
        if meta.get(field) != expected:
            raise RuntimeError(f"public simulation metadata mismatch: {field}")
    if not re.fullmatch(r"[0-9a-f]{64}", str(meta.get("base_id") or "")):
        raise RuntimeError("public simulation base_id must be a SHA-256 identifier")
    if int(meta.get("universe_count") or 0) != expected_universe_count:
        raise RuntimeError("public simulation universe_count does not match scanner rows")
    if not re.fullmatch(r"[0-9a-f]{64}", str(meta.get("membership_fingerprint") or "")):
        raise RuntimeError("public simulation membership fingerprint must be a SHA-256 identifier")
    if meta.get("membership_fingerprint") != _membership_fingerprint(expected_universe_codes):
        raise RuntimeError("public simulation membership fingerprint does not match scanner codes")
    if int(coverage.get("source_symbols") or 0) != expected_universe_count:
        raise RuntimeError("public simulation source universe does not match scanner rows")
    if int(coverage.get("simulated_symbols") or 0) != expected_universe_count:
        raise RuntimeError("public simulation does not replay every common-universe symbol")
    if int(meta.get("included_row_count") or 0) != expected_universe_count:
        raise RuntimeError("public simulation metadata does not include every common-universe row")
    expected_summary_weights = {
        "rs": expected_weights["rs"],
        "chart": expected_weights["pattern"],
        "quality": expected_weights["quality"],
    }
    if filters.get("score_preset") != "custom" or filters.get("score_weights") != expected_summary_weights:
        raise RuntimeError("public simulation summary weights do not match the 3m candidate policy")
    for trade in payload.get("trade_rows") or []:
        if str(trade.get("code") or "") not in expected_universe_codes:
            raise RuntimeError("public simulation trade is outside the common scanner universe")
        signal_date = str(trade.get("signal_date") or "")
        entry_date = str(trade.get("entry_date") or "")
        if not re.fullmatch(r"\d{8}", signal_date) or not re.fullmatch(r"\d{8}", entry_date):
            raise RuntimeError("public simulation trade signal/entry date is invalid")
        if signal_date >= entry_date:
            raise RuntimeError("public simulation entry must occur after its signal date")


def _build_candidate_weight_policy(
    payload: Any,
    *,
    expected_universe_codes: set[str] | None,
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise RuntimeError("candidate weight grid must be an object")
    meta = payload.get("meta")
    results = payload.get("results")
    if payload.get("window") != "3m" or not isinstance(meta, dict) or not isinstance(results, list):
        raise RuntimeError("candidate weight grid must use the 3m window")
    meta_universe_count = meta.get("universe_count")
    if isinstance(meta_universe_count, bool) or not isinstance(meta_universe_count, int) or meta_universe_count <= 0:
        raise RuntimeError("candidate weight grid metadata mismatch: universe_count")
    expected_universe_count = (
        len(expected_universe_codes)
        if expected_universe_codes is not None
        else meta_universe_count
    )
    anomaly_history_mode = str(meta.get("anomaly_history_mode") or "")
    if anomaly_history_mode not in _SUPPORTED_ANOMALY_HISTORY_MODES:
        raise RuntimeError("candidate weight grid metadata mismatch: anomaly_history_mode")
    anomaly_scoring_version = str(meta.get("anomaly_scoring_version") or "")
    if anomaly_scoring_version not in {
        "short-loan-composite-risk-v2",
        "short-value-loan-composite-risk-v3",
    }:
        raise RuntimeError("candidate weight grid metadata mismatch: anomaly_scoring_version")
    anomaly_history_row_count = meta.get("anomaly_history_row_count")
    if (
        isinstance(anomaly_history_row_count, bool)
        or not isinstance(anomaly_history_row_count, int)
        or anomaly_history_row_count < 0
        or (anomaly_history_mode == "derived_unverified_scored")
        != (anomaly_history_row_count > 0)
    ):
        raise RuntimeError("candidate weight grid metadata mismatch: anomaly_history_row_count")
    expected_meta = {
        "universe_id": "public_scan_common_equity_v1",
        "universe_count": expected_universe_count,
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "simulation_logic_version": "shortterm-pit-next-open-v2",
        "rs_scoring_version": "official-industry-laggard-follow-pit-v2",
        "anomaly_history_mode": anomaly_history_mode,
        "anomaly_scoring_version": anomaly_scoring_version,
        "anomaly_history_row_count": anomaly_history_row_count,
        "price_basis": "next_session_open",
        "fees_slippage_included": False,
    }
    for field, expected in expected_meta.items():
        if meta.get(field) != expected:
            raise RuntimeError(f"candidate weight grid metadata mismatch: {field}")
    for field in ("base_id", "membership_fingerprint"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(meta.get(field) or "")):
            raise RuntimeError(f"candidate weight grid {field} must be a SHA-256 identifier")
    expected_grid = _expected_candidate_weight_grid()
    expected_keys = {
        tuple(weights[field] for field in ("rs", "pattern", "quality"))
        for weights in expected_grid
    }
    if (
        expected_universe_codes is not None
        and meta.get("membership_fingerprint") != _membership_fingerprint(expected_universe_codes)
    ):
        raise RuntimeError("candidate weight grid membership fingerprint does not match scanner codes")
    evaluated: list[dict[str, Any]] = []
    seen_keys: set[tuple[float, float, float]] = set()
    timing_payload = payload.get("timing")
    timing_recorded = isinstance(timing_payload, dict)
    metric_fields = (
        "cumulative_return_pct",
        "max_drawdown_pct",
        "average_trade_return_pct",
        "win_rate_pct",
        "trade_count",
    )
    for index, item in enumerate(results):
        if not isinstance(item, dict) or not isinstance(item.get("weights"), dict) or not isinstance(item.get("metrics"), dict):
            raise RuntimeError(f"candidate weight grid row {index} is invalid")
        weights = item["weights"]
        try:
            normalized = {
                field: round(float(weights[field]), 4)
                for field in ("rs", "pattern", "quality")
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(f"candidate weight grid row {index} weights are invalid") from exc
        if any(not math.isfinite(value) or value < 0.0 or value > 100.0 for value in normalized.values()):
            raise RuntimeError(f"candidate weight grid row {index} weights are non-finite or outside 0..100")
        if abs(sum(normalized.values()) - 100.0) > 0.001:
            raise RuntimeError(f"candidate weight grid row {index} does not sum to 100")
        weight_key = tuple(normalized[field] for field in ("rs", "pattern", "quality"))
        if weight_key in seen_keys:
            raise RuntimeError(f"candidate weight grid row {index} duplicates a weight combination")
        if weight_key not in expected_keys:
            raise RuntimeError(f"candidate weight grid row {index} has an unexpected weight combination")
        seen_keys.add(weight_key)
        try:
            metrics = {
                field: float(item["metrics"][field])
                for field in metric_fields
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(f"candidate weight grid row {index} metrics are incomplete") from exc
        if any(not math.isfinite(value) for value in metrics.values()):
            raise RuntimeError(f"candidate weight grid row {index} metrics contain a non-finite value")
        duration_seconds: float | None = None
        combination_index = index + 1
        if timing_recorded:
            try:
                duration_seconds = float(item["duration_seconds"])
                combination_index = int(item["combination_index"])
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError(f"candidate weight grid row {index} timing is incomplete") from exc
            if not math.isfinite(duration_seconds) or duration_seconds < 0.0:
                raise RuntimeError(f"candidate weight grid row {index} duration is invalid")
            if combination_index != index + 1:
                raise RuntimeError(f"candidate weight grid row {index} combination_index is invalid")
        evaluated.append(
            {
                "weights": normalized,
                "metrics": metrics,
                "combination_index": combination_index,
                "duration_seconds": duration_seconds,
            }
        )
    if len(results) != len(expected_grid) or seen_keys != expected_keys or len(evaluated) != len(expected_grid):
        raise RuntimeError("candidate weight grid does not contain the exact public research combinations")
    if timing_recorded:
        assert isinstance(timing_payload, dict)
        if timing_payload.get("clock") != "monotonic":
            raise RuntimeError("candidate weight grid timing clock must be monotonic")
        for field in ("combination_count", "completed_count"):
            try:
                count = int(timing_payload[field])
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError(f"candidate weight grid timing {field} is invalid") from exc
            if count != len(expected_grid):
                raise RuntimeError(f"candidate weight grid timing {field} is incomplete")
        try:
            attempt_count = int(timing_payload.get("attempt_count") or 1)
            total_duration_seconds = float(
                timing_payload.get("total_duration_seconds")
                if timing_payload.get("total_duration_seconds") is not None
                else sum(float(item["duration_seconds"]) for item in evaluated)
            )
        except (TypeError, ValueError) as exc:
            raise RuntimeError("candidate weight grid timing summary is invalid") from exc
        if attempt_count < 1 or not math.isfinite(total_duration_seconds) or total_duration_seconds < 0.0:
            raise RuntimeError("candidate weight grid timing summary is invalid")
        durations = [float(item["duration_seconds"]) for item in evaluated]
        duration_sum = sum(durations)
        average_duration = duration_sum / len(durations)
        research_timing = {
            "status": "complete",
            "clock": "monotonic",
            "combination_count": len(expected_grid),
            "completed_count": len(expected_grid),
            "attempt_count": attempt_count,
            "total_duration_seconds": round(total_duration_seconds, 6),
            "sum_combination_duration_seconds": round(duration_sum, 6),
            "average_combination_duration_seconds": round(average_duration, 6),
            "min_combination_duration_seconds": round(min(durations), 6),
            "max_combination_duration_seconds": round(max(durations), 6),
            "projected_total_duration_seconds": round(average_duration * len(expected_grid), 6),
            "combinations": [
                {
                    "combination_index": int(item["combination_index"]),
                    "weights": dict(item["weights"]),
                    "duration_seconds": float(item["duration_seconds"]),
                }
                for item in evaluated
            ],
        }
    else:
        research_timing = {
            "status": "not_recorded_legacy_artifact",
            "clock": "not_recorded",
            "combination_count": len(expected_grid),
            "completed_count": 0,
            "attempt_count": 0,
            "total_duration_seconds": None,
            "sum_combination_duration_seconds": None,
            "average_combination_duration_seconds": None,
            "min_combination_duration_seconds": None,
            "max_combination_duration_seconds": None,
            "projected_total_duration_seconds": None,
            "combinations": [],
        }
    evaluated.sort(
        key=lambda item: (
            item["metrics"]["cumulative_return_pct"],
            item["metrics"]["max_drawdown_pct"],
            item["metrics"]["average_trade_return_pct"],
            item["metrics"]["win_rate_pct"],
            item["metrics"]["trade_count"],
        ),
        reverse=True,
    )
    selected = evaluated[0]
    artifact_generated_at = payload.get("artifact_generated_at")
    if artifact_generated_at:
        try:
            generated_at_dt = datetime.fromisoformat(str(artifact_generated_at).replace("Z", "+00:00"))
        except ValueError as exc:
            raise RuntimeError("candidate weight grid artifact_generated_at is invalid") from exc
        if generated_at_dt.tzinfo is None:
            raise RuntimeError("candidate weight grid artifact_generated_at must be timezone-aware")
        generated_at_dt = generated_at_dt.astimezone(timezone.utc)
    else:
        generated_at_dt = datetime.now(timezone.utc)
    generated_at = generated_at_dt.isoformat()
    session_date = generated_at_dt.astimezone(_KST).date().isoformat()
    identity = {
        "window": "3m",
        "base_id": meta["base_id"],
        "membership_fingerprint": meta["membership_fingerprint"],
        "selected_weights": selected["weights"],
    }
    return {
        "schema_version": 2,
        "policy_id": hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
        "window": "3m",
        "generated_at": generated_at,
        "session_date": session_date,
        "display_performance_window": "1m",
        "research_only": True,
        "live_authority": False,
        "candidate_score_source": _PUBLIC_RESEARCH_SCORE_SOURCE,
        "selection_objective": "max_recommendation_plan_guard_cumulative_return_pct",
        "selected_weights": selected["weights"],
        "selected_metrics": selected["metrics"],
        "evaluated_count": len(evaluated),
        "research_timing": research_timing,
        "promotion_eligible": False,
        "evidence_status": "needs_evidence",
        "limitations": {
            "point_in_time_membership_included": False,
            "fees_slippage_included": False,
            "historical_anomaly_scoring_included": (
                anomaly_history_mode == "derived_unverified_scored"
            ),
        },
        "meta": {
            field: meta.get(field)
            for field in (
                *expected_meta.keys(),
                "base_id",
                "membership_fingerprint",
                "snapshot_scanned_at",
            )
        },
    }


def _json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(path)


def _write_simulation_replay_artifact(
    *,
    staging: Path,
    replay_relative: str,
    payload: dict[str, Any],
) -> tuple[Path, dict[str, Any]]:
    raw_path = staging / replay_relative
    _json_write(raw_path, payload)
    raw_bytes = raw_path.stat().st_size
    if raw_bytes <= _PUBLIC_ARTIFACT_MAX_BYTES:
        return raw_path, {}

    gzip_path = raw_path.with_suffix(raw_path.suffix + ".gz")
    temporary = gzip_path.parent / f".{gzip_path.name}.{uuid.uuid4().hex}.tmp"
    gzip_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with raw_path.open("rb") as source, temporary.open("wb") as target:
            with gzip.GzipFile(fileobj=target, mode="wb", compresslevel=6, mtime=0) as compressed:
                shutil.copyfileobj(source, compressed, length=1024 * 1024)
        temporary.replace(gzip_path)
    finally:
        temporary.unlink(missing_ok=True)
    compressed_bytes = gzip_path.stat().st_size
    if compressed_bytes > _PUBLIC_ARTIFACT_MAX_BYTES:
        gzip_path.unlink(missing_ok=True)
        raise RuntimeError(
            "public simulation replay exceeds the Cloudflare Pages per-file limit "
            f"after gzip compression: {compressed_bytes} > {_PUBLIC_ARTIFACT_MAX_BYTES}"
        )
    raw_path.unlink()
    return gzip_path, {
        "encoding": "gzip",
        "uncompressed_bytes": raw_bytes,
        "compression_ratio": round(compressed_bytes / raw_bytes, 6),
        "public_artifact_max_bytes": _PUBLIC_ARTIFACT_MAX_BYTES,
    }


def _artifact_descriptor(path: Path, *, public_path: str) -> dict[str, Any]:
    content = path.read_bytes()
    return {
        "path": public_path,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def _copy_partitioned_simulation_set(
    *,
    project_root: Path,
    staging: Path,
    expected_codes: set[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    descriptor_path = project_root / "cache" / "public_feature_tape_set_descriptor.json"
    try:
        descriptor = json.loads(descriptor_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("partitioned public simulation descriptor is missing") from exc
    if not isinstance(descriptor, dict):
        raise RuntimeError("partitioned public simulation descriptor is invalid")
    body = dict(descriptor)
    descriptor_id = str(body.pop("descriptor_id", ""))
    encoded = json.dumps(
        body,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    membership = hashlib.sha256(
        "\n".join(sorted(expected_codes)).encode("ascii")
    ).hexdigest()
    objects = body.get("objects")
    if (
        descriptor_id != hashlib.sha256(encoded).hexdigest()
        or body.get("schema_version") != "public-shortterm-feature-tape-set-v1"
        or body.get("delivery") != "pages-feature-tape-set-v1"
        or body.get("public_simulation_only") is not True
        or body.get("orders_authorized") is not False
        or int(body.get("universe_count") or 0) != len(expected_codes)
        or body.get("membership_fingerprint") != membership
        or body.get("partition_semantics")
        != "storage_only_global_session_reducer_required"
        or not isinstance(objects, list)
        or not objects
    ):
        raise RuntimeError("partitioned public simulation descriptor identity mismatch")
    public_data_root = project_root / "public-web" / "public" / "data"
    copied: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in objects:
        if not isinstance(raw, dict):
            raise RuntimeError("partitioned public simulation object is invalid")
        path = str(raw.get("path") or "")
        parts = PurePosixPath(path)
        if (
            parts.is_absolute()
            or ".." in parts.parts
            or len(parts.parts) < 4
            or parts.parts[0] != "data"
            or parts.parts[1] != "simulation"
            or parts.parts[2] != "feature-tape-sets"
            or parts.parts[3] != body.get("set_id")
            or path in seen
        ):
            raise RuntimeError("partitioned public simulation object path is unsafe")
        seen.add(path)
        relative = Path(*parts.parts[1:])
        source = public_data_root / relative
        target = staging / relative
        if not source.is_file() or source.is_symlink():
            raise RuntimeError("partitioned public simulation object is missing")
        observed = _artifact_descriptor(source, public_path=path)
        if (
            observed["bytes"] != int(raw.get("bytes") or -1)
            or observed["sha256"] != raw.get("sha256")
        ):
            raise RuntimeError("partitioned public simulation object hash mismatch")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied.append({"path": path, "output": path, **observed})
    if copied[0]["path"] != objects[0].get("path") or not copied[0]["path"].endswith("/manifest.json"):
        raise RuntimeError("partitioned public simulation manifest object is missing")
    return descriptor, copied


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
    return {"applied": True, "reason": "research_cache_merge", "enriched_candidates": changed, "source": str(research_path)}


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
    simulation_replay_loader: Callable[[], Any] | None = None,
    weight_grid_loader: Callable[[], Any] | None = None,
    disclosure_exporter: Callable[..., dict[str, Any]] | None = None,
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
        rows = scan["rows"]
        if len(rows) > expected_stock_count or len(rows) < min_scan_rows:
            raise RuntimeError(
                f"scan row count mismatch: actual={len(rows)} expected_max={expected_stock_count} min={min_scan_rows}"
            )
        expected_universe_codes = {str(row.get("code") or "") for row in rows}
        load_weight_grid = weight_grid_loader or (
            lambda: _load_cached_weight_grid(project_root)
        )
        weight_grid = load_weight_grid()
        candidate_weight_policy = _build_candidate_weight_policy(
            weight_grid,
            expected_universe_codes=None,
        )
        weight_policy_path = staging / "candidate-weight-policy.json"
        _json_write(weight_policy_path, candidate_weight_policy)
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
            shortterm_base_path=(
                project_root / "cache" / "public_shortterm_simulation_base.json"
            ),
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
                "path": _WEIGHT_GRID_INTERNAL_SOURCE,
                "output": "data/candidate-weight-policy.json",
                "bytes": weight_policy_path.stat().st_size,
            },
            {
                "path": "config/premarket_parameter_policy.json",
                "output": "data/parameter-defaults.json",
                "bytes": parameter_defaults_path.stat().st_size,
            },
        ]
        selected_weights = _runtime_profile_weights(parameter_defaults)
        simulation_endpoint = "/api/simulation/shortterm/summary?" + urlencode(
            {
                "window": "1m",
                "industry": "all",
                "top_n": 5,
                "score_preset": "custom",
                "rs_weight": selected_weights["rs"],
                "chart_weight": selected_weights["pattern"],
                "quality_weight": selected_weights["quality"],
            }
        )
        replay_descriptor: dict[str, Any] | None = None
        feature_tape_set_descriptor: dict[str, Any] | None = None
        simulation_source_meta: dict[str, Any] | None = None
        if expected_stock_count > 1_000:
            feature_tape_set_descriptor, feature_exports = _copy_partitioned_simulation_set(
                project_root=project_root,
                staging=staging,
                expected_codes=expected_universe_codes,
            )
            exported.extend(feature_exports)
            set_manifest_public_path = str(
                feature_tape_set_descriptor["objects"][0]["path"]
            )
            set_manifest_relative = PurePosixPath(set_manifest_public_path)
            set_manifest = json.loads(
                (staging / Path(*set_manifest_relative.parts[1:])).read_text(
                    encoding="utf-8"
                )
            )
            simulation_source_meta = set_manifest.get("global_simulation_meta")
            if not isinstance(simulation_source_meta, dict):
                raise RuntimeError(
                    "partitioned public simulation metadata is missing"
                )
            simulation_summary = _summarize_partitioned_feature_tape(
                project_root=project_root,
                staged_data_root=staging,
                descriptor_path=project_root / "cache" / "public_feature_tape_set_descriptor.json",
                query={
                    "window": "1m",
                    "industry": "all",
                    "top_n": 5,
                    "min_total_score": 55,
                    "score_preset": "custom",
                    "score_weights": {
                        "rs": selected_weights["rs"],
                        "chart": selected_weights["pattern"],
                        "quality": selected_weights["quality"],
                    },
                },
                timeout=max(timeout, 1800),
            )
        else:
            simulation_summary = _fetch_json(
                api_base,
                simulation_endpoint,
                max(timeout, 1800),
            )
        _json_write(staging / "shortterm-simulation-summary.json", simulation_summary)
        exported.append(
            {
                "path": simulation_endpoint,
                "output": "data/shortterm-simulation-summary.json",
                "bytes": (staging / "shortterm-simulation-summary.json").stat().st_size,
            }
        )
        if expected_stock_count <= 1_000:
            replay_loader = simulation_replay_loader or (
                lambda: _load_internal_simulation_replay_base(project_root)
            )
            simulation_replay = replay_loader()
            if not isinstance(simulation_replay, dict):
                raise RuntimeError("public simulation replay base is missing")
            replay_meta = simulation_replay.get("meta")
            replay_base_id = str(simulation_replay.get("base_id") or "")
            if (
                int(simulation_replay.get("schema_version") or 0)
                not in _SUPPORTED_SIMULATION_REPLAY_SCHEMA_VERSIONS
                or not re.fullmatch(r"[0-9a-f]{64}", replay_base_id)
                or not isinstance(replay_meta, dict)
            ):
                raise RuntimeError("public simulation replay base contract is invalid")
            simulation_source_meta = replay_meta
            replay_relative = f"simulation/shortterm-replay-{replay_base_id[:16]}.json"
            replay_path, replay_delivery = _write_simulation_replay_artifact(
                staging=staging,
                replay_relative=replay_relative,
                payload=simulation_replay,
            )
            replay_descriptor = _artifact_descriptor(
                replay_path,
                public_path=f"data/{replay_path.relative_to(staging).as_posix()}",
            )
            replay_descriptor.update(
                {
                    "schema_version": simulation_replay["schema_version"],
                    "base_id": replay_base_id,
                    "membership_fingerprint": replay_meta.get("membership_fingerprint"),
                    "universe_count": replay_meta.get("universe_count"),
                    "snapshot_scanned_at": replay_meta.get("snapshot_scanned_at"),
                    "replay_count": len(simulation_replay.get("replays") or []),
                    "rs_component_row_count": replay_meta.get("rs_component_row_count"),
                    "rs_component_coverage_ratio": replay_meta.get("rs_component_coverage_ratio"),
                    "replay_row_count": sum(
                        len(item.get("rows") or [])
                        for item in simulation_replay.get("replays") or []
                        if isinstance(item, dict)
                    ),
                    "anomaly_history_row_count": sum(
                        len(item.get("rows") or [])
                        for item in simulation_replay.get("anomaly_history") or []
                        if isinstance(item, dict)
                    ),
                    **replay_delivery,
                }
            )
            exported.append(
                {
                    "path": _SIMULATION_REPLAY_INTERNAL_SOURCE,
                    "output": replay_descriptor["path"],
                    "bytes": replay_descriptor["bytes"],
                    "sha256": replay_descriptor["sha256"],
                }
            )
        longterm_metrics: dict[str, Any] = {"applied": False, "reason": "not_longterm_summary"}
        anomaly_payload: dict[str, Any] | None = None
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
                anomaly_payload = payload if isinstance(payload, dict) else None
            _json_write(staging / filename, payload)
            exported.append({"path": endpoint, "output": f"data/{filename}", "bytes": (staging / filename).stat().st_size})

        if anomaly_payload is None:
            raise RuntimeError("public anomaly summary was not exported")
        scan = _project_anomaly_evidence_into_scan(scan, anomaly_payload)
        rows = scan["rows"]
        _json_write(staging / "scan-snapshot.json", scan)

        simulation_metadata_warnings: list[dict[str, str]] = []
        disclosure_summary: dict[str, Any] = {
            "status": "unavailable_missing_api_key",
            "source": "OpenDART",
            "symbol_count": 0,
            "disclosure_count": 0,
        }
        disclosure_key = str(os.getenv("OPENDART_API_KEY") or "").strip()
        selected_disclosure_exporter = disclosure_exporter or export_public_stock_disclosures
        if disclosure_exporter is not None or disclosure_key:
            try:
                disclosure_summary = {
                    "status": "available",
                    **selected_disclosure_exporter(
                        api_key=disclosure_key or "test-injected-key",
                        scan_path=staging / "scan-snapshot.json",
                        output_root=staging / "disclosures",
                        selected_codes=set(),
                        days_back=90,
                        max_items=20,
                        timeout_sec=timeout,
                        max_pages=500,
                    ),
                }
                if int(disclosure_summary.get("symbol_count") or 0) != len(rows):
                    raise RuntimeError("OpenDART disclosure symbol count does not match the public scan")
            except Exception as exc:
                shutil.rmtree(staging / "disclosures", ignore_errors=True)
                disclosure_summary = {
                    "status": "quarantined",
                    "source": "OpenDART",
                    "symbol_count": 0,
                    "disclosure_count": 0,
                    "reason": type(exc).__name__,
                }
                simulation_metadata_warnings.append(
                    {
                        "scope": "disclosures",
                        "reason": (
                            "OpenDART disclosures were quarantined; the rest of the "
                            "public bundle remains eligible."
                        ),
                    }
                )

        rs_manifest: dict[str, Any] | None = None
        rs_detail_paths: list[tuple[str, Path]] = []
        try:
            candidate_manifest = _fetch_json(api_base, "/api/rs/analysis", timeout)
            industries = candidate_manifest.get("industries") if isinstance(candidate_manifest, dict) else None
            if not isinstance(industries, list):
                raise RuntimeError("RS lead-lag manifest has no industries list")
            if candidate_manifest.get("analysis_model_version") != "industry_lead_lag_v1":
                raise RuntimeError("RS lead-lag manifest model is unsupported")
            for industry in industries:
                industry_key = str(industry.get("industry_key") or "") if isinstance(industry, dict) else ""
                if re.fullmatch(r"[a-z0-9_]+", industry_key) is None:
                    raise RuntimeError("RS lead-lag manifest contains an invalid industry key")
                detail_endpoint = f"/api/rs/analysis/{industry_key}"
                detail_payload = _fetch_json(api_base, detail_endpoint, timeout)
                if not isinstance(detail_payload, dict) or detail_payload.get("industry_key") != industry_key:
                    raise RuntimeError("RS lead-lag industry detail contract is invalid")
                detail_path = staging / "rs-analysis" / f"{industry_key}.json"
                _json_write(detail_path, detail_payload)
                rs_detail_paths.append((industry_key, detail_path))
            rs_manifest = candidate_manifest
        except Exception:
            rs_manifest = None
            rs_detail_paths = []
            shutil.rmtree(staging / "rs-analysis", ignore_errors=True)
        if rs_manifest is not None:
            rs_manifest_path = staging / "rs-analysis.json"
            _json_write(rs_manifest_path, rs_manifest)
            exported.append(
                {
                    "path": "/api/rs/analysis",
                    "output": "data/rs-analysis.json",
                    "bytes": rs_manifest_path.stat().st_size,
                }
            )
            for industry_key, detail_path in rs_detail_paths:
                exported.append(
                    {
                        "path": f"/api/rs/analysis/{industry_key}",
                        "output": f"data/rs-analysis/{industry_key}.json",
                        "bytes": detail_path.stat().st_size,
                    }
                )

        simulation_summary = json.loads((staging / "shortterm-simulation-summary.json").read_text(encoding="utf-8"))
        simulation_summary_meta = simulation_summary.get("meta") if isinstance(simulation_summary, dict) else None
        if not isinstance(simulation_summary_meta, dict):
            raise RuntimeError("public simulation summary metadata is missing")
        if not isinstance(simulation_source_meta, dict):
            raise RuntimeError("public simulation source metadata is missing")
        candidate_policy_meta = candidate_weight_policy.get("meta")
        if (
            not isinstance(candidate_policy_meta, dict)
            or candidate_policy_meta.get("anomaly_scoring_version")
            != simulation_summary_meta.get("anomaly_scoring_version")
        ):
            raise RuntimeError(
                "candidate weight policy and simulation anomaly scoring versions differ"
            )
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
        ):
            if simulation_source_meta.get(field) != simulation_summary_meta.get(field):
                raise RuntimeError(
                    f"public simulation replay/summary metadata differ: {field}"
                )
        _assert_simulation_contract(
            simulation_summary,
            expected_universe_codes=expected_universe_codes,
            expected_weights=selected_weights,
            expected_anomaly_history_mode=str(
                simulation_summary_meta["anomaly_history_mode"]
            ),
            expected_anomaly_scoring_version=str(
                simulation_summary_meta["anomaly_scoring_version"]
            ),
            expected_anomaly_history_row_count=int(
                simulation_summary_meta["anomaly_history_row_count"]
            ),
        )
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
                chart = _fetch_json(api_base, f"/api/stocks/{code}/chart?period={chart_period}", timeout)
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

        generated_at = datetime.now(timezone.utc).isoformat()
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
                ("shortterm-simulation-summary.json", "data/shortterm-simulation-summary.json"),
                ("candidate-weight-policy.json", "data/candidate-weight-policy.json"),
                ("parameter-defaults.json", "data/parameter-defaults.json"),
                ("longterm-summary.json", "data/longterm-summary.json"),
                ("longterm-taxonomy.json", "data/longterm-taxonomy.json"),
                ("longterm-theme-map.json", "data/longterm-theme-map.json"),
                ("longterm-evidence.json", "data/longterm-evidence.json"),
            )
        }
        if rs_manifest is not None:
            rs_manifest_descriptor = _artifact_descriptor(
                staging / "rs-analysis.json",
                public_path="data/rs-analysis.json",
            )
            artifact_hashes[rs_manifest_descriptor["path"]] = rs_manifest_descriptor
            for industry_key, detail_path in rs_detail_paths:
                detail_descriptor = _artifact_descriptor(
                    detail_path,
                    public_path=f"data/rs-analysis/{industry_key}.json",
                )
                artifact_hashes[detail_descriptor["path"]] = detail_descriptor
        if replay_descriptor is not None:
            artifact_hashes[replay_descriptor["path"]] = {
                key: replay_descriptor[key]
                for key in ("path", "bytes", "sha256")
            }
        if feature_tape_set_descriptor is not None:
            for row in feature_tape_set_descriptor["objects"]:
                artifact_hashes[row["path"]] = {
                    key: row[key]
                    for key in ("path", "bytes", "sha256")
                }
        manifest = {
            "schema_version": 2,
            "common_universe_id": "public_scan_common_equity_v1",
            "common_universe_count": len(rows),
            "simulation_provenance": {
                "base_id": simulation_summary_meta.get("base_id"),
                "simulation_logic_version": simulation_summary_meta.get("simulation_logic_version"),
                "rs_scoring_version": simulation_summary_meta.get("rs_scoring_version"),
                "universe_id": simulation_summary_meta.get("universe_id"),
                "universe_count": simulation_summary_meta.get("universe_count"),
                "membership_fingerprint": simulation_summary_meta.get("membership_fingerprint"),
                "membership_mode": simulation_summary_meta.get("membership_mode"),
                "selection_mode": simulation_summary_meta.get("selection_mode"),
                "anomaly_history_mode": simulation_summary_meta.get("anomaly_history_mode"),
                "anomaly_scoring_version": simulation_summary_meta.get(
                    "anomaly_scoring_version"
                ),
                "anomaly_history_row_count": simulation_summary_meta.get(
                    "anomaly_history_row_count"
                ),
                "snapshot_scanned_at": simulation_summary_meta.get("snapshot_scanned_at"),
                "window": simulation_summary.get("filters", {}).get("window"),
                "score_weights": simulation_summary.get("filters", {}).get("score_weights"),
            },
            "candidate_weight_policy": candidate_weight_policy,
            **(
                {"simulation_replay": replay_descriptor}
                if replay_descriptor is not None
                else {
                    "simulation_feature_tape_set": feature_tape_set_descriptor,
                }
            ),
            "artifact_hashes": artifact_hashes,
            "disclosures": disclosure_summary,
            "generated_at": generated_at,
            "data_as_of": data_as_of,
            "total_stock_count": len(stock_exports),
            "successful_detail_count": len(stock_exports),
            "chart_count": len(stock_exports),
            "warning_count": partial_release.rejected_count + len(simulation_metadata_warnings),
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
            "scan_snapshot_scanned_at": data_as_of["scanner"],
            "longterm_snapshot_scanned_at": data_as_of["longterm"],
            "scan_snapshot_is_stale": False,
            "exports": exported,
            "longterm_summary_metrics": longterm_metrics,
            "stock_exports": stock_exports,
            "warnings": [*simulation_metadata_warnings, *partial_release.rejected],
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
                "warning_count": partial_release.rejected_count + len(simulation_metadata_warnings),
                "simulation_policy": {
                    "window": "1m",
                    "display_performance_window": "1m",
                    "weight_selection_window": "3m",
                    "selection_mode": "date_local_full_universe",
                    "membership_mode": "current_core_replayed",
                    "execution_price_basis": "next_session_open",
                    "anomaly_history_mode": simulation_summary_meta.get(
                        "anomaly_history_mode"
                    ),
                    "anomaly_scoring_version": simulation_summary_meta.get(
                        "anomaly_scoring_version"
                    ),
                    "anomaly_history_row_count": simulation_summary_meta.get(
                        "anomaly_history_row_count"
                    ),
                    "fees_slippage_included": False,
                    "research_only": True,
                    "live_authority": False,
                    "research_display_weights": _normalized_policy_weights(candidate_weight_policy),
                    "research_artifact_base_id": candidate_weight_policy["meta"]["base_id"],
                    "research_artifact_generated_at": candidate_weight_policy["generated_at"],
                    "effective_profile_weights": selected_weights,
                    "candidate_score_source": _PUBLIC_RESEARCH_SCORE_SOURCE,
                    "candidate_weight_policy_id": candidate_weight_policy["policy_id"],
                    "reference_weights": {"rs": 50.0, "pattern": 35.0, "quality": 15.0},
                },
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
            # Windows desktop processes can keep a directory handle open while
            # still allowing individual file writes.  Keep this explicit and
            # opt-in; Linux/Docker and production continue to use the atomic
            # directory rename above.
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
            "public simulation summary/base mismatch",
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
        "--prepare-weight-grid-cache-only",
        action="store_true",
        help="Compute and persist the scheduled weight-grid artifact, then exit.",
    )
    parser.add_argument(
        "--prepare-simulation-replay-cache-only",
        action="store_true",
        help="Compute and persist the scheduled 1y replay artifact, then exit.",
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
    if args.prepare_simulation_replay_cache_only:
        try:
            result = prepare_simulation_replay_cache(
                project_root=args.project_root.resolve(),
            )
        except (RuntimeError, OSError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.prepare_weight_grid_cache_only:
        try:
            result = refresh_weight_grid_cache(
                project_root=args.project_root.resolve(),
                api_base=args.api_base,
                timeout=args.timeout,
            )
        except (RuntimeError, OSError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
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
