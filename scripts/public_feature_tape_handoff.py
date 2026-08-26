"""Seal, transfer, verify, and adopt public-only feature-tape artifacts.

The transfer lane is deliberately disconnected from broker and order authority.
It accepts only exact, content-addressed inputs and adopts into the existing
immutable live feature-tape release tree with a create-only atomic rename.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
)
from domains.recommendation.simulation_service import (
    SHORTTERM_RS_SCORING_VERSION,
    SHORTTERM_SIMULATION_LOGIC_VERSION,
)
from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.universe.active_universe import (
    load_active_universe,
    resolve_active_source_shadow_path,
)
from domains.universe.shadow_universe import verify_shadow_universe
from scripts.build_partitioned_shortterm_feature_tape import (
    DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    RECEIPT_FILENAME,
    RECEIPT_SCHEMA_VERSIONS,
    _acquire_heavy_operation_lock,
    _daily_prefix_fingerprint,
    _read_daily_frame,
    _release_heavy_operation_lock,
    partition_symbol_metadata_by_group,
)
from scripts.prepare_live_partitioned_feature_tape import (
    _latest_daily_cache_session,
    _load_current_scan_timestamp,
)


INPUT_SCHEMA_VERSION = "public-feature-tape-input-v1"
TRANSFER_SCHEMA_VERSION = "public-feature-tape-transfer-v1"
INPUT_RECEIPT_NAME = "input-receipt.json"
INPUT_ARCHIVE_NAME = "input.tar"
TRANSFER_RECEIPT_NAME = "transfer-receipt.json"
TRANSFER_ARCHIVE_NAME = "feature-tape.tar"
MAX_INPUT_ARCHIVE_BYTES = 1024 * 1024 * 1024
MAX_TRANSFER_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_INPUT_FILE_BYTES = 64 * 1024 * 1024
MAX_TRANSFER_FILE_BYTES = 64 * 1024 * 1024
MAX_INPUT_FILES = 2_504
MAX_TRANSFER_FILES = 128
_SHA256 = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
KST = timezone(timedelta(hours=9))


class TransferPackageRejected(ValueError):
    """The optional public transfer cannot be trusted or adopted."""


def _compatible_scan_timestamp(receipt_value: Any, expected_value: Any) -> bool:
    """Accept a sealed daily tape across later same-session scan refreshes."""

    try:
        receipt_at = datetime.fromisoformat(str(receipt_value).replace("Z", "+00:00"))
        expected_at = datetime.fromisoformat(str(expected_value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if receipt_at.tzinfo is None or expected_at.tzinfo is None:
        return False
    return (
        receipt_at <= expected_at
        and receipt_at.astimezone(KST).date() == expected_at.astimezone(KST).date()
    )


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_value(value: Any) -> str:
    return _sha256_bytes(_canonical_bytes(value))


def _sha256_file(path: Path, *, byte_cap: int) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > byte_cap:
                raise TransferPackageRejected("feature-tape package file exceeds its byte cap")
            digest.update(chunk)
    return size, digest.hexdigest()


def _is_link_or_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    return bool(
        path.is_symlink()
        or (
            getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            and getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    )


def _rename_create_only(source: Path, destination: Path) -> None:
    if os.path.lexists(destination):
        raise TransferPackageRejected("feature-tape create-only destination exists")
    if os.name == "posix":
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            raise TransferPackageRejected("feature-tape create-only rename is unavailable")
        renameat2.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        renameat2.restype = ctypes.c_int
        result = renameat2(
            -100,
            os.fsencode(source),
            -100,
            os.fsencode(destination),
            1,
        )
        if result != 0:
            error_number = ctypes.get_errno()
            if error_number in {errno.EEXIST, errno.ENOTEMPTY}:
                raise TransferPackageRejected(
                    "feature-tape create-only destination appeared"
                )
            raise OSError(error_number, os.strerror(error_number), source, destination)
        return
    try:
        os.rename(source, destination)
    except FileExistsError as exc:
        raise TransferPackageRejected(
            "feature-tape create-only destination appeared"
        ) from exc


def _safe_relative(value: object) -> str:
    token = str(value or "")
    if not token or "\\" in token or "\x00" in token:
        raise TransferPackageRejected("feature-tape package path is unsafe")
    path = PurePosixPath(token)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise TransferPackageRejected("feature-tape package path is unsafe")
    return path.as_posix()


def _load_json_no_duplicates(path: Path, *, label: str) -> dict[str, Any]:
    if not path.is_file() or _is_link_or_reparse(path):
        raise TransferPackageRejected(f"{label} is not a regular file")

    def pairs(values: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in values:
            if key in result:
                raise TransferPackageRejected(f"{label} contains a duplicate key")
            result[key] = value
        return result

    try:
        payload = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)
    except TransferPackageRejected:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise TransferPackageRejected(f"{label} is unreadable") from exc
    if not isinstance(payload, dict):
        raise TransferPackageRejected(f"{label} must be an object")
    return payload


def _validated_inventory(
    raw: object,
    *,
    max_files: int,
    max_file_bytes: int,
) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw or len(raw) > max_files:
        raise TransferPackageRejected("feature-tape package inventory is invalid")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, Mapping):
            raise TransferPackageRejected("feature-tape package inventory row is invalid")
        relative = _safe_relative(item.get("path"))
        if relative in seen:
            raise TransferPackageRejected("feature-tape package inventory contains a duplicate path")
        seen.add(relative)
        try:
            size = int(item.get("bytes"))
        except (TypeError, ValueError) as exc:
            raise TransferPackageRejected("feature-tape package inventory size is invalid") from exc
        digest = str(item.get("sha256") or "")
        if size < 0 or size > max_file_bytes or _SHA256.fullmatch(digest) is None:
            raise TransferPackageRejected("feature-tape package inventory identity is invalid")
        result.append({"path": relative, "bytes": size, "sha256": digest})
    if [row["path"] for row in result] != sorted(seen):
        raise TransferPackageRejected("feature-tape package inventory is not canonical")
    return result


def _inventory_for_files(
    files: Sequence[tuple[str, Path]],
    *,
    max_files: int,
    max_file_bytes: int,
) -> list[dict[str, Any]]:
    if not files or len(files) > max_files:
        raise TransferPackageRejected("feature-tape package inventory is invalid")
    normalized: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for relative, source in files:
        safe = _safe_relative(relative)
        path = Path(source)
        if safe in seen or not path.is_file() or _is_link_or_reparse(path):
            raise TransferPackageRejected("feature-tape package source inventory is unsafe")
        seen.add(safe)
        normalized.append((safe, path))
    result: list[dict[str, Any]] = []
    for relative, source in sorted(normalized):
        size, digest = _sha256_file(source, byte_cap=max_file_bytes)
        result.append({"path": relative, "bytes": size, "sha256": digest})
    return result


def _write_deterministic_tar(
    archive_path: Path,
    *,
    files: Sequence[tuple[str, Path]],
) -> None:
    sources = {relative: Path(path) for relative, path in files}
    with archive_path.open("xb") as raw, tarfile.open(
        fileobj=raw,
        mode="w",
        format=tarfile.USTAR_FORMAT,
    ) as archive:
        for relative in sorted(sources):
            source = sources[relative]
            info = tarfile.TarInfo(relative)
            info.size = source.stat().st_size
            info.mode = 0o600
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mtime = 0
            with source.open("rb") as handle:
                archive.addfile(info, handle)


def _verify_archive(
    archive_path: Path,
    *,
    inventory: Sequence[Mapping[str, Any]],
    expected_bytes: int,
    expected_sha256: str,
    archive_byte_cap: int,
) -> None:
    if not archive_path.is_file() or _is_link_or_reparse(archive_path):
        raise TransferPackageRejected("feature-tape package archive is not a regular file")
    size, digest = _sha256_file(archive_path, byte_cap=archive_byte_cap)
    if size != expected_bytes or digest != expected_sha256:
        raise TransferPackageRejected("feature-tape package archive identity mismatch")
    expected = {str(row["path"]): dict(row) for row in inventory}
    seen: set[str] = set()
    try:
        with tarfile.open(archive_path, "r:") as archive:
            for member in archive:
                relative = _safe_relative(member.name)
                if relative in seen:
                    raise TransferPackageRejected("feature-tape package archive contains a duplicate path")
                seen.add(relative)
                if not member.isfile() or member.issym() or member.islnk() or member.isdev():
                    raise TransferPackageRejected("feature-tape package archive contains a non-regular entry")
                descriptor = expected.get(relative)
                if descriptor is None or int(member.size) != int(descriptor["bytes"]):
                    raise TransferPackageRejected("feature-tape package archive inventory mismatch")
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise TransferPackageRejected("feature-tape package archive member is unreadable")
                digest_member = hashlib.sha256()
                observed = 0
                while True:
                    chunk = extracted.read(1024 * 1024)
                    if not chunk:
                        break
                    observed += len(chunk)
                    if observed > int(descriptor["bytes"]):
                        raise TransferPackageRejected("feature-tape package archive member is oversized")
                    digest_member.update(chunk)
                if observed != int(descriptor["bytes"]) or digest_member.hexdigest() != descriptor["sha256"]:
                    raise TransferPackageRejected("feature-tape package archive member identity mismatch")
    except TransferPackageRejected:
        raise
    except (OSError, tarfile.TarError) as exc:
        raise TransferPackageRejected("feature-tape package archive is unreadable") from exc
    if seen != set(expected):
        raise TransferPackageRejected("feature-tape package archive inventory is incomplete")


def _extract_verified_archive(
    archive_path: Path,
    *,
    inventory: Sequence[Mapping[str, Any]],
    destination: Path,
) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    expected = {str(row["path"]): dict(row) for row in inventory}
    root = destination.resolve()
    try:
        with tarfile.open(archive_path, "r:") as archive:
            for member in archive:
                relative = _safe_relative(member.name)
                descriptor = expected.get(relative)
                if descriptor is None or not member.isfile():
                    raise TransferPackageRejected("feature-tape package extraction inventory mismatch")
                target = destination / Path(PurePosixPath(relative))
                target.parent.mkdir(parents=True, exist_ok=True)
                if root not in target.resolve().parents:
                    raise TransferPackageRejected("feature-tape package extraction escaped its root")
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise TransferPackageRejected("feature-tape package extraction member is unreadable")
                digest = hashlib.sha256()
                observed = 0
                with target.open("xb") as output:
                    while True:
                        chunk = extracted.read(1024 * 1024)
                        if not chunk:
                            break
                        observed += len(chunk)
                        if observed > int(descriptor["bytes"]):
                            raise TransferPackageRejected("feature-tape package extraction member is oversized")
                        output.write(chunk)
                        digest.update(chunk)
                if observed != int(descriptor["bytes"]) or digest.hexdigest() != descriptor["sha256"]:
                    raise TransferPackageRejected("feature-tape package extraction identity mismatch")
    except Exception:
        if destination.exists() and not _is_link_or_reparse(destination):
            shutil.rmtree(destination)
        raise


def _write_package_directory(
    output_dir: Path,
    *,
    archive_name: str,
    receipt_name: str,
    files: Sequence[tuple[str, Path]],
    receipt_body: dict[str, Any],
    identity_key: str,
    archive_byte_cap: int,
) -> dict[str, Any]:
    destination = Path(output_dir)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or _is_link_or_reparse(destination.parent):
        raise TransferPackageRejected("feature-tape package destination must be create-only")
    staging = destination.with_name(f".{destination.name}-{uuid.uuid4().hex[:8]}")
    try:
        staging.mkdir()
        archive_path = staging / archive_name
        _write_deterministic_tar(archive_path, files=files)
        archive_size, archive_sha256 = _sha256_file(archive_path, byte_cap=archive_byte_cap)
        body = {
            **receipt_body,
            "archive_name": archive_name,
            "archive_bytes": archive_size,
            "archive_sha256": archive_sha256,
        }
        body[identity_key] = _sha256_value(body)
        (staging / receipt_name).write_bytes(_canonical_bytes(body) + b"\n")
        _rename_create_only(staging, destination)
        return body
    except Exception:
        if staging.exists() and not _is_link_or_reparse(staging):
            shutil.rmtree(staging)
        raise


def seal_input_snapshot(
    *,
    active_universe_path: Path,
    daily_cache_root: Path,
    output_dir: Path,
    scan_snapshot_path: Path | None = None,
) -> dict[str, Any]:
    active_path = Path(active_universe_path).resolve()
    daily_root = Path(daily_cache_root).resolve()
    active = load_active_universe(active_path)
    codes = [str(value) for value in active["codes"]]
    source_shadow_path = resolve_active_source_shadow_path(active, active_path=active_path)
    source_shadow = json.loads(source_shadow_path.read_text(encoding="utf-8"))
    verified_shadow = verify_shadow_universe(source_shadow)
    if (
        source_shadow.get("artifact_fingerprint")
        != active["source_shadow_artifact_fingerprint"]
        or verified_shadow.get("membership_fingerprint")
        != active["membership_fingerprint"]
    ):
        raise TransferPackageRejected("feature-tape input source shadow mismatch")
    latest_scan = (
        Path(scan_snapshot_path).resolve()
        if scan_snapshot_path is not None
        else active_path.parents[1] / "latest_scan.json"
    )
    scanned_at = _load_current_scan_timestamp(
        active_path,
        expected_codes=codes,
        scan_snapshot_path=latest_scan,
    )
    session = _latest_daily_cache_session(daily_root, codes=codes)
    files: list[tuple[str, Path]] = [
        ("active-universe/current.json", active_path),
        (
            f"active-universe/sources/{active['source_shadow_artifact_fingerprint']}.json",
            source_shadow_path,
        ),
        ("latest_scan.json", latest_scan),
    ]
    files.extend((f"daily/{code}.pkl", daily_root / f"{code}.pkl") for code in codes)
    inventory = _inventory_for_files(
        files,
        max_files=MAX_INPUT_FILES,
        max_file_bytes=MAX_INPUT_FILE_BYTES,
    )
    body = {
        "schema_version": INPUT_SCHEMA_VERSION,
        "public_simulation_only": True,
        "orders_authorized": False,
        "live_authority": False,
        "active_universe_artifact_id": active["artifact_id"],
        "source_shadow_artifact_fingerprint": active[
            "source_shadow_artifact_fingerprint"
        ],
        "membership_fingerprint": active["membership_fingerprint"],
        "universe_count": active["universe_count"],
        "daily_cache_as_of": session,
        "snapshot_scanned_at": scanned_at,
        "inventory": inventory,
    }
    return _write_package_directory(
        output_dir,
        archive_name=INPUT_ARCHIVE_NAME,
        receipt_name=INPUT_RECEIPT_NAME,
        files=files,
        receipt_body=body,
        identity_key="input_id",
        archive_byte_cap=MAX_INPUT_ARCHIVE_BYTES,
    )


def verify_input_package(
    receipt_path: Path,
    archive_path: Path,
    *,
    extract_to: Path | None = None,
) -> dict[str, Any]:
    receipt = _load_json_no_duplicates(Path(receipt_path), label="feature-tape input receipt")
    body = dict(receipt)
    input_id = str(body.pop("input_id", ""))
    if (
        receipt.get("schema_version") != INPUT_SCHEMA_VERSION
        or _SHA256.fullmatch(input_id) is None
        or _sha256_value(body) != input_id
        or receipt.get("public_simulation_only") is not True
        or receipt.get("orders_authorized") is not False
        or receipt.get("live_authority") is not False
        or receipt.get("archive_name") != INPUT_ARCHIVE_NAME
    ):
        raise TransferPackageRejected("feature-tape input authority or identity is invalid")
    inventory = _validated_inventory(
        receipt.get("inventory"),
        max_files=MAX_INPUT_FILES,
        max_file_bytes=MAX_INPUT_FILE_BYTES,
    )
    _verify_archive(
        Path(archive_path),
        inventory=inventory,
        expected_bytes=int(receipt.get("archive_bytes") or -1),
        expected_sha256=str(receipt.get("archive_sha256") or ""),
        archive_byte_cap=MAX_INPUT_ARCHIVE_BYTES,
    )
    if extract_to is not None:
        _extract_verified_archive(
            Path(archive_path),
            inventory=inventory,
            destination=Path(extract_to),
        )
    return receipt


def _expected_tape_files(source: Path, manifest: Mapping[str, Any]) -> list[tuple[str, Path]]:
    relative_paths = ["manifest.json", RECEIPT_FILENAME]
    for partition in manifest.get("partitions") or []:
        partition_path = _safe_relative(partition.get("path"))
        child_root = source / Path(PurePosixPath(partition_path))
        child_manifest = json.loads((child_root / "manifest.json").read_text(encoding="utf-8"))
        relative_paths.append(f"{partition_path}/manifest.json")
        for block in child_manifest.get("blocks") or []:
            relative_paths.append(
                f"{partition_path}/{_safe_relative(block.get('path'))}"
            )
    if len(relative_paths) != len(set(relative_paths)):
        raise TransferPackageRejected("feature-tape source inventory contains duplicates")
    observed = sorted(
        path.relative_to(source).as_posix()
        for path in source.rglob("*")
        if path.is_file()
    )
    expected = sorted(relative_paths)
    if observed != expected:
        raise TransferPackageRejected("feature-tape source inventory is not exact")
    for path in source.rglob("*"):
        if _is_link_or_reparse(path):
            raise TransferPackageRejected("feature-tape source contains a link or reparse")
    return [(relative, source / Path(PurePosixPath(relative))) for relative in expected]


def build_transfer_package(
    *,
    tape_root: Path,
    output_dir: Path,
    source_commit: str,
    input_id: str,
    active_universe_path: Path,
) -> dict[str, Any]:
    if _COMMIT.fullmatch(str(source_commit)) is None:
        raise TransferPackageRejected("feature-tape transfer source commit is invalid")
    if _SHA256.fullmatch(str(input_id)) is None:
        raise TransferPackageRejected("feature-tape transfer input identity is invalid")
    source = Path(tape_root).resolve()
    if not source.is_dir() or _is_link_or_reparse(source):
        raise TransferPackageRejected("feature-tape transfer source is unsafe")
    active = load_active_universe(Path(active_universe_path))
    manifest = read_feature_tape_set_manifest(source / "manifest.json")
    inner = _load_json_no_duplicates(source / RECEIPT_FILENAME, label="feature-tape build receipt")
    inner_body = dict(inner)
    receipt_id = str(inner_body.pop("receipt_id", ""))
    identity = dict(manifest.get("global_base_identity") or {})
    simulation = dict(manifest.get("global_simulation_meta") or {})
    if (
        inner.get("schema_version") not in RECEIPT_SCHEMA_VERSIONS
        or _SHA256.fullmatch(receipt_id) is None
        or _sha256_value(inner_body) != receipt_id
        or inner.get("authority_contract") != "research_only_runtime_disconnected"
        or inner.get("research_only") is not True
        or inner.get("live_authority") is not False
        or inner.get("activation_allowed") is not False
        or inner.get("runtime_connected") is not False
        or inner.get("orders_authorized") is not False
        or simulation.get("orders_authorized") is not False
        or inner.get("set_id") != manifest.get("set_id")
        or inner.get("shadow_membership_fingerprint")
        != active["membership_fingerprint"]
        or inner.get("shadow_universe_artifact_fingerprint")
        != active["source_shadow_artifact_fingerprint"]
        or int(inner.get("universe_count") or 0) != active["universe_count"]
    ):
        raise TransferPackageRejected("feature-tape build authority or identity is invalid")
    decoded_rows = sum(1 for _ in iter_feature_tape_set_rows(source / "manifest.json"))
    if decoded_rows != int(manifest.get("row_count") or -1):
        raise TransferPackageRejected("feature-tape decoded row count mismatch")
    files = _expected_tape_files(source, manifest)
    inventory = _inventory_for_files(
        files,
        max_files=MAX_TRANSFER_FILES,
        max_file_bytes=MAX_TRANSFER_FILE_BYTES,
    )
    body = {
        "schema_version": TRANSFER_SCHEMA_VERSION,
        "source_commit": source_commit,
        "input_id": input_id,
        "public_simulation_only": True,
        "orders_authorized": False,
        "live_authority": False,
        "active_universe_artifact_id": active["artifact_id"],
        "source_shadow_artifact_fingerprint": active[
            "source_shadow_artifact_fingerprint"
        ],
        "membership_fingerprint": active["membership_fingerprint"],
        "universe_count": active["universe_count"],
        "daily_cache_as_of": inner.get("daily_cache_as_of"),
        "snapshot_scanned_at": identity.get("snapshot_scanned_at"),
        "daily_partition_prefix_fingerprints": inner.get(
            "daily_partition_prefix_fingerprints"
        ),
        "selected_profile_id": inner.get("selected_profile_id"),
        "selected_profile_sha256": inner.get("selected_profile_sha256"),
        "simulation_logic_version": identity.get("simulation_logic_version"),
        "rs_scoring_version": identity.get("rs_scoring_version"),
        "set_id": manifest.get("set_id"),
        "set_manifest_sha256": inner.get("set_manifest_sha256"),
        "receipt_id": receipt_id,
        "partition_count": len(manifest.get("partitions") or []),
        "row_count": decoded_rows,
        "inventory": inventory,
    }
    return _write_package_directory(
        output_dir,
        archive_name=TRANSFER_ARCHIVE_NAME,
        receipt_name=TRANSFER_RECEIPT_NAME,
        files=files,
        receipt_body=body,
        identity_key="package_id",
        archive_byte_cap=MAX_TRANSFER_ARCHIVE_BYTES,
    )


def verify_transfer_package(
    receipt_path: Path,
    archive_path: Path,
    *,
    expected_source_commit: str,
) -> dict[str, Any]:
    if _COMMIT.fullmatch(str(expected_source_commit)) is None:
        raise TransferPackageRejected("feature-tape expected source commit is invalid")
    receipt = _load_json_no_duplicates(
        Path(receipt_path), label="feature-tape transfer receipt"
    )
    body = dict(receipt)
    package_id = str(body.pop("package_id", ""))
    if (
        receipt.get("schema_version") != TRANSFER_SCHEMA_VERSION
        or _SHA256.fullmatch(package_id) is None
        or _sha256_value(body) != package_id
        or receipt.get("archive_name") != TRANSFER_ARCHIVE_NAME
    ):
        raise TransferPackageRejected("feature-tape transfer receipt identity is invalid")
    if (
        receipt.get("public_simulation_only") is not True
        or receipt.get("orders_authorized") is not False
        or receipt.get("live_authority") is not False
    ):
        raise TransferPackageRejected("feature-tape transfer authority is invalid")
    if (
        _COMMIT.fullmatch(str(receipt.get("source_commit") or "")) is None
        or receipt.get("source_commit") != expected_source_commit
    ):
        raise TransferPackageRejected("feature-tape transfer source commit mismatch")
    inventory = _validated_inventory(
        receipt.get("inventory"),
        max_files=MAX_TRANSFER_FILES,
        max_file_bytes=MAX_TRANSFER_FILE_BYTES,
    )
    _verify_archive(
        Path(archive_path),
        inventory=inventory,
        expected_bytes=int(receipt.get("archive_bytes") or -1),
        expected_sha256=str(receipt.get("archive_sha256") or ""),
        archive_byte_cap=MAX_TRANSFER_ARCHIVE_BYTES,
    )
    return receipt


def _current_daily_prefixes(
    *,
    daily_cache_root: Path,
    symbol_meta: Sequence[Mapping[str, Any]],
    session: str,
    partition_limit: int,
) -> list[str]:
    partitions = partition_symbol_metadata_by_group(
        symbol_meta,
        partition_limit=partition_limit,
    )
    fingerprints: list[str] = []
    for partition in partitions:
        frames = {
            str(row["code"]): _read_daily_frame(
                Path(daily_cache_root),
                str(row["code"]),
                as_of=session,
            )
            for row in partition
        }
        fingerprints.append(
            _daily_prefix_fingerprint(frames, through_session=session)
        )
    return fingerprints


def _validate_adoption_contents(
    root: Path,
    *,
    receipt: Mapping[str, Any],
    active: Mapping[str, Any],
    daily_cache_root: Path,
    selected_profile: Mapping[str, Any],
    partition_limit: int,
    expected_scan_timestamp: str,
) -> dict[str, Any]:
    manifest = read_feature_tape_set_manifest(
        root / "manifest.json",
        expected_set_id=str(receipt.get("set_id") or ""),
    )
    inner = _load_json_no_duplicates(root / RECEIPT_FILENAME, label="feature-tape adopted build receipt")
    inner_body = dict(inner)
    inner_receipt_id = str(inner_body.pop("receipt_id", ""))
    identity = dict(manifest.get("global_base_identity") or {})
    simulation = dict(manifest.get("global_simulation_meta") or {})
    expected_symbol_meta = [
        {
            "code": str(row["code"]),
            "name": str(row["name"]),
            "group_key": str(row["group_key"]),
        }
        for row in active["rows"]
    ]
    observed_symbol_meta = [
        {
            "code": str(row.get("code") or ""),
            "name": str(row.get("name") or ""),
            "group_key": str(row.get("group_key") or ""),
        }
        for row in manifest.get("global_symbol_meta") or []
    ]
    if (
        inner.get("schema_version") not in RECEIPT_SCHEMA_VERSIONS
        or _sha256_value(inner_body) != inner_receipt_id
        or inner_receipt_id != receipt.get("receipt_id")
        or inner.get("set_id") != manifest.get("set_id")
        or inner.get("set_manifest_sha256")
        != _sha256_bytes((root / "manifest.json").read_bytes())
        or inner.get("orders_authorized") is not False
        or inner.get("live_authority") is not False
        or simulation.get("orders_authorized") is not False
        or identity.get("simulation_logic_version")
        != SHORTTERM_SIMULATION_LOGIC_VERSION
        or identity.get("rs_scoring_version") != SHORTTERM_RS_SCORING_VERSION
        or not _compatible_scan_timestamp(
            identity.get("snapshot_scanned_at"), expected_scan_timestamp
        )
        or observed_symbol_meta != expected_symbol_meta
        or int(manifest.get("universe_count") or 0) != active["universe_count"]
        or manifest.get("ordered_codes_sha256") != active["membership_fingerprint"]
        or inner.get("shadow_universe_artifact_fingerprint")
        != active["source_shadow_artifact_fingerprint"]
        or inner.get("daily_cache_as_of") != receipt.get("daily_cache_as_of")
        or inner.get("selected_profile_sha256") != _sha256_value(dict(selected_profile))
        or inner.get("selected_profile_id") != selected_profile.get("profile_id")
    ):
        raise TransferPackageRejected("feature-tape adopted contents are incompatible")
    prefixes = _current_daily_prefixes(
        daily_cache_root=Path(daily_cache_root),
        symbol_meta=manifest.get("global_symbol_meta") or [],
        session=str(receipt["daily_cache_as_of"]),
        partition_limit=partition_limit,
    )
    if (
        prefixes != receipt.get("daily_partition_prefix_fingerprints")
        or prefixes != inner.get("daily_partition_prefix_fingerprints")
    ):
        raise TransferPackageRejected("feature-tape daily prefix mismatch")
    decoded_rows = sum(1 for _ in iter_feature_tape_set_rows(root / "manifest.json"))
    if decoded_rows != int(receipt.get("row_count") or -1):
        raise TransferPackageRejected("feature-tape adopted row count mismatch")
    return manifest


def adopt_transfer_package(
    *,
    receipt_path: Path,
    archive_path: Path,
    expected_source_commit: str,
    active_universe_path: Path,
    daily_cache_root: Path,
    release_root: Path,
    selected_profile: Mapping[str, Any],
    partition_limit: int = DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    heavy_operation_lock_path: Path = ROOT / "tmp" / "partitioned_heavy_work.lock",
) -> dict[str, Any]:
    receipt = verify_transfer_package(
        receipt_path,
        archive_path,
        expected_source_commit=expected_source_commit,
    )
    active_path = Path(active_universe_path).resolve()
    active = load_active_universe(active_path)
    codes = [str(value) for value in active["codes"]]
    expected_session = _latest_daily_cache_session(
        Path(daily_cache_root),
        codes=codes,
    )
    expected_scan_timestamp = _load_current_scan_timestamp(
        active_path,
        expected_codes=codes,
    )
    if receipt.get("active_universe_artifact_id") != active["artifact_id"]:
        raise TransferPackageRejected("feature-tape active universe mismatch")
    if receipt.get("source_shadow_artifact_fingerprint") != active[
        "source_shadow_artifact_fingerprint"
    ]:
        raise TransferPackageRejected("feature-tape source shadow mismatch")
    if receipt.get("membership_fingerprint") != active["membership_fingerprint"]:
        raise TransferPackageRejected("feature-tape membership mismatch")
    if int(receipt.get("universe_count") or 0) != active["universe_count"]:
        raise TransferPackageRejected("feature-tape universe count mismatch")
    if receipt.get("daily_cache_as_of") != expected_session:
        raise TransferPackageRejected("feature-tape session mismatch")
    if not _compatible_scan_timestamp(
        receipt.get("snapshot_scanned_at"), expected_scan_timestamp
    ):
        raise TransferPackageRejected("feature-tape scan timestamp mismatch")
    if receipt.get("selected_profile_sha256") != _sha256_value(dict(selected_profile)):
        raise TransferPackageRejected("feature-tape profile mismatch")
    if receipt.get("selected_profile_id") != selected_profile.get("profile_id"):
        raise TransferPackageRejected("feature-tape profile identity mismatch")
    if receipt.get("simulation_logic_version") != SHORTTERM_SIMULATION_LOGIC_VERSION:
        raise TransferPackageRejected("feature-tape simulation logic mismatch")
    if receipt.get("rs_scoring_version") != SHORTTERM_RS_SCORING_VERSION:
        raise TransferPackageRejected("feature-tape RS logic mismatch")

    releases = Path(release_root).resolve()
    releases.mkdir(parents=True, exist_ok=True)
    if _is_link_or_reparse(releases):
        raise TransferPackageRejected("feature-tape release root is unsafe")
    release = releases / str(active["artifact_id"])
    release.mkdir(parents=True, exist_ok=True)
    if _is_link_or_reparse(release) or release.resolve().parent != releases:
        raise TransferPackageRejected("feature-tape release path is unsafe")
    destination = release / f"g-{expected_session}"
    inventory = _validated_inventory(
        receipt.get("inventory"),
        max_files=MAX_TRANSFER_FILES,
        max_file_bytes=MAX_TRANSFER_FILE_BYTES,
    )
    lock = _acquire_heavy_operation_lock(Path(heavy_operation_lock_path))
    staging = release / f".a-{uuid.uuid4().hex[:8]}"
    try:
        if destination.exists():
            if _is_link_or_reparse(destination) or not destination.is_dir():
                raise TransferPackageRejected("feature-tape adoption destination conflicts")
            _validate_adoption_contents(
                destination,
                receipt=receipt,
                active=active,
                daily_cache_root=Path(daily_cache_root),
                selected_profile=selected_profile,
                partition_limit=partition_limit,
                expected_scan_timestamp=expected_scan_timestamp,
            )
            return {
                "adopted": False,
                "reused": True,
                "package_id": receipt["package_id"],
                "set_id": receipt["set_id"],
                "tape_root": str(destination),
            }
        _extract_verified_archive(
            Path(archive_path),
            inventory=inventory,
            destination=staging,
        )
        _validate_adoption_contents(
            staging,
            receipt=receipt,
            active=active,
            daily_cache_root=Path(daily_cache_root),
            selected_profile=selected_profile,
            partition_limit=partition_limit,
            expected_scan_timestamp=expected_scan_timestamp,
        )
        if destination.exists():
            raise TransferPackageRejected("feature-tape adoption destination appeared")
        _rename_create_only(staging, destination)
        return {
            "adopted": True,
            "reused": False,
            "package_id": receipt["package_id"],
            "set_id": receipt["set_id"],
            "tape_root": str(destination),
        }
    finally:
        if staging.exists() and not _is_link_or_reparse(staging):
            shutil.rmtree(staging)
        _release_heavy_operation_lock(lock)


def precompute_transfer_from_input(
    *,
    input_receipt_path: Path,
    input_archive_path: Path,
    output_dir: Path,
    source_commit: str,
    partition_limit: int = DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
) -> dict[str, Any]:
    destination = Path(output_dir).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise TransferPackageRejected("feature-tape transfer output must be create-only")
    input_receipt = verify_input_package(input_receipt_path, input_archive_path)
    with tempfile.TemporaryDirectory(
        prefix="feature-tape-precompute-",
        dir=destination.parent,
    ) as temporary:
        scratch = Path(temporary)
        input_root = scratch / "input"
        verify_input_package(
            input_receipt_path,
            input_archive_path,
            extract_to=input_root,
        )
        active_path = input_root / "active-universe" / "current.json"
        daily_root = input_root / "daily"
        from scripts.prepare_live_partitioned_feature_tape import (
            BUILD_POLICY_BOOTSTRAP,
            prepare_live_partitioned_feature_tape,
        )

        prepared = prepare_live_partitioned_feature_tape(
            active_universe_path=active_path,
            daily_cache_root=daily_root,
            release_root=scratch / "releases",
            public_data_root=scratch / "public-data",
            descriptor_path=scratch / "descriptor.json",
            partition_limit=partition_limit,
            build_policy=BUILD_POLICY_BOOTSTRAP,
            confirmed_active_universe_artifact_id=str(
                input_receipt["active_universe_artifact_id"]
            ),
            confirmed_expensive_full_build=True,
        )
        transfer = build_transfer_package(
            tape_root=Path(str(prepared["tape_root"])),
            output_dir=destination,
            source_commit=source_commit,
            input_id=str(input_receipt["input_id"]),
            active_universe_path=active_path,
        )
    return transfer


def _default_profile() -> dict[str, Any]:
    return build_default_shortterm_profile(load_premarket_parameter_config())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    seal = subparsers.add_parser("seal-input")
    seal.add_argument("--active-universe", type=Path, required=True)
    seal.add_argument("--daily-cache-root", type=Path, required=True)
    seal.add_argument("--scan-snapshot", type=Path)
    seal.add_argument("--output-dir", type=Path, required=True)
    verify_input = subparsers.add_parser("verify-input")
    verify_input.add_argument("--receipt", type=Path, required=True)
    verify_input.add_argument("--archive", type=Path, required=True)
    verify_input.add_argument("--extract-to", type=Path)
    package = subparsers.add_parser("package-transfer")
    package.add_argument("--tape-root", type=Path, required=True)
    package.add_argument("--output-dir", type=Path, required=True)
    package.add_argument("--source-commit", required=True)
    package.add_argument("--input-id", required=True)
    package.add_argument("--active-universe", type=Path, required=True)
    verify = subparsers.add_parser("verify-transfer")
    verify.add_argument("--receipt", type=Path, required=True)
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--expected-source-commit", required=True)
    precompute = subparsers.add_parser("precompute-transfer")
    precompute.add_argument("--input-receipt", type=Path, required=True)
    precompute.add_argument("--input-archive", type=Path, required=True)
    precompute.add_argument("--output-dir", type=Path, required=True)
    precompute.add_argument("--source-commit", required=True)
    precompute.add_argument(
        "--partition-limit",
        type=int,
        default=DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    )
    adopt = subparsers.add_parser("adopt-transfer")
    adopt.add_argument("--receipt", type=Path, required=True)
    adopt.add_argument("--archive", type=Path, required=True)
    adopt.add_argument("--expected-source-commit", required=True)
    adopt.add_argument("--active-universe", type=Path, required=True)
    adopt.add_argument("--daily-cache-root", type=Path, required=True)
    adopt.add_argument("--release-root", type=Path, required=True)
    adopt.add_argument("--partition-limit", type=int, default=DEFAULT_AWS_PARTITION_UNIVERSE_COUNT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "seal-input":
        result = seal_input_snapshot(
            active_universe_path=args.active_universe,
            daily_cache_root=args.daily_cache_root,
            output_dir=args.output_dir,
            scan_snapshot_path=args.scan_snapshot,
        )
    elif args.command == "verify-input":
        result = verify_input_package(
            args.receipt,
            args.archive,
            extract_to=args.extract_to,
        )
    elif args.command == "package-transfer":
        result = build_transfer_package(
            tape_root=args.tape_root,
            output_dir=args.output_dir,
            source_commit=args.source_commit,
            input_id=args.input_id,
            active_universe_path=args.active_universe,
        )
    elif args.command == "verify-transfer":
        result = verify_transfer_package(
            args.receipt,
            args.archive,
            expected_source_commit=args.expected_source_commit,
        )
    elif args.command == "precompute-transfer":
        result = precompute_transfer_from_input(
            input_receipt_path=args.input_receipt,
            input_archive_path=args.input_archive,
            output_dir=args.output_dir,
            source_commit=args.source_commit,
            partition_limit=args.partition_limit,
        )
    else:
        result = adopt_transfer_package(
            receipt_path=args.receipt,
            archive_path=args.archive,
            expected_source_commit=args.expected_source_commit,
            active_universe_path=args.active_universe,
            daily_cache_root=args.daily_cache_root,
            release_root=args.release_root,
            selected_profile=_default_profile(),
            partition_limit=args.partition_limit,
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
