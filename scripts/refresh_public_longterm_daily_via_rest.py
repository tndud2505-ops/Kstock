from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.provider_factory import create_market_data_client
from domains.universe.tradable_core import (
    TRADABLE_CORE_REFERENCE_PATH,
)
from domains.universe.symbol_exclusion_policy import (
    filter_public_codes,
    public_data_exclusion_codes,
)
from scripts.market_data_lifecycle import (
    assess_daily_cache,
    latest_completed_session_date,
    prune_quarantine,
    quarantine_daily_cache,
)


KST = timezone(timedelta(hours=9))
PROVIDER_PRIOR_SESSION_FALLBACK_AFTER = time(16, 20)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh public long-term daily caches through read-only Kiwoom REST.")
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--universe-path", type=Path, default=TRADABLE_CORE_REFERENCE_PATH)
    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help="Exact source membership count; defaults to --universe-path length.",
    )
    parser.add_argument("--cache-root", type=Path, default=ROOT / "cache" / "daily")
    parser.add_argument(
        "--end-date",
        default="",
        help="Latest completed KRX session to require. Defaults to the KST session policy.",
    )
    parser.add_argument(
        "--market-closed-date",
        action="append",
        default=[],
        help="Exceptional KRX closure in YYYYMMDD form; may be supplied more than once.",
    )
    parser.add_argument("--min-rows", type=int, default=20)
    parser.add_argument("--max-age-days", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--max-failures", type=int, default=0)
    parser.add_argument("--max-insufficient-history", type=int, default=10)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument("--session-probe-count", type=int, default=3)
    parser.add_argument("--quarantine-retention-days", type=int, default=30)
    parser.add_argument("--quarantine-max-files", type=int, default=500)
    parser.add_argument("--quarantine-max-bytes", type=int, default=512 * 1024 * 1024)
    parser.add_argument(
        "--reuse-current-cache",
        action="store_true",
        help="Compatibility alias. Append/reuse is now the default policy.",
    )
    parser.add_argument(
        "--force-full-refresh",
        action="store_true",
        help="Explicit bootstrap or recovery escape hatch; refresh every symbol even when its cache is current.",
    )
    parser.add_argument("--report", type=Path, default=ROOT / "tmp" / "public_longterm_daily_rest_refresh.last.json")
    args = parser.parse_args()
    args.end_date_explicit = bool(args.end_date)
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
    if args.min_rows <= 0:
        parser.error("--min-rows must be positive")
    if args.max_age_days < 0 or args.max_failures < 0 or args.max_insufficient_history < 0:
        parser.error("failure and age thresholds must be zero or positive")
    if args.session_probe_count <= 0:
        parser.error("--session-probe-count must be positive")
    if args.quarantine_retention_days < 0 or args.quarantine_max_files < 0 or args.quarantine_max_bytes < 0:
        parser.error("quarantine retention limits must be zero or positive")
    return args


def load_manual_codes(path: Path, expected_count: int | None) -> list[str]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    rows = payload.get("rows") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise RuntimeError("Tradable-core universe payload must contain a list")
    if any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("Tradable-core universe contains a non-object row")
    codes = [str(row.get("code") or "").strip() for row in rows if isinstance(row, dict)]
    if (
        (expected_count is not None and len(codes) != expected_count)
        or len(set(codes)) != len(codes)
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise RuntimeError(
            f"Expected {expected_count if expected_count is not None else 'a dynamic'} unique six-digit tradable-core codes, got {len(codes)}"
        )
    return codes


def read_cache_shape(path: Path) -> tuple[int, str | None]:
    if not Path(path).is_file():
        return 0, None
    try:
        frame = pd.read_pickle(path)
    except Exception:
        return 0, None
    rows = int(len(frame)) if hasattr(frame, "__len__") else 0
    if rows <= 0 or not hasattr(frame, "columns"):
        return rows, None
    required_columns = {"date", "open", "high", "low", "close", "volume"}
    if not required_columns.issubset(set(frame.columns)):
        return rows, None
    date_column = "date" if "date" in frame.columns else "일자" if "일자" in frame.columns else None
    if date_column is None:
        return rows, None
    dates = pd.to_datetime(frame[date_column].astype(str).str.strip(), format="%Y%m%d", errors="coerce").dropna()
    if dates.empty:
        return rows, None
    return rows, dates.max().strftime("%Y%m%d")


def cache_is_current(path: Path, *, end_date: str, min_rows: int, max_age_days: int) -> bool:
    # ``max_age_days`` remains a compatibility argument for old callers.  The
    # append policy now requires the exact completed-session date instead of a
    # broad calendar-age window that can silently reuse stale market data.
    del max_age_days
    return assess_daily_cache(path, target_as_of=end_date, min_rows=min_rows).state == "reused"


def resolve_provider_session_date(
    client: Any,
    codes: list[str],
    *,
    cache_root: Path,
    requested_end_date: str,
    min_rows: int,
    probe_count: int = 3,
    allow_prior_session: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Confirm an exceptional closure without requiring a hand-maintained holiday list.

    A valid cache already ending on the requested session avoids every REST
    probe. Otherwise multiple liquid-universe anchors must agree on the same
    prior provider session before the target is moved backward.
    """

    preferred_anchors = ("005930", "000660", "035420")
    ordered_codes = [code for code in preferred_anchors if code in codes]
    ordered_codes.extend(code for code in codes if code not in set(ordered_codes))
    probes = ordered_codes[: max(1, probe_count)]
    for code in probes:
        assessment = assess_daily_cache(
            Path(cache_root) / f"{code}.pkl",
            target_as_of=requested_end_date,
            min_rows=min_rows,
        )
        if assessment.state == "reused":
            return requested_end_date, {
                "requested_end_date": requested_end_date,
                "resolved_end_date": requested_end_date,
                "resolution": "current_cache_confirmed",
                "successful_probes": 0,
                "probe_codes": probes,
            }

    observed: list[dict[str, str]] = []
    failures: list[dict[str, str]] = []
    for code in probes:
        try:
            frame = client.get_daily(code, requested_end_date, force_refresh=True)
            rows = int(len(frame)) if hasattr(frame, "__len__") else 0
            _, latest = read_cache_shape(Path(cache_root) / f"{code}.pkl")
            if latest is None and isinstance(frame, pd.DataFrame) and not frame.empty and "date" in frame.columns:
                dates = pd.to_datetime(frame["date"].astype(str), format="%Y%m%d", errors="coerce").dropna()
                latest = dates.max().strftime("%Y%m%d") if not dates.empty else None
            if rows < min_rows or latest is None:
                failures.append({"code": code, "reason": "insufficient_probe_history"})
                continue
            observed.append({"code": code, "latest": latest})
        except Exception as exc:
            failures.append({"code": code, "reason": _redacted_error(exc, client)})

    observed_dates = {row["latest"] for row in observed}
    required_confirmations = min(2, len(probes))
    if requested_end_date in observed_dates:
        resolved = requested_end_date
        resolution = "provider_confirmed_requested_session"
    elif len(observed) >= required_confirmations and len(observed_dates) == 1:
        resolved = next(iter(observed_dates))
        if resolved > requested_end_date:
            raise RuntimeError("provider session probe returned a future market date")
        if resolved < requested_end_date and not allow_prior_session:
            raise RuntimeError(
                "provider anchors returned a prior session, but prior-session fallback is not allowed yet"
            )
        resolution = "provider_confirmed_prior_session"
    else:
        raise RuntimeError(
            "provider session probe could not safely resolve the completed KRX session: "
            f"requested={requested_end_date} observed={observed} failures={failures}"
        )
    return resolved, {
        "requested_end_date": requested_end_date,
        "resolved_end_date": resolved,
        "resolution": resolution,
        "successful_probes": len(observed),
        "probe_codes": probes,
        "observed": observed,
        "failures": failures,
    }


def write_report_atomic(path: Path, payload: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _assert_read_only_rest_status(status: dict[str, Any]) -> None:
    capabilities = dict(status.get("capabilities") or {})
    if (
        status.get("backend") != "kiwoom_rest_read_only"
        or not status.get("connected")
        or bool(status.get("live_orders_enabled"))
        or bool(capabilities.get("order_submit"))
        or bool(capabilities.get("order_cancel"))
        or not bool(capabilities.get("daily_bars"))
    ):
        raise RuntimeError("Kiwoom REST provider is not connected in read-only daily-bar mode")


def _redacted_error(exc: Exception, client: Any) -> str:
    message = str(exc)[:500]
    transport = getattr(client, "transport", None)
    config = getattr(transport, "config", None)
    for attribute in ("app_key", "app_secret"):
        secret = str(getattr(config, attribute, "") or "")
        if secret:
            message = message.replace(secret, "[redacted]")
    token = str(getattr(transport, "_token", "") or "")
    if token:
        message = message.replace(token, "[redacted]")
    return message


def _is_insufficient_history_error(message: str) -> bool:
    """Classify a valid REST response with no usable candle rows separately from transport/API failures."""
    normalized = str(message or "").lower()
    return "ka10081 returned insufficient daily rows" in normalized


def _seed_cache_from_public_chart(code: str, cache_path: Path, *, min_rows: int) -> bool:
    """Keep an unavailable/delisted symbol exportable without inventing REST data.

    The tracked public chart is only a fallback for symbols that Kiwoom
    explicitly reports as having no daily rows. It is never used for a normal
    transport failure, and the caller records the symbol as insufficient
    history so downstream recommendation gates remain conservative.
    """
    chart_path = ROOT / "public-web" / "public" / "data" / "stocks" / f"{code}-chart.json"
    if not chart_path.is_file():
        return False
    try:
        payload = json.loads(chart_path.read_text(encoding="utf-8-sig"))
        candles = payload.get("candles") if isinstance(payload, dict) else None
        if not isinstance(candles, list):
            return False
        rows = []
        for candle in candles:
            if not isinstance(candle, dict):
                continue
            row = {
                field: candle.get(field)
                for field in ("date", "open", "high", "low", "close", "volume")
            }
            if len(str(row.get("date") or "").strip()) == 8 and row.get("close") is not None:
                rows.append(row)
        frame = pd.DataFrame(rows)
        if len(frame) < min_rows:
            return False
        frame["date"] = frame["date"].astype(str).str.strip()
        for field in ("open", "high", "low", "close", "volume"):
            frame[field] = pd.to_numeric(frame[field], errors="coerce")
        frame = frame.dropna(subset=["date", "close"]).drop_duplicates("date", keep="last")
        frame = frame.sort_values("date").reset_index(drop=True)
        if len(frame) < min_rows:
            return False
        temporary = cache_path.with_name(f".{cache_path.name}.{uuid.uuid4().hex}.tmp")
        temporary.parent.mkdir(parents=True, exist_ok=True)
        try:
            frame.to_pickle(temporary)
            os.replace(temporary, cache_path)
        finally:
            temporary.unlink(missing_ok=True)
        return True
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False


def _append_no_trade_reference_sessions(
    cache_path: Path,
    *,
    reference_cache_path: Path,
    target_as_of: str,
    min_rows: int,
) -> bool:
    """Carry an explicitly unavailable symbol forward without fabricating a trade.

    Kiwoom occasionally retains a symbol in the reference universe while its
    daily-bar endpoint returns no rows.  A prior public chart can preserve the
    last verified close, but its stale calendar would otherwise block the
    entire feature-tape release.  Add only a trailing sequence of resolved
    market sessions from a current peer cache with flat, zero-volume candles.
    Downstream data-quality gates treat this as
    non-actionable; this is never a substitute for a provider daily bar.
    """
    normalized_target = str(target_as_of or "").strip()
    if len(normalized_target) != 8 or not normalized_target.isdigit():
        return False
    try:
        frame = pd.read_pickle(cache_path)
        required = {"date", "open", "high", "low", "close", "volume"}
        if len(frame) < min_rows or not required.issubset(frame.columns):
            return False
        working = frame.loc[:, ["date", "open", "high", "low", "close", "volume"]].copy()
        working["date"] = working["date"].astype(str).str.strip()
        working = working.loc[working["date"].str.fullmatch(r"\d{8}", na=False)]
        working = working.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
        reference = pd.read_pickle(reference_cache_path)
        if not isinstance(reference, pd.DataFrame) or not {"date", "close"}.issubset(reference.columns):
            return False
        reference_sessions = (
            reference["date"]
            .astype(str)
            .str.strip()
            .loc[lambda values: values.str.fullmatch(r"\d{8}", na=False)]
            .drop_duplicates()
            .sort_values()
            .tolist()
        )
        reference_sessions = [session for session in reference_sessions if session <= normalized_target]
        if not reference_sessions or reference_sessions[-1] != normalized_target:
            return False
        if len(working) < min_rows or not len(working):
            return False
        observed_sessions = set(working["date"])
        trailing_missing: list[str] = []
        for session in reversed(reference_sessions):
            if session in observed_sessions:
                if trailing_missing:
                    break
                continue
            trailing_missing.append(session)
        if not trailing_missing:
            return False
        missing_sessions = sorted(trailing_missing)
        preceding = working.loc[working["date"] < missing_sessions[0]]
        if preceding.empty:
            return False
        close = pd.to_numeric(pd.Series([preceding.iloc[-1]["close"]]), errors="coerce").iloc[0]
        if pd.isna(close) or float(close) <= 0:
            return False
        carried = pd.DataFrame(
            [
                {
                    "date": session,
                    "open": float(close),
                    "high": float(close),
                    "low": float(close),
                    "close": float(close),
                    "volume": 0.0,
                }
                for session in missing_sessions
            ]
        )
        updated = (
            pd.concat([working, carried], ignore_index=True)
            .drop_duplicates("date", keep="last")
            .sort_values("date")
            .reset_index(drop=True)
        )
        temporary = cache_path.with_name(f".{cache_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            updated.to_pickle(temporary)
            os.replace(temporary, cache_path)
        finally:
            temporary.unlink(missing_ok=True)
        return True
    except (OSError, TypeError, ValueError):
        return False


def _find_current_reference_cache(
    cache_root: Path,
    *,
    codes: list[str],
    exclude_code: str,
    target_as_of: str,
    min_rows: int,
) -> Path | None:
    for candidate in codes:
        if candidate == exclude_code:
            continue
        path = cache_root / f"{candidate}.pkl"
        assessment = assess_daily_cache(path, target_as_of=target_as_of, min_rows=min_rows)
        if assessment.state == "reused":
            return path
    return None


def main() -> int:
    args = parse_args()
    env_file = args.env_file.resolve()
    if not env_file.is_file():
        raise FileNotFoundError(f"Kiwoom REST env file was not found: {env_file}")
    source_codes = load_manual_codes(args.universe_path.resolve(), args.expected_count)
    if args.expected_count is None:
        args.expected_count = len(source_codes)
    codes = filter_public_codes(source_codes)
    excluded_codes = sorted(set(source_codes).intersection(public_data_exclusion_codes()))
    if not codes:
        raise RuntimeError("Public long-term universe is empty after applying symbol exclusions")
    cache_root = args.cache_root.resolve()
    cache_root.mkdir(parents=True, exist_ok=True)
    client = create_market_data_client("rest", env_file=env_file, cache_dir=cache_root)
    client.ensure_login()
    _assert_read_only_rest_status(dict(client.backend_status() or {}))
    requested_end_date = args.end_date
    if args.end_date_explicit:
        session_resolution = {
            "requested_end_date": requested_end_date,
            "resolved_end_date": requested_end_date,
            "resolution": "explicit_operator_target",
            "successful_probes": 0,
            "probe_codes": [],
        }
    else:
        now_kst = datetime.now(KST)
        allow_prior_session = (
            requested_end_date != now_kst.strftime("%Y%m%d")
            or now_kst.timetz().replace(tzinfo=None) >= PROVIDER_PRIOR_SESSION_FALLBACK_AFTER
        )
        args.end_date, session_resolution = resolve_provider_session_date(
            client,
            codes,
            cache_root=cache_root,
            requested_end_date=requested_end_date,
            min_rows=args.min_rows,
            probe_count=args.session_probe_count,
            allow_prior_session=allow_prior_session,
        )

    refreshed = 0
    reused = 0
    public_chart_fallback = 0
    quarantined: list[dict[str, str]] = []
    failures: list[dict[str, str]] = []
    insufficient_history: list[dict[str, Any]] = []
    started_at = datetime.now(KST).isoformat()

    for index, code in enumerate(codes, start=1):
        cache_path = cache_root / f"{code}.pkl"
        assessment = assess_daily_cache(
            cache_path,
            target_as_of=args.end_date,
            min_rows=args.min_rows,
        )
        if not args.force_full_refresh and assessment.state == "reused":
            reused += 1
        else:
            if assessment.quarantine_required and cache_path.is_file():
                quarantined_path = quarantine_daily_cache(
                    cache_path,
                    quarantine_root=cache_root / "quarantine",
                    reason=assessment.reason,
                )
                quarantined.append(
                    {
                        "code": code,
                        "reason": assessment.reason,
                        "path": str(quarantined_path),
                    }
                )
            try:
                frame = client.get_daily(code, args.end_date, force_refresh=True)
                returned_rows = int(len(frame)) if hasattr(frame, "__len__") else 0
                if returned_rows < args.min_rows:
                    insufficient_history.append({"code": code, "rows": returned_rows})
                else:
                    post_refresh = assess_daily_cache(
                        cache_path,
                        target_as_of=args.end_date,
                        min_rows=args.min_rows,
                    )
                    if post_refresh.quarantine_required and cache_path.is_file():
                        quarantined_path = quarantine_daily_cache(
                            cache_path,
                            quarantine_root=cache_root / "quarantine",
                            reason=post_refresh.reason,
                        )
                        quarantined.append(
                            {
                                "code": code,
                                "reason": post_refresh.reason,
                                "path": str(quarantined_path),
                            }
                        )
                    if post_refresh.state != "reused":
                        raise RuntimeError(
                            f"cache validation failed rows={post_refresh.row_count} latest={post_refresh.as_of_date} "
                            f"reason={post_refresh.reason}"
                        )
                    refreshed += 1
            except Exception as exc:
                error = _redacted_error(exc, client)
                if _is_insufficient_history_error(error):
                    fallback_seeded = _seed_cache_from_public_chart(code, cache_path, min_rows=args.min_rows)
                    reference_cache_path = _find_current_reference_cache(
                        cache_root,
                        codes=codes,
                        exclude_code=code,
                        target_as_of=args.end_date,
                        min_rows=args.min_rows,
                    )
                    carried_forward = (
                        _append_no_trade_reference_sessions(
                            cache_path,
                            reference_cache_path=reference_cache_path,
                            target_as_of=args.end_date,
                            min_rows=args.min_rows,
                        )
                        if fallback_seeded and reference_cache_path is not None
                        else False
                    )
                    public_chart_fallback += int(fallback_seeded)
                    insufficient_history.append(
                        {
                            "code": code,
                            "rows": 0,
                            "error": error,
                            "public_chart_fallback": fallback_seeded,
                            "carried_forward_no_trade_session": carried_forward,
                        }
                    )
                else:
                    failures.append({"code": code, "error": error})

        if index % max(1, args.progress_every) == 0 or index == len(codes):
            print(
                json.dumps(
                    {
                        "progress": True,
                        "stage": "daily_bars",
                        "processed": index,
                        "total": len(codes),
                        "refreshed": refreshed,
                        "reused": reused,
                        "public_chart_fallback": public_chart_fallback,
                        "quarantined": len(quarantined),
                        "failed": len(failures),
                        "insufficient_history": len(insufficient_history),
                        "last_code": code,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    accounted_count = refreshed + reused + len(failures) + len(insufficient_history)
    report_ok = (
        accounted_count == len(codes)
        and len(failures) <= args.max_failures
        and len(insufficient_history) <= args.max_insufficient_history
    )
    quarantine_prune = prune_quarantine(
        cache_root / "quarantine",
        retention_days=args.quarantine_retention_days,
        max_files=args.quarantine_max_files,
        max_bytes=args.quarantine_max_bytes,
    )
    report = {
        "ok": report_ok,
        "source": "kiwoom_rest_daily_bars_read_only",
        "started_at": started_at,
        "finished_at": datetime.now(KST).isoformat(),
        "end_date": args.end_date,
        "requested_end_date": requested_end_date,
        "session_resolution": session_resolution,
        "source_count": len(source_codes),
        "expected_count": len(codes),
        "candidate_count": len(codes),
        "excluded_count": len(excluded_codes),
        "excluded_codes": excluded_codes,
        "accounted_count": accounted_count,
        "refreshed_count": refreshed,
        "reused_count": reused,
        "quarantined_count": len(quarantined),
        "quarantined": quarantined,
        "quarantine_retention": {
            "retention_days": args.quarantine_retention_days,
            "max_files": args.quarantine_max_files,
            "max_bytes": args.quarantine_max_bytes,
            "deleted_count": quarantine_prune.deleted_count,
            "deleted_bytes": quarantine_prune.deleted_bytes,
            "retained_count": quarantine_prune.retained_count,
            "retained_bytes": quarantine_prune.retained_bytes,
        },
        "public_chart_fallback_count": public_chart_fallback,
        "failure_count": len(failures),
        "max_failures": args.max_failures,
        "failures": failures,
        "insufficient_history_count": len(insufficient_history),
        "max_insufficient_history": args.max_insufficient_history,
        "insufficient_history": insufficient_history,
        "reuse_current_cache": not bool(args.force_full_refresh),
        "refresh_mode": "full" if args.force_full_refresh else "append",
    }
    write_report_atomic(args.report.resolve(), report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
