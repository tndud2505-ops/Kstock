from __future__ import annotations

import hashlib
import json
from copy import deepcopy

import pytest

from domains.universe.shadow_universe import (
    EXCLUSION_FLAGS,
    build_shadow_universe,
    verify_shadow_universe,
)
from scripts import build_shadow_universe as shadow_cli


def _source(provider: str, row_count: int, *, as_of: str = "20260810") -> dict:
    return {
        "provider": provider,
        "as_of": as_of,
        "raw_sha256": ("a" if provider == "kiwoom" else "b") * 64,
        "raw_row_count": row_count,
    }


def _rehash(payload: dict) -> dict:
    payload = deepcopy(payload)
    payload.pop("artifact_fingerprint", None)
    payload["artifact_fingerprint"] = hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return payload


def _masters(count: int) -> tuple[list[dict], list[dict], list[dict]]:
    kiwoom: list[dict] = []
    krx: list[dict] = []
    history: list[dict] = []
    for index in range(1, count + 1):
        code = f"{index:06d}"
        market = "KOSPI" if index % 2 else "KOSDAQ"
        kiwoom.append({"code": code, "name": f"stock-{index}", "market": market})
        krx.append(
            {
                "code": code,
                "name": f"stock-{index}",
                "market": market,
                "security_type": "common_stock",
                **{field: False for field in EXCLUSION_FLAGS},
            }
        )
        history.append(
            {
                "code": code,
                "latest_session": "20260807",
                "completed_session_count": 252,
                "average_trading_value_20d": index * 100,
                "median_trading_value_20d": index * 90,
                "market_cap": index * 1_000,
            }
        )
    return kiwoom, krx, history


def _build(*, count: int, target: int, active_codes=()) -> dict:
    kiwoom, krx, history = _masters(count)
    return build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=active_codes,
        kiwoom_source=_source("kiwoom", len(kiwoom)),
        krx_source=_source("krx", len(krx)),
        history_source=_source(
            "kiwoom_daily",
            len(history),
            as_of="20260807",
        ),
        selection_session="20260807",
        target_count=target,
    )


def test_shadow_universe_keeps_eligible_active_anchors_then_fills_by_liquidity() -> None:
    report = _build(count=5, target=3, active_codes=["000001"])

    assert report["codes"] == ["000001", "000004", "000005"]
    assert report["counts"]["active_retained"] == 1
    assert report["counts"]["selected_additions"] == 2
    assert report["selection_policy"]["scan_score_used"] is False
    assert report["research_only"] is True
    assert report["live_authority"] is False
    assert report["activation_allowed"] is False
    assert report["point_in_time_membership"] is False
    verify_shadow_universe(report)


def test_shadow_universe_requires_structured_common_equity_classification() -> None:
    kiwoom, krx, history = _masters(4)
    krx[0]["is_spac"] = True
    del krx[1]["is_reit"]

    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", 4),
        krx_source=_source("krx", 4),
        history_source=_source("kiwoom_daily", 4, as_of="20260807"),
        selection_session="20260807",
        target_count=2,
    )

    assert report["codes"] == ["000003", "000004"]
    assert report["excluded_counts"] == {
        "classification_ambiguous": 1,
        "spac": 1,
    }


def test_shadow_universe_uses_legacy_list_only_as_classification_evidence() -> None:
    kiwoom, krx, history = _masters(3)
    legacy_evidence = shadow_cli._load_legacy_common_equity_reference()
    legacy_code = legacy_evidence["codes"][0]
    for rows in (kiwoom, krx, history):
        rows[0]["code"] = legacy_code
    for index in (0, 1):
        krx[index].pop("security_type")
        for field in EXCLUSION_FLAGS:
            krx[index].pop(field)
    krx[2]["is_reit"] = True

    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", 3),
        krx_source=_source("krx", 3),
        history_source=_source("kiwoom_daily", 3, as_of="20260807"),
        selection_session="20260807",
        legacy_common_equity_evidence=legacy_evidence,
        target_count=3,
    )

    assert report["codes"] == [legacy_code]
    assert report["rows"][0]["classification_source"] == (
        "legacy_common_equity_evidence"
    )
    assert report["excluded_counts"]["classification_ambiguous"] == 1
    assert report["excluded_counts"]["reit"] == 1
    assert report["excluded_counts"][
        "legacy_missing_from_current_official_sources"
    ] == 1_057
    assert report["target_shortfall"] == 2
    verify_shadow_universe(report)


def test_legacy_reference_is_exactly_pinned_and_self_signed_substitutes_fail() -> None:
    evidence = shadow_cli._load_legacy_common_equity_reference()

    assert evidence["code_count"] == 1_058
    assert evidence["selected_count"] == 858
    assert evidence["reserve_count"] == 200
    forged = deepcopy(evidence)
    forged["source_raw_sha256"] = "d" * 64
    forged = _rehash(forged)

    with pytest.raises(ValueError, match="membership is invalid|not the pinned"):
        build_shadow_universe(
            kiwoom_rows=_masters(1)[0],
            krx_rows=_masters(1)[1],
            history_rows=_masters(1)[2],
            active_codes=[],
            kiwoom_source=_source("kiwoom", 1),
            krx_source=_source("krx", 1),
            history_source=_source("kiwoom_daily", 1, as_of="20260807"),
            selection_session="20260807",
            legacy_common_equity_evidence=forged,
            target_count=1,
        )


def test_current_explicit_exclusion_wins_over_legacy_classification() -> None:
    kiwoom, krx, history = _masters(2)
    evidence = shadow_cli._load_legacy_common_equity_reference()
    legacy_code = evidence["codes"][0]
    for rows in (kiwoom, krx, history):
        rows[0]["code"] = legacy_code
    krx[0].pop("security_type")
    for field in EXCLUSION_FLAGS:
        krx[0].pop(field)
    krx[0]["is_reit"] = True

    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", 2),
        krx_source=_source("krx", 2),
        history_source=_source("kiwoom_daily", 2, as_of="20260807"),
        selection_session="20260807",
        legacy_common_equity_evidence=evidence,
        target_count=2,
    )

    assert legacy_code not in report["codes"]
    assert {row["code"]: row["reason"] for row in report["excluded_rows"]}[
        legacy_code
    ] == "reit"


def test_exclusion_ledger_covers_source_gaps_and_rank_cutoff() -> None:
    kiwoom, krx, history = _masters(4)
    krx.pop()

    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", 4),
        krx_source=_source("krx", 3),
        history_source=_source("kiwoom_daily", 4, as_of="20260807"),
        selection_session="20260807",
        target_count=2,
    )

    ledger = {row["code"]: row["reason"] for row in report["excluded_rows"]}
    assert ledger["000004"] == "missing_from_krx_source"
    assert sum(
        reason == "eligible_below_target_cutoff" for reason in ledger.values()
    ) == 1
    assert not (set(report["codes"]) & set(ledger))
    verify_shadow_universe(report)


def test_verifier_rejects_selected_code_in_exclusion_ledger() -> None:
    report = _build(count=3, target=2)
    tampered = deepcopy(report)
    tampered["excluded_rows"].append(
        {"code": report["codes"][0], "reason": "forged_overlap"}
    )
    tampered["excluded_rows"].sort(key=lambda row: (row["code"], row["reason"]))
    tampered["excluded_rows_fingerprint"] = hashlib.sha256(
        json.dumps(
            tampered["excluded_rows"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    tampered["excluded_counts"]["forged_overlap"] = 1
    tampered = _rehash(tampered)

    with pytest.raises(ValueError, match="exclusion ledger is invalid"):
        verify_shadow_universe(tampered)


def test_verifier_requires_pinned_receipt_for_legacy_classified_rows() -> None:
    report = _build(count=3, target=2)
    tampered = deepcopy(report)
    tampered["rows"][0]["classification_source"] = (
        "legacy_common_equity_evidence"
    )
    tampered = _rehash(tampered)

    with pytest.raises(ValueError, match="legacy classification is unsealed"):
        verify_shadow_universe(tampered)


def test_shadow_universe_returns_the_maximum_safe_count_below_target() -> None:
    kiwoom, krx, history = _masters(3)
    history[0]["completed_session_count"] = 251

    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", 3),
        krx_source=_source("krx", 3),
        history_source=_source("kiwoom_daily", 3, as_of="20260807"),
        selection_session="20260807",
        target_count=3,
    )

    assert report["actual_count"] == 2
    assert report["target_reached"] is False
    assert report["target_shortfall"] == 1
    assert "target_count_not_reached" in report["blockers"]


def test_shadow_universe_supports_exactly_two_thousand_shadow_codes() -> None:
    report = _build(count=2_005, target=2_000, active_codes=["000001"])

    assert report["actual_count"] == 2_000
    assert len(set(report["codes"])) == 2_000
    assert "000001" in report["codes"]
    assert report["shadow_universe_id"] == "shadow_common_equity_2000_of_2000_v1"


def test_shadow_universe_verifier_rejects_tampering() -> None:
    report = _build(count=3, target=2)
    tampered = deepcopy(report)
    tampered["activation_allowed"] = True

    with pytest.raises(ValueError, match="artifact fingerprint mismatch"):
        verify_shadow_universe(tampered)


def test_shadow_universe_cli_output_cannot_be_redirected_to_active_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shadow_cli, "DEFAULT_SHADOW_ROOT", shadow_cli.ROOT)

    with pytest.raises(ValueError, match="escaped the repository cache"):
        shadow_cli._shadow_output("20260810")
