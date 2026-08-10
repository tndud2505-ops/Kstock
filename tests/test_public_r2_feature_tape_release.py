from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
import os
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


def _reseal_with_arbitrary_extra_object(
    prepared: release.PreparedFeatureTapeRelease,
) -> release.PreparedFeatureTapeRelease:
    receipt = json.loads(json.dumps(prepared.receipt))
    extra_content = b'{"unexpected":true}\n'
    extra_source = release._source_descriptor(
        kind="arbitrary-extra",
        relative_source_path="extra.json",
        content=extra_content,
        uncompressed_bytes=len(extra_content),
        uncompressed_sha256=hashlib.sha256(extra_content).hexdigest(),
    )
    source_objects = [*receipt["source_objects"], extra_source]
    identity = {
        key: receipt[key]
        for key in (
            "schema_version",
            "delivery",
            "base_identity",
            "simulation_meta",
            "tape_id",
            "build_receipt_id",
            "build_evidence",
            "universe_count",
            "session_count",
            "block_count",
            "safety",
        )
    }
    identity["source_objects"] = source_objects
    release_digest = hashlib.sha256(release._canonical_bytes(identity)).hexdigest()
    object_rows = [
        release._with_release_paths(row, release_id=release_digest)
        for row in source_objects
    ]
    receipt = {
        **identity,
        "release_id": release_digest,
        "release_digest": release_digest,
        "objects": object_rows,
        "object_count": len(object_rows),
        "receipt_object_key": (
            f"previews/feature-tape/{release_digest}/release-receipt.json"
        ),
        "receipt_pages_mirror_path": (
            f"data/preview/feature-tape/{release_digest}/release-receipt.json"
        ),
        "publication_order": [
            *[row["object_key"] for row in object_rows],
            f"previews/feature-tape/{release_digest}/release-receipt.json",
        ],
    }
    receipt["receipt_id"] = hashlib.sha256(
        release._canonical_bytes(receipt)
    ).hexdigest()
    contents = {
        descriptor["source_relative_path"]: item.content
        for descriptor, item in zip(
            prepared.receipt["objects"],
            prepared.objects,
            strict=True,
        )
    }
    contents["extra.json"] = extra_content
    return release.PreparedFeatureTapeRelease(
        receipt=receipt,
        objects=tuple(
            release.PreparedObject(
                relative_path=row["object_key"],
                content=contents[row["source_relative_path"]],
            )
            for row in object_rows
        ),
    )


def test_v3_preview_rejects_arbitrary_extra_self_signed_object(tmp_path: Path) -> None:
    prepared, _, _, _ = _prepare(tmp_path)
    poisoned = _reseal_with_arbitrary_extra_object(prepared)
    release_root = tmp_path / "release-root"

    with pytest.raises(ValueError, match="differs from the tape manifest"):
        release.materialize_feature_tape_release(poisoned, release_root)

    target = (
        release_root
        / "previews"
        / "feature-tape"
        / poisoned.receipt["release_id"]
    )
    assert target.is_dir()
    assert not (target / "release-receipt.json").exists()


def test_v3_preview_target_reservation_rejects_competitor_without_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared, _, _, _ = _prepare(tmp_path)
    release_root = tmp_path / "release-root"
    target = (
        release_root
        / "previews"
        / "feature-tape"
        / prepared.receipt["release_id"]
    )
    original_mkdir = Path.mkdir
    competed = False

    def racing_mkdir(path: Path, *args, **kwargs):
        nonlocal competed
        if path == target and not competed:
            competed = True
            original_mkdir(path, parents=False, exist_ok=False)
            (path / "competitor-marker").write_bytes(b"owned-by-competitor")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", racing_mkdir)
    with pytest.raises(ValueError, match="destination already exists"):
        release.materialize_feature_tape_release(prepared, release_root)

    assert (target / "competitor-marker").read_bytes() == b"owned-by-competitor"
    assert not (target / "release-receipt.json").exists()


def test_v3_preview_exact_tree_rejects_extra_directory_and_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared, base, identity, evidence = _prepare(tmp_path)
    first_root = tmp_path / "extra-dir-root"
    first_receipt = release.materialize_feature_tape_release(prepared, first_root)
    (first_receipt.parent / "unexpected-empty-directory").mkdir()
    with pytest.raises(ValueError, match="tree inventory differs"):
        release.verify_local_feature_tape_release(
            release_root=first_root,
            receipt_path=first_receipt,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=evidence["receipt"]["tape_id"],
            selected_profile=evidence["profile"],
            profile_window_sessions=21,
        )

    second_root = tmp_path / "symlink-root"
    second_receipt = release.materialize_feature_tape_release(prepared, second_root)
    outside = tmp_path / "outside"
    outside.mkdir()
    link = second_receipt.parent / "unexpected-link"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError:
        link.mkdir()
        original_link_check = release._is_link_or_reparse
        monkeypatch.setattr(
            release,
            "_is_link_or_reparse",
            lambda path: path == link or original_link_check(path),
        )
    with pytest.raises(ValueError, match="contains a link"):
        release.verify_local_feature_tape_release(
            release_root=second_root,
            receipt_path=second_receipt,
            base_payload=base,
            expected_base_identity=identity,
            expected_tape_id=evidence["receipt"]["tape_id"],
            selected_profile=evidence["profile"],
            profile_window_sessions=21,
        )


def test_preview_manifest_descriptor_is_separate_pure_and_non_activating(
    tmp_path: Path,
) -> None:
    prepared, _, _, _ = _prepare(tmp_path)
    original_receipt = json.loads(json.dumps(prepared.receipt))

    first = release.build_feature_tape_preview_manifest_descriptor(prepared.receipt)
    second = release.build_feature_tape_preview_manifest_descriptor(prepared.receipt)

    assert first == second
    assert prepared.receipt == original_receipt
    assert set(first) == {
        "schema_version",
        "delivery",
        "authority_contract",
        "preview_only",
        "activation_allowed",
        "runtime_connected",
        "release_id",
        "release_digest",
        "receipt_id",
        "tape_id",
        "build_receipt_id",
        "base_identity",
        "simulation_meta",
        "build_evidence",
        "receipt",
        "objects",
        "publication_order",
    }
    assert first["schema_version"] == "simulation-feature-tape-preview-v1"
    assert first["authority_contract"] == "public_preview_research_only"
    assert first["preview_only"] is True
    assert first["activation_allowed"] is False
    assert first["runtime_connected"] is False
    assert first["receipt_id"] == prepared.receipt["receipt_id"]
    assert set(first["receipt"]) == {
        "object_key",
        "pages_mirror_path",
        "bytes",
        "sha256",
    }
    canonical_receipt = release._canonical_bytes(
        prepared.receipt,
        trailing_newline=True,
    )
    assert first["receipt"] == {
        "object_key": prepared.receipt["receipt_object_key"],
        "pages_mirror_path": prepared.receipt["receipt_pages_mirror_path"],
        "bytes": len(canonical_receipt),
        "sha256": hashlib.sha256(canonical_receipt).hexdigest(),
    }
    assert first["receipt"]["sha256"] != first["receipt_id"]
    assert first["objects"] == prepared.receipt["objects"]
    assert first["tape_id"] == prepared.receipt["tape_id"]
    assert first["build_receipt_id"] == prepared.receipt["build_receipt_id"]
    assert first["base_identity"] == prepared.receipt["base_identity"]
    assert first["build_evidence"] == prepared.receipt["build_evidence"]


def test_attach_uses_only_separate_field_preserves_v1_v2_and_rolls_back(
    tmp_path: Path,
) -> None:
    prepared, _, _, _ = _prepare(tmp_path)
    manifest_path = tmp_path / "caller-temporary-manifest.json"
    original = {
        "schema_version": 3,
        "generated_at": "2026-08-10T12:00:00+09:00",
        "simulation_replay": {
            "delivery": "session-blocks-v2",
            "v1": {"release_id": "legacy-v1", "bytes": 123},
            "v2": {"release_id": "legacy-v2", "bytes": 456},
            "r2": {"release_id": "existing-r2", "receipt": "sealed"},
        },
        "unrelated": {"keep": [1, 2, 3]},
    }
    manifest_path.write_bytes(release._canonical_bytes(original, trailing_newline=True))
    simulation_replay_before = release._canonical_bytes(original["simulation_replay"])

    attached = release.attach_feature_tape_preview_to_temporary_manifest(
        temporary_manifest_path=manifest_path,
        receipt=prepared.receipt,
    )
    observed = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert observed == attached
    assert set(observed) == {*original, "simulation_feature_tape_preview"}
    assert release._canonical_bytes(observed["simulation_replay"]) == simulation_replay_before
    first_bytes = manifest_path.read_bytes()
    release.attach_feature_tape_preview_to_temporary_manifest(
        temporary_manifest_path=manifest_path,
        receipt=prepared.receipt,
    )
    assert manifest_path.read_bytes() == first_bytes

    poisoned = _reseal_with_arbitrary_extra_object(prepared)
    with pytest.raises(ValueError, match="already differs"):
        release.attach_feature_tape_preview_to_temporary_manifest(
            temporary_manifest_path=manifest_path,
            receipt=poisoned.receipt,
        )
    assert manifest_path.read_bytes() == first_bytes

    restored = release.remove_feature_tape_preview_from_temporary_manifest(
        temporary_manifest_path=manifest_path,
        expected_receipt_id=prepared.receipt["receipt_id"],
    )
    assert restored == original
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == original


def test_pages_mirror_uses_exact_receipt_paths_bytes_and_receipt_last(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared, _, _, _ = _prepare(tmp_path)
    public_root = tmp_path / "caller-temporary-public-root"
    public_root.mkdir()
    write_order: list[Path] = []
    original_open = Path.open

    def tracking_open(path: Path, mode: str = "r", *args, **kwargs):
        if mode == "xb" and public_root in path.parents:
            write_order.append(path)
        return original_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", tracking_open)
    receipt_path = release.materialize_feature_tape_pages_mirror(
        prepared,
        temporary_public_root=public_root,
    )

    assert receipt_path == (
        public_root
        / "data"
        / "preview"
        / "feature-tape"
        / prepared.receipt["release_id"]
        / "release-receipt.json"
    )
    assert write_order[-1] == receipt_path
    assert receipt_path.read_bytes() == release._canonical_bytes(
        prepared.receipt,
        trailing_newline=True,
    )
    for descriptor, item in zip(
        prepared.receipt["objects"],
        prepared.objects,
        strict=True,
    ):
        mirror_path = public_root.joinpath(
            *Path(descriptor["pages_mirror_path"]).parts
        )
        payload = mirror_path.read_bytes()
        assert payload == item.content
        assert len(payload) == descriptor["bytes"]
        assert hashlib.sha256(payload).hexdigest() == descriptor["sha256"]
    with pytest.raises(ValueError, match="destination already exists"):
        release.materialize_feature_tape_pages_mirror(
            prepared,
            temporary_public_root=public_root,
        )


def test_pages_mirror_rejects_child_ancestor_reparse_before_deeper_mkdir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared, _, _, _ = _prepare(tmp_path)
    public_root = tmp_path / "caller-temporary-public-root"
    data = public_root / "data"
    data.mkdir(parents=True)
    outside = tmp_path / "outside-pages-root"
    outside.mkdir()
    preview = data / "preview"
    try:
        os.symlink(outside, preview, target_is_directory=True)
    except OSError:
        preview.mkdir()
        original_link_check = release._is_link_or_reparse
        monkeypatch.setattr(
            release,
            "_is_link_or_reparse",
            lambda path: path == preview or original_link_check(path),
        )

    with pytest.raises(ValueError, match="directory chain contains a link"):
        release.materialize_feature_tape_pages_mirror(
            prepared,
            temporary_public_root=public_root,
        )
    assert not (outside / "feature-tape").exists()
    assert not (preview / "feature-tape").exists()


def test_pages_mirror_rechecks_reserved_target_before_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared, _, _, _ = _prepare(tmp_path)
    public_root = tmp_path / "caller-temporary-public-root"
    public_root.mkdir()
    original_check = release._assert_safe_existing_directory_chain
    target_checks = 0

    def replacing_target_check(root: Path, *, relative_parts: tuple[str, ...]):
        nonlocal target_checks
        if relative_parts[-1] == prepared.receipt["release_id"]:
            target_checks += 1
            if target_checks == 3:
                raise ValueError("simulated target reparse before receipt")
        return original_check(root, relative_parts=relative_parts)

    monkeypatch.setattr(
        release,
        "_assert_safe_existing_directory_chain",
        replacing_target_check,
    )
    with pytest.raises(ValueError, match="before receipt"):
        release.materialize_feature_tape_pages_mirror(
            prepared,
            temporary_public_root=public_root,
        )
    target = (
        public_root
        / "data"
        / "preview"
        / "feature-tape"
        / prepared.receipt["release_id"]
    )
    assert target.is_dir()
    assert not (target / "release-receipt.json").exists()
