from __future__ import annotations

import hashlib
import io
import json
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

import domains.universe.active_universe as active_universe_module
from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.universe.active_universe import (
    build_active_universe_candidate,
    materialize_active_universe,
)
from domains.universe.shadow_universe import (
    EXCLUSION_FLAGS,
    OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
    build_shadow_universe,
)
from scripts.build_partitioned_shortterm_feature_tape import (
    build_partitioned_shortterm_feature_tape,
)
from scripts.public_feature_tape_handoff import (
    TransferPackageRejected,
    adopt_transfer_package,
    build_transfer_package,
    seal_input_snapshot,
    verify_input_package,
    verify_transfer_package,
)
from scripts import prepare_live_partitioned_feature_tape as prepare_module
from scripts.prepare_live_partitioned_feature_tape import (
    prepare_live_partitioned_feature_tape,
)


TARGET_COMMIT = "a" * 40


def _canonical_hash(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()


def _source(provider: str, rows: list[dict], *, as_of: str) -> dict:
    normalized = sorted((dict(row) for row in rows), key=lambda row: row["code"])
    return {
        "schema_version": OFFICIAL_SOURCE_RECEIPT_SCHEMA_VERSION,
        "provider": provider,
        "as_of": as_of,
        "raw_sha256": _canonical_hash(rows),
        "raw_row_count": len(rows),
        "normalized_rows_sha256": _canonical_hash(normalized),
        "fetched_at": "2026-08-18T16:20:00+09:00",
    }


def _shadow() -> dict:
    kiwoom: list[dict] = []
    krx: list[dict] = []
    history: list[dict] = []
    for index in range(1, 5):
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
                "latest_session": "20260818",
                "completed_session_count": 252,
                "average_trading_value_20d": index * 100,
                "median_trading_value_20d": index * 90,
                "market_cap": index * 1_000,
            }
        )
    return build_shadow_universe(
        kiwoom_rows=kiwoom,
        krx_rows=krx,
        history_rows=history,
        active_codes=[],
        kiwoom_source=_source("kiwoom", kiwoom, as_of="20260818"),
        krx_source=_source("krx", krx, as_of="20260818"),
        history_source=_source("kiwoom_daily", history, as_of="20260818"),
        selection_session="20260818",
        target_count=4,
    )


def _profile() -> dict:
    return build_default_shortterm_profile(load_premarket_parameter_config())


def _write_daily(path: Path, code: str) -> None:
    sessions = pd.bdate_range(end="2026-08-18", periods=300)
    offset = int(code)
    close = [100.0 + offset * 0.01 + index * 0.05 for index in range(len(sessions))]
    pd.DataFrame(
        {
            "date": [value.strftime("%Y%m%d") for value in sessions],
            "open": close,
            "high": [value * 1.01 for value in close],
            "low": [value * 0.99 for value in close],
            "close": close,
            "volume": [100_000 + index for index in range(len(sessions))],
        }
    ).to_pickle(path / f"{code}.pkl")


def _fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    monkeypatch.setattr(active_universe_module, "MINIMUM_LIVE_UNIVERSE_COUNT", 1)
    shadow = _shadow()
    metadata = [
        {
            "code": code,
            "name": f"stock-{int(code)}",
            "market": "KOSPI" if int(code) % 2 else "KOSDAQ",
            "group_key": f"group-{int(code) % 2}",
            "industry": f"test-{int(code) % 2}",
            "sub_industry": None,
            "is_etf": False,
        }
        for code in shadow["codes"]
    ]
    candidate = build_active_universe_candidate(
        shadow,
        metadata_references=[metadata],
        expected_shadow_artifact_fingerprint=shadow["artifact_fingerprint"],
        expected_count=4,
        approval_id="test-public-feature-transfer",
        approved_at=datetime(2026, 8, 18, 7, 20, tzinfo=timezone.utc),
    )
    cache_root = tmp_path / "cache"
    active_root = cache_root / "active-universe"
    materialize_active_universe(candidate, active_root=active_root, source_shadow=shadow)
    (cache_root / "latest_scan.json").write_text(
        json.dumps(
            {
                "schema_version": 3,
                "scanned_at": "2026-08-18T16:20:00+09:00",
                "items": [{"code": code} for code in reversed(shadow["codes"])],
            }
        ),
        encoding="utf-8",
    )
    daily_root = cache_root / "daily"
    daily_root.mkdir()
    for code in shadow["codes"]:
        _write_daily(daily_root, code)
    tape_root = tmp_path / "tape"
    build_partitioned_shortterm_feature_tape(
        shadow_payload=shadow,
        metadata_references=[candidate["rows"]],
        daily_cache_root=daily_root,
        destination=tape_root,
        selected_profile=_profile(),
        snapshot_scanned_at="2026-08-18T16:20:00+09:00",
        as_of_session="20260818",
        partition_limit=2,
        block_session_count=21,
        heavy_operation_lock_path=tmp_path / "build.lock",
    )
    return {
        "active": candidate,
        "active_path": active_root / "current.json",
        "cache_root": cache_root,
        "daily_root": daily_root,
        "tape_root": tape_root,
    }


def test_input_snapshot_is_deterministic_and_verifies_exact_inventory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    first = seal_input_snapshot(
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        output_dir=tmp_path / "input-one",
    )
    second = seal_input_snapshot(
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        output_dir=tmp_path / "input-two",
    )

    assert first["input_id"] == second["input_id"]
    assert first["archive_sha256"] == second["archive_sha256"]
    verified = verify_input_package(
        tmp_path / "input-one" / "input-receipt.json",
        tmp_path / "input-one" / "input.tar",
    )
    assert verified["daily_cache_as_of"] == "20260818"
    assert verified["orders_authorized"] is False


def test_input_snapshot_uses_explicit_immutable_scan_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    immutable_scan = tmp_path / "immutable-scan.json"
    immutable_scan.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "scanned_at": "2026-08-18T10:04:58+09:00",
                "items": [
                    {"code": code, "scanned_at": "2026-08-18T10:04:58+09:00"}
                    for code in reversed(_shadow()["codes"])
                ],
            }
        ),
        encoding="utf-8",
    )

    receipt = seal_input_snapshot(
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        scan_snapshot_path=immutable_scan,
        output_dir=tmp_path / "input-immutable",
    )
    extracted = tmp_path / "extracted-immutable"
    verify_input_package(
        tmp_path / "input-immutable" / "input-receipt.json",
        tmp_path / "input-immutable" / "input.tar",
        extract_to=extracted,
    )

    packaged_scan = json.loads((extracted / "latest_scan.json").read_text(encoding="utf-8"))
    assert receipt["snapshot_scanned_at"] == "2026-08-18T10:04:58+09:00"
    assert packaged_scan["scanned_at"] == "2026-08-18T10:04:58+09:00"


def test_transfer_package_adopts_atomically_with_exact_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    package = build_transfer_package(
        tape_root=fixture["tape_root"],
        output_dir=tmp_path / "package",
        source_commit=TARGET_COMMIT,
        input_id="b" * 64,
        active_universe_path=fixture["active_path"],
    )
    verified = verify_transfer_package(
        tmp_path / "package" / "transfer-receipt.json",
        tmp_path / "package" / "feature-tape.tar",
        expected_source_commit=TARGET_COMMIT,
    )
    assert verified["public_simulation_only"] is True
    assert verified["orders_authorized"] is False

    result = adopt_transfer_package(
        receipt_path=tmp_path / "package" / "transfer-receipt.json",
        archive_path=tmp_path / "package" / "feature-tape.tar",
        expected_source_commit=TARGET_COMMIT,
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        release_root=tmp_path / "releases",
        selected_profile=_profile(),
        partition_limit=2,
        heavy_operation_lock_path=tmp_path / "adopt.lock",
    )
    destination = Path(result["tape_root"])
    assert result["adopted"] is True
    assert destination.name == "g-20260818"
    assert (destination / "manifest.json").is_file()

    repeated = adopt_transfer_package(
        receipt_path=tmp_path / "package" / "transfer-receipt.json",
        archive_path=tmp_path / "package" / "feature-tape.tar",
        expected_source_commit=TARGET_COMMIT,
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        release_root=tmp_path / "releases",
        selected_profile=_profile(),
        partition_limit=2,
        heavy_operation_lock_path=tmp_path / "adopt.lock",
    )
    assert repeated["adopted"] is False
    assert repeated["reused"] is True


def test_transfer_adoption_accepts_later_same_kst_session_scan_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    package = build_transfer_package(
        tape_root=fixture["tape_root"],
        output_dir=tmp_path / "package",
        source_commit=TARGET_COMMIT,
        input_id="b" * 64,
        active_universe_path=fixture["active_path"],
    )
    latest_scan = fixture["cache_root"] / "latest_scan.json"
    scan_payload = json.loads(latest_scan.read_text(encoding="utf-8"))
    scan_payload["scanned_at"] = "2026-08-18T17:05:00+09:00"
    latest_scan.write_text(json.dumps(scan_payload), encoding="utf-8")

    result = adopt_transfer_package(
        receipt_path=tmp_path / "package" / "transfer-receipt.json",
        archive_path=tmp_path / "package" / "feature-tape.tar",
        expected_source_commit=TARGET_COMMIT,
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        release_root=tmp_path / "releases",
        selected_profile=_profile(),
        partition_limit=2,
        heavy_operation_lock_path=tmp_path / "adopt.lock",
    )

    assert result["adopted"] is True


def test_transfer_adoption_rejects_cross_session_scan_timestamp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    package = build_transfer_package(
        tape_root=fixture["tape_root"],
        output_dir=tmp_path / "package",
        source_commit=TARGET_COMMIT,
        input_id="b" * 64,
        active_universe_path=fixture["active_path"],
    )
    latest_scan = fixture["cache_root"] / "latest_scan.json"
    scan_payload = json.loads(latest_scan.read_text(encoding="utf-8"))
    scan_payload["scanned_at"] = "2026-08-19T09:05:00+09:00"
    latest_scan.write_text(json.dumps(scan_payload), encoding="utf-8")

    with pytest.raises(TransferPackageRejected, match="scan timestamp mismatch"):
        adopt_transfer_package(
            receipt_path=tmp_path / "package" / "transfer-receipt.json",
            archive_path=tmp_path / "package" / "feature-tape.tar",
            expected_source_commit=TARGET_COMMIT,
            active_universe_path=fixture["active_path"],
            daily_cache_root=fixture["daily_root"],
            release_root=tmp_path / "releases",
            selected_profile=_profile(),
            partition_limit=2,
            heavy_operation_lock_path=tmp_path / "adopt.lock",
        )


def test_live_preparation_consumes_inbox_without_changing_stage_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    package = build_transfer_package(
        tape_root=fixture["tape_root"],
        output_dir=tmp_path / "package",
        source_commit=TARGET_COMMIT,
        input_id="b" * 64,
        active_universe_path=fixture["active_path"],
    )
    inbox = tmp_path / "inbox"
    candidate = inbox / TARGET_COMMIT / package["package_id"]
    candidate.parent.mkdir(parents=True)
    shutil.copytree(tmp_path / "package", candidate)

    result = prepare_live_partitioned_feature_tape(
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        release_root=tmp_path / "releases",
        public_data_root=tmp_path / "public",
        descriptor_path=tmp_path / "descriptor.json",
        partition_limit=2,
        build_policy="incremental",
        precomputed_inbox_root=inbox,
        expected_source_commit=TARGET_COMMIT,
    )

    assert result["precomputed_transfer"]["status"] == "accepted"
    assert result["precomputed_transfer"]["package_id"] == package["package_id"]
    assert result["server_compute_fallback"] is False
    assert result["recovery_mode"] == "precomputed_transfer_adopted"
    assert result["orders_authorized"] is False


def test_live_preparation_rejects_inbox_and_keeps_server_compute_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    release_root = tmp_path / "releases"
    invalid = tmp_path / "inbox" / TARGET_COMMIT / ("f" * 64)
    invalid.mkdir(parents=True)
    (invalid / "transfer-receipt.json").write_text("{}", encoding="utf-8")
    (invalid / "feature-tape.tar").write_bytes(b"not-a-tar")
    reusable_calls = 0

    def reusable(*args, **kwargs):
        nonlocal reusable_calls
        reusable_calls += 1
        return fixture["tape_root"] if reusable_calls == 3 else None

    def increment(**kwargs):
        shutil.copytree(fixture["tape_root"], kwargs["destination"])

    monkeypatch.setattr(prepare_module, "_find_reusable_tape_root", reusable)
    monkeypatch.setattr(
        prepare_module,
        "_incremental_catchup_sessions",
        lambda *args, **kwargs: ["20260818"],
    )
    monkeypatch.setattr(
        prepare_module,
        "increment_partitioned_shortterm_feature_tape",
        increment,
    )

    result = prepare_live_partitioned_feature_tape(
        active_universe_path=fixture["active_path"],
        daily_cache_root=fixture["daily_root"],
        release_root=release_root,
        public_data_root=tmp_path / "public",
        descriptor_path=tmp_path / "descriptor.json",
        partition_limit=2,
        build_policy="incremental",
        precomputed_inbox_root=tmp_path / "inbox",
        expected_source_commit=TARGET_COMMIT,
    )

    assert result["precomputed_transfer"]["status"] == "rejected_fallback"
    assert result["server_compute_fallback"] is True
    assert result["recovery_mode"] == "incremental"
    assert result["incremented_sessions"] == ["20260818"]


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("source_commit", "c" * 40, "source commit"),
        ("daily_cache_as_of", "20260814", "session"),
        ("membership_fingerprint", "d" * 64, "membership"),
        ("selected_profile_sha256", "e" * 64, "profile"),
        ("simulation_logic_version", "wrong", "simulation logic"),
    ],
)
def test_transfer_adoption_rejects_exact_identity_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
    error: str,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    build_transfer_package(
        tape_root=fixture["tape_root"],
        output_dir=tmp_path / "package",
        source_commit=TARGET_COMMIT,
        input_id="b" * 64,
        active_universe_path=fixture["active_path"],
    )
    receipt_path = tmp_path / "package" / "transfer-receipt.json"
    payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    payload[field] = value
    body = dict(payload)
    body.pop("package_id")
    payload["package_id"] = _canonical_hash(body)
    receipt_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(TransferPackageRejected, match=error):
        adopt_transfer_package(
            receipt_path=receipt_path,
            archive_path=tmp_path / "package" / "feature-tape.tar",
            expected_source_commit=TARGET_COMMIT,
            active_universe_path=fixture["active_path"],
            daily_cache_root=fixture["daily_root"],
            release_root=tmp_path / "releases",
            selected_profile=_profile(),
            partition_limit=2,
            heavy_operation_lock_path=tmp_path / "adopt.lock",
        )


def test_transfer_verifier_rejects_traversal_duplicate_link_and_device(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    build_transfer_package(
        tape_root=fixture["tape_root"],
        output_dir=tmp_path / "package",
        source_commit=TARGET_COMMIT,
        input_id="b" * 64,
        active_universe_path=fixture["active_path"],
    )
    receipt_path = tmp_path / "package" / "transfer-receipt.json"

    for member in (
        tarfile.TarInfo("../escape"),
        tarfile.TarInfo("manifest.json"),
        tarfile.TarInfo("link"),
        tarfile.TarInfo("device"),
    ):
        archive = tmp_path / f"bad-{member.name.replace('/', '-')}.tar"
        if member.name == "link":
            member.type = tarfile.SYMTYPE
            member.linkname = "manifest.json"
        elif member.name == "device":
            member.type = tarfile.CHRTYPE
        with tarfile.open(archive, "w") as handle:
            if member.name == "manifest.json":
                first = tarfile.TarInfo("manifest.json")
                first.size = 2
                handle.addfile(first, io.BytesIO(b"{}"))
                second = tarfile.TarInfo("manifest.json")
                second.size = 2
                handle.addfile(second, io.BytesIO(b"{}"))
            else:
                member.size = 0
                handle.addfile(member, io.BytesIO())
        with pytest.raises(TransferPackageRejected):
            verify_transfer_package(
                receipt_path,
                archive,
                expected_source_commit=TARGET_COMMIT,
            )


def test_transfer_verifier_rejects_authority_claim_and_archive_tamper(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, monkeypatch)
    build_transfer_package(
        tape_root=fixture["tape_root"],
        output_dir=tmp_path / "package",
        source_commit=TARGET_COMMIT,
        input_id="b" * 64,
        active_universe_path=fixture["active_path"],
    )
    receipt_path = tmp_path / "package" / "transfer-receipt.json"
    archive_path = tmp_path / "package" / "feature-tape.tar"
    payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    payload["orders_authorized"] = True
    body = dict(payload)
    body.pop("package_id")
    payload["package_id"] = _canonical_hash(body)
    receipt_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(TransferPackageRejected, match="authority"):
        verify_transfer_package(
            receipt_path,
            archive_path,
            expected_source_commit=TARGET_COMMIT,
        )

    payload["orders_authorized"] = False
    body = dict(payload)
    body.pop("package_id")
    payload["package_id"] = _canonical_hash(body)
    receipt_path.write_text(json.dumps(payload), encoding="utf-8")
    archive_path.write_bytes(archive_path.read_bytes() + b"tampered")
    with pytest.raises(TransferPackageRejected, match="archive"):
        verify_transfer_package(
            receipt_path,
            archive_path,
            expected_source_commit=TARGET_COMMIT,
        )
