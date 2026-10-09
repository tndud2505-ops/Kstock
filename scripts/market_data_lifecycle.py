"""Deterministic lifecycle rules for persisted KRX daily-bar caches.

This module intentionally has no network or broker dependency.  The collector
uses it to decide which symbols need an append/repair; the same rules are used
by the fixture harness so a Docker restart cannot silently turn into a full
remote refresh.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import os
from pathlib import Path
import re
import shutil
from typing import Iterable
from zoneinfo import ZoneInfo

import holidays
import pandas as pd


KST = ZoneInfo("Asia/Seoul")
DAILY_CACHE_SCHEMA_VERSION = 1
REQUIRED_DAILY_COLUMNS = ("date", "open", "high", "low", "close", "volume")
MARKET_CLOSE = time(15, 30)
_DATE_PATTERN = re.compile(r"^\d{8}$")


@dataclass(frozen=True)
class DailyCacheAssessment:
    state: str
    reason: str
    as_of_date: str | None
    row_count: int
    quarantine_required: bool = False


@dataclass(frozen=True)
class RetentionPruneResult:
    deleted_count: int
    deleted_bytes: int
    retained_count: int
    retained_bytes: int
    deleted_paths: tuple[str, ...] = ()


def _automatic_krx_closed_dates(years: Iterable[int]) -> set[str]:
    normalized_years = sorted({int(year) for year in years})
    market_holidays = holidays.financial_holidays("XKRX", years=normalized_years)
    return {day.strftime("%Y%m%d") for day in market_holidays}


def parse_closed_dates(
    values: Iterable[str] | None = None,
    *,
    years: Iterable[int] | None = None,
) -> frozenset[str]:
    """Return automatic KRX closures plus validated runtime overrides.

    Korean public holidays, substitute holidays, Workers' Day and the KRX
    year-end closure are automatic. Operators can still add exceptional KRX
    closures through ``KIWOM_KRX_MARKET_CLOSED_DATES=YYYYMMDD,...``.
    """

    raw_values = list(values or [])
    configured = str(os.environ.get("KIWOM_KRX_MARKET_CLOSED_DATES") or "")
    raw_values.extend(configured.split(","))
    parsed: set[str] = set()
    for value in raw_values:
        text = str(value or "").strip()
        if not text:
            continue
        if not _DATE_PATTERN.fullmatch(text):
            raise ValueError(f"market closed date must use YYYYMMDD: {text!r}")
        datetime.strptime(text, "%Y%m%d")
        parsed.add(text)
    target_years = set(int(year) for year in (years or ()))
    target_years.update(int(value[:4]) for value in parsed)
    if not target_years:
        current_year = datetime.now(KST).year
        target_years.update((current_year - 1, current_year, current_year + 1))
    parsed.update(_automatic_krx_closed_dates(target_years))
    return frozenset(parsed)


def _is_session_day(value: date, closed_dates: frozenset[str]) -> bool:
    return value.weekday() < 5 and value.strftime("%Y%m%d") not in closed_dates


def _previous_session_day(value: date, closed_dates: frozenset[str]) -> date:
    candidate = value - timedelta(days=1)
    while not _is_session_day(candidate, closed_dates):
        candidate -= timedelta(days=1)
    return candidate


def latest_completed_session_date(
    now: datetime,
    *,
    closed_dates: Iterable[str] | None = None,
    market_close: time = MARKET_CLOSE,
) -> str:
    """Resolve the latest completed KRX session for the current KST instant.

    The close-to-midnight window belongs to the same day's close.  Before the
    next market opens, including weekends and configured exceptional closures,
    the preceding completed session remains the only valid daily-bar target.
    """

    current = now.astimezone(KST)
    closed = parse_closed_dates(
        closed_dates,
        years=(current.year - 1, current.year, current.year + 1),
    )
    if _is_session_day(current.date(), closed) and current.timetz().replace(tzinfo=None) >= market_close:
        return current.strftime("%Y%m%d")
    return _previous_session_day(current.date(), closed).strftime("%Y%m%d")


def public_market_calendar(now: datetime) -> dict:
    """Bounded calendar lets a static reader detect missed sessions after publication."""
    year = now.astimezone(KST).year
    return {
        "valid_from": f"{year - 1}0101", "valid_to": f"{year + 1}1231",
        "closed_dates": sorted(parse_closed_dates(years=(year - 1, year, year + 1))),
        "time_zone": "Asia/Seoul", "close_minutes": 15 * 60 + 30,
    }


def _valid_dates(frame: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(frame["date"].astype(str).str.strip(), format="%Y%m%d", errors="coerce")


def assess_daily_frame(frame: object, *, target_as_of: str, min_rows: int) -> DailyCacheAssessment:
    """Classify a persisted frame without modifying it.

    ``reused`` is deliberately strict: a cache must be structurally valid and
    end on the latest completed session.  A valid but older cache is eligible
    for an append; corrupt data is never served and must be quarantined first.
    """

    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return DailyCacheAssessment("append_required", "missing_or_empty", None, 0)
    row_count = int(len(frame))
    missing_columns = [column for column in REQUIRED_DAILY_COLUMNS if column not in frame.columns]
    if missing_columns:
        return DailyCacheAssessment(
            "quarantined_corrupt",
            f"missing_columns:{','.join(missing_columns)}",
            None,
            row_count,
            True,
        )
    dates = _valid_dates(frame)
    if dates.isna().any():
        return DailyCacheAssessment("quarantined_corrupt", "invalid_dates", None, row_count, True)
    normalized_dates = dates.dt.strftime("%Y%m%d")
    if normalized_dates.duplicated().any():
        return DailyCacheAssessment("quarantined_corrupt", "duplicate_dates", None, row_count, True)
    if not normalized_dates.is_monotonic_increasing:
        return DailyCacheAssessment("quarantined_corrupt", "unordered_dates", None, row_count, True)
    numeric = frame.loc[:, ["open", "high", "low", "close", "volume"]].apply(pd.to_numeric, errors="coerce")
    if numeric.isna().any().any():
        return DailyCacheAssessment("quarantined_corrupt", "invalid_ohlcv", None, row_count, True)
    if (numeric[["open", "high", "low", "close"]] <= 0).any().any() or (numeric["volume"] < 0).any():
        return DailyCacheAssessment("quarantined_corrupt", "invalid_ohlcv", None, row_count, True)
    if (numeric["high"] < numeric[["open", "close", "low"]].max(axis=1)).any() or (
        numeric["low"] > numeric[["open", "close", "high"]].min(axis=1)
    ).any():
        return DailyCacheAssessment("quarantined_corrupt", "invalid_ohlc_bounds", None, row_count, True)
    as_of_date = str(normalized_dates.iloc[-1])
    if row_count < min_rows:
        return DailyCacheAssessment("append_required", "insufficient_rows", as_of_date, row_count)
    if as_of_date != target_as_of:
        return DailyCacheAssessment("append_required", "as_of_mismatch", as_of_date, row_count)
    return DailyCacheAssessment("reused", "current", as_of_date, row_count)


def assess_daily_cache(path: Path, *, target_as_of: str, min_rows: int) -> DailyCacheAssessment:
    source = Path(path)
    if not source.is_file():
        return DailyCacheAssessment("append_required", "missing", None, 0)
    try:
        frame = pd.read_pickle(source)
    except Exception:
        return DailyCacheAssessment("quarantined_corrupt", "unreadable_pickle", None, 0, True)
    return assess_daily_frame(frame, target_as_of=target_as_of, min_rows=min_rows)


def quarantine_daily_cache(path: Path, *, quarantine_root: Path, now: datetime | None = None, reason: str = "corrupt") -> Path:
    """Move an invalid cache aside without deleting the last forensic copy."""

    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"daily cache is missing: {source}")
    timestamp = (now or datetime.now(KST)).astimezone(KST).strftime("%Y%m%dT%H%M%S")
    safe_reason = re.sub(r"[^a-z0-9_-]+", "_", str(reason).lower()).strip("_") or "corrupt"
    destination_dir = Path(quarantine_root) / timestamp[:8]
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"{source.stem}.{safe_reason}.{timestamp}{source.suffix}"
    suffix = 1
    while destination.exists():
        destination = destination_dir / f"{source.stem}.{safe_reason}.{timestamp}.{suffix}{source.suffix}"
        suffix += 1
    shutil.move(str(source), str(destination))
    return destination


def _prune_files(
    root: Path,
    *,
    pattern: str,
    now: datetime | None,
    retention_days: int,
    max_files: int,
    max_bytes: int,
) -> RetentionPruneResult:
    if retention_days < 0 or max_files < 0 or max_bytes < 0:
        raise ValueError("retention limits must be zero or positive")
    source = Path(root).resolve()
    if not source.is_dir():
        return RetentionPruneResult(0, 0, 0, 0)
    current = (now or datetime.now(KST)).astimezone(KST)
    cutoff = current.timestamp() - retention_days * 86400
    files: list[tuple[Path, float, int]] = []
    for candidate in source.rglob(pattern):
        if not candidate.is_file():
            continue
        resolved = candidate.resolve()
        if source not in resolved.parents:
            continue
        stat = resolved.stat()
        files.append((resolved, float(stat.st_mtime), int(stat.st_size)))
    files.sort(key=lambda item: (item[1], str(item[0])), reverse=True)

    retained: list[tuple[Path, float, int]] = []
    deleted: list[tuple[Path, int]] = []
    retained_bytes = 0
    for path, modified_at, size in files:
        expired = modified_at < cutoff
        over_count = len(retained) >= max_files
        over_bytes = retained_bytes + size > max_bytes
        if expired or over_count or over_bytes:
            path.unlink(missing_ok=True)
            deleted.append((path, size))
            continue
        retained.append((path, modified_at, size))
        retained_bytes += size
    return RetentionPruneResult(
        deleted_count=len(deleted),
        deleted_bytes=sum(size for _, size in deleted),
        retained_count=len(retained),
        retained_bytes=retained_bytes,
        deleted_paths=tuple(str(path) for path, _ in deleted),
    )


def prune_quarantine(
    quarantine_root: Path,
    *,
    now: datetime | None = None,
    retention_days: int = 30,
    max_files: int = 500,
    max_bytes: int = 512 * 1024 * 1024,
) -> RetentionPruneResult:
    return _prune_files(
        quarantine_root,
        pattern="*",
        now=now,
        retention_days=retention_days,
        max_files=max_files,
        max_bytes=max_bytes,
    )


def prune_scan_backup_residue(
    cache_root: Path,
    *,
    now: datetime | None = None,
    retention_days: int = 7,
    max_files: int = 20,
    max_bytes: int = 64 * 1024 * 1024,
) -> RetentionPruneResult:
    return _prune_files(
        cache_root,
        pattern=".latest_scan.json.*.bak.tmp",
        now=now,
        retention_days=retention_days,
        max_files=max_files,
        max_bytes=max_bytes,
    )


__all__ = [
    "DAILY_CACHE_SCHEMA_VERSION",
    "DailyCacheAssessment",
    "RetentionPruneResult",
    "MARKET_CLOSE",
    "REQUIRED_DAILY_COLUMNS",
    "assess_daily_cache",
    "assess_daily_frame",
    "latest_completed_session_date",
    "parse_closed_dates",
    "prune_quarantine",
    "prune_scan_backup_residue",
    "quarantine_daily_cache",
]
