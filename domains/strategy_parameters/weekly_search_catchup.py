from __future__ import annotations

import json
import os
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time as clock_time, timedelta
from pathlib import Path
from typing import Any, Iterator, Mapping
from zoneinfo import ZoneInfo

from domains.strategy_parameters.promotion_policy import (
    canonical_fingerprint,
    write_json_atomic,
)


KST = ZoneInfo("Asia/Seoul")
SCHEMA_ID = "kiwom.weekly-search-catchup-state.v1"
STATE_STATUSES = frozenset({"pending", "running", "complete", "failed", "expired"})
_HEX = frozenset("0123456789abcdef")


class WeeklySearchCatchupLockBusy(RuntimeError):
    pass


def _is_sha256(value: Any) -> bool:
    token = str(value or "").lower()
    return len(token) == 64 and all(character in _HEX for character in token)


def _read_object(path: str | Path) -> dict[str, Any] | None:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _parse_date(value: Any) -> date | None:
    try:
        parsed = date.fromisoformat(str(value or ""))
    except ValueError:
        return None
    return parsed


def _parse_timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or ""))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(KST)


def _invalid_run_status(value: Any) -> bool:
    token = str(value or "").strip().lower()
    return not token or token.startswith(("failed", "skipped", "error"))


def assess_weekly_parameter_artifact(
    *,
    report_path: str | Path,
    promotion_artifact_path: str | Path,
    expected_evidence_fingerprint: str,
    now: datetime,
    maximum_age_days: int = 7,
) -> dict[str, Any]:
    """Validate the same weekly identity that premarket reuse depends on.

    A structurally valid research result may still select the checked-in
    fallback. Promotion/live-order authority is deliberately irrelevant here;
    failed or skipped research execution is not accepted as a fresh success.
    """

    current = _kst(now)
    blockers: list[str] = []
    expected = str(expected_evidence_fingerprint or "").lower()
    if not _is_sha256(expected):
        blockers.append("expected_evidence_fingerprint_invalid")

    report = _read_object(report_path)
    artifact = _read_object(promotion_artifact_path)
    if report is None:
        blockers.append("weekly_report_missing_or_unreadable")
        report = {}
    if artifact is None:
        blockers.append("weekly_promotion_artifact_missing_or_unreadable")
        artifact = {}

    weekly_date = _parse_date(
        report.get("scheduler_weekly_search_date")
        or report.get("scheduler_session_date")
    )
    if weekly_date is None:
        blockers.append("weekly_search_date_invalid")
        age_days = None
    else:
        age_days = (current.date() - weekly_date).days
        if age_days < 0:
            blockers.append("weekly_artifact_from_future")
        elif age_days >= max(1, int(maximum_age_days)):
            blockers.append("weekly_artifact_stale")

    scheduler_inputs = report.get("scheduler_inputs")
    observed_evidence = (
        str(scheduler_inputs.get("evidence_fingerprint") or "").lower()
        if isinstance(scheduler_inputs, Mapping)
        else ""
    )
    if observed_evidence != expected:
        blockers.append("weekly_artifact_evidence_identity_mismatch")

    simulation_status = report.get("scheduler_simulation_status") or report.get(
        "status"
    )
    if _invalid_run_status(simulation_status):
        blockers.append("weekly_search_did_not_complete_successfully")
    input_builder = report.get("scheduler_input_builder")
    if isinstance(input_builder, Mapping) and str(
        input_builder.get("status") or ""
    ).lower() == "failed":
        blockers.append("weekly_search_input_builder_failed")

    declared_artifact_fingerprint = str(
        artifact.get("artifact_fingerprint") or ""
    ).lower()
    artifact_core = dict(artifact)
    artifact_core.pop("artifact_fingerprint", None)
    if (
        not _is_sha256(declared_artifact_fingerprint)
        or declared_artifact_fingerprint != canonical_fingerprint(artifact_core)
    ):
        blockers.append("weekly_promotion_artifact_fingerprint_invalid")

    embedded = report.get("promotion_artifact")
    if not isinstance(embedded, Mapping):
        blockers.append("weekly_report_promotion_artifact_missing")
    elif canonical_fingerprint(dict(embedded)) != canonical_fingerprint(artifact):
        blockers.append("weekly_report_promotion_artifact_mismatch")

    safety = artifact.get("safety")
    if (
        not isinstance(safety, Mapping)
        or safety.get("orders_authorized") is not False
        or safety.get("broker_gates_bypassed") is not False
    ):
        blockers.append("weekly_artifact_read_only_safety_invalid")

    return {
        "valid": not blockers,
        "blockers": sorted(set(blockers)),
        "weekly_search_date": weekly_date.isoformat() if weekly_date else None,
        "age_days": age_days,
        "expected_evidence_fingerprint": expected or None,
        "observed_evidence_fingerprint": observed_evidence or None,
        "artifact_fingerprint": declared_artifact_fingerprint or None,
        "simulation_status": str(simulation_status or "unknown"),
        "fallback_available": True,
        "authority": _authority_contract(),
    }


def _parse_clock(value: str) -> clock_time:
    try:
        hour_text, minute_text = str(value).split(":", 1)
        parsed = clock_time(hour=int(hour_text), minute=int(minute_text))
    except (TypeError, ValueError):
        raise ValueError(f"invalid KST clock: {value}") from None
    return parsed


def _clock_datetime(day: date, value: clock_time) -> datetime:
    return datetime.combine(day, value, tzinfo=KST)


def _kst(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return value.astimezone(KST)


def _authority_contract() -> dict[str, bool]:
    return {
        "orders_authorized": False,
        "broker_write_authority": False,
        "engine_start_authorized": False,
        "buy_pause_release_authorized": False,
    }


@dataclass(frozen=True)
class WeeklySearchCatchupPolicy:
    start_at: str = "05:40"
    hard_cutoff_at: str = "07:20"
    journal_at: str = "08:10"
    premarket_apply_at: str = "08:20"
    maximum_runtime_seconds: int = 5_400
    maximum_artifact_age_days: int = 7
    lock_stale_seconds: int = 30

    def __post_init__(self) -> None:
        start = _parse_clock(self.start_at)
        cutoff = _parse_clock(self.hard_cutoff_at)
        journal = _parse_clock(self.journal_at)
        apply_at = _parse_clock(self.premarket_apply_at)
        if not start < cutoff < journal < apply_at:
            raise ValueError(
                "catch-up clocks must satisfy start < cutoff < journal < apply"
            )
        if int(self.maximum_runtime_seconds) <= 0:
            raise ValueError("maximum_runtime_seconds must be positive")
        if int(self.maximum_artifact_age_days) <= 0:
            raise ValueError("maximum_artifact_age_days must be positive")
        if int(self.lock_stale_seconds) <= 0:
            raise ValueError("lock_stale_seconds must be positive")


class WeeklySearchCatchupCoordinator:
    """Persist a single bounded research launch per KST trading session."""

    def __init__(
        self,
        *,
        state_root: str | Path,
        policy: WeeklySearchCatchupPolicy | None = None,
    ) -> None:
        self.state_root = Path(state_root)
        self.policy = policy or WeeklySearchCatchupPolicy()

    def session_key(
        self,
        *,
        session_date: date,
        expected_evidence_fingerprint: str,
    ) -> str:
        return (
            f"{session_date.isoformat()}:weekly-search-catchup:"
            f"{expected_evidence_fingerprint}"
        )

    def state_path(
        self,
        *,
        session_date: date,
        expected_evidence_fingerprint: str,
    ) -> Path:
        identity = canonical_fingerprint(
            self.session_key(
                session_date=session_date,
                expected_evidence_fingerprint=expected_evidence_fingerprint,
            )
        )
        return self.state_root / session_date.isoformat() / f"{identity}.json"

    def claim(
        self,
        *,
        now: datetime,
        trading_day: bool,
        expected_evidence_fingerprint: str,
        report_path: str | Path,
        promotion_artifact_path: str | Path,
        owner_id: str,
    ) -> dict[str, Any]:
        current = _kst(now)
        if not trading_day:
            return {
                "launch": False,
                "status": "not_trading_day",
                "fallback_available": True,
                "authority": _authority_contract(),
            }
        if not str(owner_id or "").strip():
            raise ValueError("owner_id is required")
        if not _is_sha256(expected_evidence_fingerprint):
            raise ValueError("expected_evidence_fingerprint must be SHA-256")

        path = self.state_path(
            session_date=current.date(),
            expected_evidence_fingerprint=expected_evidence_fingerprint,
        )
        with self._state_lock(path):
            artifact = assess_weekly_parameter_artifact(
                report_path=report_path,
                promotion_artifact_path=promotion_artifact_path,
                expected_evidence_fingerprint=expected_evidence_fingerprint,
                now=current,
                maximum_age_days=self.policy.maximum_artifact_age_days,
            )
            existing = _read_object(path)
            expected_key = self.session_key(
                session_date=current.date(),
                expected_evidence_fingerprint=expected_evidence_fingerprint,
            )
            if existing is not None and existing.get("session_key") != expected_key:
                raise RuntimeError("catch-up state session identity mismatch")

            if artifact["valid"]:
                state = self._state(
                    current=current,
                    expected_evidence_fingerprint=expected_evidence_fingerprint,
                    status="complete",
                    existing=existing,
                    blockers=[],
                    artifact=artifact,
                    completion_reason="fresh_weekly_artifact_reused",
                )
                write_json_atomic(path, state)
                return self._decision(state, launch=False, path=path)

            if existing is not None and existing.get("status") in {
                "complete",
                "failed",
                "expired",
            }:
                return self._decision(existing, launch=False, path=path)

            start = _clock_datetime(current.date(), _parse_clock(self.policy.start_at))
            cutoff = _clock_datetime(
                current.date(), _parse_clock(self.policy.hard_cutoff_at)
            )
            if current < start:
                state = self._state(
                    current=current,
                    expected_evidence_fingerprint=expected_evidence_fingerprint,
                    status="pending",
                    existing=existing,
                    blockers=artifact["blockers"],
                    artifact=artifact,
                )
                write_json_atomic(path, state)
                return self._decision(state, launch=False, path=path)

            if current >= cutoff:
                state = self._terminal_state(
                    current=current,
                    expected_evidence_fingerprint=expected_evidence_fingerprint,
                    existing=existing,
                    status="expired",
                    blocker="weekly_search_catchup_cutoff_elapsed",
                    artifact=artifact,
                )
                write_json_atomic(path, state)
                return self._decision(state, launch=False, path=path)

            if existing is not None and existing.get("status") == "running":
                deadline = _parse_timestamp(existing.get("deadline_at"))
                if deadline is None:
                    state = self._terminal_state(
                        current=current,
                        expected_evidence_fingerprint=expected_evidence_fingerprint,
                        existing=existing,
                        status="failed",
                        blocker="weekly_search_catchup_state_deadline_invalid",
                        artifact=artifact,
                    )
                    write_json_atomic(path, state)
                    return self._decision(state, launch=False, path=path)
                if current >= deadline:
                    state = self._terminal_state(
                        current=current,
                        expected_evidence_fingerprint=expected_evidence_fingerprint,
                        existing=existing,
                        status="failed",
                        blocker="weekly_search_catchup_timeout",
                        artifact=artifact,
                    )
                    write_json_atomic(path, state)
                    return self._decision(state, launch=False, path=path)
                return self._decision(existing, launch=False, path=path)

            runtime_deadline = min(
                current + timedelta(seconds=int(self.policy.maximum_runtime_seconds)),
                cutoff,
            )
            state = self._state(
                current=current,
                expected_evidence_fingerprint=expected_evidence_fingerprint,
                status="running",
                existing=existing,
                blockers=artifact["blockers"],
                artifact=artifact,
                owner_id=str(owner_id),
                started_at=current.isoformat(timespec="seconds"),
                deadline_at=runtime_deadline.isoformat(timespec="seconds"),
                attempt_count=1,
            )
            write_json_atomic(path, state)
            return self._decision(state, launch=True, path=path)

    def finish(
        self,
        *,
        now: datetime,
        expected_evidence_fingerprint: str,
        report_path: str | Path,
        promotion_artifact_path: str | Path,
        owner_id: str,
        search_succeeded: bool,
        failure_reason: str | None = None,
    ) -> dict[str, Any]:
        current = _kst(now)
        path = self.state_path(
            session_date=current.date(),
            expected_evidence_fingerprint=expected_evidence_fingerprint,
        )
        with self._state_lock(path):
            existing = _read_object(path)
            if existing is None:
                raise RuntimeError("catch-up state is missing")
            if existing.get("status") != "running":
                return self._decision(existing, launch=False, path=path)
            if str(existing.get("owner_id") or "") != str(owner_id or ""):
                raise RuntimeError("catch-up owner mismatch")

            artifact = assess_weekly_parameter_artifact(
                report_path=report_path,
                promotion_artifact_path=promotion_artifact_path,
                expected_evidence_fingerprint=expected_evidence_fingerprint,
                now=current,
                maximum_age_days=self.policy.maximum_artifact_age_days,
            )
            cutoff = _clock_datetime(
                current.date(), _parse_clock(self.policy.hard_cutoff_at)
            )
            deadline = _parse_timestamp(existing.get("deadline_at"))
            if current >= cutoff:
                status = "expired"
                blockers = ["weekly_search_catchup_cutoff_elapsed"]
            elif deadline is None:
                status = "failed"
                blockers = ["weekly_search_catchup_state_deadline_invalid"]
            elif current >= deadline:
                status = "failed"
                blockers = ["weekly_search_catchup_timeout"]
            elif not search_succeeded:
                status = "failed"
                blockers = [
                    f"weekly_search_catchup_failed:{str(failure_reason or 'unknown')[:300]}"
                ]
            elif not artifact["valid"]:
                status = "failed"
                blockers = [
                    f"weekly_search_artifact_invalid_after_catchup:{item}"
                    for item in artifact["blockers"]
                ]
            else:
                status = "complete"
                blockers = []
            state = self._state(
                current=current,
                expected_evidence_fingerprint=expected_evidence_fingerprint,
                status=status,
                existing=existing,
                blockers=blockers,
                artifact=artifact,
                completion_reason=(
                    "catchup_search_completed" if status == "complete" else None
                ),
                finished_at=current.isoformat(timespec="seconds"),
            )
            write_json_atomic(path, state)
            return self._decision(state, launch=False, path=path)

    def _state(
        self,
        *,
        current: datetime,
        expected_evidence_fingerprint: str,
        status: str,
        existing: Mapping[str, Any] | None,
        blockers: list[str],
        artifact: Mapping[str, Any],
        **updates: Any,
    ) -> dict[str, Any]:
        if status not in STATE_STATUSES:
            raise ValueError(f"invalid catch-up status: {status}")
        state = dict(existing or {})
        state.update(
            {
                "schema": SCHEMA_ID,
                "session_key": self.session_key(
                    session_date=current.date(),
                    expected_evidence_fingerprint=expected_evidence_fingerprint,
                ),
                "session_date": current.date().isoformat(),
                "expected_evidence_fingerprint": expected_evidence_fingerprint,
                "status": status,
                "updated_at": current.isoformat(timespec="seconds"),
                "created_at": state.get("created_at")
                or current.isoformat(timespec="seconds"),
                "blockers": sorted(set(str(item) for item in blockers if str(item))),
                "artifact_assessment": dict(artifact),
                "fallback_available": True,
                "authority": _authority_contract(),
            }
        )
        state.update({key: value for key, value in updates.items() if value is not None})
        return state

    def _terminal_state(
        self,
        *,
        current: datetime,
        expected_evidence_fingerprint: str,
        existing: Mapping[str, Any] | None,
        status: str,
        blocker: str,
        artifact: Mapping[str, Any],
    ) -> dict[str, Any]:
        return self._state(
            current=current,
            expected_evidence_fingerprint=expected_evidence_fingerprint,
            status=status,
            existing=existing,
            blockers=[blocker],
            artifact=artifact,
            finished_at=current.isoformat(timespec="seconds"),
        )

    @staticmethod
    def _decision(state: Mapping[str, Any], *, launch: bool, path: Path) -> dict[str, Any]:
        return {
            "launch": bool(launch),
            "status": str(state.get("status") or "unknown"),
            "session_key": state.get("session_key"),
            "state_path": str(path),
            "deadline_at": state.get("deadline_at"),
            "blockers": list(state.get("blockers") or []),
            "fallback_available": True,
            "authority": _authority_contract(),
            "state": dict(state),
        }

    @contextmanager
    def _state_lock(self, state_path: Path) -> Iterator[None]:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = state_path.with_suffix(state_path.suffix + ".lock")
        token = uuid.uuid4().hex
        descriptor: int | None = None
        for _ in range(2):
            try:
                descriptor = os.open(
                    lock_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                    0o600,
                )
            except FileExistsError:
                try:
                    age_seconds = time.time() - lock_path.stat().st_mtime
                except OSError:
                    age_seconds = 0.0
                if age_seconds <= int(self.policy.lock_stale_seconds):
                    raise WeeklySearchCatchupLockBusy(str(lock_path)) from None
                stale = lock_path.with_name(f"{lock_path.name}.stale.{uuid.uuid4().hex}")
                try:
                    os.replace(lock_path, stale)
                    stale.unlink(missing_ok=True)
                except OSError:
                    raise WeeklySearchCatchupLockBusy(str(lock_path)) from None
                continue
            else:
                os.write(descriptor, token.encode("ascii"))
                os.fsync(descriptor)
                break
        if descriptor is None:
            raise WeeklySearchCatchupLockBusy(str(lock_path))
        try:
            yield
        finally:
            os.close(descriptor)
            try:
                if lock_path.read_text(encoding="ascii") == token:
                    lock_path.unlink()
            except OSError:
                pass


__all__ = [
    "KST",
    "SCHEMA_ID",
    "STATE_STATUSES",
    "WeeklySearchCatchupCoordinator",
    "WeeklySearchCatchupLockBusy",
    "WeeklySearchCatchupPolicy",
    "assess_weekly_parameter_artifact",
]
