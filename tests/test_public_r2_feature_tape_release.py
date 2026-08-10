from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
from pathlib import Path

import pytest

from domains.recommendation.simulation_service import (
    validate_shortterm_simulation_base_identity,
)
from scripts.build_shortterm_feature_tape import build_shortterm_feature_tape
from scripts import public_r2_feature_tape_release as release
from tests.test_shortterm_feature_tape_pipeline import _base, _profile


def _built_tape(tmp_path: Path) -> tuple[Path, dict, dict, dict]:
    base = _base()
    profile = _profile()
    identity = validate_shortterm_simulation_base_identity(base)
    tape = tmp_path / "tape"
    receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=profile,
        destination=tape,
        profile_window_sessions=21,
        block_session_count=2,
    )
    return tape, base, identity, {"profile": profile, "receipt": receipt}


def _prepare(tmp_path: Path) -> tuple[release.PreparedFeatureTapeRelease, dict, dict, dict]:
    tape, base, identity, evidence = _built_tape(tmp_path)
    prepared = release.prepare_feature_tape_release(
        tape_root=tape,
        base_payload=base,
        expected_base_identity=identity,
        expected_tape_id=evidence["receipt"]["tape_id"],
        selected_profile=evidence["profile"],
        profile_window_sessions=21,
    )
    return prepared, base, identity, evidence


def test_v3_preview_is_deterministic_and_seals_exact_object_inventory(
    tmp_path: Path,
) -> None:
    tape, base, identity, evidence = _built_tape(tmp_path)
    kwargs = {
        "tape_root": tape,
        "base_payload": base,
        "expected_base_identity": identity,
        "expected_tape_id": evidence["receipt"]["tape_id"],
        "selected_profile": evidence["profile"],
        "profile_window_sessions": 21,
    }

    first = release.prepare_feature_tape_release(**kwargs)
    second = release.prepare_feature_tape_release(**kwargs)

    assert first == second
    receipt = first.receipt
    assert receipt["schema_version"] == "public-r2-feature-tape-release-v3"
    assert receipt["simulation_meta"] == base["meta"]
    assert receipt["tape_id"] == evidence["receipt"]["tape_id"]
    assert receipt["release_id"] == receipt["release_digest"]
    assert len(receipt["release_id"]) == 64
    assert receipt["build_evidence"]["selected_profile_id"] == "selected-shadow-profile"
    assert receipt["build_evidence"]["parity"]["row_count"] == 8
    assert receipt["object_count"] == 4
    assert [row["kind"] for row in receipt["objects"]] == [
        "feature-tape-manifest",
        "feature-tape-block",
        "feature-tape-block",
        "feature-tape-build-receipt",
    ]
    assert receipt["publication_order"][-1] == receipt["receipt_object_key"]
    assert receipt["receipt_object_key"].endswith("/release-receipt.json")
    for descriptor in receipt["objects"]:
        assert descriptor["object_key"].startswith(
            f"previews/feature-tape/{receipt['release_id']}/"
        )
        assert descriptor["pages_mirror_path"].startswith(
            f"data/preview/feature-tape/{receipt['release_id']}/"
        )
        assert descriptor["bytes"] > 0
        assert descriptor["uncompressed_bytes"] > 0
        assert len(descriptor["sha256"]) == 64
        assert len(descriptor["uncompressed_sha256"]) == 64


def test_v3_preview_materializes_create_only_and_verifies_receipt_last(
    tmp_path: Path,
) -> None:
    prepared, base, identity, evidence = _prepare(tmp_path)
    release_root = tmp_path / "release-root"

    receipt_path = release.materialize_feature_tape_release(prepared, release_root)
    verified = release.verify_local_feature_tape_release(
        release_root=release_root,
        receipt_path=receipt_path,
        base_payload=base,
        expected_base_identity=identity,
        expected_tape_id=evidence["receipt"]["tape_id"],
        selected_profile=evidence["profile"],
        profile_window_sessions=21,
    )
    plan = release.preview_publication_plan(
        release_root=release_root,
        receipt_path=receipt_path,
        base_payload=base,
        expected_base_identity=identity,
        expected_tape_id=evidence["receipt"]["tape_id"],
        selected_profile=evidence["profile"],
        profile_window_sessions=21,
    )

    assert verified == prepared.receipt
    assert plan["publication_order"][-1] == prepared.receipt["receipt_object_key"]
    assert plan["objects"][-1]["kind"] == "release-receipt"
    receipt_bytes = receipt_path.read_bytes()
    assert plan["objects"][-1]["sha256"] == hashlib.sha256(receipt_bytes).hexdigest()
    assert plan["safety"] == {
        "authority_contract": "research_only_runtime_disconnected",
        "preview_only": True,
        "runtime_connected": False,
        "network_calls": 0,
        "upload_allowed": False,
        "delete_allowed": False,
        "site_switch_allowed": False,
        "production_activation_allowed": False,
        "maximum_universe_count": 1000,
    }
    with pytest.raises(ValueError, match="destination already exists"):
        release.materialize_feature_tape_release(prepared, release_root)


def test_v3_preview_rejects_extra_directory_in_local_inventory(tmp_path: Path) -> None:
    prepared, base, identity, evidence = _prepare(tmp_path)
    release_root = tmp_path / "release-root"
    receipt_path = release.materialize_feature_tape_release(prepared, release_root)
    (receipt_path.parent / "unexpected-empty-directory").mkdir()

    with pytest.raises(ValueError, match="local tree inventory"):
        release.verify_local_feature_tape_release(
            release_root=release_root,
            receipt_path=receipt_path,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=evidence["receipt"]["tape_id"],
            selected_profile=evidence["profile"],
            profile_window_sessions=21,
        )


def test_v3_preview_rejects_symbolic_release_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared, base, identity, evidence = _prepare(tmp_path)
    release_root = tmp_path / "release-root"
    receipt_path = release.materialize_feature_tape_release(prepared, release_root)
    original = release._is_link_or_reparse
    monkeypatch.setattr(
        release,
        "_is_link_or_reparse",
        lambda path: path == receipt_path.parent or original(path),
    )

    with pytest.raises(ValueError, match="tree root is symbolic or invalid"):
        release.verify_local_feature_tape_release(
            release_root=release_root,
            receipt_path=receipt_path,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=evidence["receipt"]["tape_id"],
            selected_profile=evidence["profile"],
            profile_window_sessions=21,
        )


def test_v3_preview_rejects_self_signed_extra_object_before_receipt_commit(
    tmp_path: Path,
) -> None:
    prepared, _base_payload, _identity_value, _evidence = _prepare(tmp_path)
    extra_content = b"not-part-of-the-feature-tape"
    extra_source = release._source_descriptor(
        kind="untrusted-extra",
        relative_source_path="extra.bin",
        content=extra_content,
        uncompressed_bytes=len(extra_content),
        uncompressed_sha256=hashlib.sha256(extra_content).hexdigest(),
    )
    source_objects = [*prepared.receipt["source_objects"], extra_source]
    identity = {
        "schema_version": prepared.receipt["schema_version"],
        "delivery": prepared.receipt["delivery"],
        "base_identity": prepared.receipt["base_identity"],
        "simulation_meta": prepared.receipt["simulation_meta"],
        "tape_id": prepared.receipt["tape_id"],
        "build_receipt_id": prepared.receipt["build_receipt_id"],
        "build_evidence": prepared.receipt["build_evidence"],
        "universe_count": prepared.receipt["universe_count"],
        "session_count": prepared.receipt["session_count"],
        "block_count": prepared.receipt["block_count"],
        "source_objects": source_objects,
        "safety": prepared.receipt["safety"],
    }
    release_id = hashlib.sha256(release._canonical_bytes(identity)).hexdigest()
    objects = [
        release._with_release_paths(row, release_id=release_id)
        for row in source_objects
    ]
    receipt_key = f"previews/feature-tape/{release_id}/release-receipt.json"
    receipt = {
        **identity,
        "release_id": release_id,
        "release_digest": release_id,
        "objects": objects,
        "object_count": len(objects),
        "receipt_object_key": receipt_key,
        "receipt_pages_mirror_path": (
            f"data/preview/feature-tape/{release_id}/release-receipt.json"
        ),
        "publication_order": [
            *[row["object_key"] for row in objects],
            receipt_key,
        ],
    }
    receipt["receipt_id"] = hashlib.sha256(release._canonical_bytes(receipt)).hexdigest()
    tampered_objects = tuple(
        release.PreparedObject(
            relative_path=objects[index]["object_key"],
            content=(
                prepared.objects[index].content
                if index < len(prepared.objects)
                else extra_content
            ),
        )
        for index in range(len(objects))
    )
    tampered = release.PreparedFeatureTapeRelease(
        receipt=receipt,
        objects=tampered_objects,
    )
    release_root = tmp_path / "release-root"

    with pytest.raises(ValueError, match="inventory differs from the tape manifest"):
        release.materialize_feature_tape_release(tampered, release_root)
    incomplete = release_root / "previews" / "feature-tape" / release_id
    assert incomplete.is_dir()
    assert not (incomplete / "release-receipt.json").exists()


def test_v3_preview_rejects_self_signed_unknown_receipt_field(tmp_path: Path) -> None:
    prepared, _base_payload, _identity_value, _evidence = _prepare(tmp_path)
    receipt = {**prepared.receipt, "unexpected_extension": "not-allowed"}
    receipt["receipt_id"] = hashlib.sha256(
        release._canonical_bytes(
            {key: value for key, value in receipt.items() if key != "receipt_id"}
        )
    ).hexdigest()
    tampered = release.PreparedFeatureTapeRelease(
        receipt=receipt,
        objects=prepared.objects,
    )

    with pytest.raises(ValueError, match="receipt fields are not exact"):
        release.materialize_feature_tape_release(
            tampered,
            tmp_path / "release-root",
        )


def test_v3_preview_rejects_reparse_release_root_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared, _base_payload, _identity_value, _evidence = _prepare(tmp_path)
    release_root = tmp_path / "release-root"
    release_root.mkdir()
    original = release._is_link_or_reparse
    monkeypatch.setattr(
        release,
        "_is_link_or_reparse",
        lambda path: path.absolute() == release_root.absolute() or original(path),
    )

    with pytest.raises(ValueError, match="release root contains a symbolic"):
        release.materialize_feature_tape_release(prepared, release_root)
    assert not (release_root / "previews").exists()


def test_v3_preview_rejects_tampering_and_external_pin_mismatch(tmp_path: Path) -> None:
    prepared, base, identity, evidence = _prepare(tmp_path)
    release_root = tmp_path / "release-root"
    receipt_path = release.materialize_feature_tape_release(prepared, release_root)
    first_block = next(
        row for row in prepared.receipt["objects"] if row["kind"] == "feature-tape-block"
    )
    prefix = f"previews/feature-tape/{prepared.receipt['release_id']}/"
    block_path = receipt_path.parent / first_block["object_key"][len(prefix) :]
    payload = bytearray(block_path.read_bytes())
    payload[-1] ^= 1
    block_path.write_bytes(payload)

    with pytest.raises(ValueError, match="object hash mismatch"):
        release.verify_local_feature_tape_release(
            release_root=release_root,
            receipt_path=receipt_path,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=evidence["receipt"]["tape_id"],
            selected_profile=evidence["profile"],
            profile_window_sessions=21,
        )

    with pytest.raises(ValueError, match="expected tape identity mismatch"):
        release.prepare_feature_tape_release(
            tape_root=tmp_path / "tape",
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id="f" * 64,
            selected_profile=evidence["profile"],
            profile_window_sessions=21,
        )


def test_v3_preview_rejects_more_than_one_thousand_symbols_before_reading_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_identity = {
        "base_id": "a" * 64,
        "simulation_logic_version": "v",
        "rs_scoring_version": "r",
        "universe_id": "u",
        "universe_count": 1001,
        "membership_fingerprint": "b" * 64,
        "snapshot_scanned_at": None,
    }
    monkeypatch.setattr(
        release,
        "verify_shortterm_feature_tape_build",
        lambda *args, **kwargs: {"receipt_id": "c" * 64},
    )
    monkeypatch.setattr(
        release,
        "read_feature_tape_manifest",
        lambda *args, **kwargs: {
            "base_identity": fake_identity,
            "simulation_meta": {},
            "tape_id": "d" * 64,
            "universe_count": 1001,
            "session_count": 1,
            "blocks": [],
        },
    )

    with pytest.raises(ValueError, match="at most 1000"):
        release.prepare_feature_tape_release(
            tape_root=tmp_path / "does-not-exist",
            base_payload={"meta": {}},
            expected_base_identity=fake_identity,
            expected_tape_id="d" * 64,
            selected_profile={"profile_id": "p"},
            profile_window_sessions=21,
        )


def test_v3_preview_has_no_network_or_mutating_publication_surface() -> None:
    path = Path(release.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported_roots = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        (node.module or "").split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    function_names = {
        node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
    }

    assert imported_roots.isdisjoint(
        {"boto3", "botocore", "requests", "urllib", "httpx", "socket"}
    )
    assert function_names.isdisjoint(
        {
            "upload",
            "publish",
            "delete",
            "activate",
            "switch_site",
            "upload_release",
            "activate_release",
        }
    )
    assert not dataclasses.asdict(release.PreparedObject("x", b"x")).get(
        "upload"
    )
