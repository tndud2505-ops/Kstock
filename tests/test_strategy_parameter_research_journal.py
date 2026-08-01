from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from domains.strategy_parameters.research_journal import (
    canonical_fingerprint,
    membership_fingerprint,
    produce_research_journal_capture,
)
from domains.strategy_parameters.evaluation_harness import (
    evaluate_shared_deployment_profile,
)
from domains.strategy_parameters.profile_search import (
    build_default_allocation_profile,
    build_default_longterm_profile,
    build_default_shortterm_profile,
)
from scripts.build_trading_parameter_harness_input import (
    _shared_account_replay_evidence_from_path,
)
from scripts.run_linux_trading_scheduler import _candidate_templates


KST = timezone(timedelta(hours=9))


def _capture(now: datetime) -> dict:
    codes = ["000660", "005930"]
    as_of = now.isoformat(timespec="seconds")
    source_payloads = {
        "account": {"equity": 20_000_000},
        "positions": [{"code": "005930"}],
        "pending_orders": [{"code": "000660", "side": "BUY"}],
        "shortterm_candidates": [{"code": "005930"}],
        "longterm_candidates": [{"code": "000660"}],
        "market_context": {"risk": 30},
        "overlay_state": {"strength": 55},
        "universe": codes,
    }
    capture = {
        "session_date": now.date().isoformat(),
        "capture_phase": "premarket",
        "captured_at": as_of,
        "source_fingerprints": {
            key: {
                "fingerprint": canonical_fingerprint(value),
                "as_of": as_of,
                "maximum_age_seconds": 300,
            }
            for key, value in source_payloads.items()
        },
        "universe_identity": {
            "count": len(codes),
            "codes": codes,
            "membership_fingerprint": membership_fingerprint(codes),
            "source": "fixture",
        },
        "account": {
            "equity_krw": 20_000_000,
            "cash_krw": 5_000_000,
            "as_of": as_of,
            "source": "read_only_fixture",
        },
        "positions": [
            {
                "code": "005930",
                "qty": 10,
                "avg_price": 70_000,
                "strategy_scope": "shortterm",
            }
        ],
        "pending_buy_reservations": [
            {
                "order_id": "pending-1",
                "code": "000660",
                "side": "BUY",
                "status": "SUBMITTED",
                "quantity": 1,
                "limit_price": 190_000,
                "reserved_notional_krw": 190_000,
                "strategy_scope": "longterm",
            }
        ],
        "candidate_order_templates": {
            "shortterm": [
                {
                    "lane": "shortterm",
                    "code": "005930",
                    "score": 67,
                    "order_template": {
                        "entry_min": 69_000,
                        "entry_max": 71_000,
                        "stop_loss": 66_000,
                    },
                    "candidate": {"code": "005930", "total_score": 67},
                }
            ],
            "longterm": [
                {
                    "lane": "longterm",
                    "code": "000660",
                    "score": 75,
                    "order_template": {"action": "BUY", "qty": 1},
                    "candidate": {"code": "000660", "score": 75},
                }
            ],
        },
        "market_context": {
            "market_risk_off_score": 30,
            "breadth_weakness_score": 40,
            "context_weakness_score": 20,
            "as_of": as_of,
        },
        "overlay_state": {
            "source": "verified_prior_session_policy",
            "profile_fingerprint": "a" * 64,
            "smoothed_market_strength": 55,
            "shortterm": {"minimum_total_score": 54},
            "longterm": {"minimum_score": 58},
            "as_of": as_of,
        },
        "provenance": {
            "capture_mode": "read_only",
            "broker_write_authority": False,
            "orders_authorized": False,
            "orders_submitted": 0,
            "fabricated_backfill": False,
        },
        "collection_blockers": [],
    }
    prior_session = (now.date() - timedelta(days=1)).isoformat()
    initial_overlay = {
        "source_session_date": prior_session,
        "source_window_end": prior_session,
        "source_entry_fingerprint": "b" * 64,
        "overlay_state": {
            "smoothed_market_strength": 55,
            "shortterm": {
                "minimum_total_score": 54,
                "maximum_new_buys_per_day": 2,
                "maximum_new_buys_per_cycle": 1,
            },
            "longterm": {
                "minimum_score": 58,
                "watch_score": 62,
                "core_score": 68,
                "add_score": 72,
            },
        },
    }
    initial_overlay["source_fingerprint"] = canonical_fingerprint(initial_overlay)
    policy = {
        "max_positions": 10,
        "daily_committed_buy_cap": 1_000_000,
        "rolling_5_session_committed_buy_cap": 3_000_000,
        "rolling_20_session_committed_buy_cap": 5_000_000,
        "buy_cost_bps": 0,
        "sell_cost_bps": 0,
        "target_1_sell_fraction": 0.5,
    }
    capture["replay_seed"] = {
        "status": "ready",
        "blockers": [],
            "initial_cash": 5_000_000,
        "initial_positions": [
            {
                "code": "005930",
                "quantity": 10,
                "avg_price": 70_000,
                "stop_loss": 66_000,
                "target_1": 75_000,
                "target_2": 80_000,
                "trailing_stop_pct": 5,
                "max_holding_sessions": 10,
                "opened_on": prior_session,
                "holding_sessions": 1,
                "highest_price": 72_000,
            }
        ],
        "initial_pending_buys": [
            {
                "order_id": "pending-1",
                "code": "000660",
                "quantity": 1,
                "limit_price": 190_000,
                "submitted_on": prior_session,
                "status": "pending",
                "stop_loss": 180_000,
                "target_1": 205_000,
                "target_2": 220_000,
                "trailing_stop_pct": 5,
                "max_holding_sessions": 20,
            }
        ],
        "prior_committed_buys": [{"date": prior_session, "amount": 0}],
        "prior_committed_session_membership_fingerprint": canonical_fingerprint(
            [prior_session]
        ),
        "buy_orders": [],
        "candidate_template_fingerprint": canonical_fingerprint(
            capture["candidate_order_templates"]
        ),
        "policy": policy,
        "policy_fingerprint": canonical_fingerprint(policy),
        "initial_overlay_state": initial_overlay,
    }
    return capture


def test_complete_capture_is_atomic_and_session_phase_idempotent(tmp_path: Path) -> None:
    now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    capture = _capture(now)

    first = produce_research_journal_capture(capture, journal_root=tmp_path, now=now)
    second = produce_research_journal_capture(capture, journal_root=tmp_path, now=now)

    assert first["ok"] is True
    assert first["status"] == "complete"
    assert first["persistence"] == "written"
    assert second["status"] == "complete"
    assert second["persistence"] == "reused"
    target = tmp_path / "2026-08-03" / "premarket.json"
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["status"] == "complete"
    assert payload["account"]["equity_krw"] == 20_000_000
    assert payload["completeness"]["shortterm_candidate_count"] == 1
    assert payload["completeness"]["longterm_candidate_count"] == 1
    assert not list(target.parent.glob(".*.tmp"))


def test_complete_zero_short_and_long_scan_is_valid_no_trade_session(
    tmp_path: Path,
) -> None:
    premarket_now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    premarket = _capture(premarket_now)
    premarket["positions"] = []
    premarket["pending_buy_reservations"] = []
    premarket["candidate_order_templates"] = {
        "shortterm": [],
        "longterm": [],
    }
    premarket["replay_seed"].update(
        {
            "initial_positions": [],
            "initial_pending_buys": [],
            "buy_orders": [],
            "candidate_template_fingerprint": canonical_fingerprint(
                premarket["candidate_order_templates"]
            ),
        }
    )
    proof: dict[str, dict] = {}
    for lane in ("shortterm", "longterm"):
        response_fingerprint = premarket["source_fingerprints"][
            f"{lane}_candidates"
        ]["fingerprint"]
        proof[lane] = {
            "status": "complete",
            "candidate_count": 0,
            "membership_fingerprint": membership_fingerprint([]),
            "candidate_payload_fingerprint": canonical_fingerprint([]),
            "source_fingerprint": "a" * 64,
            "contract_fingerprint": "b" * 64,
            "response_fingerprint": response_fingerprint,
            "source_scan_complete": True,
            "source_universe_count": 2,
            "source_universe_membership_fingerprint": membership_fingerprint(
                ["000660", "005930"]
            ),
            "source_scan_fingerprint": "c" * 64,
        }
    premarket["candidate_scan_proof"] = proof

    first = produce_research_journal_capture(
        premarket,
        journal_root=tmp_path,
        now=premarket_now,
    )
    assert first["ok"] is True

    close_now = datetime(2026, 8, 3, 18, 10, tzinfo=KST)
    close = deepcopy(premarket)
    close["capture_phase"] = "close"
    close["captured_at"] = close_now.isoformat(timespec="seconds")
    close.pop("replay_seed")
    for source in close["source_fingerprints"].values():
        source["as_of"] = close["captured_at"]
    close["account"]["as_of"] = close["captured_at"]
    close["market_context"]["as_of"] = close["captured_at"]
    close["overlay_state"]["as_of"] = close["captured_at"]
    close["close_replay_evidence"] = {
        "session_bars": [],
        "pending_updates": [],
        "blockers": [],
    }

    result = produce_research_journal_capture(
        close,
        journal_root=tmp_path,
        now=close_now,
    )
    assert result["ok"] is True
    payload = json.loads(
        (tmp_path / "2026-08-03" / "close.json").read_text(encoding="utf-8")
    )
    window = payload["account_replay_window"]
    assert window["candidate_outcomes"] == []
    assert window["replay_input"]["sessions"][0]["buy_orders"] == []
    assert window["candidate_scan_proof"] == proof


@pytest.mark.parametrize(
    "break_seed,expected_blocker",
    [
        (
            lambda seed: seed.update(
                {"status": "incomplete", "blockers": ["account_snapshot_stale"]}
            ),
            "replay_seed_not_ready",
        ),
        (
            lambda seed: seed.pop("policy_fingerprint"),
            "replay_seed_policy_fingerprint_mismatch",
        ),
    ],
)
def test_incomplete_seed_writes_diagnostic_then_same_session_can_recover(
    tmp_path: Path,
    break_seed,
    expected_blocker: str,
) -> None:
    now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    valid = _capture(now)
    broken = deepcopy(valid)
    break_seed(broken["replay_seed"])

    rejected = produce_research_journal_capture(
        broken,
        journal_root=tmp_path,
        now=now,
    )

    assert rejected["ok"] is False
    assert expected_blocker in rejected["blockers"]
    canonical = tmp_path / "2026-08-03" / "premarket.json"
    assert canonical.exists() is False

    recovered = produce_research_journal_capture(
        valid,
        journal_root=tmp_path,
        now=now,
    )
    assert recovered["ok"] is True
    assert recovered["status"] == "complete"
    assert recovered["persistence"] == "written"
    assert canonical.is_file()


def test_premarket_universe_transition_requires_exact_no_hindsight_fingerprint(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    capture = _capture(now)
    transition = {
        "source_session_date": "2026-07-31",
        "target_session_date": "2026-08-03",
        "source_membership_fingerprint": "a" * 64,
        "target_membership_fingerprint": capture["universe_identity"][
            "membership_fingerprint"
        ],
        "source_window_fingerprint": "b" * 64,
        "source_entry_fingerprint": "c" * 64,
        "observed_at": capture["captured_at"],
        "no_hindsight": True,
    }
    transition["transition_fingerprint"] = canonical_fingerprint(transition)
    capture["universe_transition"] = transition

    accepted = produce_research_journal_capture(
        capture,
        journal_root=tmp_path / "accepted",
        now=now,
    )
    assert accepted["ok"] is True
    assert accepted["status"] == "complete"

    tampered = deepcopy(capture)
    tampered["universe_transition"]["target_membership_fingerprint"] = "d" * 64
    rejected = produce_research_journal_capture(
        tampered,
        journal_root=tmp_path / "rejected",
        now=now,
    )
    assert rejected["ok"] is False
    assert "universe_transition_target_membership_mismatch" in rejected["blockers"]
    assert "universe_transition_fingerprint_mismatch" in rejected["blockers"]


def test_different_capture_cannot_overwrite_immutable_session_phase(tmp_path: Path) -> None:
    now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    first = _capture(now)
    changed = deepcopy(first)
    changed["account"]["cash_krw"] = 4_000_000
    changed["source_fingerprints"]["account"]["fingerprint"] = canonical_fingerprint(
        changed["account"]
    )
    produce_research_journal_capture(first, journal_root=tmp_path, now=now)

    with pytest.raises(FileExistsError):
        produce_research_journal_capture(changed, journal_root=tmp_path, now=now)

    persisted = json.loads(
        (tmp_path / "2026-08-03" / "premarket.json").read_text(encoding="utf-8")
    )
    assert persisted["account"]["cash_krw"] == 5_000_000


@pytest.mark.parametrize(
    "mutate,expected_blocker",
    [
        (
            lambda capture: capture["account"].update({"equity_krw": 0}),
            "account_equity_zero_or_negative",
        ),
        (
            lambda capture: capture["universe_identity"].update(
                {"membership_fingerprint": "f" * 64}
            ),
            "universe_membership_fingerprint_mismatch",
        ),
        (
            lambda capture: capture["candidate_order_templates"].update(
                {"longterm": []}
            ),
            "candidate_order_templates_longterm_zero",
        ),
    ],
)
def test_zero_incomplete_or_membership_mismatch_never_creates_canonical(
    tmp_path: Path,
    mutate,
    expected_blocker: str,
) -> None:
    now = datetime(2026, 8, 3, 18, 10, tzinfo=KST)
    capture = _capture(now)
    capture["capture_phase"] = "close"
    mutate(capture)

    result = produce_research_journal_capture(capture, journal_root=tmp_path, now=now)

    assert result["ok"] is False
    assert expected_blocker in result["blockers"]
    assert not (tmp_path / "2026-08-03" / "close.json").exists()
    diagnostic = json.loads(Path(result["diagnostic_path"]).read_text(encoding="utf-8"))
    assert diagnostic["canonical_file_created"] is False
    assert diagnostic["status"] == "rejected"


def test_stale_or_backfilled_capture_is_rejected_without_success_marker(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 8, 3, 18, 10, tzinfo=KST)
    capture = _capture(now - timedelta(days=1))
    capture["capture_phase"] = "close"

    result = produce_research_journal_capture(capture, journal_root=tmp_path, now=now)

    assert result["ok"] is False
    assert "fabricated_or_backfilled_capture_time" in result["blockers"]
    assert not (tmp_path / capture["session_date"] / "close.json").exists()


def test_collection_blocker_prevents_canonical_even_when_fields_are_present(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    capture = _capture(now)
    capture["collection_blockers"] = ["gateway_account_snapshot_stale"]

    result = produce_research_journal_capture(capture, journal_root=tmp_path, now=now)

    assert result["ok"] is False
    assert "collection_incomplete:gateway_account_snapshot_stale" in result["blockers"]
    assert not (tmp_path / "2026-08-03" / "premarket.json").exists()


def test_close_builds_exact_replay_window_from_immutable_premarket_anchor(
    tmp_path: Path,
) -> None:
    premarket_now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    premarket = _capture(premarket_now)
    premarket["positions"] = []
    premarket["pending_buy_reservations"] = []
    premarket["candidate_order_templates"] = {
        "shortterm": _candidate_templates(
            [
                {
                    "code": "005930",
                    "runtime_execution_status": "NOW",
                    "trade_side": "LONG",
                    "total_score": 67,
                    "trade_plan": {
                        "entry_min": 69_000,
                        "entry_max": 71_000,
                        "stop_loss": 66_000,
                    },
                }
            ],
            lane="shortterm",
        ),
        "longterm": _candidate_templates(
            [{"code": "000660", "score": 75}],
            lane="longterm",
            longterm_actions={"000660": {"action": "BUY", "qty": 1}},
        ),
    }
    initial_overlay = {
        "source_session_date": "2026-07-31",
        "source_window_end": "2026-07-31",
        "source_entry_fingerprint": "b" * 64,
        "overlay_state": {
            "smoothed_market_strength": 50,
            "shortterm": {
                "minimum_total_score": 54,
                "maximum_new_buys_per_day": 2,
                "maximum_new_buys_per_cycle": 1,
            },
            "longterm": {
                "minimum_score": 58,
                "watch_score": 62,
                "core_score": 68,
                "add_score": 72,
            },
        },
    }
    initial_overlay["source_fingerprint"] = canonical_fingerprint(initial_overlay)
    policy = {
        "max_positions": 10,
        "daily_committed_buy_cap": 1_000_000,
        "rolling_5_session_committed_buy_cap": 3_000_000,
        "rolling_20_session_committed_buy_cap": 5_000_000,
        "buy_cost_bps": 0,
        "sell_cost_bps": 0,
        "target_1_sell_fraction": 0.5,
    }
    premarket["replay_seed"] = {
        "status": "ready",
        "blockers": [],
        "initial_cash": 20_000_000,
        "initial_positions": [],
        "initial_pending_buys": [],
        "prior_committed_buys": [{"date": "2026-07-31", "amount": 0}],
        "prior_committed_session_membership_fingerprint": canonical_fingerprint(
            ["2026-07-31"]
        ),
        "buy_orders": [],
        "candidate_template_fingerprint": canonical_fingerprint(
            premarket["candidate_order_templates"]
        ),
        "policy": policy,
        "policy_fingerprint": canonical_fingerprint(policy),
        "initial_overlay_state": initial_overlay,
    }
    first = produce_research_journal_capture(
        premarket,
        journal_root=tmp_path,
        now=premarket_now,
    )
    assert first["ok"] is True
    premarket_path = tmp_path / "2026-08-03" / "premarket.json"
    premarket_bytes = premarket_path.read_bytes()

    close_now = datetime(2026, 8, 3, 18, 10, tzinfo=KST)
    close = deepcopy(premarket)
    close["capture_phase"] = "close"
    close["captured_at"] = close_now.isoformat(timespec="seconds")
    close.pop("replay_seed")
    for source in close["source_fingerprints"].values():
        source["as_of"] = close["captured_at"]
    close["account"]["as_of"] = close["captured_at"]
    close["market_context"]["as_of"] = close["captured_at"]
    close["overlay_state"]["as_of"] = close["captured_at"]
    close["close_replay_evidence"] = {
        "session_bars": [
            {"code": "005930", "open": 70_000, "high": 73_000, "low": 69_000, "close": 72_000},
            {"code": "000660", "open": 19_000, "high": 19_500, "low": 18_800, "close": 19_400},
        ],
        "pending_updates": [],
        "blockers": [],
    }

    result = produce_research_journal_capture(
        close,
        journal_root=tmp_path,
        now=close_now,
    )

    assert result["ok"] is True
    assert premarket_path.read_bytes() == premarket_bytes
    payload = json.loads(
        (tmp_path / "2026-08-03" / "close.json").read_text(encoding="utf-8")
    )
    window = payload["account_replay_window"]
    assert window["status"] == "complete"
    assert window["premarket_entry_fingerprint"] == first["entry_fingerprint"]
    assert window["replay_input"]["sessions"][0]["date"] == "2026-08-03"
    assert len(window["candidate_outcomes"]) == 2
    assert window["start_position_state_fingerprint"] == canonical_fingerprint([])
    assert window["end_position_state_fingerprint"] == canonical_fingerprint([])
    assert window["start_pending_state_fingerprint"] == canonical_fingerprint([])
    assert window["end_pending_state_fingerprint"] == canonical_fingerprint([])
    fingerprint_body = deepcopy(window)
    fingerprint_body.pop("window_fingerprint")
    assert window["window_fingerprint"] == canonical_fingerprint(fingerprint_body)
    evidence, diagnostic = _shared_account_replay_evidence_from_path(tmp_path)
    assert diagnostic["accepted_file_count"] == 1
    assert diagnostic["exact_window_count"] == 1
    assert evidence is not None
    assert evidence["windows"][0]["replay_input"]["sessions"][0]["date"] == (
        "2026-08-03"
    )
    short_profile = build_default_shortterm_profile()
    long_profile = build_default_longterm_profile()
    shared_result = evaluate_shared_deployment_profile(
        [
            {
                "_deployment_lane": "shortterm",
                "session": "2026-08-03",
                "code": "005930",
                "rs_score": 90,
                "pattern_score": 90,
                "quality_score": 90,
                "anomaly_risk_score": 0,
                "future_return_pct": 2,
                "execution_status": "NOW",
                "risk_reward": 2,
                "tradable": True,
                "data_ready": True,
                "market_risk_off_score": 0,
                "group_breadth_weakness_score": 0,
                "context_weakening_score": 0,
                "candidate_notional_ratio": 0,
                "cycle": "fixture",
            },
            {
                "_deployment_lane": "longterm",
                "session": "2026-08-03",
                "code": "000660",
                "sector": "fixture",
                "industry_turnaround_score": 90,
                "stock_recovery_score": 90,
                "liquidity_stability_score": 90,
                "future_return_1m_pct": 2,
                "future_return_3m_pct": 4,
                "future_return_6m_pct": 6,
                "benchmark_return_1m_pct": 0,
                "benchmark_return_3m_pct": 0,
                "benchmark_return_6m_pct": 0,
                "score_input_ready": True,
                "data_ready": True,
                "market_risk_off_score": 0,
                "group_breadth_weakness_score": 0,
                "context_weakening_score": 0,
                "rebalance_due": True,
            },
        ],
        build_default_allocation_profile(),
        shortterm_profile=short_profile,
        longterm_profile=long_profile,
        account_replay_evidence=evidence,
    )
    assert shared_result["overlay_state_replay"]["status"] == (
        "sequential_runtime_equivalent"
    )
    assert shared_result["overlay_state_replay"]["initial_state_source"] == (
        "canonical_nested_account_replay_overlay"
    )
    assert shared_result["account_objective"]["status"] == "applied"
    assert shared_result["account_replay_evidence"][
        "research_candidate_intent_count"
    ] == 2
    assert shared_result["account_replay_evidence"][
        "research_hypothetical_trade_count"
    ] == 2
    assert shared_result["account_replay_evidence"]["net_return_pct"] > 0


def test_close_without_complete_exact_replay_window_fails_closed(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
    premarket = _capture(now)
    produce_research_journal_capture(premarket, journal_root=tmp_path, now=now)
    close_now = datetime(2026, 8, 3, 18, 10, tzinfo=KST)
    close = _capture(close_now)
    close["capture_phase"] = "close"
    close["close_replay_evidence"] = {
        "session_bars": [],
        "pending_updates": [],
        "blockers": ["session_bars_missing"],
    }

    result = produce_research_journal_capture(
        close,
        journal_root=tmp_path,
        now=close_now,
    )

    assert result["ok"] is False
    assert not (tmp_path / "2026-08-03" / "close.json").exists()
    assert any("close_replay_incomplete" in item for item in result["blockers"])
