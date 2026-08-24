"""Schedule expensive public research artifact generation outside site deploys.

This process has no broker, order, Cloudflare, or site-deployment authority. It
only refreshes the sealed three-month public weight-grid cache that the daily
static exporter consumes read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # Windows test/development fallback.
    fcntl = None


ROOT = Path(__file__).resolve().parents[1]
KST = timezone(timedelta(hours=9))
DEFAULT_STATUS_PATH = ROOT / "tmp" / "public_research_scheduler.last.json"
DEFAULT_CACHE_PATH = ROOT / "cache" / "public_shortterm_weight_grid_3m.json"
DEFAULT_PROGRESS_PATH = ROOT / "tmp" / "public_shortterm_weight_grid_3m.progress.json"


def _parse_clock(value: str) -> tuple[int, int]:
    parts = str(value or "").strip().split(":")
    if len(parts) != 2:
        raise ValueError("clock must be HH:MM")
    hour, minute = (int(part) for part in parts)
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("clock must be HH:MM")
    return hour, minute


def _clock_minutes(value: str) -> int:
    hour, minute = _parse_clock(value)
    return hour * 60 + minute


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _read_object(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_age_hours(path: Path, now: datetime) -> float | None:
    if not path.is_file():
        return None
    modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return max(0.0, (now.astimezone(timezone.utc) - modified).total_seconds() / 3600.0)


def _week_key(now: datetime) -> str:
    iso = now.astimezone(KST).date().isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


class PublicResearchScheduler:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.root = args.project_root.resolve()
        self.status_path = args.status_path.resolve()
        self.cache_path = self.root / "cache" / "public_shortterm_weight_grid_3m.json"
        self.progress_path = self.root / "tmp" / "public_shortterm_weight_grid_3m.progress.json"
        self.lock_path = self.root / "tmp" / "public_research_scheduler.lock"

    def _acquire_lock(self) -> int | None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        if fcntl is None:
            try:
                descriptor = os.open(
                    self.lock_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                    0o600,
                )
            except FileExistsError:
                return None
        else:
            descriptor = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(descriptor)
                return None
            os.ftruncate(descriptor, 0)
        os.write(descriptor, str(os.getpid()).encode("ascii"))
        return descriptor

    def _release_lock(self, descriptor: int) -> None:
        if fcntl is not None:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)
        if fcntl is None:
            self.lock_path.unlink(missing_ok=True)

    def _due(self, now: datetime) -> bool:
        current_minutes = now.hour * 60 + now.minute
        in_window = (
            now.weekday() == int(self.args.weekday)
            and _clock_minutes(self.args.at) <= current_minutes < _clock_minutes(self.args.window_end)
        )
        if not in_window:
            return False
        age_hours = _artifact_age_hours(self.cache_path, now)
        if age_hours is None or age_hours >= float(self.args.max_artifact_age_hours):
            return True
        previous = _read_object(self.status_path) or {}
        return not (
            previous.get("ok") is True
            and previous.get("week_key") == _week_key(now)
        )

    def _status(self, now: datetime, **fields: Any) -> dict[str, Any]:
        payload = {
            "scheduler": "public_research_scheduler",
            "now": now.isoformat(timespec="seconds"),
            "week_key": _week_key(now),
            "cache_path": str(self.cache_path),
            "orders_sent": False,
            "broker_write_authority": False,
            "deployment_performed": False,
            **fields,
        }
        _write_json_atomic(self.status_path, payload)
        return payload

    def prepare(self, now: datetime | None = None) -> dict[str, Any]:
        current = (now or datetime.now(KST)).astimezone(KST)
        descriptor = self._acquire_lock()
        if descriptor is None:
            return self._status(
                current,
                ok=False,
                status="busy",
                error="another public research preparation is running",
            )

        started = time.monotonic()
        self._status(current, ok=False, status="running", started_at=current.isoformat(timespec="seconds"))
        command = [
            sys.executable,
            str(self.root / "scripts" / "export_public_pages_static_snapshots.py"),
            "--project-root",
            str(self.root),
            "--api-base",
            self.args.public_api_base,
            "--timeout",
            str(int(self.args.timeout_seconds)),
            "--prepare-weight-grid-cache-only",
        ]
        try:
            result = subprocess.run(
                command,
                cwd=self.root,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=float(self.args.timeout_seconds) + 120.0,
                check=False,
            )
            if result.returncode != 0:
                return self._status(
                    datetime.now(KST),
                    ok=False,
                    status="failed",
                    exit_code=result.returncode,
                    error=(result.stderr or result.stdout or "weight research failed")[-2000:],
                    duration_seconds=round(time.monotonic() - started, 3),
                    grid_progress=_read_object(self.progress_path),
                )
            payload = _read_object(self.cache_path)
            meta = payload.get("meta") if isinstance(payload, dict) else None
            if not isinstance(payload, dict) or payload.get("window") != "3m" or not isinstance(meta, dict):
                raise RuntimeError("sealed public weight artifact is invalid after preparation")
            return self._status(
                datetime.now(KST),
                ok=True,
                status="complete",
                exit_code=0,
                duration_seconds=round(time.monotonic() - started, 3),
                artifact_sha256=_sha256(self.cache_path),
                artifact_bytes=self.cache_path.stat().st_size,
                base_id=meta.get("base_id"),
                membership_fingerprint=meta.get("membership_fingerprint"),
                universe_count=meta.get("universe_count"),
                snapshot_scanned_at=meta.get("snapshot_scanned_at"),
                research_timing=payload.get("timing"),
                grid_progress=_read_object(self.progress_path),
            )
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return self._status(
                datetime.now(KST),
                ok=False,
                status="failed",
                error=f"{type(exc).__name__}: {str(exc)[:1800]}",
                duration_seconds=round(time.monotonic() - started, 3),
                grid_progress=_read_object(self.progress_path),
            )
        finally:
            self._release_lock(descriptor)

    def run_once(self, *, force: bool = False) -> dict[str, Any]:
        now = datetime.now(KST)
        if force or self._due(now):
            return self.prepare(now)
        return self._status(
            now,
            ok=True,
            status="idle",
            artifact_age_hours=_artifact_age_hours(self.cache_path, now),
            research_timing=(
                (_read_object(self.cache_path) or {}).get("timing")
            ),
            grid_progress=_read_object(self.progress_path),
        )

    def run_forever(self) -> int:
        while True:
            payload = self.run_once()
            print(json.dumps(payload, ensure_ascii=False), flush=True)
            time.sleep(max(10, int(self.args.poll_seconds)))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument(
        "--public-api-base",
        default=os.environ.get("KIWOM_PUBLIC_API_BASE", "http://127.0.0.1:8100"),
    )
    parser.add_argument("--status-path", type=Path, default=DEFAULT_STATUS_PATH)
    parser.add_argument("--weekday", type=int, default=int(os.environ.get("KIWOM_PUBLIC_RESEARCH_WEEKDAY", "6")))
    parser.add_argument("--at", default=os.environ.get("KIWOM_PUBLIC_RESEARCH_AT", "04:30"))
    parser.add_argument("--window-end", default=os.environ.get("KIWOM_PUBLIC_RESEARCH_WINDOW_END", "06:00"))
    parser.add_argument("--max-artifact-age-hours", type=float, default=float(os.environ.get("KIWOM_PUBLIC_RESEARCH_MAX_AGE_HOURS", "192")))
    parser.add_argument("--timeout-seconds", type=int, default=int(os.environ.get("KIWOM_PUBLIC_RESEARCH_TIMEOUT_SECONDS", "3600")))
    parser.add_argument("--poll-seconds", type=int, default=int(os.environ.get("KIWOM_PUBLIC_RESEARCH_POLL_SECONDS", "60")))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--prepare-now", action="store_true")
    args = parser.parse_args(argv)
    _parse_clock(args.at)
    _parse_clock(args.window_end)
    if not 0 <= args.weekday <= 6:
        parser.error("--weekday must be between 0 and 6")
    if _clock_minutes(args.at) >= _clock_minutes(args.window_end):
        parser.error("research schedule window is invalid")
    if args.max_artifact_age_hours <= 0 or args.timeout_seconds <= 0 or args.poll_seconds <= 0:
        parser.error("research age, timeout, and poll values must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    scheduler = PublicResearchScheduler(args)
    if args.prepare_now:
        result = scheduler.run_once(force=True)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") is True else 1
    if args.once:
        result = scheduler.run_once()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") is True else 1
    return scheduler.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
