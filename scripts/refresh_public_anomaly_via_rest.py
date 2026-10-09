from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.anomaly.rest_snapshot_application import (
    AnomalyCollectionPolicy,
    build_rest_anomaly_summary,
    write_anomaly_scoring_snapshot_atomic,
    write_anomaly_summary_atomic,
)
from domains.anomaly.point_in_time_archive import archive_anomaly_snapshot
from domains.market_data.provider_factory import create_market_data_client
from domains.universe.symbol_exclusion_policy import (
    filter_public_rows,
    public_data_exclusion_codes,
)
from domains.universe.tradable_core import (
    TRADABLE_CORE_REFERENCE_PATH,
    load_tradable_core_reference_universe,
)
from scripts.market_data_lifecycle import latest_completed_session_date


KST = timezone(timedelta(hours=9))
PRODUCTION_OUTPUT_PATH = ROOT / "cache" / "public_anomaly_summary.json"
PUBLIC_STATIC_OUTPUT_PATH = ROOT / "public-web" / "public" / "data" / "anomaly-summary.json"
SCORING_OUTPUT_PATH = ROOT / "cache" / "anomaly_scoring_latest.json"
POINT_IN_TIME_ARCHIVE_ROOT = ROOT / "cache" / "anomaly_point_in_time"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the public short-selling summary from verified Kiwoom REST TRs.")
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument(
        "--universe-path",
        type=Path,
        default=TRADABLE_CORE_REFERENCE_PATH,
        help="Canonical reference or a validated active-membership JSON list.",
    )
    parser.add_argument(
        "--end-date",
        default="",
        help="Completed KRX session in YYYYMMDD; defaults to the latest completed session.",
    )
    parser.add_argument(
        "--market-closed-date",
        action="append",
        default=[],
        help="Exceptional KRX closure in YYYYMMDD form; may be supplied more than once.",
    )
    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help="Exact active membership count; defaults to --universe-path length.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Read-only smoke-test limit; zero uses the complete universe")
    parser.add_argument("--top-n", type=int, default=20)
    parser.add_argument(
        "--loan-candidate-limit",
        type=int,
        default=0,
        help=(
            "Non-production diagnostic limit for ka20068; zero collects the complete "
            "active common universe"
        ),
    )
    parser.add_argument("--min-coverage-ratio", type=float, default=0.90)
    parser.add_argument("--min-loan-coverage-ratio", type=float, default=0.90)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--diagnostics-report",
        type=Path,
        default=ROOT / "tmp" / "public_anomaly_collection.last.json",
    )
    parser.add_argument(
        "--point-in-time-archive-dir",
        type=Path,
        default=POINT_IN_TIME_ARCHIVE_ROOT,
        help="Immutable production archive root for the observed public/private pair",
    )
    args = parser.parse_args()
    if args.end_date:
        try:
            datetime.strptime(str(args.end_date), "%Y%m%d")
        except ValueError:
            parser.error("--end-date must use YYYYMMDD")
    else:
        try:
            args.end_date = latest_completed_session_date(
                datetime.now(KST),
                closed_dates=args.market_closed_date,
            )
        except ValueError as exc:
            parser.error(str(exc))
    return args


def _validate_universe(symbols, expected_count: int) -> None:
    codes = [str(symbol.code or "").strip() for symbol in symbols]
    if len(codes) != expected_count or len(set(codes)) != expected_count:
        raise RuntimeError(f"Expected {expected_count} unique anomaly universe codes, got {len(codes)}")
    if any(len(code) != 6 or not code.isdigit() for code in codes):
        raise RuntimeError("Anomaly universe contains an invalid domestic stock code")


def _load_collection_universe(path: Path):
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = payload.get("rows") if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("Anomaly universe path must contain a list of stock rows")
    requested_codes = [str(row.get("code") or "").strip() for row in rows]
    if len(requested_codes) != len(set(requested_codes)):
        raise RuntimeError("Anomaly universe path contains duplicate codes")
    excluded = public_data_exclusion_codes()
    reference = {
        str(symbol.code or "").strip(): symbol
        for symbol in load_tradable_core_reference_universe(path)
        if str(symbol.code or "").strip() not in excluded
    }
    missing = [code for code in requested_codes if code not in reference]
    if missing:
        raise RuntimeError(
            "Anomaly active universe is not a subset of the canonical reference: "
            + ", ".join(missing[:10])
        )
    return [reference[code] for code in requested_codes]


def _resolve_output_path(output: Path | None, *, limit: int) -> Path:
    if output is None:
        if limit > 0:
            raise RuntimeError("--limit requires an explicit non-production --output path")
        return PRODUCTION_OUTPUT_PATH.resolve()
    resolved = Path(output).resolve()
    if limit > 0 and resolved == PRODUCTION_OUTPUT_PATH.resolve():
        raise RuntimeError("--limit must not target the production anomaly cache")
    if limit > 0 and resolved == PUBLIC_STATIC_OUTPUT_PATH.resolve():
        raise RuntimeError("--limit must not target the deployed public anomaly snapshot")
    return resolved


def _write_json_atomic(path: Path, payload: dict) -> None:
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _write_diagnostics(path: Path, payload: dict) -> None:
    _write_json_atomic(path, payload)
    if payload.get("status") == "failed":
        # Keep one completed failure across the next run's running/success report.
        _write_json_atomic(path.with_name(f"{path.stem}.last-failed{path.suffix}"), payload)


def _retry_metrics(client) -> dict:
    getter = getattr(client, "retry_metrics", None)
    if not callable(getter):
        return {"total": 0, "by_api": {}}
    try:
        payload = dict(getter() or {})
        return {"total": int(payload.get("total") or 0), "by_api": dict(payload.get("by_api") or {})}
    except (TypeError, ValueError):
        return {"total": 0, "by_api": {}}


def _redacted_error(exc: Exception, client) -> str:
    message = str(exc)[:500]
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
    return message


def main() -> int:
    args = parse_args()
    if args.loan_candidate_limit < 0:
        raise ValueError("--loan-candidate-limit must be zero or positive")
    output_path = _resolve_output_path(args.output, limit=args.limit)
    is_production_output = output_path == PRODUCTION_OUTPUT_PATH.resolve()
    is_publish_output = output_path in {
        PRODUCTION_OUTPUT_PATH.resolve(),
        PUBLIC_STATIC_OUTPUT_PATH.resolve(),
    }
    symbols = _load_collection_universe(args.universe_path.resolve())
    production_expected_count = len(symbols)
    if args.expected_count is None:
        args.expected_count = production_expected_count
    if is_publish_output and args.loan_candidate_limit > 0:
        raise RuntimeError(
            "Production anomaly collection requires ka20068 for the complete active common universe; "
            "--loan-candidate-limit requires an explicit non-production --output"
        )
    if is_production_output and args.expected_count != production_expected_count:
        raise RuntimeError(
            "Production anomaly collection requires "
            f"expected_count={production_expected_count}"
        )
    _validate_universe(symbols, args.expected_count)
    if args.limit > 0:
        symbols = symbols[: args.limit]

    progress_every = max(1, int(args.progress_every))

    def report_progress(stage: str, processed: int, total: int, failures: int) -> None:
        if processed % progress_every == 0 or processed == total:
            print(
                json.dumps(
                    {
                        "progress": True,
                        "stage": stage,
                        "processed": processed,
                        "total": total,
                        "failures": failures,
                        "last_code": None,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    loan_candidate_limit = (
        min(args.loan_candidate_limit, len(symbols))
        if args.loan_candidate_limit > 0
        else None
    )
    loan_candidate_count = loan_candidate_limit or len(symbols)
    diagnostics: list[dict] = []
    scoring_snapshots: list[dict] = []
    started_at = datetime.now(KST).isoformat()
    run_id = uuid.uuid4().hex
    phase = "oauth"
    client = None
    archive_result: dict | None = None
    _write_diagnostics(
        args.diagnostics_report,
        {
            "ok": False,
            "status": "running",
            "run_id": run_id,
            "phase": phase,
            "started_at": started_at,
            "finished_at": None,
            "requested_end_date": args.end_date,
            "universe_count": len(symbols),
            "loan_candidate_count": loan_candidate_count,
            "minimum_loan_coverage_ratio": args.min_loan_coverage_ratio,
            "excluded_count": 0,
            "excluded": [],
            "retry_metrics": {"total": 0, "by_api": {}},
        },
    )
    try:
        client = create_market_data_client("rest", env_file=args.env_file.resolve())
        client.ensure_login()
        phase = "collection"
        summary = build_rest_anomaly_summary(
            client,
            symbols,
            end_date=args.end_date,
            policy=AnomalyCollectionPolicy(
                top_n=args.top_n,
                loan_candidate_limit=loan_candidate_limit,
                expected_universe_count=(
                    production_expected_count if is_production_output else len(symbols)
                ),
                min_short_coverage_ratio=args.min_coverage_ratio,
                min_loan_coverage_ratio=args.min_loan_coverage_ratio,
            ),
            progress_callback=report_progress,
            diagnostic_callback=diagnostics.append,
            scoring_snapshot_callback=scoring_snapshots.append,
        )
        for section in ("loan_pressure", "short_pressure"):
            rows = summary.get(section)
            if isinstance(rows, list):
                summary[section] = filter_public_rows(rows)
        scoring_output_path = None
        if is_production_output:
            if len(scoring_snapshots) != 1:
                raise RuntimeError("Production anomaly collection did not produce one scoring snapshot")
            phase = "archive"
            archive_result = archive_anomaly_snapshot(
                public_payload=summary,
                scoring_payload=scoring_snapshots[0],
                archive_root=Path(
                    getattr(
                        args,
                        "point_in_time_archive_dir",
                        POINT_IN_TIME_ARCHIVE_ROOT,
                    )
                ).resolve(),
                publication_available_at=datetime.now(KST),
            )
        phase = "publish"
        output_path = write_anomaly_summary_atomic(output_path, summary)
        if is_production_output:
            scoring_output_path = write_anomaly_scoring_snapshot_atomic(
                SCORING_OUTPUT_PATH,
                scoring_snapshots[0],
            )
    except Exception as exc:
        _write_diagnostics(
            args.diagnostics_report,
            {
                "ok": False,
                "status": "failed",
                "run_id": run_id,
                "phase": phase,
                "started_at": started_at,
                "finished_at": datetime.now(KST).isoformat(),
                "requested_end_date": args.end_date,
                "universe_count": len(symbols),
                "loan_candidate_count": loan_candidate_count,
                "minimum_loan_coverage_ratio": args.min_loan_coverage_ratio,
                "loan_failure_count": sum(
                    1 for item in diagnostics if item.get("api_id") == "ka20068"
                ),
                "excluded_count": len(diagnostics),
                "excluded": diagnostics,
                "retry_metrics": _retry_metrics(client),
                "error": _redacted_error(exc, client),
            },
        )
        raise
    snapshot = summary["snapshot"]
    _write_diagnostics(
        args.diagnostics_report,
        {
            "ok": True,
            "status": "ok",
            "run_id": run_id,
            "phase": "complete",
            "started_at": started_at,
            "finished_at": datetime.now(KST).isoformat(),
            "requested_end_date": args.end_date,
            "as_of_date": snapshot["as_of_date"],
            "universe_count": snapshot["universe_count"],
            "loan_candidate_count": loan_candidate_count,
            "loan_collected_count": scoring_snapshots[0]["snapshot"]["loan_collected_count"],
            "minimum_loan_coverage_ratio": args.min_loan_coverage_ratio,
            "point_in_time_archive_manifest": (
                archive_result.get("manifest_path") if archive_result else None
            ),
            "collected_count": snapshot["collected_count"],
            "excluded_count": len(diagnostics),
            "excluded": diagnostics,
            "retry_metrics": _retry_metrics(client),
        },
    )
    print(
        json.dumps(
            {
                "ok": True,
                "source": snapshot["source"],
                "source_api_ids": snapshot["source_api_ids"],
                "as_of_date": snapshot["as_of_date"],
                "universe_count": snapshot["universe_count"],
                "collected_count": snapshot["collected_count"],
                "excluded_count": snapshot["excluded_count"],
                "loan_rows": len(summary["loan_pressure"]),
                "short_rows": len(summary["short_pressure"]),
                "output": str(output_path),
                "scoring_output": str(scoring_output_path) if scoring_output_path else None,
                "point_in_time_archive_manifest": (
                    archive_result.get("manifest_path") if archive_result else None
                ),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
