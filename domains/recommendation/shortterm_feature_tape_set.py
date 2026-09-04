from __future__ import annotations

import hashlib
import heapq
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Iterator, Mapping, Sequence

from domains.recommendation.shortterm_feature_tape import (
    _symbol_dictionary,
    _validate_identity,
    _validate_simulation_meta,
    iter_feature_tape_rows,
    read_feature_tape_manifest,
)


SCHEMA_VERSION = "shortterm-feature-tape-set-v1"
AUTHORITY_CONTRACT = "research_only_runtime_disconnected"
MAX_PARTITION_COUNT = 4
MAX_PARTITION_UNIVERSE_COUNT = 1_000
MAX_GLOBAL_UNIVERSE_COUNT = 2_500
MAX_SET_MANIFEST_BYTES = 2 * 1024 * 1024

_HASH = re.compile(r"[0-9a-f]{64}")
_SHARED_META_FIELDS = (
    "simulation_logic_version",
    "rs_scoring_version",
    "universe_id",
    "snapshot_scanned_at",
    "membership_mode",
    "selection_mode",
    "signal_price_cutoff",
    "execution_price_basis",
    "anomaly_history_mode",
    "anomaly_scoring_version",
    "simulation_filter_version",
)


def _canonical_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _ordered_fingerprint(values: Iterable[str]) -> str:
    return _sha256("\n".join(values).encode("utf-8"))


def _row_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return str(row.get("session") or ""), str(row.get("code") or "")


def _relative_partition_path(root: Path, child: Path, index: int) -> str:
    root = root.resolve()
    child = child.resolve()
    if root not in child.parents or child.name != f"part-{index:04d}":
        raise ValueError("feature tape set partition path is invalid")
    relative = child.relative_to(root).as_posix()
    if (
        PurePosixPath(relative).is_absolute()
        or ".." in PurePosixPath(relative).parts
        or relative != f"partitions/part-{index:04d}"
    ):
        raise ValueError("feature tape set partition path is invalid")
    return relative


def _merged_rows(
    partition_roots: Sequence[Path],
    partition_manifests: Sequence[Mapping[str, Any]],
) -> Iterator[dict[str, Any]]:
    iterators = [
        iter_feature_tape_rows(
            root,
            expected_base_identity=manifest["base_identity"],
            expected_simulation_meta=manifest["simulation_meta"],
            expected_tape_id=str(manifest["tape_id"]),
        )
        for root, manifest in zip(partition_roots, partition_manifests)
    ]
    previous: tuple[str, str] | None = None
    for row in heapq.merge(*iterators, key=_row_key):
        key = _row_key(row)
        if previous is not None and key <= previous:
            raise ValueError("feature tape set rows overlap or are not ordered")
        previous = key
        yield row


def _global_data_fingerprint(
    partition_roots: Sequence[Path],
    partition_manifests: Sequence[Mapping[str, Any]],
) -> tuple[str, int]:
    digest = hashlib.sha256()
    count = 0
    for row in _merged_rows(partition_roots, partition_manifests):
        digest.update(_canonical_bytes(row))
        digest.update(b"\n")
        count += 1
    return digest.hexdigest(), count


def _homogeneous_feature_tape_schema(
    manifests: Sequence[Mapping[str, Any]],
) -> str:
    schema_versions = {
        str(manifest.get("schema_version") or "") for manifest in manifests
    }
    if len(schema_versions) != 1:
        raise ValueError("feature tape set child schema versions are mixed")
    return next(iter(schema_versions))


def _validated_partition_manifests(
    manifest_path: Path,
    payload: Mapping[str, Any],
) -> tuple[list[Path], list[dict[str, Any]], str]:
    root = Path(manifest_path).resolve().parent
    roots: list[Path] = []
    manifests: list[dict[str, Any]] = []
    observed_codes: list[str] = []
    global_identity = payload["global_base_identity"]
    global_meta = payload["global_simulation_meta"]
    expected_sessions = list(payload["sessions"])
    expected_blocks = [
        (int(row["index"]), list(row["sessions"]))
        for row in payload["blocks"]
    ]
    for descriptor in payload["partitions"]:
        child = (root / str(descriptor["path"])).resolve()
        if root not in child.parents or child.is_symlink():
            raise ValueError("feature tape set partition path is unsafe")
        child_manifest = read_feature_tape_manifest(
            child,
            expected_tape_id=str(descriptor["tape_id"]),
        )
        child_codes = list(child_manifest["codes"])
        child_blocks = [
            (int(row["index"]), list(row["sessions"]))
            for row in child_manifest["blocks"]
        ]
        if (
            int(descriptor["universe_count"])
            != int(child_manifest["universe_count"])
            or descriptor["ordered_codes_sha256"]
            != child_manifest["ordered_codes_sha256"]
            or int(descriptor["row_count"])
            != sum(int(block["row_count"]) for block in child_manifest["blocks"])
            or list(child_manifest["sessions"]) != expected_sessions
            or child_blocks != expected_blocks
        ):
            raise ValueError("feature tape set child descriptor mismatch")
        for field in _SHARED_META_FIELDS:
            if child_manifest["simulation_meta"].get(field) != global_meta.get(field):
                raise ValueError("feature tape set child simulation contract mismatch")
        for field in (
            "schema_version",
            "simulation_logic_version",
            "rs_scoring_version",
            "universe_id",
        ):
            if child_manifest["base_identity"].get(field) != global_identity.get(field):
                raise ValueError("feature tape set child base contract mismatch")
        if set(observed_codes).intersection(child_codes):
            raise ValueError("feature tape set child membership overlaps")
        observed_codes.extend(child_codes)
        roots.append(child)
        manifests.append(child_manifest)
    global_codes = [str(row["code"]) for row in payload["global_symbol_meta"]]
    if sorted(observed_codes) != global_codes:
        raise ValueError("feature tape set child membership mismatch")
    schema_version = _homogeneous_feature_tape_schema(manifests)
    declared_schema = payload.get("feature_tape_schema_version")
    if declared_schema is not None and str(declared_schema) != schema_version:
        raise ValueError("feature tape set child schema version mismatch")
    return roots, manifests, schema_version


def write_feature_tape_set_manifest(
    destination: Path,
    *,
    partition_roots: Sequence[Path],
    global_base_identity: Mapping[str, Any],
    global_simulation_meta: Mapping[str, Any],
    global_symbol_meta: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    destination = Path(destination)
    root = destination.parent.resolve()
    roots = [Path(value).resolve() for value in partition_roots]
    if destination.name != "manifest.json" or destination.exists():
        raise ValueError("feature tape set manifest destination is not create-only")
    if not 1 <= len(roots) <= MAX_PARTITION_COUNT:
        raise ValueError("feature tape set partition count is invalid")

    manifests = [read_feature_tape_manifest(path) for path in roots]
    feature_tape_schema_version = _homogeneous_feature_tape_schema(manifests)
    identity = _validate_identity(global_base_identity)
    meta = _validate_simulation_meta(
        global_simulation_meta,
        base_identity=identity,
    )
    sessions = list(manifests[0]["sessions"])
    block_geometry = [
        (int(block["index"]), list(block["sessions"]))
        for block in manifests[0]["blocks"]
    ]
    shared_meta = manifests[0]["simulation_meta"]
    observed_codes: list[str] = []
    partitions: list[dict[str, Any]] = []
    for index, (path, manifest) in enumerate(zip(roots, manifests)):
        codes = list(manifest["codes"])
        if not 1 <= len(codes) <= MAX_PARTITION_UNIVERSE_COUNT:
            raise ValueError("feature tape set child universe is invalid")
        if list(manifest["sessions"]) != sessions or [
            (int(block["index"]), list(block["sessions"]))
            for block in manifest["blocks"]
        ] != block_geometry:
            raise ValueError("feature tape set child calendar mismatch")
        for field in _SHARED_META_FIELDS:
            if manifest["simulation_meta"].get(field) != shared_meta.get(field):
                raise ValueError("feature tape set child simulation contract mismatch")
        child_identity = manifest["base_identity"]
        for field in (
            "schema_version",
            "simulation_logic_version",
            "rs_scoring_version",
            "universe_id",
        ):
            if (
                child_identity.get(field) != manifests[0]["base_identity"].get(field)
                or child_identity.get(field) != identity.get(field)
            ):
                raise ValueError("feature tape set child base contract mismatch")
        if set(observed_codes).intersection(codes):
            raise ValueError("feature tape set child membership overlaps")
        observed_codes.extend(codes)
        partitions.append(
            {
                "index": index,
                "path": _relative_partition_path(root, path, index),
                "tape_id": manifest["tape_id"],
                "universe_count": len(codes),
                "ordered_codes_sha256": manifest["ordered_codes_sha256"],
                "row_count": sum(int(block["row_count"]) for block in manifest["blocks"]),
            }
        )

    codes = sorted(observed_codes)
    if (
        len(observed_codes) != len(codes)
        or len(set(observed_codes)) != len(codes)
        or not 1 <= len(codes) <= MAX_GLOBAL_UNIVERSE_COUNT
    ):
        raise ValueError("feature tape set global codes must be ordered and bounded")
    symbol_meta = _symbol_dictionary(global_symbol_meta, ordered_codes=codes)
    child_symbol_meta = sorted(
        (
            dict(row)
            for manifest in manifests
            for row in manifest["symbol_meta"]
        ),
        key=lambda row: str(row["code"]),
    )
    if symbol_meta != child_symbol_meta:
        raise ValueError("feature tape set global symbol metadata mismatch")
    membership = _ordered_fingerprint(codes)
    if (
        int(identity.get("universe_count") or 0) != len(codes)
        or identity.get("membership_fingerprint") != membership
        or int(meta.get("universe_count") or 0) != len(codes)
        or meta.get("membership_fingerprint") != membership
        or meta.get("base_id") != identity.get("base_id")
    ):
        raise ValueError("feature tape set global identity mismatch")
    for field in _SHARED_META_FIELDS:
        if meta.get(field) != shared_meta.get(field):
            raise ValueError("feature tape set global simulation contract mismatch")

    data_fingerprint, row_count = _global_data_fingerprint(roots, manifests)
    if row_count != int(meta.get("replay_row_count") or -1):
        raise ValueError("feature tape set global replay row count mismatch")
    body = {
        "schema_version": SCHEMA_VERSION,
        "feature_tape_schema_version": feature_tape_schema_version,
        "authority_contract": AUTHORITY_CONTRACT,
        "research_only": True,
        "live_authority": False,
        "activation_allowed": False,
        "partition_semantics": "storage_only_global_session_reducer_required",
        "universe_count": len(codes),
        "session_count": len(sessions),
        "row_count": row_count,
        "ordered_codes_sha256": membership,
        "session_fingerprint": _ordered_fingerprint(sessions),
        "global_data_fingerprint": data_fingerprint,
        "global_base_identity": identity,
        "global_simulation_meta": meta,
        "global_symbol_meta": symbol_meta,
        "sessions": sessions,
        "blocks": [
            {"index": index, "sessions": block_sessions}
            for index, block_sessions in block_geometry
        ],
        "partitions": partitions,
    }
    identity_payload = _canonical_bytes(body).decode("utf-8")
    payload = {
        **body,
        "manifest_identity_payload": identity_payload,
        "set_id": _sha256(identity_payload.encode("utf-8")),
    }
    encoded = _canonical_bytes(payload) + b"\n"
    if len(encoded) > MAX_SET_MANIFEST_BYTES:
        raise ValueError("feature tape set manifest exceeds the byte cap")
    destination.write_bytes(encoded)
    return payload


def _read_validated_feature_tape_set(
    source: Path,
    *,
    expected_set_id: str | None = None,
) -> tuple[dict[str, Any], list[Path], list[dict[str, Any]]]:
    source = Path(source)
    if (
        not source.is_file()
        or source.is_symlink()
        or source.stat().st_size > MAX_SET_MANIFEST_BYTES
    ):
        raise ValueError("feature tape set manifest is unreadable")
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("feature tape set manifest is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("feature tape set manifest is invalid")
    identity_payload = payload.get("manifest_identity_payload")
    body = {
        key: value
        for key, value in payload.items()
        if key not in {"manifest_identity_payload", "set_id"}
    }
    if (
        not isinstance(identity_payload, str)
        or _canonical_bytes(body).decode("utf-8") != identity_payload
        or payload.get("set_id") != _sha256(identity_payload.encode("utf-8"))
        or body.get("schema_version") != SCHEMA_VERSION
        or body.get("authority_contract") != AUTHORITY_CONTRACT
        or body.get("research_only") is not True
        or body.get("live_authority") is not False
        or body.get("activation_allowed") is not False
        or body.get("partition_semantics")
        != "storage_only_global_session_reducer_required"
    ):
        raise ValueError("feature tape set manifest identity mismatch")
    if expected_set_id is not None and payload.get("set_id") != expected_set_id:
        raise ValueError("feature tape set expected identity mismatch")
    partitions = body.get("partitions")
    if not isinstance(partitions, list) or not 1 <= len(partitions) <= MAX_PARTITION_COUNT:
        raise ValueError("feature tape set partitions are invalid")
    if any(
        not isinstance(row, Mapping)
        or row.get("index") != index
        or row.get("path") != f"partitions/part-{index:04d}"
        or not _HASH.fullmatch(str(row.get("tape_id") or ""))
        or not 1 <= int(row.get("universe_count") or 0) <= MAX_PARTITION_UNIVERSE_COUNT
        for index, row in enumerate(partitions)
    ):
        raise ValueError("feature tape set partition descriptor is invalid")
    symbol_meta = body.get("global_symbol_meta")
    sessions = body.get("sessions")
    blocks = body.get("blocks")
    identity = body.get("global_base_identity")
    meta = body.get("global_simulation_meta")
    if (
        not isinstance(symbol_meta, list)
        or not isinstance(sessions, list)
        or not isinstance(blocks, list)
        or not isinstance(identity, Mapping)
        or not isinstance(meta, Mapping)
    ):
        raise ValueError("feature tape set global contract is missing")
    codes = [str(row.get("code") or "") for row in symbol_meta if isinstance(row, Mapping)]
    try:
        validated_identity = _validate_identity(identity)
        validated_meta = _validate_simulation_meta(
            meta,
            base_identity=validated_identity,
        )
        validated_symbol_meta = _symbol_dictionary(symbol_meta, ordered_codes=codes)
    except ValueError as exc:
        raise ValueError("feature tape set global contract is invalid") from exc
    if (
        len(codes) != len(symbol_meta)
        or codes != sorted(set(codes))
        or not 1 <= len(codes) <= MAX_GLOBAL_UNIVERSE_COUNT
        or sessions != sorted(set(str(value) for value in sessions))
        or int(body.get("universe_count") or 0) != len(codes)
        or int(body.get("session_count") or 0) != len(sessions)
        or sum(int(row.get("universe_count") or 0) for row in partitions)
        != len(codes)
        or sum(int(row.get("row_count") or 0) for row in partitions)
        != int(body.get("row_count") or -1)
        or body.get("ordered_codes_sha256") != _ordered_fingerprint(codes)
        or body.get("session_fingerprint") != _ordered_fingerprint(sessions)
        or int(identity.get("universe_count") or 0) != len(codes)
        or identity.get("membership_fingerprint") != body.get("ordered_codes_sha256")
        or int(meta.get("universe_count") or 0) != len(codes)
        or meta.get("membership_fingerprint") != body.get("ordered_codes_sha256")
        or meta.get("base_id") != identity.get("base_id")
        or int(meta.get("replay_row_count") or -1) != int(body.get("row_count") or -2)
        or _canonical_bytes(validated_identity) != _canonical_bytes(identity)
        or _canonical_bytes(validated_meta) != _canonical_bytes(meta)
        or validated_symbol_meta != symbol_meta
    ):
        raise ValueError("feature tape set global contract is invalid")
    if (
        len(blocks) < 1
        or any(
            not isinstance(row, Mapping)
            or row.get("index") != index
            or not isinstance(row.get("sessions"), list)
            for index, row in enumerate(blocks)
        )
        or [session for row in blocks for session in row["sessions"]] != sessions
    ):
        raise ValueError("feature tape set global block geometry is invalid")
    roots, manifests, _schema_version = _validated_partition_manifests(
        source,
        payload,
    )
    return payload, roots, manifests


def read_feature_tape_set_manifest(
    source: Path,
    *,
    expected_set_id: str | None = None,
) -> dict[str, Any]:
    payload, _roots, _manifests = _read_validated_feature_tape_set(
        source,
        expected_set_id=expected_set_id,
    )
    return payload


def iter_feature_tape_set_rows(
    source: Path,
    *,
    expected_set_id: str | None = None,
) -> Iterator[dict[str, Any]]:
    manifest_path = Path(source).resolve()
    payload, roots, manifests = _read_validated_feature_tape_set(
        manifest_path,
        expected_set_id=expected_set_id,
    )

    digest = hashlib.sha256()
    count = 0
    seen_codes: set[str] = set()
    seen_sessions: set[str] = set()
    for row in _merged_rows(roots, manifests):
        digest.update(_canonical_bytes(row))
        digest.update(b"\n")
        count += 1
        seen_codes.add(str(row["code"]))
        seen_sessions.add(str(row["session"]))
        yield row
    if (
        count != int(payload["row_count"])
        or digest.hexdigest() != payload["global_data_fingerprint"]
        or _ordered_fingerprint(sorted(seen_codes)) != payload["ordered_codes_sha256"]
        or _ordered_fingerprint(sorted(seen_sessions)) != payload["session_fingerprint"]
    ):
        raise ValueError("feature tape set global coverage mismatch")


__all__ = [
    "AUTHORITY_CONTRACT",
    "MAX_GLOBAL_UNIVERSE_COUNT",
    "MAX_PARTITION_UNIVERSE_COUNT",
    "SCHEMA_VERSION",
    "iter_feature_tape_set_rows",
    "read_feature_tape_set_manifest",
    "write_feature_tape_set_manifest",
]
