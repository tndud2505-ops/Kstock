from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.provider_factory import create_market_data_client
from domains.universe.symbol_exclusion_policy import (
    filter_public_codes,
    public_data_exclusion_codes,
)


KST = timezone(timedelta(hours=9))
REQUIRED_MANUAL_UNIVERSE_COUNT = 2000


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh public long-term daily caches through read-only Kiwoom REST.")
    parser.add_argument("--env-file", type=Path, default=ROOT / "kiwoom.rest.env")
    parser.add_argument("--universe-path", type=Path, default=ROOT / "data" / "manual_universe_kr.json")
    parser.add_argument("--cache-root", type=Path, default=ROOT / "cache" / "daily")
    parser.add_argument("--end-date", default=datetime.now(KST).strftime("%Y%m%d"))
    parser.add_argument("--min-rows", type=int, default=20)
    parser.add_argument("--max-age-days", type=int, default=7)
    parser.add_argument("--max-failures", type=int, default=0)
    parser.add_argument("--max-insufficient-history", type=int, default=10)
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument(
        "--reuse-current-cache",
        action="store_true",
        help="Reuse already-valid cache files during an explicit recovery run; the normal morning run refreshes all 2,000 symbols.",
    )
    parser.add_argument("--report", type=Path, default=ROOT / "tmp" / "public_longterm_daily_rest_refresh.last.json")
    args = parser.parse_args()
    try:
        datetime.strptime(str(args.end_date), "%Y%m%d")
    except ValueError:
        parser.error("--end-date must use YYYYMMDD")
    if args.min_rows <= 0:
        parser.error("--min-rows must be positive")
    if args.max_age_days < 0 or args.max_failures < 0 or args.max_insufficient_history < 0:
        parser.error("failure and age thresholds must be zero or positive")
    return args


def load_manual_codes(path: Path, expected_count: int) -> list[str]:
    payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(payload, list):
        raise RuntimeError("Manual universe payload must be a list")
    codes = [str(row.get("code") or "").strip() for row in payload if isinstance(row, dict)]
    if (
        len(codes) != expected_count
        or len(set(codes)) != expected_count
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise RuntimeError(
            f"Expected {expected_count} unique six-digit manual-universe codes, got {len(codes)}"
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
    rows, latest = read_cache_shape(path)
    if rows < min_rows or latest is None:
        return False
    end = datetime.strptime(end_date, "%Y%m%d").date()
    latest_date = datetime.strptime(latest, "%Y%m%d").date()
    age_days = (end - latest_date).days
    return -1 <= age_days <= max_age_days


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


def main() -> int:
    args = parse_args()
    env_file = args.env_file.resolve()
    if not env_file.is_file():
        raise FileNotFoundError(f"Kiwoom REST env file was not found: {env_file}")
    source_codes = load_manual_codes(args.universe_path.resolve(), REQUIRED_MANUAL_UNIVERSE_COUNT)
    codes = filter_public_codes(source_codes)
    excluded_codes = sorted(set(source_codes).intersection(public_data_exclusion_codes()))
    if not codes:
        raise RuntimeError("Public long-term universe is empty after applying symbol exclusions")
    cache_root = args.cache_root.resolve()
    cache_root.mkdir(parents=True, exist_ok=True)
    client = create_market_data_client("rest", env_file=env_file, cache_dir=cache_root)
    client.ensure_login()
    _assert_read_only_rest_status(dict(client.backend_status() or {}))

    refreshed = 0
    reused = 0
    failures: list[dict[str, str]] = []
    insufficient_history: list[dict[str, Any]] = []
    started_at = datetime.now(KST).isoformat()

    for index, code in enumerate(codes, start=1):
        cache_path = cache_root / f"{code}.pkl"
        if args.reuse_current_cache and cache_is_current(
            cache_path,
            end_date=args.end_date,
            min_rows=args.min_rows,
            max_age_days=args.max_age_days,
        ):
            reused += 1
        else:
            try:
                frame = client.get_daily(code, args.end_date, force_refresh=True)
                returned_rows = int(len(frame)) if hasattr(frame, "__len__") else 0
                if returned_rows < args.min_rows:
                    insufficient_history.append({"code": code, "rows": returned_rows})
                elif not cache_is_current(
                    cache_path,
                    end_date=args.end_date,
                    min_rows=args.min_rows,
                    max_age_days=args.max_age_days,
                ):
                    cache_rows, latest = read_cache_shape(cache_path)
                    raise RuntimeError(f"cache validation failed rows={cache_rows} latest={latest}")
                else:
                    refreshed += 1
            except Exception as exc:
                error = _redacted_error(exc, client)
                if _is_insufficient_history_error(error):
                    insufficient_history.append({"code": code, "rows": 0, "error": error})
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
    report = {
        "ok": report_ok,
        "source": "kiwoom_rest_daily_bars_read_only",
        "started_at": started_at,
        "finished_at": datetime.now(KST).isoformat(),
        "end_date": args.end_date,
        "source_count": len(source_codes),
        "expected_count": len(codes),
        "candidate_count": len(codes),
        "excluded_count": len(excluded_codes),
        "excluded_codes": excluded_codes,
        "accounted_count": accounted_count,
        "refreshed_count": refreshed,
        "reused_count": reused,
        "failure_count": len(failures),
        "max_failures": args.max_failures,
        "failures": failures,
        "insufficient_history_count": len(insufficient_history),
        "max_insufficient_history": args.max_insufficient_history,
        "insufficient_history": insufficient_history,
        "reuse_current_cache": bool(args.reuse_current_cache),
    }
    write_report_atomic(args.report.resolve(), report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
