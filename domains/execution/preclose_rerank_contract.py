from __future__ import annotations

import hashlib
import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from common.json_store_utils import save_json_dict


KST = timezone(timedelta(hours=9))
STRATEGY_ID = "shortterm_preclose_current_price_rerank"
LIVE_SETUP_ALLOWLIST = {"pullback"}
SHADOW_SETUP_ALLOWLIST = {"breakout", "rebound"}
DEFAULT_QUOTE_BATCH_SIZE = 48
DEFAULT_MAX_SELECTED = 2
DEFAULT_MAX_SELECTED_PER_GROUP = 1
DEFAULT_SNAPSHOT_MAX_AGE_MINUTES = 15.0
DEFAULT_QUOTE_MAX_AGE_SECONDS = 120.0
SUBMIT_WINDOW_START = time(14, 40)
SUBMIT_WINDOW_END = time(15, 15)


def _parse_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(KST)


def _age_seconds(value: Any, *, now: datetime) -> float | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    age = (now - parsed).total_seconds()
    return None if age < 0.0 else age


def _number(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _candidate_code(row: dict[str, Any]) -> str:
    return str(row.get("code") or "").strip().upper()


def _trade_plan(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("trade_plan")
    return dict(value) if isinstance(value, dict) else {}


def _is_structured_bullish_candidate(row: dict[str, Any]) -> bool:
    if str(row.get("signal_state") or "").strip().upper() != "BULLISH_CANDIDATE":
        return False
    plan = _trade_plan(row)
    setup = str(plan.get("trade_setup") or "").strip().lower()
    if setup not in LIVE_SETUP_ALLOWLIST | SHADOW_SETUP_ALLOWLIST:
        return False
    return bool(
        _candidate_code(row)
        and _number(plan.get("entry_min")) > 0.0
        and _number(plan.get("entry_max")) > 0.0
        and _number(plan.get("stop_loss")) > 0.0
        and _number(plan.get("target_1")) > 0.0
    )


def _stable_hash(payload: Any) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _candidate_sort_key(row: dict[str, Any]) -> tuple[float, float, float, str]:
    return (
        -_number(row.get("preclose_entry_score")),
        -_number(row.get("runtime_total_score") or row.get("total_score")),
        -_number(row.get("rs_score")),
        _candidate_code(row),
    )


def build_preclose_rerank_decision(
    *,
    candidates: list[dict[str, Any]],
    snapshot_scanned_at: str | None,
    now: datetime,
    weights: dict[str, Any],
    scoring_version: str,
    runtime_commit: str,
    quote_batch_size: int = DEFAULT_QUOTE_BATCH_SIZE,
    max_selected: int = DEFAULT_MAX_SELECTED,
    max_selected_per_group: int = DEFAULT_MAX_SELECTED_PER_GROUP,
    snapshot_max_age_minutes: float = DEFAULT_SNAPSHOT_MAX_AGE_MINUTES,
    quote_max_age_seconds: float = DEFAULT_QUOTE_MAX_AGE_SECONDS,
) -> dict[str, Any]:
    current = now if now.tzinfo is not None else now.replace(tzinfo=KST)
    current = current.astimezone(KST)
    session_date = current.date().isoformat()
    ranked = sorted(
        [dict(row) for row in candidates if isinstance(row, dict) and _is_structured_bullish_candidate(row)],
        key=_candidate_sort_key,
    )
    blockers: list[str] = []
    current_time = current.timetz().replace(tzinfo=None)
    if not (SUBMIT_WINDOW_START <= current_time < SUBMIT_WINDOW_END):
        blockers.append("outside_preclose_submit_window")
    snapshot_age_seconds = _age_seconds(snapshot_scanned_at, now=current)
    if snapshot_age_seconds is None:
        blockers.append("snapshot_scanned_at_missing")
    elif snapshot_age_seconds > float(snapshot_max_age_minutes) * 60.0:
        blockers.append("preclose_snapshot_stale")
    if ranked and max(0, int(quote_batch_size)) <= 0:
        blockers.append("live_quote_cap_disabled")

    live_price_count = 0
    stale_quote_count = 0
    for row in ranked:
        quote_age = _age_seconds(row.get("preclose_price_at"), now=current)
        live_quote = bool(
            str(row.get("preclose_price_source") or "").strip().lower() == "live"
            and _number(row.get("preclose_price")) > 0.0
            and quote_age is not None
            and quote_age <= float(quote_max_age_seconds)
        )
        if live_quote:
            live_price_count += 1
        elif quote_age is not None and quote_age > float(quote_max_age_seconds):
            stale_quote_count += 1
    price_coverage_pct = round((live_price_count / len(ranked) * 100.0), 2) if ranked else 100.0
    if ranked and live_price_count != len(ranked):
        blockers.append("live_price_coverage_incomplete")
    if stale_quote_count:
        blockers.append("live_price_quote_stale")

    weights_hash = _stable_hash(weights)[:16]
    decision_identity = {
        "session_date": session_date,
        "snapshot_scanned_at": snapshot_scanned_at,
        "scoring_version": str(scoring_version or ""),
        "weights_hash": weights_hash,
        "runtime_commit": str(runtime_commit or ""),
        "candidates": [
            {
                "code": _candidate_code(row),
                "preclose_price": row.get("preclose_price"),
                "preclose_price_at": row.get("preclose_price_at"),
                "preclose_entry_score": row.get("preclose_entry_score"),
            }
            for row in ranked
        ],
    }
    decision_id = f"pcr_{_stable_hash(decision_identity)[:24]}"

    selected_count = 0
    selected_by_group: dict[str, int] = {}
    decorated: list[dict[str, Any]] = []
    for rank, raw_row in enumerate(ranked, 1):
        row = dict(raw_row)
        plan = _trade_plan(row)
        setup = str(plan.get("trade_setup") or "").strip().lower()
        row_blockers: list[str] = []
        if blockers:
            row_blockers.extend(blockers)
        if setup not in LIVE_SETUP_ALLOWLIST:
            row_blockers.append("setup_shadow_only")
        if not bool(row.get("preclose_entry_ready")):
            row_blockers.append("preclose_entry_not_ready")
        if not bool(row.get("preflight_ready")) or str(row.get("runtime_execution_status") or "") != "now":
            row_blockers.append("runtime_preflight_not_ready")
        group_key = str(row.get("group_key") or "").strip()
        can_select = not row_blockers and selected_count < max(0, int(max_selected))
        if can_select and selected_by_group.get(group_key, 0) >= max(0, int(max_selected_per_group)):
            row_blockers.append("preclose_group_cap_reached")
            can_select = False
        if can_select:
            selected_count += 1
            selected_by_group[group_key] = selected_by_group.get(group_key, 0) + 1
        row["preclose_decision_id"] = decision_id
        row["preclose_rank"] = rank
        row["preclose_setup_eligible"] = setup in LIVE_SETUP_ALLOWLIST
        row["preclose_gate_status"] = (
            "selected"
            if can_select
            else "blocked"
            if blockers or setup in LIVE_SETUP_ALLOWLIST
            else "shadow"
        )
        row["preclose_gate_reasons"] = row_blockers
        row["preclose_selected"] = can_select
        decorated.append(row)

    status = "no_eligible" if not ranked else "blocked" if blockers else "ready"
    return {
        "strategy_id": STRATEGY_ID,
        "decision_id": decision_id,
        "session_date": session_date,
        "phase": "rerank",
        "status": status,
        "scheduled_at": f"{session_date}T14:40:00+09:00",
        "started_at": current.isoformat(timespec="seconds"),
        "finished_at": current.isoformat(timespec="seconds"),
        "deadline_at": f"{session_date}T15:15:00+09:00",
        "snapshot_path": "cache/latest_scan_preclose.json",
        "snapshot_scanned_at": snapshot_scanned_at,
        "snapshot_age_minutes": round(snapshot_age_seconds / 60.0, 2) if snapshot_age_seconds is not None else None,
        "price_as_of": max(
            (str(row.get("preclose_price_at") or "") for row in decorated),
            default=None,
        ),
        "universe_count": len(decorated),
        "live_price_count": live_price_count,
        "price_coverage_pct": price_coverage_pct,
        "quote_batch_size": max(0, int(quote_batch_size)),
        "ranked_count": len(decorated),
        "eligible_count": sum(1 for row in decorated if row.get("preclose_setup_eligible")),
        "selected_count": selected_count,
        "order_attempt_count": 0,
        "order_accepted_count": 0,
        "order_ids": [],
        "weights": dict(weights),
        "weights_hash": weights_hash,
        "scoring_version": str(scoring_version or ""),
        "runtime_commit": str(runtime_commit or ""),
        "blockers": blockers,
        "error": None,
        "outcome_due_session": None,
        "orders_allowed": bool(status == "ready" and selected_count > 0),
        "candidates": decorated,
    }


def save_preclose_rerank_decision(
    decision: dict[str, Any],
    *,
    root: str | Path = "cache/preclose_rerank",
) -> Path:
    session_date = str(decision.get("session_date") or "").strip()
    if not session_date:
        raise ValueError("preclose decision session_date is required")
    target = Path(root) / f"{session_date}.decision.json"
    save_json_dict(target, decision, module_name="preclose_current_price_rerank")
    return target
