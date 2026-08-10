#!/usr/bin/env python3
"""Prepare a local, immutable R2 v3 feature-tape release preview.

This module intentionally has no network, upload, delete, activation, or site
switch operation.  It only verifies a sealed tape and materializes a local
receipt-last preview that can be independently inspected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.shortterm_feature_tape import (  # noqa: E402
    MAX_BLOCK_COMPRESSED_BYTES,
    MAX_MANIFEST_BYTES,
    read_feature_tape_manifest,
)
from scripts.build_shortterm_feature_tape import (  # noqa: E402
    MAX_PUBLIC_CONVERTER_UNIVERSE_COUNT,
    MAX_RECEIPT_BYTES,
    RECEIPT_FILENAME as BUILD_RECEIPT_FILENAME,
    _read_json,
    verify_shortterm_feature_tape_build,
)


RELEASE_SCHEMA_VERSION = "public-r2-feature-tape-release-v3"
RELEASE_RECEIPT_FILENAME = "release-receipt.json"
DELIVERY_MODE = "r2-feature-tape-preview-v3"
OBJECT_PREVIEW_PREFIX = "previews/feature-tape"
PAGES_MIRROR_PREFIX = "data/preview/feature-tape"
MAX_RELEASE_RECEIPT_BYTES = 512 * 1024
MAX_PUBLIC_MANIFEST_BYTES = 4 * 1024 * 1024
PREVIEW_DESCRIPTOR_SCHEMA_VERSION = "simulation-feature-tape-preview-v1"
RECEIPT_KEYS = frozenset(
    {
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
        "source_objects",
        "safety",
        "release_id",
        "release_digest",
        "objects",
        "object_count",
        "receipt_object_key",
        "receipt_pages_mirror_path",
        "publication_order",
        "receipt_id",
    }
)
SOURCE_DESCRIPTOR_KEYS = frozenset(
    {
        "kind",
        "source_relative_path",
        "content_encoding",
        "bytes",
        "sha256",
        "uncompressed_bytes",
        "uncompressed_sha256",
    }
)


@dataclass(frozen=True)
class PreparedObject:
    relative_path: str
    content: bytes


@dataclass(frozen=True)
class PreparedFeatureTapeRelease:
    receipt: dict[str, Any]
    objects: tuple[PreparedObject, ...]


def _canonical_bytes(value: Any, *, trailing_newline: bool = False) -> bytes:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return payload + (b"\n" if trailing_newline else b"")


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _required_sha256(value: Any, label: str) -> str:
    token = str(value or "")
    if len(token) != 64 or any(character not in "0123456789abcdef" for character in token):
        raise ValueError(f"{label} must be a lowercase SHA-256")
    return token


def _safe_parts(value: str, label: str) -> tuple[str, ...]:
    if not value or "\\" in value or ":" in value:
        raise ValueError(f"{label} is unsafe")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError(f"{label} is unsafe")
    return path.parts


def _assert_within(root: Path, candidate: Path, label: str) -> None:
    resolved_root = root.resolve()
    resolved_candidate = candidate.resolve()
    if resolved_candidate != resolved_root and resolved_root not in resolved_candidate.parents:
        raise ValueError(f"{label} escapes its root")


def _read_regular_file(path: Path, *, byte_cap: int, label: str) -> bytes:
    try:
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"{label} is missing or symbolic")
        size = path.stat().st_size
    except OSError as exc:
        raise ValueError(f"{label} is unreadable") from exc
    if size < 1 or size > byte_cap:
        raise ValueError(f"{label} exceeds its byte contract")
    payload = path.read_bytes()
    if len(payload) != size:
        raise ValueError(f"{label} changed while being read")
    return payload


def _safety_contract() -> dict[str, Any]:
    return {
        "authority_contract": "research_only_runtime_disconnected",
        "preview_only": True,
        "runtime_connected": False,
        "network_calls": 0,
        "upload_allowed": False,
        "delete_allowed": False,
        "site_switch_allowed": False,
        "production_activation_allowed": False,
        "maximum_universe_count": MAX_PUBLIC_CONVERTER_UNIVERSE_COUNT,
    }


def _source_descriptor(
    *,
    kind: str,
    relative_source_path: str,
    content: bytes,
    uncompressed_bytes: int,
    uncompressed_sha256: str,
) -> dict[str, Any]:
    _safe_parts(relative_source_path, "feature-tape source path")
    return {
        "kind": kind,
        "source_relative_path": relative_source_path,
        "content_encoding": "gzip" if relative_source_path.endswith(".gz") else "identity",
        "bytes": len(content),
        "sha256": _sha256(content),
        "uncompressed_bytes": uncompressed_bytes,
        "uncompressed_sha256": _required_sha256(
            uncompressed_sha256,
            "feature-tape uncompressed_sha256",
        ),
    }


def _source_inventory_from_directory(
    tape_root: Path,
    *,
    manifest: Mapping[str, Any],
    build_receipt: Mapping[str, Any],
) -> list[tuple[str, bytes, dict[str, Any]]]:
    manifest_bytes = _read_regular_file(
        tape_root / "manifest.json",
        byte_cap=MAX_MANIFEST_BYTES,
        label="feature-tape manifest",
    )
    receipt_bytes = _read_regular_file(
        tape_root / BUILD_RECEIPT_FILENAME,
        byte_cap=MAX_RECEIPT_BYTES,
        label="feature-tape build receipt",
    )
    if manifest_bytes != _canonical_bytes(manifest, trailing_newline=True):
        raise ValueError("feature-tape manifest changed after verification")
    if receipt_bytes != _canonical_bytes(build_receipt, trailing_newline=True):
        raise ValueError("feature-tape build receipt changed after verification")

    result: list[tuple[str, bytes, dict[str, Any]]] = [
        (
            "manifest.json",
            manifest_bytes,
            _source_descriptor(
                kind="feature-tape-manifest",
                relative_source_path="manifest.json",
                content=manifest_bytes,
                uncompressed_bytes=len(manifest_bytes),
                uncompressed_sha256=_sha256(manifest_bytes),
            ),
        )
    ]
    for block in manifest.get("blocks") or []:
        if not isinstance(block, Mapping):
            raise ValueError("feature-tape manifest block inventory is invalid")
        relative_path = str(block.get("path") or "")
        _safe_parts(relative_path, "feature-tape block path")
        path = tape_root.joinpath(*PurePosixPath(relative_path).parts)
        _assert_within(tape_root, path, "feature-tape block")
        content = _read_regular_file(
            path,
            byte_cap=MAX_BLOCK_COMPRESSED_BYTES,
            label=f"feature-tape block {relative_path}",
        )
        if len(content) != int(block.get("bytes") or -1) or _sha256(content) != block.get(
            "sha256"
        ):
            raise ValueError(f"feature-tape block changed after verification: {relative_path}")
        result.append(
            (
                relative_path,
                content,
                _source_descriptor(
                    kind="feature-tape-block",
                    relative_source_path=relative_path,
                    content=content,
                    uncompressed_bytes=int(block["uncompressed_bytes"]),
                    uncompressed_sha256=str(block["uncompressed_sha256"]),
                ),
            )
        )
    result.append(
        (
            BUILD_RECEIPT_FILENAME,
            receipt_bytes,
            _source_descriptor(
                kind="feature-tape-build-receipt",
                relative_source_path=BUILD_RECEIPT_FILENAME,
                content=receipt_bytes,
                uncompressed_bytes=len(receipt_bytes),
                uncompressed_sha256=_sha256(receipt_bytes),
            ),
        )
    )
    return result


def _is_link_or_reparse(path: Path) -> bool:
    try:
        metadata = os.lstat(path)
    except OSError as exc:
        raise ValueError(f"R2 feature-tape local entry is unreadable: {path}") from exc
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return path.is_symlink() or bool(
        getattr(metadata, "st_file_attributes", 0) & reparse_flag
    )


def _assert_lexical_path_no_reparse(path: Path, label: str) -> None:
    current = path.absolute()
    while True:
        if os.path.lexists(current) and _is_link_or_reparse(current):
            raise ValueError(f"{label} contains a symbolic or reparse component: {current}")
        parent = current.parent
        if parent == current:
            return
        current = parent


def _assert_exact_local_tree(root: Path, *, expected_files: set[str]) -> None:
    if _is_link_or_reparse(root) or not root.is_dir():
        raise ValueError("R2 feature-tape local tree root is symbolic or invalid")
    if _is_link_or_reparse(root) or not root.is_dir():
        raise ValueError("R2 feature-tape local tree root is symbolic or invalid")
    expected_dirs: set[str] = set()
    for relative in expected_files:
        parts = PurePosixPath(relative).parts[:-1]
        for size in range(1, len(parts) + 1):
            expected_dirs.add(PurePosixPath(*parts[:size]).as_posix())
    observed_files: set[str] = set()
    observed_dirs: set[str] = set()
    for current, directory_names, file_names in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        for name in list(directory_names):
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if _is_link_or_reparse(path):
                raise ValueError(f"R2 feature-tape local tree contains a link: {relative}")
            if not path.is_dir():
                raise ValueError(f"R2 feature-tape local tree entry is not a directory: {relative}")
            observed_dirs.add(relative)
        for name in file_names:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if _is_link_or_reparse(path):
                raise ValueError(f"R2 feature-tape local tree contains a link: {relative}")
            if not path.is_file():
                raise ValueError(f"R2 feature-tape local tree entry is not a file: {relative}")
            observed_files.add(relative)
    if observed_files != expected_files or observed_dirs != expected_dirs:
        raise ValueError("R2 feature-tape local tree inventory differs from receipt")


def _ensure_safe_lexical_directory_chain(
    root: Path,
    *,
    relative_parts: tuple[str, ...],
) -> Path:
    current = root
    for part in relative_parts:
        current = current / part
        if os.path.lexists(current):
            if _is_link_or_reparse(current) or not current.is_dir():
                raise ValueError(
                    f"Pages preview directory chain contains a link or non-directory: {current}"
                )
        else:
            try:
                current.mkdir(exist_ok=False)
            except FileExistsError:
                if _is_link_or_reparse(current) or not current.is_dir():
                    raise ValueError(
                        "Pages preview directory chain lost a creation race"
                    )
        _assert_within(root, current, "Pages preview directory chain")
    return current


def _assert_safe_existing_directory_chain(
    root: Path,
    *,
    relative_parts: tuple[str, ...],
) -> Path:
    current = root
    if _is_link_or_reparse(current) or not current.is_dir():
        raise ValueError("caller-provided temporary public root is invalid")
    for part in relative_parts:
        current = current / part
        if (
            not os.path.lexists(current)
            or _is_link_or_reparse(current)
            or not current.is_dir()
        ):
            raise ValueError(
                f"Pages preview directory chain contains a link or non-directory: {current}"
            )
        _assert_within(root, current, "Pages preview directory chain")
    return current


def _release_identity(
    *,
    tape_manifest: Mapping[str, Any],
    build_receipt: Mapping[str, Any],
    source_objects: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": RELEASE_SCHEMA_VERSION,
        "delivery": DELIVERY_MODE,
        "base_identity": dict(tape_manifest["base_identity"]),
        "simulation_meta": dict(tape_manifest["simulation_meta"]),
        "tape_id": tape_manifest["tape_id"],
        "build_receipt_id": build_receipt["receipt_id"],
        "build_evidence": _build_evidence(build_receipt),
        "universe_count": tape_manifest["universe_count"],
        "session_count": tape_manifest["session_count"],
        "block_count": len(tape_manifest["blocks"]),
        "source_objects": source_objects,
        "safety": _safety_contract(),
    }


def _with_release_paths(
    descriptor: Mapping[str, Any],
    *,
    release_id: str,
) -> dict[str, Any]:
    source_relative_path = str(descriptor["source_relative_path"])
    return {
        **dict(descriptor),
        "object_key": f"{OBJECT_PREVIEW_PREFIX}/{release_id}/{source_relative_path}",
        "pages_mirror_path": (
            f"{PAGES_MIRROR_PREFIX}/{release_id}/{source_relative_path}"
        ),
    }


def _build_evidence(build_receipt: Mapping[str, Any]) -> dict[str, Any]:
    parity = build_receipt.get("parity")
    if not isinstance(parity, Mapping):
        raise ValueError("feature-tape build receipt parity evidence is missing")
    evidence = {
        "selected_profile_id": build_receipt.get("selected_profile_id"),
        "selected_profile_sha256": build_receipt.get("selected_profile_sha256"),
        "profile_window_sessions": build_receipt.get("profile_window_sessions"),
        "parity": {
            "row_count": parity.get("row_count"),
            "source_projection_sha256": parity.get("source_projection_sha256"),
            "tape_projection_sha256": parity.get("tape_projection_sha256"),
            "selected_profile_result_sha256": parity.get(
                "selected_profile_result_sha256"
            ),
        },
    }
    if not str(evidence["selected_profile_id"] or ""):
        raise ValueError("feature-tape selected profile identity is missing")
    _required_sha256(
        evidence["selected_profile_sha256"],
        "feature-tape selected profile sha256",
    )
    if not isinstance(evidence["profile_window_sessions"], int):
        raise ValueError("feature-tape profile window is invalid")
    if not isinstance(evidence["parity"]["row_count"], int) or evidence["parity"][
        "row_count"
    ] < 1:
        raise ValueError("feature-tape parity row count is invalid")
    for field in (
        "source_projection_sha256",
        "tape_projection_sha256",
        "selected_profile_result_sha256",
    ):
        _required_sha256(evidence["parity"][field], f"feature-tape parity {field}")
    return evidence


def prepare_feature_tape_release(
    *,
    tape_root: Path,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
) -> PreparedFeatureTapeRelease:
    """Verify source evidence and deterministically prepare immutable bytes."""

    tape_root = Path(tape_root).resolve()
    build_receipt = verify_shortterm_feature_tape_build(
        tape_root,
        base_payload=base_payload,
        expected_base_identity=expected_base_identity,
        expected_tape_id=expected_tape_id,
        selected_profile=selected_profile,
        profile_window_sessions=profile_window_sessions,
    )
    manifest = read_feature_tape_manifest(
        tape_root,
        expected_base_identity=expected_base_identity,
        expected_simulation_meta=base_payload["meta"],
        expected_tape_id=expected_tape_id,
    )
    universe_count = int(manifest["universe_count"])
    if universe_count > MAX_PUBLIC_CONVERTER_UNIVERSE_COUNT:
        raise ValueError("R2 feature-tape preview accepts at most 1000 symbols")

    raw_objects = _source_inventory_from_directory(
        tape_root,
        manifest=manifest,
        build_receipt=build_receipt,
    )
    source_descriptors = [row[2] for row in raw_objects]
    release_identity = _release_identity(
        tape_manifest=manifest,
        build_receipt=build_receipt,
        source_objects=source_descriptors,
    )
    release_digest = _sha256(_canonical_bytes(release_identity))
    release_id = release_digest
    object_descriptors = [
        _with_release_paths(row, release_id=release_id) for row in source_descriptors
    ]
    receipt_object_key = (
        f"{OBJECT_PREVIEW_PREFIX}/{release_id}/{RELEASE_RECEIPT_FILENAME}"
    )
    receipt_pages_path = f"{PAGES_MIRROR_PREFIX}/{release_id}/{RELEASE_RECEIPT_FILENAME}"
    receipt: dict[str, Any] = {
        **release_identity,
        "release_id": release_id,
        "release_digest": release_digest,
        "objects": object_descriptors,
        "object_count": len(object_descriptors),
        "receipt_object_key": receipt_object_key,
        "receipt_pages_mirror_path": receipt_pages_path,
        "publication_order": [
            *[str(row["object_key"]) for row in object_descriptors],
            receipt_object_key,
        ],
    }
    receipt["receipt_id"] = _sha256(_canonical_bytes(receipt))
    receipt_bytes_final = _canonical_bytes(receipt, trailing_newline=True)
    if len(receipt_bytes_final) > MAX_RELEASE_RECEIPT_BYTES:
        raise ValueError("R2 feature-tape release receipt exceeds its byte cap")
    prepared_objects = tuple(
        PreparedObject(relative_path=str(descriptor["object_key"]), content=content)
        for (_, content, _), descriptor in zip(raw_objects, object_descriptors, strict=True)
    )
    return PreparedFeatureTapeRelease(receipt=receipt, objects=prepared_objects)


def _receipt_body(receipt: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in receipt.items() if key != "receipt_id"}


def _validate_receipt_contract(receipt: Mapping[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    if set(receipt) != RECEIPT_KEYS:
        raise ValueError("R2 feature-tape receipt fields are not exact")
    if (
        receipt.get("schema_version") != RELEASE_SCHEMA_VERSION
        or receipt.get("delivery") != DELIVERY_MODE
        or receipt.get("safety") != _safety_contract()
    ):
        raise ValueError("R2 feature-tape release contract is invalid")
    receipt_id = _required_sha256(receipt.get("receipt_id"), "release receipt_id")
    if receipt_id != _sha256(_canonical_bytes(_receipt_body(receipt))):
        raise ValueError("R2 feature-tape receipt identity mismatch")
    release_digest = _required_sha256(
        receipt.get("release_digest"),
        "R2 feature-tape release_digest",
    )
    release_id = _required_sha256(receipt.get("release_id"), "R2 release_id")
    if release_id != release_digest:
        raise ValueError("R2 feature-tape release_id is invalid")
    objects = receipt.get("objects")
    if not isinstance(objects, list) or not objects or receipt.get("object_count") != len(objects):
        raise ValueError("R2 feature-tape object inventory is invalid")
    typed_objects: list[dict[str, Any]] = []
    source_objects: list[dict[str, Any]] = []
    for raw in objects:
        if not isinstance(raw, dict):
            raise ValueError("R2 feature-tape object descriptor is invalid")
        descriptor = dict(raw)
        source_descriptor = {
            key: value
            for key, value in descriptor.items()
            if key not in {"object_key", "pages_mirror_path"}
        }
        if set(source_descriptor) != SOURCE_DESCRIPTOR_KEYS:
            raise ValueError("R2 feature-tape source descriptor fields are not exact")
        expected = _with_release_paths(source_descriptor, release_id=release_id)
        if descriptor != expected:
            raise ValueError("R2 feature-tape object path mapping is invalid")
        _required_sha256(descriptor.get("sha256"), "R2 object sha256")
        _required_sha256(
            descriptor.get("uncompressed_sha256"),
            "R2 object uncompressed_sha256",
        )
        if int(descriptor.get("bytes") or 0) < 1 or int(
            descriptor.get("uncompressed_bytes") or 0
        ) < 1:
            raise ValueError("R2 feature-tape object size is invalid")
        _safe_parts(str(descriptor["object_key"]), "R2 object key")
        _safe_parts(str(descriptor["pages_mirror_path"]), "Pages mirror path")
        typed_objects.append(descriptor)
        source_objects.append(source_descriptor)
    identity = {
        "schema_version": receipt["schema_version"],
        "delivery": receipt["delivery"],
        "base_identity": receipt.get("base_identity"),
        "simulation_meta": receipt.get("simulation_meta"),
        "tape_id": receipt.get("tape_id"),
        "build_receipt_id": receipt.get("build_receipt_id"),
        "build_evidence": receipt.get("build_evidence"),
        "universe_count": receipt.get("universe_count"),
        "session_count": receipt.get("session_count"),
        "block_count": receipt.get("block_count"),
        "source_objects": source_objects,
        "safety": receipt["safety"],
    }
    if receipt.get("source_objects") != source_objects:
        raise ValueError("R2 feature-tape source inventory mismatch")
    if _sha256(_canonical_bytes(identity)) != release_digest:
        raise ValueError("R2 feature-tape release identity mismatch")
    receipt_key = f"{OBJECT_PREVIEW_PREFIX}/{release_id}/{RELEASE_RECEIPT_FILENAME}"
    expected_order = [
        *[str(row["object_key"]) for row in typed_objects],
        receipt_key,
    ]
    if (
        receipt.get("receipt_object_key") != receipt_key
        or receipt.get("receipt_pages_mirror_path")
        != f"{PAGES_MIRROR_PREFIX}/{release_id}/{RELEASE_RECEIPT_FILENAME}"
        or receipt.get("publication_order") != expected_order
    ):
        raise ValueError("R2 feature-tape receipt-last contract is invalid")
    return release_id, typed_objects


def _write_prepared_payload_objects(
    prepared: PreparedFeatureTapeRelease,
    *,
    descriptors: list[dict[str, Any]],
    target: Path,
    destination_field: str,
    expected_prefix: str,
) -> None:
    if len(prepared.objects) != len(descriptors):
        raise ValueError("prepared R2 feature-tape object inventory is invalid")
    for prepared_object, descriptor in zip(
        prepared.objects,
        descriptors,
        strict=True,
    ):
        if prepared_object.relative_path != descriptor.get("object_key"):
            raise ValueError("prepared R2 feature-tape object order is unsealed")
        if (
            len(prepared_object.content) != descriptor["bytes"]
            or _sha256(prepared_object.content) != descriptor["sha256"]
        ):
            raise ValueError("prepared R2 feature-tape object bytes differ from receipt")
        destination_path = str(descriptor.get(destination_field) or "")
        if not destination_path.startswith(expected_prefix):
            raise ValueError("prepared R2 feature-tape destination path is invalid")
        relative = destination_path[len(expected_prefix) :]
        destination = target.joinpath(*_safe_parts(relative, "local preview object path"))
        _assert_within(target, destination, "local preview object")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as target_file:
            target_file.write(prepared_object.content)


def _validate_materialized_payload(
    target: Path,
    *,
    prepared: PreparedFeatureTapeRelease,
    descriptors: list[dict[str, Any]],
    release_id: str,
) -> set[str]:
    manifest = read_feature_tape_manifest(
        target,
        expected_base_identity=prepared.receipt["base_identity"],
        expected_simulation_meta=prepared.receipt["simulation_meta"],
        expected_tape_id=str(prepared.receipt["tape_id"]),
    )
    build_receipt = _read_json(
        target / BUILD_RECEIPT_FILENAME,
        byte_cap=MAX_RECEIPT_BYTES,
    )
    if (
        build_receipt.get("receipt_id") != prepared.receipt.get("build_receipt_id")
        or _sha256(_canonical_bytes(_receipt_body(build_receipt)))
        != build_receipt.get("receipt_id")
        or _build_evidence(build_receipt) != prepared.receipt.get("build_evidence")
    ):
        raise ValueError("prepared feature-tape build receipt evidence is invalid")
    derived_inventory = _source_inventory_from_directory(
        target,
        manifest=manifest,
        build_receipt=build_receipt,
    )
    derived_sources = [row[2] for row in derived_inventory]
    derived_objects = [
        _with_release_paths(row, release_id=release_id) for row in derived_sources
    ]
    if (
        prepared.receipt.get("source_objects") != derived_sources
        or descriptors != derived_objects
    ):
        raise ValueError("prepared R2 feature-tape inventory differs from the tape manifest")
    expected_payload_files = {row[0] for row in derived_inventory}
    _assert_exact_local_tree(target, expected_files=expected_payload_files)
    return expected_payload_files


def materialize_feature_tape_release(
    prepared: PreparedFeatureTapeRelease,
    release_root: Path,
) -> Path:
    """Create one local immutable preview directory; never overwrite it."""

    release_id, descriptors = _validate_receipt_contract(prepared.receipt)
    lexical_root = Path(release_root).absolute()
    _assert_lexical_path_no_reparse(lexical_root, "R2 feature-tape release root")
    root = lexical_root.resolve()
    releases_root = root / "previews" / "feature-tape"
    target = releases_root / release_id
    receipt_path = target / RELEASE_RECEIPT_FILENAME
    root.mkdir(parents=True, exist_ok=True)
    _assert_lexical_path_no_reparse(lexical_root, "R2 feature-tape release root")
    releases_root.mkdir(parents=True, exist_ok=True)
    _assert_lexical_path_no_reparse(
        lexical_root / "previews" / "feature-tape",
        "R2 feature-tape preview root",
    )
    _assert_within(root, releases_root, "R2 feature-tape preview root")
    try:
        target.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError("R2 feature-tape release destination already exists") from exc
    # Target mkdir is the create-only reservation. Any interruption leaves an
    # incomplete directory without the receipt, which is intentionally
    # fail-closed and cannot be reused by a later materialization.
    try:
        _write_prepared_payload_objects(
            prepared,
            descriptors=descriptors,
            target=target,
            destination_field="object_key",
            expected_prefix=f"{OBJECT_PREVIEW_PREFIX}/{release_id}/",
        )
        _validate_materialized_payload(
            target,
            prepared=prepared,
            descriptors=descriptors,
            release_id=release_id,
        )

        # The release receipt is deliberately the final file written.
        if _is_link_or_reparse(target) or not target.is_dir():
            raise ValueError("R2 feature-tape release target changed before receipt commit")
        with receipt_path.open("xb") as target_file:
            target_file.write(_canonical_bytes(prepared.receipt, trailing_newline=True))
    except Exception:
        # Do not clean the reserved target. Its absent receipt is durable
        # evidence of an incomplete attempt and future runs fail closed.
        raise
    return receipt_path


def build_feature_tape_preview_manifest_descriptor(
    receipt: Mapping[str, Any],
) -> dict[str, Any]:
    """Build a pure, research-only public-manifest descriptor."""

    _, objects = _validate_receipt_contract(receipt)
    canonical_receipt = _canonical_bytes(receipt, trailing_newline=True)
    descriptor = {
        "schema_version": PREVIEW_DESCRIPTOR_SCHEMA_VERSION,
        "delivery": receipt["delivery"],
        "authority_contract": "public_preview_research_only",
        "preview_only": True,
        "activation_allowed": False,
        "runtime_connected": False,
        "release_id": receipt["release_id"],
        "release_digest": receipt["release_digest"],
        "receipt_id": receipt["receipt_id"],
        "tape_id": receipt["tape_id"],
        "build_receipt_id": receipt["build_receipt_id"],
        "base_identity": receipt["base_identity"],
        "simulation_meta": receipt["simulation_meta"],
        "build_evidence": receipt["build_evidence"],
        "receipt": {
            "object_key": receipt["receipt_object_key"],
            "pages_mirror_path": receipt["receipt_pages_mirror_path"],
            "bytes": len(canonical_receipt),
            "sha256": _sha256(canonical_receipt),
        },
        "objects": objects,
        "publication_order": receipt["publication_order"],
    }
    # Canonical round-trip provides a detached JSON value and rejects aliases.
    return json.loads(_canonical_bytes(descriptor).decode("utf-8"))


def _read_temporary_public_manifest(path: Path) -> dict[str, Any]:
    path = Path(path)
    payload = _read_regular_file(
        path,
        byte_cap=MAX_PUBLIC_MANIFEST_BYTES,
        label="caller-provided temporary public manifest",
    )
    try:
        parsed = json.loads(payload.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("caller-provided temporary public manifest is invalid") from exc
    if not isinstance(parsed, dict):
        raise ValueError("caller-provided temporary public manifest must be an object")
    return parsed


def _atomic_write_temporary_public_manifest(path: Path, payload: Mapping[str, Any]) -> None:
    path = Path(path)
    if path.is_symlink() or _is_link_or_reparse(path):
        raise ValueError("caller-provided temporary public manifest must not be a link")
    temporary = path.with_name(f".{path.name}.feature-tape-preview-{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as target:
            target.write(_canonical_bytes(payload, trailing_newline=True))
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def attach_feature_tape_preview_to_temporary_manifest(
    *,
    temporary_manifest_path: Path,
    receipt: Mapping[str, Any],
) -> dict[str, Any]:
    """Atomically attach only `simulation_feature_tape_preview` to a temp manifest."""

    manifest = _read_temporary_public_manifest(temporary_manifest_path)
    descriptor = build_feature_tape_preview_manifest_descriptor(receipt)
    existing = manifest.get("simulation_feature_tape_preview")
    if existing is not None:
        if existing != descriptor:
            raise ValueError("temporary manifest feature-tape preview already differs")
        return manifest
    preserved = _canonical_bytes(manifest)
    updated = {**manifest, "simulation_feature_tape_preview": descriptor}
    without_preview = {
        key: value
        for key, value in updated.items()
        if key != "simulation_feature_tape_preview"
    }
    if _canonical_bytes(without_preview) != preserved:
        raise ValueError("temporary manifest existing fields changed during preview attach")
    _atomic_write_temporary_public_manifest(temporary_manifest_path, updated)
    return updated


def remove_feature_tape_preview_from_temporary_manifest(
    *,
    temporary_manifest_path: Path,
    expected_receipt_id: str,
) -> dict[str, Any]:
    """Rollback only the separately attached preview field."""

    manifest = _read_temporary_public_manifest(temporary_manifest_path)
    existing = manifest.get("simulation_feature_tape_preview")
    if existing is None:
        return manifest
    if (
        not isinstance(existing, Mapping)
        or existing.get("receipt_id") != _required_sha256(
            expected_receipt_id,
            "expected preview receipt_id",
        )
    ):
        raise ValueError("temporary manifest feature-tape preview rollback pin mismatch")
    restored = {
        key: value
        for key, value in manifest.items()
        if key != "simulation_feature_tape_preview"
    }
    _atomic_write_temporary_public_manifest(temporary_manifest_path, restored)
    return restored


def materialize_feature_tape_pages_mirror(
    prepared: PreparedFeatureTapeRelease,
    *,
    temporary_public_root: Path,
) -> Path:
    """Create a caller-scoped Pages mirror; never writes to a default public path."""

    release_id, descriptors = _validate_receipt_contract(prepared.receipt)
    public_root = Path(temporary_public_root)
    if (
        not public_root.is_dir()
        or public_root.is_symlink()
        or _is_link_or_reparse(public_root)
    ):
        raise ValueError("caller-provided temporary public root is invalid")
    public_root = public_root.resolve()
    preview_parts = ("data", "preview", "feature-tape")
    preview_root = _ensure_safe_lexical_directory_chain(
        public_root,
        relative_parts=preview_parts,
    )
    target = preview_root / release_id
    _assert_safe_existing_directory_chain(
        public_root,
        relative_parts=preview_parts,
    )
    try:
        target.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError("Pages feature-tape preview destination already exists") from exc
    _assert_safe_existing_directory_chain(
        public_root,
        relative_parts=(*preview_parts, release_id),
    )
    receipt_path = target / RELEASE_RECEIPT_FILENAME
    try:
        _assert_safe_existing_directory_chain(
            public_root,
            relative_parts=(*preview_parts, release_id),
        )
        _write_prepared_payload_objects(
            prepared,
            descriptors=descriptors,
            target=target,
            destination_field="pages_mirror_path",
            expected_prefix=f"{PAGES_MIRROR_PREFIX}/{release_id}/",
        )
        expected_payload_files = _validate_materialized_payload(
            target,
            prepared=prepared,
            descriptors=descriptors,
            release_id=release_id,
        )
        # Recheck the complete lexical chain, including the reserved target,
        # immediately before publishing the receipt-last completion marker.
        _assert_safe_existing_directory_chain(
            public_root,
            relative_parts=(*preview_parts, release_id),
        )
        with receipt_path.open("xb") as receipt_file:
            receipt_file.write(_canonical_bytes(prepared.receipt, trailing_newline=True))
        _assert_exact_local_tree(
            target,
            expected_files={*expected_payload_files, RELEASE_RECEIPT_FILENAME},
        )
    except Exception:
        # Keep an incomplete, receipt-less reservation fail-closed.
        raise
    return receipt_path


def verify_local_feature_tape_release(
    *,
    release_root: Path,
    receipt_path: Path,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
) -> dict[str, Any]:
    """Verify local bytes, exact inventory, and the underlying build evidence."""

    lexical_root = Path(release_root).absolute()
    _assert_lexical_path_no_reparse(lexical_root, "R2 feature-tape release root")
    root = lexical_root.resolve()
    receipt_file = Path(receipt_path)
    if not receipt_file.is_file() or receipt_file.is_symlink():
        raise ValueError("R2 feature-tape release receipt is missing or symbolic")
    _assert_within(root, receipt_file, "R2 feature-tape release receipt")
    receipt_bytes = _read_regular_file(
        receipt_file,
        byte_cap=MAX_RELEASE_RECEIPT_BYTES,
        label="R2 feature-tape release receipt",
    )
    try:
        receipt = json.loads(receipt_bytes.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("R2 feature-tape release receipt is invalid") from exc
    if not isinstance(receipt, dict) or receipt_bytes != _canonical_bytes(
        receipt,
        trailing_newline=True,
    ):
        raise ValueError("R2 feature-tape release receipt is not canonical JSON")
    release_id, descriptors = _validate_receipt_contract(receipt)
    release_dir = root / "previews" / "feature-tape" / release_id
    if receipt_file.resolve() != (release_dir / RELEASE_RECEIPT_FILENAME).resolve():
        raise ValueError("R2 feature-tape receipt path does not match release_id")
    expected_files = {RELEASE_RECEIPT_FILENAME}
    for descriptor in descriptors:
        prefix = f"{OBJECT_PREVIEW_PREFIX}/{release_id}/"
        relative = str(descriptor["object_key"])[len(prefix) :]
        expected_files.add(relative)
        object_path = release_dir.joinpath(*_safe_parts(relative, "local release object path"))
        _assert_within(release_dir, object_path, "local release object")
        payload = _read_regular_file(
            object_path,
            byte_cap=max(int(descriptor["bytes"]), 1),
            label=f"local release object {relative}",
        )
        if len(payload) != descriptor["bytes"] or _sha256(payload) != descriptor["sha256"]:
            raise ValueError(f"R2 feature-tape object hash mismatch: {relative}")
    _assert_exact_local_tree(release_dir, expected_files=expected_files)

    verified_build_receipt = verify_shortterm_feature_tape_build(
        release_dir,
        base_payload=base_payload,
        expected_base_identity=expected_base_identity,
        expected_tape_id=expected_tape_id,
        selected_profile=selected_profile,
        profile_window_sessions=profile_window_sessions,
    )
    local_manifest = read_feature_tape_manifest(
        release_dir,
        expected_base_identity=expected_base_identity,
        expected_simulation_meta=base_payload["meta"],
        expected_tape_id=expected_tape_id,
    )
    derived_inventory = _source_inventory_from_directory(
        release_dir,
        manifest=local_manifest,
        build_receipt=verified_build_receipt,
    )
    derived_sources = [row[2] for row in derived_inventory]
    derived_objects = [
        _with_release_paths(row, release_id=release_id) for row in derived_sources
    ]
    if (
        receipt.get("base_identity") != local_manifest.get("base_identity")
        or receipt.get("simulation_meta") != base_payload["meta"]
        or receipt.get("tape_id") != expected_tape_id
        or receipt.get("build_receipt_id") != verified_build_receipt.get("receipt_id")
        or receipt.get("build_evidence") != _build_evidence(verified_build_receipt)
        or receipt.get("build_evidence", {}).get("selected_profile_sha256")
        != hashlib.sha256(_canonical_bytes(selected_profile)).hexdigest()
        or receipt.get("build_evidence", {}).get("profile_window_sessions")
        != profile_window_sessions
        or receipt.get("source_objects") != derived_sources
        or descriptors != derived_objects
    ):
        raise ValueError("R2 feature-tape external identity pin mismatch")
    return receipt


def preview_publication_plan(
    *,
    release_root: Path,
    receipt_path: Path,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
) -> dict[str, Any]:
    """Return byte/hash evidence only; this function cannot publish anything."""

    receipt = verify_local_feature_tape_release(
        release_root=release_root,
        receipt_path=receipt_path,
        base_payload=base_payload,
        expected_base_identity=expected_base_identity,
        expected_tape_id=expected_tape_id,
        selected_profile=selected_profile,
        profile_window_sessions=profile_window_sessions,
    )
    receipt_bytes = Path(receipt_path).read_bytes()
    return {
        "schema_version": "public-r2-feature-tape-publication-plan-v3-preview",
        "release_id": receipt["release_id"],
        "safety": _safety_contract(),
        "objects": [
            *receipt["objects"],
            {
                "kind": "release-receipt",
                "object_key": receipt["receipt_object_key"],
                "pages_mirror_path": receipt["receipt_pages_mirror_path"],
                "content_encoding": "identity",
                "bytes": len(receipt_bytes),
                "sha256": _sha256(receipt_bytes),
                "uncompressed_bytes": len(receipt_bytes),
                "uncompressed_sha256": _sha256(receipt_bytes),
            },
        ],
        "publication_order": receipt["publication_order"],
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-root", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--base-identity", type=Path, required=True)
    parser.add_argument("--tape-id", required=True)
    parser.add_argument("--selected-profile", type=Path, required=True)
    parser.add_argument("--profile-window-sessions", type=int, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = preview_publication_plan(
            release_root=args.release_root,
            receipt_path=args.receipt,
            base_payload=_read_json(args.base, byte_cap=256 * 1024 * 1024),
            expected_base_identity=_read_json(
                args.base_identity,
                byte_cap=MAX_RECEIPT_BYTES,
            ),
            expected_tape_id=args.tape_id,
            selected_profile=_read_json(
                args.selected_profile,
                byte_cap=MAX_RECEIPT_BYTES,
            ),
            profile_window_sessions=args.profile_window_sessions,
        )
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "plan": result}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DELIVERY_MODE",
    "PREVIEW_DESCRIPTOR_SCHEMA_VERSION",
    "PreparedFeatureTapeRelease",
    "PreparedObject",
    "RELEASE_SCHEMA_VERSION",
    "attach_feature_tape_preview_to_temporary_manifest",
    "build_feature_tape_preview_manifest_descriptor",
    "materialize_feature_tape_pages_mirror",
    "materialize_feature_tape_release",
    "prepare_feature_tape_release",
    "preview_publication_plan",
    "remove_feature_tape_preview_from_temporary_manifest",
    "verify_local_feature_tape_release",
]
