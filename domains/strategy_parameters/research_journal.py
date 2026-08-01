from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


SCHEMA_ID = "kiwom.shared-account-research-journal.v1"
SCHEMA_VERSION = 2
CAPTURE_PHASES = frozenset({"premarket", "close"})
REQUIRED_SOURCE_KEYS = frozenset(
    {
        "account",
        "positions",
        "pending_orders",
        "shortterm_candidates",
        "longterm_candidates",
        "market_context",
        "overlay_state",
        "universe",
    }
)
_HEX = frozenset("0123456789abcdef")


class ResearchJournalValidationError(ValueError):
    def __init__(self, blockers: list[str]):
        self.blockers = sorted(set(str(item) for item in blockers if str(item)))
        super().__init__("; ".join(self.blockers) or "research journal capture is invalid")


def canonical_fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def membership_fingerprint(codes: list[str]) -> str:
    ordered = sorted(set(codes))
    return hashlib.sha256("\n".join(ordered).encode("ascii")).hexdigest()


def row_membership_fingerprint(rows: list[Mapping[str, Any]], *, key: str) -> str:
    tokens = [str(row.get(key) or "").strip() for row in rows]
    return canonical_fingerprint(sorted(tokens))


def _is_sha256(value: Any) -> bool:
    token = str(value or "").lower()
    return len(token) == 64 and all(character in _HEX for character in token)


def _aware_datetime(value: Any, field: str, blockers: list[str]) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or ""))
    except ValueError:
        blockers.append(f"{field}_invalid")
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        blockers.append(f"{field}_timezone_missing")
        return None
    return parsed


def _finite(value: Any, field: str, blockers: list[str]) -> float | None:
    if isinstance(value, bool):
        blockers.append(f"{field}_invalid")
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        blockers.append(f"{field}_invalid")
        return None
    if not math.isfinite(parsed):
        blockers.append(f"{field}_invalid")
        return None
    return parsed


def _mapping(value: Any, field: str, blockers: list[str]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        blockers.append(f"{field}_missing")
        return {}
    return deepcopy(dict(value))


def _rows(value: Any, field: str, blockers: list[str]) -> list[dict[str, Any]]:
    if not isinstance(value, list) or any(not isinstance(row, Mapping) for row in value):
        blockers.append(f"{field}_invalid")
        return []
    return [deepcopy(dict(row)) for row in value]


def _normalized_code(value: Any) -> str:
    token = str(value or "").strip()
    return token if len(token) == 6 and token.isdigit() else ""


def _validate_canonical_initial_overlay_state(
    value: Any,
    *,
    blockers: list[str],
    prefix: str,
) -> dict[str, Any]:
    state = _mapping(value, prefix, blockers)
    for field in ("source_session_date", "source_window_end"):
        try:
            datetime.strptime(str(state.get(field) or ""), "%Y-%m-%d")
        except ValueError:
            blockers.append(f"{prefix}_{field}_invalid")
    if not _is_sha256(state.get("source_entry_fingerprint")):
        blockers.append(f"{prefix}_source_entry_fingerprint_invalid")
    if state.get("bootstrap") is True:
        bootstrap_as_of = _aware_datetime(
            state.get("bootstrap_as_of"),
            f"{prefix}_bootstrap_as_of",
            blockers,
        )
        if (
            bootstrap_as_of is not None
            and bootstrap_as_of.date().isoformat()
            != str(state.get("source_session_date") or "")
        ):
            blockers.append(f"{prefix}_bootstrap_as_of_session_mismatch")
        if not _is_sha256(state.get("bootstrap_profile_fingerprint")):
            blockers.append(f"{prefix}_bootstrap_profile_fingerprint_invalid")
        bootstrap_source = _mapping(
            state.get("bootstrap_source"),
            f"{prefix}_bootstrap_source",
            blockers,
        )
        if (
            canonical_fingerprint(bootstrap_source)
            != state.get("bootstrap_source_fingerprint")
        ):
            blockers.append(f"{prefix}_bootstrap_source_fingerprint_mismatch")
        if (
            state.get("source_entry_fingerprint")
            != state.get("bootstrap_source_fingerprint")
        ):
            blockers.append(f"{prefix}_bootstrap_entry_source_mismatch")
    overlay = _mapping(state.get("overlay_state"), f"{prefix}_overlay_state", blockers)
    smoothed = _finite(
        overlay.get("smoothed_market_strength"),
        f"{prefix}_smoothed_market_strength",
        blockers,
    )
    if smoothed is not None and not 0.0 <= smoothed <= 100.0:
        blockers.append(f"{prefix}_smoothed_market_strength_out_of_range")
    shortterm = _mapping(
        overlay.get("shortterm"),
        f"{prefix}_shortterm",
        blockers,
    )
    longterm = _mapping(
        overlay.get("longterm"),
        f"{prefix}_longterm",
        blockers,
    )
    for field in (
        "minimum_total_score",
        "maximum_new_buys_per_day",
        "maximum_new_buys_per_cycle",
    ):
        if shortterm.get(field) is None:
            blockers.append(f"{prefix}_shortterm_{field}_missing")
    for field in ("minimum_score", "watch_score", "core_score", "add_score"):
        if longterm.get(field) is None:
            blockers.append(f"{prefix}_longterm_{field}_missing")
    declared = str(state.get("source_fingerprint") or "")
    body = deepcopy(state)
    body.pop("source_fingerprint", None)
    if declared != canonical_fingerprint(body):
        blockers.append(f"{prefix}_source_fingerprint_mismatch")
    return state


def _validate_replay_seed(
    value: Any,
    *,
    templates: Mapping[str, Any],
    blockers: list[str],
) -> dict[str, Any]:
    seed = _mapping(value, "replay_seed", blockers)
    if seed.get("status") != "ready":
        blockers.append("replay_seed_not_ready")
        blockers.extend(
            f"replay_seed_incomplete:{item}"
            for item in list(seed.get("blockers") or [])
            if str(item)
        )
    if seed.get("blockers") not in (None, []):
        blockers.append("replay_seed_blockers_present")
    initial_cash = _finite(seed.get("initial_cash"), "replay_seed_initial_cash", blockers)
    if initial_cash is not None and initial_cash < 0.0:
        blockers.append("replay_seed_initial_cash_negative")
    for field in (
        "initial_positions",
        "initial_pending_buys",
        "prior_committed_buys",
        "buy_orders",
    ):
        _rows(seed.get(field), f"replay_seed_{field}", blockers)
    if not _is_sha256(seed.get("prior_committed_session_membership_fingerprint")):
        blockers.append("replay_seed_prior_committed_membership_fingerprint_invalid")
    declared_template = str(seed.get("candidate_template_fingerprint") or "")
    if declared_template != canonical_fingerprint(templates):
        blockers.append("replay_seed_candidate_template_fingerprint_mismatch")
    policy = _mapping(seed.get("policy"), "replay_seed_policy", blockers)
    declared_policy = str(seed.get("policy_fingerprint") or "")
    if declared_policy != canonical_fingerprint(policy):
        blockers.append("replay_seed_policy_fingerprint_mismatch")
    caps = [
        _finite(policy.get(field), f"replay_seed_policy_{field}", blockers)
        for field in (
            "daily_committed_buy_cap",
            "rolling_5_session_committed_buy_cap",
            "rolling_20_session_committed_buy_cap",
        )
    ]
    if all(value is not None for value in caps) and not caps[0] <= caps[1] <= caps[2]:
        blockers.append("replay_seed_policy_caps_nonmonotonic")
    max_positions = _finite(
        policy.get("max_positions"),
        "replay_seed_policy_max_positions",
        blockers,
    )
    if (
        max_positions is not None
        and (max_positions <= 0 or not float(max_positions).is_integer())
    ):
        blockers.append("replay_seed_policy_max_positions_invalid")
    _validate_canonical_initial_overlay_state(
        seed.get("initial_overlay_state"),
        blockers=blockers,
        prefix="replay_seed_initial_overlay_state",
    )
    return seed


def _validate_universe_transition(
    value: Any,
    *,
    session_date: str,
    target_membership_fingerprint: str,
    captured_at: datetime | None,
    blockers: list[str],
    prefix: str,
) -> dict[str, Any]:
    transition = _mapping(value, prefix, blockers)
    source_session = str(transition.get("source_session_date") or "")
    target_session = str(transition.get("target_session_date") or "")
    if not source_session or not source_session < session_date:
        blockers.append(f"{prefix}_source_session_invalid")
    if target_session != session_date:
        blockers.append(f"{prefix}_target_session_mismatch")
    for field in (
        "source_membership_fingerprint",
        "target_membership_fingerprint",
        "source_window_fingerprint",
        "source_entry_fingerprint",
    ):
        if not _is_sha256(transition.get(field)):
            blockers.append(f"{prefix}_{field}_invalid")
    if (
        str(transition.get("target_membership_fingerprint") or "")
        != target_membership_fingerprint
    ):
        blockers.append(f"{prefix}_target_membership_mismatch")
    if transition.get("no_hindsight") is not True:
        blockers.append(f"{prefix}_no_hindsight_missing")
    observed = _aware_datetime(
        transition.get("observed_at"),
        f"{prefix}_observed_at",
        blockers,
    )
    if (
        captured_at is not None
        and observed is not None
        and observed.astimezone(timezone.utc) > captured_at.astimezone(timezone.utc)
    ):
        blockers.append(f"{prefix}_observed_after_capture")
    declared = str(transition.get("transition_fingerprint") or "")
    body = deepcopy(transition)
    body.pop("transition_fingerprint", None)
    if declared != canonical_fingerprint(body):
        blockers.append(f"{prefix}_fingerprint_mismatch")
    return transition


def _validate_account_replay_window(
    window: dict[str, Any],
    *,
    session_date: str,
    blockers: list[str],
) -> None:
    if window.get("status") != "complete":
        blockers.append("account_replay_window_not_complete")
    if str(window.get("session_date") or "") != session_date:
        blockers.append("account_replay_window_session_mismatch")
    if not _is_sha256(window.get("premarket_entry_fingerprint")):
        blockers.append("account_replay_window_premarket_fingerprint_invalid")
    for field in (
        "universe_membership_fingerprint",
        "start_universe_membership_fingerprint",
        "end_universe_membership_fingerprint",
        "start_position_membership_fingerprint",
        "end_position_membership_fingerprint",
        "start_pending_membership_fingerprint",
        "end_pending_membership_fingerprint",
        "start_position_state_fingerprint",
        "end_position_state_fingerprint",
        "start_pending_state_fingerprint",
        "end_pending_state_fingerprint",
        "candidate_template_fingerprint",
        "account_start_state_fingerprint",
        "account_end_state_fingerprint",
        "policy_fingerprint",
    ):
        if not _is_sha256(window.get(field)):
            blockers.append(f"account_replay_window_{field}_invalid")
    if window.get("universe_membership_fingerprint") != window.get(
        "start_universe_membership_fingerprint"
    ):
        blockers.append("account_replay_window_start_universe_fingerprint_mismatch")
    if window.get("universe_membership_fingerprint") != window.get(
        "end_universe_membership_fingerprint"
    ):
        blockers.append("account_replay_window_intraday_universe_changed")
    transition = window.get("universe_transition")
    if transition is not None:
        _validate_universe_transition(
            transition,
            session_date=session_date,
            target_membership_fingerprint=str(
                window.get("start_universe_membership_fingerprint") or ""
            ),
            captured_at=None,
            blockers=blockers,
            prefix="account_replay_window_universe_transition",
        )
    for field, fingerprint_field in (
        ("start_positions", "start_position_state_fingerprint"),
        ("end_positions", "end_position_state_fingerprint"),
        ("start_pending_buy_reservations", "start_pending_state_fingerprint"),
        ("end_pending_buy_reservations", "end_pending_state_fingerprint"),
    ):
        rows = _rows(
            window.get(field),
            f"account_replay_window_{field}",
            blockers,
        )
        if canonical_fingerprint(rows) != window.get(fingerprint_field):
            blockers.append(
                f"account_replay_window_{fingerprint_field}_mismatch"
            )
    _aware_datetime(window.get("window_start"), "account_replay_window_start", blockers)
    _aware_datetime(window.get("window_end"), "account_replay_window_end", blockers)
    for field in ("account_start", "account_end"):
        account = _mapping(window.get(field), f"account_replay_window_{field}", blockers)
        value = _finite(
            account.get("equity_krw"),
            f"account_replay_window_{field}_equity_krw",
            blockers,
        )
        if value is not None and value <= 0:
            blockers.append(f"account_replay_window_{field}_equity_nonpositive")
    if canonical_fingerprint(window.get("account_start")) != window.get(
        "account_start_state_fingerprint"
    ):
        blockers.append("account_replay_window_account_start_fingerprint_mismatch")
    if canonical_fingerprint(window.get("account_end")) != window.get(
        "account_end_state_fingerprint"
    ):
        blockers.append("account_replay_window_account_end_fingerprint_mismatch")

    outcomes = _rows(
        window.get("candidate_outcomes"),
        "account_replay_window_candidate_outcomes",
        blockers,
    )
    window_zero_proof = (
        window.get("candidate_scan_proof")
        if isinstance(window.get("candidate_scan_proof"), Mapping)
        else {}
    )
    window_templates = (
        window.get("candidate_order_templates")
        if isinstance(window.get("candidate_order_templates"), Mapping)
        else {}
    )
    zero_session_proven = all(
        not list(window_templates.get(lane) or [])
        and _complete_zero_candidate_proof_valid(
            window_zero_proof.get(lane),
            lane=lane,
            sources={
                f"{lane}_candidates": {
                    "fingerprint": (
                        window_zero_proof.get(lane, {}).get(
                            "response_fingerprint"
                        )
                        if isinstance(window_zero_proof.get(lane), Mapping)
                        else None
                    )
                }
            },
        )
        for lane in ("shortterm", "longterm")
    )
    if not outcomes and not zero_session_proven:
        blockers.append("account_replay_window_candidate_outcomes_zero")
    for index, row in enumerate(outcomes):
        if not _normalized_code(row.get("code")):
            blockers.append(f"account_replay_window_outcome_code_invalid:{index}")
        for field in ("open", "high", "low", "close"):
            value = _finite(
                row.get(field),
                f"account_replay_window_outcome_{field}:{index}",
                blockers,
            )
            if value is not None and value <= 0:
                blockers.append(
                    f"account_replay_window_outcome_{field}_nonpositive:{index}"
                )

    replay_input = _mapping(
        window.get("replay_input"),
        "account_replay_window_replay_input",
        blockers,
    )
    sessions = _rows(
        replay_input.get("sessions"),
        "account_replay_window_sessions",
        blockers,
    )
    if len(sessions) != 1 or str(sessions[0].get("date") or "") != session_date:
        blockers.append("account_replay_window_exact_session_missing")
    _rows(
        replay_input.get("prior_committed_buys"),
        "account_replay_window_prior_committed_buys",
        blockers,
    )
    _rows(
        sessions[0].get("pending_updates") if sessions else None,
        "account_replay_window_pending_updates",
        blockers,
    )
    if not isinstance(replay_input.get("policy"), Mapping):
        blockers.append("account_replay_window_policy_missing")
    elif canonical_fingerprint(replay_input.get("policy")) != window.get(
        "policy_fingerprint"
    ):
        blockers.append("account_replay_window_policy_fingerprint_mismatch")

    initial_overlay = _validate_canonical_initial_overlay_state(
        window.get("initial_overlay_state"),
        blockers=blockers,
        prefix="account_replay_window_initial_overlay_state",
    )
    prior_session = str(window.get("prior_session_date") or "")
    if not prior_session or not prior_session < session_date:
        blockers.append("account_replay_window_prior_session_invalid")
    if not (
        str(initial_overlay.get("source_session_date") or "")
        == str(initial_overlay.get("source_window_end") or "")
        == prior_session
    ):
        blockers.append("account_replay_window_overlay_provenance_mismatch")
    declared_window_fingerprint = str(window.get("window_fingerprint") or "")
    window_body = deepcopy(window)
    window_body.pop("window_fingerprint", None)
    if declared_window_fingerprint != canonical_fingerprint(window_body):
        blockers.append("account_replay_window_fingerprint_mismatch")


def _validate_sources(
    sources: dict[str, Any],
    *,
    captured_at: datetime | None,
    blockers: list[str],
) -> None:
    missing = sorted(REQUIRED_SOURCE_KEYS - set(sources))
    blockers.extend(f"source_fingerprint_missing:{key}" for key in missing)
    for key in sorted(REQUIRED_SOURCE_KEYS & set(sources)):
        item = sources.get(key)
        if not isinstance(item, Mapping):
            blockers.append(f"source_fingerprint_invalid:{key}")
            continue
        if not _is_sha256(item.get("fingerprint")):
            blockers.append(f"source_fingerprint_invalid:{key}")
        as_of = _aware_datetime(item.get("as_of"), f"source_as_of:{key}", blockers)
        maximum_age = _finite(
            item.get("maximum_age_seconds"),
            f"source_maximum_age_seconds:{key}",
            blockers,
        )
        if maximum_age is not None and maximum_age <= 0.0:
            blockers.append(f"source_maximum_age_seconds_nonpositive:{key}")
        if captured_at is not None and as_of is not None and maximum_age is not None:
            age = (captured_at.astimezone(timezone.utc) - as_of.astimezone(timezone.utc)).total_seconds()
            if age < -300.0:
                blockers.append(f"source_from_future:{key}")
            elif age > maximum_age:
                blockers.append(f"source_stale:{key}")


def _complete_zero_candidate_proof_valid(
    value: Any,
    *,
    lane: str,
    sources: Mapping[str, Any],
) -> bool:
    if not isinstance(value, Mapping):
        return False
    source_key = f"{lane}_candidates"
    source = sources.get(source_key)
    return bool(
        value.get("status") == "complete"
        and value.get("candidate_count") == 0
        and value.get("source_scan_complete") is True
        and int(value.get("source_universe_count") or 0) > 0
        and all(
            _is_sha256(value.get(field))
            for field in (
                "membership_fingerprint",
                "candidate_payload_fingerprint",
                "source_fingerprint",
                "contract_fingerprint",
                "response_fingerprint",
                "source_universe_membership_fingerprint",
                "source_scan_fingerprint",
            )
        )
        and isinstance(source, Mapping)
        and value.get("response_fingerprint") == source.get("fingerprint")
    )


def build_research_journal_entry(
    capture: Mapping[str, Any],
    *,
    now: datetime | None = None,
    maximum_capture_clock_skew_seconds: float = 300.0,
    require_close_replay_window: bool = True,
) -> dict[str, Any]:
    blockers: list[str] = []
    payload = deepcopy(dict(capture))
    collection_blockers = payload.get("collection_blockers")
    if collection_blockers not in (None, []):
        if not isinstance(collection_blockers, list):
            blockers.append("collection_blockers_invalid")
        else:
            blockers.extend(
                f"collection_incomplete:{str(item)}"
                for item in collection_blockers
                if str(item)
            )
    session_date = str(payload.get("session_date") or "")
    try:
        parsed_session = datetime.strptime(session_date, "%Y-%m-%d").date()
    except ValueError:
        parsed_session = None
        blockers.append("session_date_invalid")
    phase = str(payload.get("capture_phase") or "")
    if phase not in CAPTURE_PHASES:
        blockers.append("capture_phase_invalid")
    captured_at = _aware_datetime(payload.get("captured_at"), "captured_at", blockers)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if captured_at is not None:
        skew = abs(
            (
                current.astimezone(timezone.utc)
                - captured_at.astimezone(timezone.utc)
            ).total_seconds()
        )
        if skew > max(0.0, float(maximum_capture_clock_skew_seconds)):
            blockers.append("fabricated_or_backfilled_capture_time")
        if parsed_session is not None and captured_at.date() != parsed_session:
            blockers.append("session_date_capture_date_mismatch")

    sources = _mapping(payload.get("source_fingerprints"), "source_fingerprints", blockers)
    _validate_sources(sources, captured_at=captured_at, blockers=blockers)

    universe = _mapping(payload.get("universe_identity"), "universe_identity", blockers)
    universe_codes_raw = universe.get("codes")
    universe_codes = (
        [_normalized_code(code) for code in universe_codes_raw]
        if isinstance(universe_codes_raw, list)
        else []
    )
    if not universe_codes or any(not code for code in universe_codes):
        blockers.append("universe_codes_missing_or_invalid")
    if len(universe_codes) != len(set(universe_codes)):
        blockers.append("universe_codes_duplicate")
    declared_count = int(universe.get("count") or 0)
    if declared_count <= 0 or declared_count != len(universe_codes):
        blockers.append("universe_count_mismatch_or_zero")
    expected_membership_fingerprint = (
        membership_fingerprint(universe_codes) if universe_codes else None
    )
    if (
        expected_membership_fingerprint is None
        or universe.get("membership_fingerprint") != expected_membership_fingerprint
    ):
        blockers.append("universe_membership_fingerprint_mismatch")
    if payload.get("universe_transition") is not None:
        _validate_universe_transition(
            payload.get("universe_transition"),
            session_date=session_date,
            target_membership_fingerprint=str(
                universe.get("membership_fingerprint") or ""
            ),
            captured_at=captured_at,
            blockers=blockers,
            prefix="universe_transition",
        )

    account = _mapping(payload.get("account"), "account", blockers)
    equity = _finite(account.get("equity_krw"), "account_equity_krw", blockers)
    cash = _finite(account.get("cash_krw"), "account_cash_krw", blockers)
    if equity is not None and equity <= 0.0:
        blockers.append("account_equity_zero_or_negative")
    if cash is not None and cash < 0.0:
        blockers.append("account_cash_negative")
    if not str(account.get("source") or ""):
        blockers.append("account_source_missing")
    _aware_datetime(account.get("as_of"), "account_as_of", blockers)

    positions = _rows(payload.get("positions"), "positions", blockers)
    reservations = _rows(
        payload.get("pending_buy_reservations"),
        "pending_buy_reservations",
        blockers,
    )
    for index, row in enumerate(reservations):
        if str(row.get("side") or "").upper() != "BUY":
            blockers.append(f"pending_buy_reservation_side_invalid:{index}")
        if str(row.get("status") or "").upper() not in {
            "SUBMITTED",
            "PARTIAL",
            "ACCEPTED",
            "PENDING",
            "WORKING",
        }:
            blockers.append(f"pending_buy_reservation_status_invalid:{index}")
        notional = _finite(
            row.get("reserved_notional_krw"),
            f"pending_buy_reservation_notional:{index}",
            blockers,
        )
        if notional is not None and notional <= 0.0:
            blockers.append(f"pending_buy_reservation_notional_nonpositive:{index}")

    templates = _mapping(
        payload.get("candidate_order_templates"),
        "candidate_order_templates",
        blockers,
    )
    candidate_scan_proof = (
        payload.get("candidate_scan_proof")
        if isinstance(payload.get("candidate_scan_proof"), Mapping)
        else {}
    )
    allowed_codes = set(universe_codes)
    normalized_templates: dict[str, list[dict[str, Any]]] = {}
    for lane in ("shortterm", "longterm"):
        lane_rows = _rows(
            templates.get(lane),
            f"candidate_order_templates_{lane}",
            blockers,
        )
        if not lane_rows and not _complete_zero_candidate_proof_valid(
            candidate_scan_proof.get(lane),
            lane=lane,
            sources=sources,
        ):
            blockers.append(f"candidate_order_templates_{lane}_zero")
        seen: set[str] = set()
        for index, row in enumerate(lane_rows):
            if str(row.get("lane") or "") != lane:
                blockers.append(f"candidate_lane_mismatch:{lane}:{index}")
            code = _normalized_code(row.get("code"))
            if not code:
                blockers.append(f"candidate_code_invalid:{lane}:{index}")
            elif code not in allowed_codes:
                blockers.append(f"candidate_membership_mismatch:{lane}:{code}")
            elif code in seen:
                blockers.append(f"candidate_code_duplicate:{lane}:{code}")
            seen.add(code)
            if not isinstance(row.get("order_template"), Mapping):
                blockers.append(f"candidate_order_template_missing:{lane}:{index}")
        normalized_templates[lane] = lane_rows

    market = _mapping(payload.get("market_context"), "market_context", blockers)
    for field in (
        "market_risk_off_score",
        "breadth_weakness_score",
        "context_weakness_score",
    ):
        score = _finite(market.get(field), f"market_context_{field}", blockers)
        if score is not None and not 0.0 <= score <= 100.0:
            blockers.append(f"market_context_{field}_out_of_range")
    _aware_datetime(market.get("as_of"), "market_context_as_of", blockers)

    overlay = _mapping(payload.get("overlay_state"), "overlay_state", blockers)
    if not str(overlay.get("source") or ""):
        blockers.append("overlay_state_source_missing")
    if not _is_sha256(overlay.get("profile_fingerprint")):
        blockers.append("overlay_state_profile_fingerprint_invalid")
    smoothed = _finite(
        overlay.get("smoothed_market_strength"),
        "overlay_state_smoothed_market_strength",
        blockers,
    )
    if smoothed is not None and not 0.0 <= smoothed <= 100.0:
        blockers.append("overlay_state_smoothed_market_strength_out_of_range")
    _aware_datetime(overlay.get("as_of"), "overlay_state_as_of", blockers)
    for lane in ("shortterm", "longterm"):
        if not isinstance(overlay.get(lane), Mapping) or not overlay.get(lane):
            blockers.append(f"overlay_state_{lane}_missing")

    provenance = _mapping(payload.get("provenance"), "provenance", blockers)
    if (
        provenance.get("capture_mode") != "read_only"
        or provenance.get("broker_write_authority") is not False
        or provenance.get("orders_authorized") is not False
        or int(provenance.get("orders_submitted") or 0) != 0
    ):
        blockers.append("read_only_provenance_contract_violated")

    replay_seed = payload.get("replay_seed")
    if phase == "premarket":
        replay_seed = _validate_replay_seed(
            replay_seed,
            templates=normalized_templates,
            blockers=blockers,
        )
    replay_window = payload.get("account_replay_window")
    if phase == "close" and require_close_replay_window:
        replay_window = _mapping(
            replay_window,
            "account_replay_window",
            blockers,
        )
        _validate_account_replay_window(
            replay_window,
            session_date=session_date,
            blockers=blockers,
        )

    if blockers:
        raise ResearchJournalValidationError(blockers)

    body = {
        "schema": SCHEMA_ID,
        "schema_version": SCHEMA_VERSION,
        "session_date": session_date,
        "capture_phase": phase,
        "captured_at": captured_at.isoformat(timespec="seconds"),
        "status": "complete",
        "source_fingerprints": sources,
        "universe_identity": {
            **universe,
            "count": len(universe_codes),
            "codes": universe_codes,
            "membership_fingerprint": expected_membership_fingerprint,
        },
        "account": account,
        "positions": positions,
        "pending_buy_reservations": reservations,
        "candidate_order_templates": normalized_templates,
        "candidate_scan_proof": deepcopy(dict(candidate_scan_proof)),
        "market_context": market,
        "overlay_state": overlay,
        **({"replay_seed": deepcopy(replay_seed)} if phase == "premarket" else {}),
        **(
            {"account_replay_window": deepcopy(replay_window)}
            if phase == "close" and require_close_replay_window
            else {}
        ),
        "provenance": provenance,
        "completeness": {
            "complete": True,
            "blockers": [],
            "position_count": len(positions),
            "pending_buy_reservation_count": len(reservations),
            "shortterm_candidate_count": len(normalized_templates["shortterm"]),
            "longterm_candidate_count": len(normalized_templates["longterm"]),
        },
    }
    body["entry_fingerprint"] = canonical_fingerprint(body)
    return body


def canonical_journal_path(
    journal_root: str | Path,
    *,
    session_date: str,
    capture_phase: str,
) -> Path:
    if capture_phase not in CAPTURE_PHASES:
        raise ValueError("capture_phase must be premarket or close")
    return Path(journal_root) / session_date / f"{capture_phase}.json"


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(dict(payload), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _diagnostic_path(
    journal_root: Path,
    *,
    session_date: str,
    capture_phase: str,
    captured_at: str,
) -> Path:
    token = "".join(character for character in captured_at if character.isdigit())[:14]
    token = token or datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return journal_root / "diagnostics" / f"{session_date}.{capture_phase}.{token}.json"


def _read_immutable_premarket_entry(
    journal_root: Path,
    *,
    session_date: str,
) -> dict[str, Any]:
    path = canonical_journal_path(
        journal_root,
        session_date=session_date,
        capture_phase="premarket",
    )
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ResearchJournalValidationError(
            ["account_replay_premarket_anchor_missing_or_unreadable"]
        ) from exc
    if not isinstance(value, dict) or value.get("status") != "complete":
        raise ResearchJournalValidationError(
            ["account_replay_premarket_anchor_incomplete"]
        )
    declared = str(value.get("entry_fingerprint") or "")
    body = deepcopy(value)
    body.pop("entry_fingerprint", None)
    if declared != canonical_fingerprint(body):
        raise ResearchJournalValidationError(
            ["account_replay_premarket_anchor_fingerprint_mismatch"]
        )
    return value


def _compose_close_replay_window(
    capture: Mapping[str, Any],
    *,
    premarket: Mapping[str, Any],
) -> dict[str, Any]:
    blockers: list[str] = []
    blockers.extend(
        f"collection_incomplete:{item}"
        for item in list(capture.get("collection_blockers") or [])
    )
    session_date = str(capture.get("session_date") or "")
    if str(premarket.get("session_date") or "") != session_date:
        blockers.append("account_replay_premarket_session_mismatch")
    seed = _mapping(premarket.get("replay_seed"), "replay_seed", blockers)
    if seed.get("status") != "ready":
        blockers.extend(
            f"account_replay_seed_incomplete:{item}"
            for item in list(seed.get("blockers") or ["unknown"])
        )
    evidence = _mapping(
        capture.get("close_replay_evidence"),
        "close_replay_evidence",
        blockers,
    )
    bars = _rows(evidence.get("session_bars"), "close_replay_session_bars", blockers)
    pending_updates = _rows(
        evidence.get("pending_updates"),
        "close_replay_pending_updates",
        blockers,
    )
    if evidence.get("blockers") not in (None, []):
        blockers.extend(
            f"close_replay_incomplete:{item}"
            for item in list(evidence.get("blockers") or [])
        )

    templates = premarket.get("candidate_order_templates")
    if not isinstance(templates, Mapping):
        templates = {}
        blockers.append("premarket_candidate_order_templates_missing")
    template_rows = [
        dict(row)
        for lane in ("shortterm", "longterm")
        for row in list(templates.get(lane) or [])
        if isinstance(row, Mapping)
    ]
    initial_positions = _rows(
        seed.get("initial_positions"),
        "replay_seed_initial_positions",
        blockers,
    )
    initial_pending = _rows(
        seed.get("initial_pending_buys"),
        "replay_seed_initial_pending_buys",
        blockers,
    )
    if membership_fingerprint(
        [_normalized_code(row.get("code")) for row in initial_positions]
    ) != membership_fingerprint(
        [_normalized_code(row.get("code")) for row in list(premarket.get("positions") or [])]
    ):
        blockers.append("replay_seed_initial_position_membership_mismatch")
    if row_membership_fingerprint(
        initial_pending,
        key="order_id",
    ) != row_membership_fingerprint(
        list(premarket.get("pending_buy_reservations") or []),
        key="order_id",
    ):
        blockers.append("replay_seed_initial_pending_membership_mismatch")
    prior_committed = _rows(
        seed.get("prior_committed_buys"),
        "replay_seed_prior_committed_buys",
        blockers,
    )
    buy_orders = _rows(
        seed.get("buy_orders"),
        "replay_seed_buy_orders",
        blockers,
    )
    policy = _mapping(seed.get("policy"), "replay_seed_policy", blockers)
    initial_overlay = _mapping(
        seed.get("initial_overlay_state"),
        "replay_seed_initial_overlay_state",
        blockers,
    )
    initial_cash = _finite(seed.get("initial_cash"), "replay_seed_initial_cash", blockers)
    if initial_cash is not None and initial_cash < 0:
        blockers.append("replay_seed_initial_cash_negative")

    required_bar_codes = {
        _normalized_code(row.get("code"))
        for row in [*template_rows, *initial_positions, *initial_pending]
    }
    required_bar_codes.discard("")
    bar_codes = [_normalized_code(row.get("code")) for row in bars]
    if any(not code for code in bar_codes) or len(bar_codes) != len(set(bar_codes)):
        blockers.append("close_replay_bar_membership_invalid")
    missing_bars = sorted(required_bar_codes - set(bar_codes))
    blockers.extend(f"close_replay_bar_missing:{code}" for code in missing_bars)

    replay_input = {
        "initial_cash": initial_cash,
        "initial_positions": initial_positions,
        "initial_pending_buys": initial_pending,
        "prior_committed_buys": prior_committed,
        "sessions": [
            {
                "date": session_date,
                "bars": bars,
                "pending_updates": pending_updates,
                "buy_orders": buy_orders,
            }
        ],
        "policy": policy,
    }
    if not blockers:
        from domains.strategy_parameters.account_ledger_replay import (
            AccountLedgerReplayPolicy,
            replay_account_ledger,
        )

        try:
            replay_result = replay_account_ledger(
                initial_cash=float(initial_cash),
                initial_positions=initial_positions,
                initial_pending_buys=initial_pending,
                prior_committed_buys=prior_committed,
                sessions=replay_input["sessions"],
                policy=AccountLedgerReplayPolicy(**policy),
            )
        except (TypeError, ValueError) as exc:
            blockers.append(
                f"account_replay_contract_invalid:{type(exc).__name__}"
            )
        else:
            blockers.extend(
                f"account_replay_incomplete:{item}"
                for item in list(replay_result.get("blockers") or [])
            )
            if replay_result.get("completeness") is not True and not replay_result.get(
                "blockers"
            ):
                blockers.append("account_replay_incomplete:unknown")
    if blockers:
        raise ResearchJournalValidationError(blockers)

    start_positions = list(premarket.get("positions") or [])
    end_positions = list(capture.get("positions") or [])
    start_pending = list(premarket.get("pending_buy_reservations") or [])
    end_pending = list(capture.get("pending_buy_reservations") or [])
    window = {
        "status": "complete",
        "session_date": session_date,
        "prior_session_date": str(initial_overlay.get("source_session_date") or ""),
        "window_start": premarket.get("captured_at"),
        "window_end": capture.get("captured_at"),
        "premarket_entry_fingerprint": premarket.get("entry_fingerprint"),
        "premarket_source_fingerprints_fingerprint": canonical_fingerprint(
            premarket.get("source_fingerprints")
        ),
        "universe_membership_fingerprint": premarket.get(
            "universe_identity", {}
        ).get("membership_fingerprint"),
        "start_universe_membership_fingerprint": premarket.get(
            "universe_identity", {}
        ).get("membership_fingerprint"),
        "end_universe_membership_fingerprint": capture.get(
            "universe_identity", {}
        ).get("membership_fingerprint"),
        **(
            {"universe_transition": deepcopy(premarket.get("universe_transition"))}
            if isinstance(premarket.get("universe_transition"), Mapping)
            else {}
        ),
        "start_position_membership_fingerprint": membership_fingerprint(
            [_normalized_code(row.get("code")) for row in start_positions]
        ),
        "end_position_membership_fingerprint": membership_fingerprint(
            [_normalized_code(row.get("code")) for row in end_positions]
        ),
        "start_pending_membership_fingerprint": row_membership_fingerprint(
            start_pending,
            key="order_id",
        ),
        "end_pending_membership_fingerprint": row_membership_fingerprint(
            end_pending,
            key="order_id",
        ),
        "start_position_state_fingerprint": canonical_fingerprint(start_positions),
        "end_position_state_fingerprint": canonical_fingerprint(end_positions),
        "start_pending_state_fingerprint": canonical_fingerprint(start_pending),
        "end_pending_state_fingerprint": canonical_fingerprint(end_pending),
        "candidate_template_fingerprint": canonical_fingerprint(templates),
        "account_start": deepcopy(premarket.get("account")),
        "account_end": deepcopy(capture.get("account")),
        "account_start_state_fingerprint": canonical_fingerprint(
            premarket.get("account")
        ),
        "account_end_state_fingerprint": canonical_fingerprint(
            capture.get("account")
        ),
        "start_positions": deepcopy(start_positions),
        "end_positions": deepcopy(end_positions),
        "start_pending_buy_reservations": deepcopy(start_pending),
        "end_pending_buy_reservations": deepcopy(end_pending),
        "candidate_order_templates": deepcopy(templates),
        "candidate_scan_proof": deepcopy(
            premarket.get("candidate_scan_proof") or {}
        ),
        "candidate_outcomes": bars,
        "pending_updates": pending_updates,
        "prior_committed": prior_committed,
        "policy": policy,
        "policy_fingerprint": canonical_fingerprint(policy),
        "initial_overlay_state": initial_overlay,
        "replay_input": replay_input,
    }
    window["window_fingerprint"] = canonical_fingerprint(window)
    return window


def produce_research_journal_capture(
    capture: Mapping[str, Any],
    *,
    journal_root: str | Path,
    now: datetime | None = None,
) -> dict[str, Any]:
    root = Path(journal_root)
    session_date = str(capture.get("session_date") or "invalid-session")
    phase = str(capture.get("capture_phase") or "invalid-phase")
    captured_at = str(capture.get("captured_at") or "")
    try:
        prepared = deepcopy(dict(capture))
        if phase == "close":
            # Preserve source/completeness blockers before consulting the
            # separate immutable premarket anchor.
            build_research_journal_entry(
                prepared,
                now=now,
                require_close_replay_window=False,
            )
            premarket = _read_immutable_premarket_entry(
                root,
                session_date=session_date,
            )
            prepared["account_replay_window"] = _compose_close_replay_window(
                prepared,
                premarket=premarket,
            )
        entry = build_research_journal_entry(prepared, now=now)
        target = canonical_journal_path(
            root,
            session_date=entry["session_date"],
            capture_phase=entry["capture_phase"],
        )
        if target.is_file():
            try:
                existing = json.loads(target.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"existing research journal is unreadable: {target}") from exc
            if not isinstance(existing, dict) or existing.get("entry_fingerprint") != entry["entry_fingerprint"]:
                raise FileExistsError(
                    "research journal session/phase already has a different immutable capture"
                )
            return {
                "ok": True,
                "status": "complete",
                "persistence": "reused",
                "path": str(target),
                "entry_fingerprint": entry["entry_fingerprint"],
            }
        _write_json_atomic(target, entry)
        return {
            "ok": True,
            "status": "complete",
            "persistence": "written",
            "path": str(target),
            "entry_fingerprint": entry["entry_fingerprint"],
        }
    except ResearchJournalValidationError as exc:
        diagnostic = {
            "schema": SCHEMA_ID,
            "schema_version": SCHEMA_VERSION,
            "status": "rejected",
            "session_date": session_date,
            "capture_phase": phase,
            "captured_at": captured_at or None,
            "blockers": exc.blockers,
            "input_fingerprint": canonical_fingerprint(dict(capture)),
            "canonical_file_created": False,
        }
        diagnostic_path = _diagnostic_path(
            root,
            session_date=session_date,
            capture_phase=phase,
            captured_at=captured_at,
        )
        _write_json_atomic(diagnostic_path, diagnostic)
        return {
            "ok": False,
            "status": "rejected",
            "blockers": exc.blockers,
            "diagnostic_path": str(diagnostic_path),
            "canonical_file_created": False,
        }


__all__ = [
    "CAPTURE_PHASES",
    "REQUIRED_SOURCE_KEYS",
    "ResearchJournalValidationError",
    "SCHEMA_ID",
    "SCHEMA_VERSION",
    "build_research_journal_entry",
    "canonical_fingerprint",
    "canonical_journal_path",
    "membership_fingerprint",
    "produce_research_journal_capture",
]
