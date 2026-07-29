from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.execution.kiwoom_gateway_client import KiwoomGatewayClient
from domains.universe.tradable_core import tradable_core_count


KST = timezone(timedelta(hours=9))


class PublicLongTermDailyGateway:
    """Expose only the Gateway status and daily-bar calls used here."""

    def __init__(self, base_url: str) -> None:
        self._client = KiwoomGatewayClient(base_url=base_url, timeout_sec=120.0)

    def status(self) -> dict[str, Any]:
        payload = self._client.backend_status()
        return {
            "ok": bool(payload.get("ok", True)),
            "connected": bool(payload.get("connected")),
            "backend": payload.get("backend"),
            "server_mode": payload.get("server_mode"),
        }

    def get_daily(self, code: str, end_yyyymmdd: str) -> list[dict[str, Any]]:
        return self._client.get_daily(code, end_yyyymmdd=end_yyyymmdd)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh public long-term daily caches through the session Gateway.")
    parser.add_argument("--gateway-url", default="http://127.0.0.1:18765")
    parser.add_argument("--source-summary", type=Path, default=ROOT / "public-web" / "public" / "data" / "longterm-summary.json")
    parser.add_argument("--expected-count", type=int, default=tradable_core_count())
    parser.add_argument("--end-date", default=datetime.now(KST).strftime("%Y%m%d"))
    parser.add_argument("--min-rows", type=int, default=20)
    parser.add_argument("--max-age-days", type=int, default=7)
    parser.add_argument("--max-insufficient-history", type=int, default=10)
    parser.add_argument("--progress-every", type=int, default=25)
    parser.add_argument("--report", type=Path, default=ROOT / "tmp" / "public_longterm_daily_refresh.last.json")
    return parser.parse_args()


def load_candidate_codes(path: Path, expected_count: int) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    candidates = payload.get("candidates") or []
    codes = [str(row.get("code") or "").strip() for row in candidates if isinstance(row, dict)]
    if (
        len(codes) != expected_count
        or len(set(codes)) != expected_count
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise RuntimeError(f"Expected {expected_count} unique six-digit long-term codes, got {len(codes)}")
    return codes


def read_cache_shape(path: Path) -> tuple[int, str | None]:
    if not path.is_file():
        return 0, None
    try:
        frame = pd.read_pickle(path)
    except Exception:
        return 0, None
    rows = int(len(frame)) if hasattr(frame, "__len__") else 0
    if rows <= 0 or not hasattr(frame, "columns"):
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


def write_report(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    args = parse_args()
    source_summary = args.source_summary.resolve()
    report_path = args.report.resolve()
    codes = load_candidate_codes(source_summary, args.expected_count)
    gateway = PublicLongTermDailyGateway(args.gateway_url)
    status = gateway.status()
    if not status.get("connected"):
        raise RuntimeError("Session Gateway is not connected for public market-data refresh")

    cache_root = ROOT / "cache" / "daily"
    cache_root.mkdir(parents=True, exist_ok=True)
    refreshed = 0
    reused = 0
    failures: list[dict[str, str]] = []
    insufficient_history: list[dict[str, Any]] = []
    started_at = datetime.now(KST).isoformat()

    for index, code in enumerate(codes, start=1):
        cache_path = cache_root / f"{code}.pkl"
        if cache_is_current(
            cache_path,
            end_date=args.end_date,
            min_rows=args.min_rows,
            max_age_days=args.max_age_days,
        ):
            reused += 1
        else:
            try:
                rows = gateway.get_daily(code, args.end_date)
                if len(rows) < args.min_rows:
                    insufficient_history.append({"code": code, "rows": len(rows)})
                    continue
                if not cache_is_current(
                    cache_path,
                    end_date=args.end_date,
                    min_rows=args.min_rows,
                    max_age_days=args.max_age_days,
                ):
                    cache_rows, latest = read_cache_shape(cache_path)
                    raise RuntimeError(f"cache validation failed rows={cache_rows} latest={latest}")
                refreshed += 1
            except Exception as exc:
                failures.append({"code": code, "error": str(exc)})

        if index % max(1, args.progress_every) == 0 or index == len(codes):
            print(
                json.dumps(
                    {
                        "processed": index,
                        "total": len(codes),
                        "refreshed": refreshed,
                        "reused": reused,
                        "failed": len(failures),
                        "insufficient_history": len(insufficient_history),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    report_ok = not failures and len(insufficient_history) <= args.max_insufficient_history
    report = {
        "ok": report_ok,
        "source": "external_session_gateway_daily_bars",
        "started_at": started_at,
        "finished_at": datetime.now(KST).isoformat(),
        "end_date": args.end_date,
        "expected_count": args.expected_count,
        "candidate_count": len(codes),
        "refreshed_count": refreshed,
        "reused_count": reused,
        "failure_count": len(failures),
        "failures": failures,
        "insufficient_history_count": len(insufficient_history),
        "max_insufficient_history": args.max_insufficient_history,
        "insufficient_history": insufficient_history,
    }
    write_report(report_path, report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
