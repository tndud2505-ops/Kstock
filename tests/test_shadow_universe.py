from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from domains.universe.shadow_universe import (
    EXCLUSION_FLAGS,
    OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
    build_active_common_equity_evidence,
    build_shadow_universe,
    verify_active_common_equity_evidence,
    verify_shadow_universe,
)
from scripts import build_shadow_universe as shadow_cli


def _normalized_rows_sha256(rows: list[dict]) -> str:
    normalized = deepcopy(rows)
    for row in normalized:
        code = str(row["code"]).strip().upper()
        row["code"] = code[1:] if code.startswith("A") and len(code) == 7 else code
    normalized.sort(key=lambda row: row["code"])
    return hashlib.sha256(
        json.dumps(
            normalized,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()


def _source(provider: str, rows: list[dict], *, as_of: str = "20260810") -> dict:
    return {
        "schema_version": OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
        "provider": provider,
        "as_of": as_of,
        "raw_sha256": hashlib.sha256(
            json.dumps(
                rows,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest(),
        "raw_row_count": len(rows),
        "normalized_rows_sha256": _normalized_rows_sha256(rows),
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
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source(
            "kiwoom_daily",
            history,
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
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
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
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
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


def test_shadow_universe_combines_pinned_active_and_legacy_classification() -> None:
    active_evidence = shadow_cli._load_active_common_equity_reference()
    legacy_evidence = shadow_cli._load_legacy_common_equity_reference()
    active_code = active_evidence["codes"][0]
    legacy_code = next(
        code for code in legacy_evidence["codes"] if code not in active_evidence["codes"]
    )
    kiwoom, krx, history = _masters(2)
    for index, code in enumerate((active_code, legacy_code)):
        for rows in (kiwoom, krx, history):
            rows[index]["code"] = code
        krx[index].pop("security_type")
        for field in EXCLUSION_FLAGS:
            krx[index].pop(field)

    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=active_evidence["codes"],
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
        selection_session="20260807",
        active_common_equity_evidence=active_evidence,
        legacy_common_equity_evidence=legacy_evidence,
        target_count=2,
    )

    assert report["codes"] == sorted([active_code, legacy_code])
    assert {
        row["classification_source"] for row in report["rows"]
    } == {
        "active_common_equity_evidence",
        "legacy_common_equity_evidence",
    }
    assert report["counts"]["active_retained"] == 1
    assert report["sources"]["active_common_equity"]["code_count"] == 946


def test_active_classification_accepts_a_dynamic_sealed_reference() -> None:
    evidence = shadow_cli._load_active_common_equity_reference()
    added_code = "999999"
    dynamic_codes = sorted([*evidence["codes"], added_code])
    dynamic = build_active_common_equity_evidence(
        codes=dynamic_codes,
        source_bytes=json.dumps(dynamic_codes).encode("utf-8"),
    )
    kiwoom, krx, history = _masters(1)
    for rows in (kiwoom, krx, history):
        rows[0]["code"] = added_code
    krx[0].pop("security_type")
    for field in EXCLUSION_FLAGS:
        krx[0].pop(field)

    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=dynamic_codes,
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
        selection_session="20260807",
        active_common_equity_evidence=dynamic,
        target_count=1,
    )

    assert report["codes"] == [added_code]
    assert report["rows"][0]["classification_source"] == (
        "active_common_equity_evidence"
    )
    assert report["sources"]["active_common_equity"]["code_count"] == len(
        dynamic_codes
    )
    verify_shadow_universe(report)

    tampered = deepcopy(report)
    tampered["sources"]["active_common_equity"]["codes"] = dynamic_codes[:-1]
    tampered = _rehash(tampered)
    with pytest.raises(ValueError, match="active classification evidence"):
        verify_shadow_universe(tampered)

    with pytest.raises(ValueError, match="active anchor membership"):
        build_shadow_universe(
            kiwoom_rows=kiwoom,
            krx_rows=krx,
            history_rows=history,
            active_codes=dynamic_codes[:-1],
            kiwoom_source=_source("kiwoom", kiwoom),
            krx_source=_source("krx", krx),
            history_source=_source(
                "kiwoom_daily", history, as_of="20260807"
            ),
            selection_session="20260807",
            active_common_equity_evidence=dynamic,
            target_count=1,
        )


def test_historical_946_active_evidence_remains_verifiable() -> None:
    evidence = shadow_cli._load_active_common_equity_reference()
    historical = deepcopy(evidence)
    historical["schema_version"] = "active-common-equity-evidence-v1"
    historical = _rehash(historical)

    assert verify_active_common_equity_evidence(historical)[
        "artifact_fingerprint"
    ] == historical["artifact_fingerprint"]


def test_active_reference_loader_uses_one_resolved_dynamic_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    active_path = tmp_path / "active.json"
    active_path.write_text(
        json.dumps([{"code": "000001"}, {"code": "000002"}]),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        shadow_cli,
        "resolve_tradable_core_reference_path",
        lambda: active_path,
    )

    evidence = shadow_cli._load_active_common_equity_reference()

    assert evidence["codes"] == ["000001", "000002"]
    assert evidence["source_raw_sha256"] == hashlib.sha256(
        active_path.read_bytes()
    ).hexdigest()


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
            kiwoom_source=_source("kiwoom", _masters(1)[0]),
            krx_source=_source("krx", _masters(1)[1]),
            history_source=_source("kiwoom_daily", _masters(1)[2], as_of="20260807"),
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
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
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
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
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
        kiwoom_source=_source("kiwoom", kiwoom),
        krx_source=_source("krx", krx),
        history_source=_source("kiwoom_daily", history, as_of="20260807"),
        selection_session="20260807",
        target_count=3,
    )

    assert report["actual_count"] == 2
    assert report["target_reached"] is False
    assert report["target_shortfall"] == 1
    assert "target_count_not_reached" in report["blockers"]
    assert report["selection_policy"]["source_receipt_rows_binding_verified"] is True
    assert report["selection_policy"][
        "maximum_safe_eligible_below_target_allowed"
    ] is True


def test_shadow_universe_rejects_receipt_not_bound_to_normalized_rows() -> None:
    kiwoom, krx, history = _masters(2)
    forged_kiwoom_source = _source("kiwoom", kiwoom)
    forged_kiwoom_source["normalized_rows_sha256"] = "f" * 64

    with pytest.raises(ValueError, match="normalized rows fingerprint mismatch"):
        build_shadow_universe(
            kiwoom_rows=kiwoom,
            krx_rows=krx,
            history_rows=history,
            active_codes=[],
            kiwoom_source=forged_kiwoom_source,
            krx_source=_source("krx", krx),
            history_source=_source(
                "kiwoom_daily", history, as_of="20260807"
            ),
            selection_session="20260807",
            target_count=2,
        )


def test_shadow_universe_rejects_receipt_not_bound_to_raw_rows() -> None:
    kiwoom, krx, history = _masters(2)
    forged_kiwoom_source = _source("kiwoom", kiwoom)
    forged_kiwoom_source["raw_sha256"] = "f" * 64

    with pytest.raises(ValueError, match="raw rows fingerprint mismatch"):
        build_shadow_universe(
            kiwoom_rows=kiwoom,
            krx_rows=krx,
            history_rows=history,
            active_codes=[],
            kiwoom_source=forged_kiwoom_source,
            krx_source=_source("krx", krx),
            history_source=_source(
                "kiwoom_daily", history, as_of="20260807"
            ),
            selection_session="20260807",
            target_count=2,
        )


@pytest.mark.parametrize(
    ("official_as_of", "message"),
    [
        ("20260230", "as_of is invalid"),
        ("20260701", "not fresh for selection_session"),
    ],
)
def test_shadow_universe_rejects_invalid_or_stale_official_receipts(
    official_as_of: str,
    message: str,
) -> None:
    kiwoom, krx, history = _masters(2)

    with pytest.raises(ValueError, match=message):
        build_shadow_universe(
            kiwoom_rows=kiwoom,
            krx_rows=krx,
            history_rows=history,
            active_codes=[],
            kiwoom_source=_source("kiwoom", kiwoom, as_of=official_as_of),
            krx_source=_source("krx", krx, as_of=official_as_of),
            history_source=_source("kiwoom_daily", history, as_of="20260807"),
            selection_session="20260807",
            target_count=2,
        )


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


def test_shadow_universe_cli_rejects_dated_output_junction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_root = tmp_path / "cache"
    shadow_root = cache_root / "shadow-universe"
    dated_root = shadow_root / "20260810"
    dated_root.mkdir(parents=True)
    monkeypatch.setattr(shadow_cli, "ROOT", tmp_path)
    monkeypatch.setattr(shadow_cli, "DEFAULT_SHADOW_ROOT", shadow_root)
    original = shadow_cli._is_link_or_junction
    monkeypatch.setattr(
        shadow_cli,
        "_is_link_or_junction",
        lambda path: Path(path) == dated_root or original(Path(path)),
    )

    with pytest.raises(ValueError, match="dated output root"):
        shadow_cli._shadow_output("20260810")
