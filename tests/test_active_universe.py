from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import pytest

from domains.universe.active_universe import (
    build_active_universe_candidate,
    load_active_universe,
    materialize_active_universe,
    verify_active_universe,
    repair_missing_industries,
    remove_approved_members,
    resolve_active_source_shadow_path,
)
from domains.universe.shadow_universe import (
    EXCLUSION_FLAGS,
    OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
    build_shadow_universe,
    verify_shadow_universe,
)
from domains.universe.tradable_core import load_tradable_core_reference_codes


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _source(provider: str, rows: list[dict], *, as_of: str) -> dict:
    digest = hashlib.sha256(_canonical(rows)).hexdigest()
    return {
        "schema_version": OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
        "provider": provider,
        "as_of": as_of,
        "raw_sha256": digest,
        "raw_row_count": len(rows),
        "normalized_rows_sha256": digest,
    }


def _shadow(count: int = 1_900, *, session: str = "20260811", industry: str | None = None) -> tuple[dict, list[dict]]:
    kiwoom: list[dict] = []
    krx: list[dict] = []
    history: list[dict] = []
    metadata: list[dict] = []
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
                **({"industry": industry} if industry else {}),
                **{field: False for field in EXCLUSION_FLAGS},
            }
        )
        history.append(
            {
                "code": code,
                "latest_session": session,
                "completed_session_count": 252,
                "average_trading_value_20d": index * 100.0,
                "median_trading_value_20d": index * 90.0,
                "market_cap": index * 1_000.0,
            }
        )
        metadata.append(
            {
                "code": code,
                "name": f"stock-{index}",
                "market": market,
                "group_key": f"group-{index % 10}",
                "industry": "test",
                "sub_industry": None,
                "is_etf": False,
            }
        )
    report = build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", kiwoom, as_of="20260812"),
        krx_source=_source("krx", krx, as_of="20260812"),
        history_source=_source("kiwoom_daily", history, as_of=session),
        selection_session=session,
        target_count=2_000,
    )
    return report, metadata


def _candidate(count: int = 1_900) -> dict:
    shadow, metadata = _shadow(count)
    return build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=count,
        approval_id="user-approved-live-1985-20260812",
        approved_at=datetime(2026, 8, 12, 3, 0, tzinfo=timezone.utc),
    )


def test_active_universe_candidate_seals_current_membership_without_order_authority() -> None:
    candidate = _candidate()

    assert candidate["universe_count"] == 1_900
    assert len(candidate["rows"]) == 1_900
    assert candidate["activation_scope"] == "live_current_membership_only"
    assert candidate["historical_point_in_time_authority"] is False
    assert candidate["orders_authorized"] is False
    assert candidate["broker_authority_granted"] is False
    assert candidate["classified_metadata_count"] == 1_900


def test_active_universe_accepts_an_explicitly_approved_count_below_1900() -> None:
    shadow, metadata = _shadow(1_899)
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=1_899,
        approval_id="user-approved-live-dynamic-count-20260813",
        approved_at=datetime(2026, 8, 12, 3, 0, tzinfo=timezone.utc),
    )

    assert candidate["universe_count"] == 1_899


def test_active_universe_materializes_immutable_release_and_runtime_loader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate = _candidate()
    root = tmp_path / "active-universe"
    result = materialize_active_universe(candidate, active_root=root)
    repeated = materialize_active_universe(candidate, active_root=root)

    assert result["artifact_id"] == candidate["artifact_id"]
    assert repeated["artifact_id"] == candidate["artifact_id"]
    assert Path(result["release_path"]).read_bytes() == (root / "current.json").read_bytes()
    monkeypatch.setenv("KIWOM_ACTIVE_UNIVERSE_PATH", str(root / "current.json"))
    assert len(load_tradable_core_reference_codes()) == 1_900

    corrupted = deepcopy(candidate)
    corrupted["rows"][0]["name"] = "tampered"
    (root / "current.json").write_text(json.dumps(corrupted), encoding="utf-8")
    with pytest.raises(ValueError, match="identity"):
        load_tradable_core_reference_codes()


def test_active_universe_rejects_stale_or_unsealed_source() -> None:
    shadow, metadata = _shadow()
    with pytest.raises(ValueError, match="stale"):
        build_active_universe_candidate(
            shadow,
            metadata_references=[metadata],
            expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
            expected_count=1_900,
            approval_id="approval",
            approved_at=datetime(2026, 8, 30, tzinfo=timezone.utc),
        )

    current = _candidate()
    current["orders_authorized"] = True
    with pytest.raises(ValueError, match="identity|authority"):
        verify_active_universe(current)


def test_official_industry_survives_shadow_selection_and_missing_reference() -> None:
    shadow, metadata = _shadow(3, industry="전자부품 제조업")
    candidate = build_active_universe_candidate(
        shadow, metadata_references=[metadata[1:]],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=3, approval_id="test",
        approved_at=datetime(2026, 8, 12, tzinfo=timezone.utc),
    )
    assert candidate["rows"][0]["industry"] == "전자부품 제조업"
    assert candidate["rows"][0]["group_key"] == "unclassified_000001"
    assert candidate["rows"][1]["industry"] == "test"


def _missing_industry_candidate() -> dict:
    candidate = _candidate(3)
    candidate["rows"][0]["industry"] = None
    candidate["rows"][2]["industry"] = None
    candidate.pop("artifact_id")
    candidate["artifact_id"] = hashlib.sha256(_canonical(candidate)).hexdigest()
    return candidate


def test_approved_member_removal_preserves_survivors_and_recovery(tmp_path: Path) -> None:
    from scripts.promote_shadow_universe_live import remove_active_delisted_members

    original = _candidate(4)
    source_shadow, _ = _shadow(4)
    materialize_active_universe(original, active_root=tmp_path, source_shadow=source_shadow)
    codes = ["000001", "000003"]
    evidence = tmp_path / "delistings.json"
    evidence.write_text(json.dumps([
        {"code": code, "delisting_date": "2026-10-12", "url": "https://kind.krx.co.kr/fixture"}
        for code in codes
    ]), encoding="utf-8")
    args = dict(active_root=tmp_path, expected_artifact_id=original["artifact_id"],
                approval_id="user-approved-delisted-removal", codes=codes, evidence_path=evidence)
    preview = remove_active_delisted_members(**args)
    assert preview["materialized"] is False
    assert load_active_universe(tmp_path / "current.json") == original
    result = remove_active_delisted_members(**args, materialize=True)
    amended = load_active_universe(tmp_path / "current.json")
    assert result["materialized"] is True
    assert amended["rows"] == [original["rows"][1], original["rows"][3]]
    assert amended["codes"] == ["000002", "000004"]
    assert amended["universe_count"] == amended["classified_metadata_count"] == 2
    assert amended["membership_fingerprint"] != original["membership_fingerprint"]
    for key in ("approval_id", "approved_at", "source_selection_session",
                "orders_authorized", "broker_authority_granted"):
        assert amended[key] == original[key]
    assert amended["source_receipts"]["membership_removal"]["previous_active_artifact_id"] == original["artifact_id"]
    shadow_path = resolve_active_source_shadow_path(amended, active_path=tmp_path / "current.json")
    shadow_payload = json.loads(shadow_path.read_text(encoding="utf-8"))
    shadow = verify_shadow_universe(shadow_payload)
    assert shadow_payload["artifact_fingerprint"] == amended["source_shadow_artifact_fingerprint"]
    assert shadow["membership_fingerprint"] == amended["membership_fingerprint"]
    assert shadow["codes"] == amended["codes"]
    assert shadow["selection_session"] == source_shadow["selection_session"]
    assert [row["code"] for row in sorted(shadow["rows"], key=lambda row: row["selection_rank"])] == [
        row["code"] for row in sorted(source_shadow["rows"], key=lambda row: row["selection_rank"])
        if row["code"] not in codes]
    materialize_active_universe(load_active_universe(tmp_path / "releases" / f"{original['artifact_id']}.json"),
                                active_root=tmp_path)
    assert load_active_universe(tmp_path / "current.json") == original


def test_member_removal_rejects_wrong_identity_or_unapproved_members() -> None:
    original = _candidate(3)
    source_shadow, _ = _shadow(3)
    for codes in ([], ["999999"], ["000001", "000001"], original["codes"]):
        with pytest.raises(ValueError):
            remove_approved_members(original, codes=codes,
                                    source_receipt={"codes": sorted(codes), "approval_id": "test"},
                                    expected_artifact_id=original["artifact_id"], source_shadow=source_shadow)
    for expected, receipt in (
        ("0" * 64, {"codes": ["000001"], "approval_id": "test"}),
        (original["artifact_id"], {"codes": ["000002"], "approval_id": "test"}),
        (original["artifact_id"], {"codes": ["000001"]}),
    ):
        with pytest.raises(ValueError):
            remove_approved_members(original, codes=["000001"], source_receipt=receipt,
                                    expected_artifact_id=expected, source_shadow=source_shadow)


def test_industry_repair_preserves_membership_authority_and_existing_metadata(tmp_path: Path) -> None:
    original = _missing_industry_candidate()
    official = [
        {"code": "000001", "market": "KOSPI", "industry": "전자부품 제조업"},
        {"code": "000002", "market": "KOSDAQ", "industry": "must not overwrite"},
    ]
    receipt = _source("krx", official, as_of="20261018")
    amended = repair_missing_industries(
        original, official_rows=official, source_receipt=receipt,
        expected_artifact_id=original["artifact_id"],
    )
    assert original["rows"][0]["industry"] is None
    assert amended["rows"][0] == {**original["rows"][0], "industry": "전자부품 제조업"}
    assert amended["rows"][1:] == original["rows"][1:]
    assert {k:v for k,v in amended.items() if k not in {"rows", "source_receipts", "artifact_id"}} == {
        k:v for k,v in original.items() if k not in {"rows", "source_receipts", "artifact_id"}
    }
    materialize_active_universe(original, active_root=tmp_path)
    materialize_active_universe(amended, active_root=tmp_path)
    assert load_active_universe(tmp_path / "current.json")["artifact_id"] == amended["artifact_id"]
    assert (tmp_path / "releases" / (original["artifact_id"] + ".json")).is_file()
    assert repair_missing_industries(
        amended, official_rows=official, source_receipt=receipt,
        expected_artifact_id=amended["artifact_id"],
    ) == amended


def test_industry_repair_rejects_wrong_target_market_or_source_binding() -> None:
    original = _missing_industry_candidate()
    official = [{"code": "000001", "market": "KOSDAQ", "industry": "전자부품 제조업"}]
    receipt = _source("krx", official, as_of="20261018")
    with pytest.raises(ValueError, match="market mismatch"):
        repair_missing_industries(original, official_rows=official, source_receipt=receipt,
                                 expected_artifact_id=original["artifact_id"])
    with pytest.raises(ValueError, match="expected artifact"):
        repair_missing_industries(original, official_rows=official, source_receipt=receipt,
                                 expected_artifact_id="0" * 64)
    receipt["normalized_rows_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="source receipt"):
        repair_missing_industries(original, official_rows=official, source_receipt=receipt,
                                 expected_artifact_id=original["artifact_id"])
