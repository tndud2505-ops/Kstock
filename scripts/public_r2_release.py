"""Prepare and verify immutable, sharded public replay releases for R2.

This module is intentionally local-only.  It never authenticates, opens a
network connection, starts Wrangler, uploads an object, overwrites an existing
release, or deletes a release.  Its upload output is a non-executable inventory
for a future conditional S3 uploader.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


RELEASE_VERSION = "public-r2-release-v1"
SHARD_VERSION = "public-r2-replay-shard-v1"
DELIVERY_MODE = "r2-sharded-v1"
DEFAULT_CACHE_CONTROL = "public, max-age=31536000, immutable"
MAX_UNIVERSE_COUNT = 1_000
MAX_SHARD_SYMBOL_COUNT = 200
MAX_SOURCE_COMPRESSED_BYTES = 32 * 1024 * 1024
MAX_SOURCE_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_SHARD_COMPRESSED_BYTES = 16 * 1024 * 1024
MAX_SHARD_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
SUPPORTED_REPLAY_SCHEMA_VERSIONS = {5, 6}
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
REPLAY_PATH_PATTERN = re.compile(
    r"^data/simulation/shortterm-replay-[0-9a-f]{16}\.json(?:\.gz)?$"
)
BUCKET_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")


@dataclass(frozen=True)
class PreparedObject:
    relative_path: str
    content: bytes


@dataclass(frozen=True)
class PreparedRelease:
    receipt: dict[str, Any]
    objects: tuple[PreparedObject, ...]


def _canonical_json_bytes(value: Any, *, trailing_newline: bool = False) -> bytes:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return encoded + (b"\n" if trailing_newline else b"")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _gzip_bytes(value: bytes) -> bytes:
    output = io.BytesIO()
    with gzip.GzipFile(
        filename="",
        mode="wb",
        fileobj=output,
        compresslevel=6,
        mtime=0,
    ) as handle:
        handle.write(value)
    return output.getvalue()


def _membership_fingerprint(codes: Iterable[str]) -> str:
    return _sha256_bytes("\n".join(sorted(codes)).encode("ascii"))


def _ordered_codes_sha256(codes: Iterable[str]) -> str:
    return _sha256_bytes("\n".join(codes).encode("ascii"))


def _required_sha256(value: Any, label: str) -> str:
    text = str(value or "")
    if not SHA256_PATTERN.fullmatch(text):
        raise RuntimeError(f"{label} must be a lowercase SHA-256 value")
    return text


def _required_positive_int(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise RuntimeError(f"{label} must be a positive integer")
    if isinstance(value, int):
        normalized = value
    elif isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value.strip()):
        normalized = int(value.strip())
    else:
        raise RuntimeError(f"{label} must be a positive integer")
    if normalized <= 0:
        raise RuntimeError(f"{label} must be a positive integer")
    return normalized


def _required_nonnegative_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError(f"{label} must be a non-negative integer")
    return value


def _safety_contract() -> dict[str, int]:
    return {
        "max_universe_count": MAX_UNIVERSE_COUNT,
        "max_shard_symbol_count": MAX_SHARD_SYMBOL_COUNT,
        "max_source_compressed_bytes": MAX_SOURCE_COMPRESSED_BYTES,
        "max_source_uncompressed_bytes": MAX_SOURCE_UNCOMPRESSED_BYTES,
        "max_shard_compressed_bytes": MAX_SHARD_COMPRESSED_BYTES,
        "max_shard_uncompressed_bytes": MAX_SHARD_UNCOMPRESSED_BYTES,
    }


def _decompress_gzip_limited(value: bytes, *, max_bytes: int, label: str) -> bytes:
    source = io.BytesIO(value)
    output = io.BytesIO()
    try:
        with gzip.GzipFile(fileobj=source, mode="rb") as handle:
            while True:
                chunk = handle.read(min(1024 * 1024, max_bytes + 1))
                if not chunk:
                    break
                if output.tell() + len(chunk) > max_bytes:
                    raise RuntimeError(
                        f"{label} exceeded the decompression safety cap: {max_bytes}"
                    )
                output.write(chunk)
    except (EOFError, OSError) as exc:
        raise RuntimeError(f"{label} gzip data is invalid") from exc
    return output.getvalue()


def _safe_relative_parts(value: str, label: str) -> tuple[str, ...]:
    if not value or "\\" in value or ":" in value or "\x00" in value:
        raise RuntimeError(f"{label} is unsafe: {value}")
    relative = PurePosixPath(value)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise RuntimeError(f"{label} is unsafe: {value}")
    return relative.parts


def _safe_public_source(data_root: Path, public_path: str) -> Path:
    if not REPLAY_PATH_PATTERN.fullmatch(public_path):
        raise RuntimeError(f"replay descriptor path is invalid: {public_path}")
    relative = PurePosixPath(public_path.removeprefix("data/"))
    if relative.is_absolute() or ".." in relative.parts:
        raise RuntimeError(f"replay descriptor path is unsafe: {public_path}")
    root = data_root.resolve()
    source = root.joinpath(*relative.parts)
    try:
        source.resolve().relative_to(root)
    except ValueError as exc:
        raise RuntimeError(f"replay descriptor path escapes the data root: {public_path}") from exc
    if source.is_symlink():
        raise RuntimeError("replay source must not be a symbolic link")
    if not source.is_file():
        raise RuntimeError(f"replay source is missing: {source}")
    return source


def _load_sealed_replay(
    *,
    data_root: Path,
    descriptor: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(descriptor, dict):
        raise RuntimeError("replay descriptor must be an object")
    public_path = str(descriptor.get("path") or "")
    source = _safe_public_source(data_root, public_path)
    expected_bytes = _required_positive_int(descriptor.get("bytes"), "replay descriptor bytes")
    source_bytes = source.stat().st_size
    if source_bytes != expected_bytes:
        raise RuntimeError("replay descriptor byte count does not match the sealed file")
    encoding = str(descriptor.get("encoding") or "identity")
    if encoding == "gzip":
        if source_bytes > MAX_SOURCE_COMPRESSED_BYTES:
            raise RuntimeError(
                "compressed replay source exceeds the safety cap: "
                f"{source_bytes}>{MAX_SOURCE_COMPRESSED_BYTES}"
            )
    elif encoding == "identity":
        if source_bytes > MAX_SOURCE_UNCOMPRESSED_BYTES:
            raise RuntimeError(
                "identity replay source exceeds the uncompressed safety cap: "
                f"{source_bytes}>{MAX_SOURCE_UNCOMPRESSED_BYTES}"
            )
    else:
        raise RuntimeError(f"replay descriptor encoding is unsupported: {encoding}")
    stored = source.read_bytes()
    expected_sha256 = _required_sha256(
        descriptor.get("sha256"),
        "replay descriptor SHA-256",
    )
    if _sha256_bytes(stored) != expected_sha256:
        raise RuntimeError("replay descriptor SHA-256 does not match the sealed file")

    if encoding == "gzip":
        if not public_path.endswith(".json.gz"):
            raise RuntimeError("gzip replay descriptor path must end with .json.gz")
        declared_uncompressed_bytes = _required_positive_int(
            descriptor.get("uncompressed_bytes"),
            "replay descriptor uncompressed_bytes",
        )
        if declared_uncompressed_bytes > MAX_SOURCE_UNCOMPRESSED_BYTES:
            raise RuntimeError(
                "replay descriptor uncompressed bytes exceed the safety cap: "
                f"{declared_uncompressed_bytes}>{MAX_SOURCE_UNCOMPRESSED_BYTES}"
            )
        raw = _decompress_gzip_limited(
            stored,
            max_bytes=MAX_SOURCE_UNCOMPRESSED_BYTES,
            label="sealed replay",
        )
        if declared_uncompressed_bytes != len(raw):
            raise RuntimeError("replay descriptor uncompressed byte count is invalid")
    elif encoding == "identity":
        if public_path.endswith(".gz"):
            raise RuntimeError("identity replay descriptor path must not end with .gz")
        raw = stored
    else:
        raise RuntimeError(f"replay descriptor encoding is unsupported: {encoding}")

    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("sealed replay is not valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("sealed replay payload must be an object")
    source_identity = {
        "path": public_path,
        "bytes": len(stored),
        "sha256": expected_sha256,
        "encoding": encoding,
        "uncompressed_bytes": len(raw),
        "uncompressed_sha256": _sha256_bytes(raw),
    }
    return payload, source_identity


def _row_map(
    rows: Any,
    label: str,
    *,
    expected_codes: set[str],
    require_complete: bool = True,
) -> dict[str, dict[str, Any]]:
    if not isinstance(rows, list):
        raise RuntimeError(f"replay {label} must be a list")
    mapped: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise RuntimeError(f"replay {label} contains a non-object row: {index}")
        code = str(row.get("code") or "")
        if code not in expected_codes:
            raise RuntimeError(f"replay {label} contains an unknown code: {code}")
        if code in mapped:
            raise RuntimeError(f"replay {label} contains a duplicate code: {code}")
        mapped[code] = row
    if require_complete and set(mapped) != expected_codes:
        missing = sorted(expected_codes - set(mapped))
        raise RuntimeError(f"replay {label} code coverage is incomplete: {missing[:10]}")
    return mapped


def _validated_base(payload: dict[str, Any], descriptor: dict[str, Any]) -> dict[str, Any]:
    schema_version = payload.get("schema_version")
    if schema_version not in SUPPORTED_REPLAY_SCHEMA_VERSIONS or payload.get("max_window") != "1y":
        raise RuntimeError("sealed replay schema/window is unsupported")
    base_id = _required_sha256(payload.get("base_id"), "replay base_id")
    meta = payload.get("meta")
    symbols = payload.get("symbol_meta")
    if not isinstance(meta, dict) or not isinstance(symbols, list) or not symbols:
        raise RuntimeError("sealed replay metadata or symbol_meta is invalid")
    codes: list[str] = []
    symbol_by_code: dict[str, dict[str, Any]] = {}
    for index, symbol in enumerate(symbols):
        if not isinstance(symbol, dict):
            raise RuntimeError(f"replay symbol_meta contains a non-object row: {index}")
        code = str(symbol.get("code") or "")
        if not re.fullmatch(r"[0-9]{6}", code) or code in symbol_by_code:
            raise RuntimeError(f"replay symbol_meta code is invalid or duplicated: {code}")
        codes.append(code)
        symbol_by_code[code] = symbol
    expected_codes = set(codes)
    replay_by_code = _row_map(payload.get("replays"), "replays", expected_codes=expected_codes)
    anomaly_by_code = _row_map(
        payload.get("anomaly_history"),
        "anomaly_history",
        expected_codes=expected_codes,
        require_complete=False,
    )
    universe_count = _required_positive_int(meta.get("universe_count"), "replay universe_count")
    if universe_count != len(codes):
        raise RuntimeError("replay universe_count does not match symbol_meta")
    membership_fingerprint = _required_sha256(
        meta.get("membership_fingerprint"),
        "replay membership_fingerprint",
    )
    if membership_fingerprint != _membership_fingerprint(codes):
        raise RuntimeError("replay membership_fingerprint does not match symbol_meta")

    expected_descriptor = {
        "schema_version": schema_version,
        "base_id": base_id,
        "membership_fingerprint": membership_fingerprint,
        "universe_count": universe_count,
        "replay_count": universe_count,
    }
    for field, expected in expected_descriptor.items():
        if field in descriptor and descriptor.get(field) != expected:
            raise RuntimeError(f"replay descriptor metadata mismatch: {field}")
    return {
        "schema_version": schema_version,
        "max_window": "1y",
        "base_id": base_id,
        "membership_fingerprint": membership_fingerprint,
        "universe_count": universe_count,
        "snapshot_scanned_at": meta.get("snapshot_scanned_at"),
        "meta": meta,
        "codes": codes,
        "symbol_by_code": symbol_by_code,
        "replay_by_code": replay_by_code,
        "anomaly_by_code": anomaly_by_code,
    }


def _release_identity(
    *,
    base: dict[str, Any],
    source_identity: dict[str, Any],
    shard_symbol_count: int,
    shard_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "version": RELEASE_VERSION,
        "delivery": DELIVERY_MODE,
        "schema_version": base["schema_version"],
        "max_window": base["max_window"],
        "base_id": base["base_id"],
        "membership_fingerprint": base["membership_fingerprint"],
        "universe_count": base["universe_count"],
        "snapshot_scanned_at": base["snapshot_scanned_at"],
        "meta_sha256": _sha256_bytes(_canonical_json_bytes(base["meta"])),
        "ordered_codes_sha256": _ordered_codes_sha256(base["codes"]),
        "source": source_identity,
        "safety": _safety_contract(),
        "shard_symbol_count": shard_symbol_count,
        "shards": [
            {
                "index": row["index"],
                "symbol_count": row["symbol_count"],
                "code_fingerprint": row["code_fingerprint"],
                "bytes": row["bytes"],
                "sha256": row["sha256"],
                "uncompressed_bytes": row["uncompressed_bytes"],
                "uncompressed_sha256": row["uncompressed_sha256"],
            }
            for row in shard_rows
        ],
    }


def prepare_release(
    *,
    data_root: Path,
    descriptor: dict[str, Any],
    shard_symbol_count: int = 100,
    expected_universe_count: int | None = None,
    expected_membership_fingerprint: str | None = None,
) -> PreparedRelease:
    """Build deterministic shard bytes and a receipt without writing them."""
    normalized_shard_count = _required_positive_int(
        shard_symbol_count,
        "shard_symbol_count",
    )
    if normalized_shard_count > MAX_SHARD_SYMBOL_COUNT:
        raise RuntimeError(
            "shard_symbol_count exceeds the safety cap: "
            f"{normalized_shard_count}>{MAX_SHARD_SYMBOL_COUNT}"
        )
    descriptor_universe_count = (
        _required_positive_int(descriptor.get("universe_count"), "replay descriptor universe_count")
        if isinstance(descriptor, dict) and "universe_count" in descriptor
        else None
    )
    if descriptor_universe_count is not None and descriptor_universe_count > MAX_UNIVERSE_COUNT:
        raise RuntimeError(
            "replay universe safety cap blocks this release until streaming validation is implemented: "
            f"{descriptor_universe_count}>{MAX_UNIVERSE_COUNT}"
        )
    normalized_expected_count = (
        _required_positive_int(expected_universe_count, "expected universe_count")
        if expected_universe_count is not None
        else None
    )
    if (
        normalized_expected_count is not None
        and descriptor_universe_count is not None
        and descriptor_universe_count != normalized_expected_count
    ):
        raise RuntimeError("replay descriptor does not match expected universe_count")
    normalized_expected_fingerprint = (
        _required_sha256(
            expected_membership_fingerprint,
            "expected membership_fingerprint",
        )
        if expected_membership_fingerprint is not None
        else None
    )
    if (
        normalized_expected_fingerprint is not None
        and descriptor.get("membership_fingerprint") is not None
        and descriptor.get("membership_fingerprint") != normalized_expected_fingerprint
    ):
        raise RuntimeError("replay descriptor does not match expected membership_fingerprint")
    payload, source_identity = _load_sealed_replay(
        data_root=data_root,
        descriptor=descriptor,
    )
    base = _validated_base(payload, descriptor)
    if base["universe_count"] > MAX_UNIVERSE_COUNT:
        raise RuntimeError(
            "replay universe safety cap blocks this release until streaming validation is implemented: "
            f"{base['universe_count']}>{MAX_UNIVERSE_COUNT}"
        )
    if normalized_expected_count is not None and base["universe_count"] != normalized_expected_count:
        raise RuntimeError("replay payload does not match expected universe_count")
    if (
        normalized_expected_fingerprint is not None
        and base["membership_fingerprint"] != normalized_expected_fingerprint
    ):
        raise RuntimeError("replay payload does not match expected membership_fingerprint")
    codes: list[str] = base["codes"]
    code_chunks = [
        codes[offset : offset + normalized_shard_count]
        for offset in range(0, len(codes), normalized_shard_count)
    ]
    prepared_payloads: list[tuple[dict[str, Any], bytes]] = []
    shard_rows: list[dict[str, Any]] = []
    for index, chunk in enumerate(code_chunks):
        shard_payload = {
            "contract_version": SHARD_VERSION,
            "source_schema_version": base["schema_version"],
            "max_window": base["max_window"],
            "base_id": base["base_id"],
            "membership_fingerprint": base["membership_fingerprint"],
            "universe_count": base["universe_count"],
            "snapshot_scanned_at": base["snapshot_scanned_at"],
            "shard_index": index,
            "shard_count": len(code_chunks),
            "codes": chunk,
            "symbol_meta": [base["symbol_by_code"][code] for code in chunk],
            "replays": [base["replay_by_code"][code] for code in chunk],
            "anomaly_history": [
                base["anomaly_by_code"][code]
                for code in chunk
                if code in base["anomaly_by_code"]
            ],
        }
        raw = _canonical_json_bytes(shard_payload)
        if len(raw) > MAX_SHARD_UNCOMPRESSED_BYTES:
            raise RuntimeError(
                "R2 shard uncompressed bytes exceed the safety cap: "
                f"{len(raw)}>{MAX_SHARD_UNCOMPRESSED_BYTES}"
            )
        compressed = _gzip_bytes(raw)
        if len(compressed) > MAX_SHARD_COMPRESSED_BYTES:
            raise RuntimeError(
                "R2 shard compressed bytes exceed the safety cap: "
                f"{len(compressed)}>{MAX_SHARD_COMPRESSED_BYTES}"
            )
        row = {
            "index": index,
            "symbol_count": len(chunk),
            "code_fingerprint": _membership_fingerprint(chunk),
            "bytes": len(compressed),
            "sha256": _sha256_bytes(compressed),
            "uncompressed_bytes": len(raw),
            "uncompressed_sha256": _sha256_bytes(raw),
            "content_type": "application/gzip",
            "content_encoding": "identity",
            "cache_control": DEFAULT_CACHE_CONTROL,
        }
        prepared_payloads.append((row, compressed))
        shard_rows.append(row)

    identity = _release_identity(
        base=base,
        source_identity=source_identity,
        shard_symbol_count=normalized_shard_count,
        shard_rows=shard_rows,
    )
    release_id = _sha256_bytes(_canonical_json_bytes(identity))
    objects: list[PreparedObject] = []
    receipt_shards: list[dict[str, Any]] = []
    for row, compressed in prepared_payloads:
        filename = (
            f"shortterm-replay-{int(row['index']):04d}-"
            f"{str(row['sha256'])[:16]}.json.gz"
        )
        object_key = f"releases/{release_id}/simulation/{filename}"
        receipt_row = {**row, "object_key": object_key}
        receipt_shards.append(receipt_row)
        objects.append(PreparedObject(relative_path=object_key, content=compressed))

    receipt = {
        "version": RELEASE_VERSION,
        "delivery": DELIVERY_MODE,
        "release_id": release_id,
        "base": {
            "schema_version": base["schema_version"],
            "max_window": base["max_window"],
            "base_id": base["base_id"],
            "membership_fingerprint": base["membership_fingerprint"],
            "universe_count": base["universe_count"],
            "snapshot_scanned_at": base["snapshot_scanned_at"],
            "meta": base["meta"],
            "meta_canonical_json": _canonical_json_bytes(base["meta"]).decode("utf-8"),
            "meta_sha256": _sha256_bytes(_canonical_json_bytes(base["meta"])),
            "ordered_codes_sha256": _ordered_codes_sha256(codes),
        },
        "source": source_identity,
        "safety": _safety_contract(),
        "shard_symbol_count": normalized_shard_count,
        "shard_count": len(receipt_shards),
        "shards": receipt_shards,
    }
    return PreparedRelease(receipt=receipt, objects=tuple(objects))


def _receipt_bytes(receipt: dict[str, Any]) -> bytes:
    return _canonical_json_bytes(receipt, trailing_newline=True)


def _assert_within(root: Path, target: Path, label: str) -> None:
    try:
        target.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise RuntimeError(f"{label} escapes its configured root: {target}") from exc


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if is_junction and is_junction():
        return True
    try:
        attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(
        attributes
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    )


def _validate_shard_source_metadata(
    shard: dict[str, Any],
    base: dict[str, Any],
    object_key: str,
) -> None:
    expected_fields = {
        "source_schema_version": base.get("schema_version"),
        "max_window": base.get("max_window"),
        "snapshot_scanned_at": base.get("snapshot_scanned_at"),
    }
    for field, expected in expected_fields.items():
        if shard.get(field) != expected:
            raise RuntimeError(
                f"R2 shard source metadata mismatch: {object_key}:{field}"
            )


def _validated_releases_root(root: Path) -> Path:
    releases_root = root / "releases"
    if _is_link_or_junction(releases_root):
        raise RuntimeError("R2 releases directory must not be a symbolic link or junction")
    _assert_within(root, releases_root, "R2 releases directory")
    if releases_root.exists() and not releases_root.is_dir():
        raise RuntimeError("R2 releases path exists but is not a directory")
    return releases_root


def _cleanup_staging(staging: Path, releases_root: Path) -> None:
    if not staging.exists():
        return
    _assert_within(releases_root, staging, "R2 release staging directory")
    if staging.parent.resolve() != releases_root.resolve() or not staging.name.startswith("."):
        raise RuntimeError(f"refusing to clean an unexpected staging directory: {staging}")
    shutil.rmtree(staging)


def materialize_release(prepared: PreparedRelease, release_root: Path) -> Path:
    """Atomically create a new immutable local release, or verify an exact one."""
    release_id = _required_sha256(prepared.receipt.get("release_id"), "release_id")
    root = release_root.resolve()
    releases_root = _validated_releases_root(root)
    target = releases_root / release_id
    receipt_path = target / "release-receipt.json"
    _assert_within(releases_root, target, "R2 release destination")
    _assert_within(target, receipt_path, "R2 release receipt destination")
    if target.exists():
        observed = verify_local_release(release_root=root, receipt_path=receipt_path)
        if observed != prepared.receipt:
            raise RuntimeError("existing immutable R2 release receipt differs from the prepared release")
        return receipt_path

    releases_root.mkdir(parents=True, exist_ok=True)
    releases_root = _validated_releases_root(root)
    staging = releases_root / f".{release_id}.{uuid.uuid4().hex}.tmp"
    _assert_within(releases_root, staging, "R2 release staging directory")
    staging.mkdir(exist_ok=False)
    try:
        expected_prefix = f"releases/{release_id}/"
        shard_rows = prepared.receipt.get("shards")
        if not isinstance(shard_rows, list):
            raise RuntimeError("prepared R2 receipt shard inventory is invalid")
        for item in prepared.objects:
            _safe_relative_parts(
                item.relative_path,
                "prepared R2 object destination",
            )
            if not item.relative_path.startswith(expected_prefix):
                raise RuntimeError("prepared R2 object is outside the immutable release prefix")
        expected_object_keys = {
            str(row.get("object_key") or "")
            for row in shard_rows
            if isinstance(row, dict)
        }
        prepared_object_keys = {item.relative_path for item in prepared.objects}
        if (
            len(expected_object_keys) != len(shard_rows)
            or len(prepared_object_keys) != len(prepared.objects)
            or prepared_object_keys != expected_object_keys
        ):
            raise RuntimeError("prepared R2 object inventory differs from its receipt")
        for item in prepared.objects:
            if not item.relative_path.startswith(expected_prefix):
                raise RuntimeError("prepared R2 object is outside the immutable release prefix")
            relative_inside_release = _safe_relative_parts(
                item.relative_path.removeprefix(expected_prefix),
                "prepared R2 object destination",
            )
            destination = staging.joinpath(*relative_inside_release)
            _assert_within(staging, destination, "prepared R2 object destination")
            _assert_within(staging, destination.parent, "prepared R2 object parent")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as handle:
                handle.write(item.content)
        staging_receipt = staging / "release-receipt.json"
        _assert_within(staging, staging_receipt, "R2 release receipt destination")
        with staging_receipt.open("xb") as handle:
            handle.write(_receipt_bytes(prepared.receipt))
        _assert_within(releases_root, target, "R2 release destination")
        staging.rename(target)
    except Exception:
        _cleanup_staging(staging, releases_root)
        raise
    return receipt_path


def _load_receipt(release_root: Path, receipt_path: Path) -> tuple[Path, dict[str, Any]]:
    root = release_root.resolve()
    lexical_receipt = receipt_path.absolute()
    if _is_link_or_junction(lexical_receipt):
        raise RuntimeError(f"R2 release receipt is missing or symbolic: {lexical_receipt}")
    receipt = receipt_path.resolve()
    _assert_within(root, receipt, "R2 release receipt")
    if receipt.is_symlink() or not receipt.is_file():
        raise RuntimeError(f"R2 release receipt is missing or symbolic: {receipt}")
    try:
        payload = json.loads(receipt.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"R2 release receipt is invalid: {receipt}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("R2 release receipt must be an object")
    return receipt, payload


def _release_identity_from_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    base = receipt.get("base")
    source = receipt.get("source")
    shards = receipt.get("shards")
    if not isinstance(base, dict) or not isinstance(source, dict) or not isinstance(shards, list):
        raise RuntimeError("R2 release receipt sections are invalid")
    return {
        "version": receipt.get("version"),
        "delivery": receipt.get("delivery"),
        "schema_version": base.get("schema_version"),
        "max_window": base.get("max_window"),
        "base_id": base.get("base_id"),
        "membership_fingerprint": base.get("membership_fingerprint"),
        "universe_count": base.get("universe_count"),
        "snapshot_scanned_at": base.get("snapshot_scanned_at"),
        "meta_sha256": base.get("meta_sha256"),
        "ordered_codes_sha256": base.get("ordered_codes_sha256"),
        "source": source,
        "safety": receipt.get("safety"),
        "shard_symbol_count": receipt.get("shard_symbol_count"),
        "shards": [
            {
                "index": row.get("index") if isinstance(row, dict) else None,
                "symbol_count": row.get("symbol_count") if isinstance(row, dict) else None,
                "code_fingerprint": row.get("code_fingerprint") if isinstance(row, dict) else None,
                "bytes": row.get("bytes") if isinstance(row, dict) else None,
                "sha256": row.get("sha256") if isinstance(row, dict) else None,
                "uncompressed_bytes": row.get("uncompressed_bytes") if isinstance(row, dict) else None,
                "uncompressed_sha256": row.get("uncompressed_sha256") if isinstance(row, dict) else None,
            }
            for row in shards
        ],
    }


def verify_local_release(*, release_root: Path, receipt_path: Path) -> dict[str, Any]:
    """Verify the receipt, exact file inventory, hashes, and code boundaries."""
    root = release_root.resolve()
    releases_root = _validated_releases_root(root)
    receipt_file, receipt = _load_receipt(release_root, receipt_path)
    if receipt_file.read_bytes() != _receipt_bytes(receipt):
        raise RuntimeError("R2 release receipt is not canonical UTF-8 JSON")
    if receipt.get("version") != RELEASE_VERSION or receipt.get("delivery") != DELIVERY_MODE:
        raise RuntimeError("R2 release receipt version/delivery is invalid")
    release_id = _required_sha256(receipt.get("release_id"), "release_id")
    expected_receipt = releases_root / release_id / "release-receipt.json"
    if receipt_file != expected_receipt:
        raise RuntimeError("R2 release receipt path does not match its release_id")
    identity = _release_identity_from_receipt(receipt)
    if _sha256_bytes(_canonical_json_bytes(identity)) != release_id:
        raise RuntimeError("R2 release_id does not match the sealed receipt identity")

    base = receipt["base"]
    if base.get("schema_version") not in SUPPORTED_REPLAY_SCHEMA_VERSIONS or base.get("max_window") != "1y":
        raise RuntimeError("R2 release base schema/window is invalid")
    base_meta = base.get("meta")
    if not isinstance(base_meta, dict):
        raise RuntimeError("R2 release base meta is missing")
    canonical_meta = _canonical_json_bytes(base_meta)
    if base.get("meta_canonical_json") != canonical_meta.decode("utf-8"):
        raise RuntimeError("R2 release base canonical meta is missing or changed")
    if _sha256_bytes(canonical_meta) != _required_sha256(
        base.get("meta_sha256"),
        "R2 base meta SHA-256",
    ):
        raise RuntimeError("R2 release base meta SHA-256 mismatch")
    if receipt.get("safety") != _safety_contract():
        raise RuntimeError("R2 release safety contract is missing or changed")
    _required_sha256(base.get("base_id"), "R2 base_id")
    universe_count = _required_positive_int(base.get("universe_count"), "R2 universe_count")
    if universe_count > MAX_UNIVERSE_COUNT:
        raise RuntimeError(
            "R2 universe safety cap blocks local verification: "
            f"{universe_count}>{MAX_UNIVERSE_COUNT}"
        )
    membership_fingerprint = _required_sha256(
        base.get("membership_fingerprint"),
        "R2 membership_fingerprint",
    )
    ordered_codes_sha256 = _required_sha256(
        base.get("ordered_codes_sha256"),
        "R2 ordered_codes_sha256",
    )
    shard_rows = receipt.get("shards")
    shard_count = _required_positive_int(receipt.get("shard_count"), "R2 shard_count")
    if not isinstance(shard_rows, list) or len(shard_rows) != shard_count:
        raise RuntimeError("R2 shard receipt inventory is incomplete")
    shard_symbol_count = _required_positive_int(
        receipt.get("shard_symbol_count"),
        "R2 shard_symbol_count",
    )
    if shard_symbol_count > MAX_SHARD_SYMBOL_COUNT:
        raise RuntimeError("R2 shard_symbol_count exceeds the safety cap")
    expected_shard_count = (universe_count + shard_symbol_count - 1) // shard_symbol_count
    if shard_count != expected_shard_count:
        raise RuntimeError("R2 shard geometry does not cover the universe exactly")

    source = receipt.get("source")
    if not isinstance(source, dict):
        raise RuntimeError("R2 release source descriptor is invalid")
    source_bytes = _required_positive_int(source.get("bytes"), "R2 source bytes")
    source_uncompressed_bytes = _required_positive_int(
        source.get("uncompressed_bytes"),
        "R2 source uncompressed_bytes",
    )
    source_encoding = source.get("encoding")
    if source_encoding == "gzip" and source_bytes > MAX_SOURCE_COMPRESSED_BYTES:
        raise RuntimeError("R2 compressed source bytes exceed the safety cap")
    if source_encoding not in {"gzip", "identity"}:
        raise RuntimeError("R2 release source encoding is invalid")
    if source_encoding == "identity" and source_bytes > MAX_SOURCE_UNCOMPRESSED_BYTES:
        raise RuntimeError("R2 identity source bytes exceed the safety cap")
    if source_uncompressed_bytes > MAX_SOURCE_UNCOMPRESSED_BYTES:
        raise RuntimeError("R2 source uncompressed bytes exceed the safety cap")
    _required_sha256(source.get("sha256"), "R2 source SHA-256")
    _required_sha256(
        source.get("uncompressed_sha256"),
        "R2 source uncompressed SHA-256",
    )

    release_dir = receipt_file.parent
    _assert_within(releases_root, release_dir, "R2 release directory")
    entries = list(release_dir.rglob("*"))
    for entry in entries:
        _assert_within(release_dir, entry, "R2 local release entry")
    links = [path for path in entries if _is_link_or_junction(path)]
    if links:
        raise RuntimeError(f"R2 local release contains symbolic links or junctions: {links[0]}")
    actual_files = {
        path.relative_to(root).as_posix()
        for path in entries
        if path.is_file()
    }
    expected_files = {f"releases/{release_id}/release-receipt.json"}
    for row in shard_rows:
        if not isinstance(row, dict):
            raise RuntimeError("R2 shard receipt inventory is invalid")
        object_key = str(row.get("object_key") or "")
        _safe_relative_parts(object_key, "R2 shard object key")
        expected_files.add(object_key)
    if actual_files != expected_files:
        raise RuntimeError("R2 local release file inventory does not match its receipt")

    combined_codes: list[str] = []
    for expected_index, row in enumerate(shard_rows):
        if (
            not isinstance(row, dict)
            or _required_nonnegative_int(row.get("index"), "R2 shard index")
            != expected_index
        ):
            raise RuntimeError("R2 shard indexes are invalid")
        object_key = str(row.get("object_key") or "")
        expected_prefix = f"releases/{release_id}/simulation/"
        expected_hash = _required_sha256(row.get("sha256"), "R2 shard SHA-256")
        expected_object_key = (
            f"{expected_prefix}shortterm-replay-{expected_index:04d}-"
            f"{expected_hash[:16]}.json.gz"
        )
        if object_key != expected_object_key:
            raise RuntimeError("R2 shard object key is outside the immutable release prefix")
        if (
            row.get("content_type") != "application/gzip"
            or row.get("content_encoding") != "identity"
            or row.get("cache_control") != DEFAULT_CACHE_CONTROL
        ):
            raise RuntimeError(f"R2 shard HTTP metadata is invalid: {object_key}")
        object_parts = _safe_relative_parts(object_key, "R2 shard object key")
        path = root.joinpath(*object_parts)
        _assert_within(release_dir, path, "R2 shard")
        if _is_link_or_junction(path):
            raise RuntimeError(f"R2 shard must not be symbolic or a junction: {object_key}")
        expected_stored_bytes = _required_positive_int(row.get("bytes"), "R2 shard bytes")
        if expected_stored_bytes > MAX_SHARD_COMPRESSED_BYTES:
            raise RuntimeError(f"R2 shard compressed bytes exceed the safety cap: {object_key}")
        if path.stat().st_size > MAX_SHARD_COMPRESSED_BYTES:
            raise RuntimeError(f"R2 shard file exceeds the compressed safety cap: {object_key}")
        stored = path.read_bytes()
        if len(stored) != expected_stored_bytes:
            raise RuntimeError(f"R2 shard byte count mismatch: {object_key}")
        if _sha256_bytes(stored) != expected_hash:
            raise RuntimeError(f"R2 shard SHA-256 mismatch: {object_key}")
        expected_uncompressed_bytes = _required_positive_int(
            row.get("uncompressed_bytes"),
            "R2 shard uncompressed_bytes",
        )
        if expected_uncompressed_bytes > MAX_SHARD_UNCOMPRESSED_BYTES:
            raise RuntimeError(
                f"R2 shard uncompressed bytes exceed the safety cap: {object_key}"
            )
        raw = _decompress_gzip_limited(
            stored,
            max_bytes=MAX_SHARD_UNCOMPRESSED_BYTES,
            label=f"R2 shard {object_key}",
        )
        if len(raw) != expected_uncompressed_bytes:
            raise RuntimeError(f"R2 shard uncompressed byte count mismatch: {object_key}")
        if _sha256_bytes(raw) != _required_sha256(
            row.get("uncompressed_sha256"),
            "R2 shard uncompressed SHA-256",
        ):
            raise RuntimeError(f"R2 shard uncompressed SHA-256 mismatch: {object_key}")
        try:
            shard = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"R2 shard JSON is invalid: {object_key}") from exc
        if not isinstance(shard, dict) or shard.get("contract_version") != SHARD_VERSION:
            raise RuntimeError(f"R2 shard contract is invalid: {object_key}")
        _validate_shard_source_metadata(shard, base, object_key)
        if (
            _required_nonnegative_int(shard.get("shard_index"), "R2 payload shard_index")
            != expected_index
            or _required_positive_int(shard.get("shard_count"), "R2 payload shard_count")
            != shard_count
        ):
            raise RuntimeError(f"R2 shard boundary metadata is invalid: {object_key}")
        for field in ("base_id", "membership_fingerprint", "universe_count"):
            expected = base.get(field)
            if shard.get(field) != expected:
                raise RuntimeError(f"R2 shard base metadata mismatch: {object_key}:{field}")
        codes = shard.get("codes")
        if not isinstance(codes, list) or any(not re.fullmatch(r"[0-9]{6}", str(code)) for code in codes):
            raise RuntimeError(f"R2 shard codes are invalid: {object_key}")
        normalized_codes = [str(code) for code in codes]
        expected_symbol_count = min(
            shard_symbol_count,
            universe_count - expected_index * shard_symbol_count,
        )
        row_symbol_count = _required_positive_int(
            row.get("symbol_count"),
            "R2 shard symbol_count",
        )
        if row_symbol_count != expected_symbol_count:
            raise RuntimeError(f"R2 shard receipt geometry is invalid: {object_key}")
        if len(normalized_codes) != row_symbol_count:
            raise RuntimeError(f"R2 shard symbol_count mismatch: {object_key}")
        if _membership_fingerprint(normalized_codes) != _required_sha256(
            row.get("code_fingerprint"),
            "R2 shard code_fingerprint",
        ):
            raise RuntimeError(f"R2 shard code fingerprint mismatch: {object_key}")
        for section in ("symbol_meta", "replays", "anomaly_history"):
            section_rows = shard.get(section)
            section_codes = (
                [str(item.get("code") or "") for item in section_rows]
                if isinstance(section_rows, list) and all(isinstance(item, dict) for item in section_rows)
                else []
            )
            section_codes_valid = (
                section_codes == normalized_codes
                if section != "anomaly_history"
                else len(section_codes) == len(set(section_codes))
                and all(code in normalized_codes for code in section_codes)
                and section_codes
                == [code for code in normalized_codes if code in set(section_codes)]
            )
            if not section_codes_valid:
                raise RuntimeError(f"R2 shard code boundary mismatch: {object_key}:{section}")
        combined_codes.extend(normalized_codes)

    if len(combined_codes) != universe_count or len(set(combined_codes)) != universe_count:
        raise RuntimeError("R2 shard combined universe is incomplete or duplicated")
    if _membership_fingerprint(combined_codes) != membership_fingerprint:
        raise RuntimeError("R2 shard combined membership fingerprint is invalid")
    if _ordered_codes_sha256(combined_codes) != ordered_codes_sha256:
        raise RuntimeError("R2 shard combined code order is invalid")
    return receipt


def activate_manifest_r2(
    *,
    manifest_path: Path,
    release_root: Path,
    receipt_path: Path,
) -> dict[str, Any]:
    """Atomically attach a verified R2 receipt to its exact Pages descriptor."""
    receipt = verify_local_release(
        release_root=release_root,
        receipt_path=receipt_path,
    )
    lexical_manifest = manifest_path.absolute()
    if _is_link_or_junction(lexical_manifest):
        raise RuntimeError("public manifest must not be a symbolic link or junction")
    manifest = manifest_path.resolve()
    if manifest.is_symlink() or not manifest.is_file():
        raise RuntimeError(f"public manifest is missing or symbolic: {manifest}")
    if _is_link_or_junction(manifest.parent):
        raise RuntimeError("public manifest parent must not be a symbolic link or junction")
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"public manifest is invalid: {manifest}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("public manifest must be an object")
    descriptor = payload.get("simulation_replay")
    if not isinstance(descriptor, dict):
        raise RuntimeError("public manifest simulation_replay descriptor is missing")

    source = receipt.get("source")
    base = receipt.get("base")
    if not isinstance(source, dict) or not isinstance(base, dict):
        raise RuntimeError("verified R2 receipt identity is incomplete")
    identity_pairs = {
        "path": (descriptor.get("path"), source.get("path")),
        "bytes": (descriptor.get("bytes"), source.get("bytes")),
        "sha256": (descriptor.get("sha256"), source.get("sha256")),
        "encoding": (descriptor.get("encoding", "identity"), source.get("encoding")),
        "uncompressed_bytes": (
            descriptor.get("uncompressed_bytes", descriptor.get("bytes")),
            source.get("uncompressed_bytes"),
        ),
        "schema_version": (descriptor.get("schema_version"), base.get("schema_version")),
        "base_id": (descriptor.get("base_id"), base.get("base_id")),
        "membership_fingerprint": (
            descriptor.get("membership_fingerprint"),
            base.get("membership_fingerprint"),
        ),
        "universe_count": (descriptor.get("universe_count"), base.get("universe_count")),
        "snapshot_scanned_at": (
            descriptor.get("snapshot_scanned_at"),
            base.get("snapshot_scanned_at"),
        ),
    }
    for field, (observed, expected) in identity_pairs.items():
        if observed != expected:
            raise RuntimeError(f"R2 receipt identity mismatch: {field}")
    common_count = payload.get("common_universe_count")
    if common_count is not None and common_count != base.get("universe_count"):
        raise RuntimeError("R2 receipt identity mismatch: common_universe_count")

    existing = descriptor.get("r2")
    if existing == receipt:
        return {
            "ok": True,
            "changed": False,
            "release_id": receipt["release_id"],
            "manifest": str(manifest),
        }
    if existing is not None and not isinstance(existing, dict):
        raise RuntimeError("public manifest R2 descriptor must be an object")
    descriptor["r2"] = receipt
    encoded = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    temporary = manifest.with_name(f".{manifest.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(encoded)
        os.replace(temporary, manifest)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {
        "ok": True,
        "changed": True,
        "release_id": receipt["release_id"],
        "manifest": str(manifest),
    }


def _upload_inventory(
    *,
    receipt: dict[str, Any],
    release_root: Path,
    bucket: str,
) -> list[dict[str, Any]]:
    if not BUCKET_PATTERN.fullmatch(bucket):
        raise RuntimeError("R2 bucket name must be 3-63 lowercase letters, numbers, or hyphens")
    inventory: list[dict[str, Any]] = []
    for row in receipt.get("shards") or []:
        if not isinstance(row, dict):
            raise RuntimeError("R2 upload inventory contains an invalid shard descriptor")
        object_key = str(row.get("object_key") or "")
        object_parts = _safe_relative_parts(object_key, "R2 upload object key")
        local_path = release_root.resolve().joinpath(*object_parts)
        _assert_within(release_root.resolve(), local_path, "R2 upload source")
        inventory.append(
            {
                "kind": "replay-shard",
                "bucket": bucket,
                "object_key": object_key,
                "local_path": str(local_path),
                "bytes": row.get("bytes"),
                "sha256": row.get("sha256"),
                "production_upload_blocked": True,
                "blocked_reason": (
                    "inventory is non-executable; use the separately reviewed "
                    "conditional uploader"
                ),
                "required_condition": {"If-None-Match": "*"},
                "required_headers": {
                    "Content-Type": "application/gzip",
                    "Cache-Control": DEFAULT_CACHE_CONTROL,
                },
            }
        )
    release_id = _required_sha256(receipt.get("release_id"), "R2 release_id")
    receipt_key = f"releases/{release_id}/release-receipt.json"
    receipt_parts = _safe_relative_parts(receipt_key, "R2 receipt upload object key")
    receipt_path = release_root.resolve().joinpath(*receipt_parts)
    _assert_within(release_root.resolve(), receipt_path, "R2 receipt upload source")
    canonical_receipt = _receipt_bytes(receipt)
    inventory.append(
        {
            "kind": "release-receipt",
            "bucket": bucket,
            "object_key": receipt_key,
            "local_path": str(receipt_path),
            "bytes": len(canonical_receipt),
            "sha256": _sha256_bytes(canonical_receipt),
            "production_upload_blocked": True,
            "blocked_reason": (
                "inventory is non-executable; use the separately reviewed "
                "conditional uploader"
            ),
            "required_condition": {"If-None-Match": "*"},
            "required_headers": {
                "Content-Type": "application/json; charset=utf-8",
                "Cache-Control": DEFAULT_CACHE_CONTROL,
            },
        }
    )
    return inventory


def build_upload_inventory(
    *,
    release_root: Path,
    receipt_path: Path,
    bucket: str,
) -> list[dict[str, Any]]:
    """Return verified object metadata, never an executable upload instruction."""
    receipt = verify_local_release(
        release_root=release_root,
        receipt_path=receipt_path,
    )
    return _upload_inventory(
        receipt=receipt,
        release_root=release_root,
        bucket=bucket,
    )


def build_wrangler_upload_plan(
    *,
    release_root: Path,
    receipt_path: Path,
    bucket: str,
    wrangler_version: str | None = None,
) -> list[dict[str, Any]]:
    """Fail closed: Wrangler PUT cannot enforce immutable create-only writes."""
    del release_root, receipt_path, bucket, wrangler_version
    raise RuntimeError(
        "Wrangler PUT is production-blocked because it cannot guarantee "
        "create-only If-None-Match: *"
    )


def _load_descriptor(manifest_path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"replay manifest/descriptor is invalid: {manifest_path}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("replay manifest/descriptor must be an object")
    descriptor = payload.get("simulation_replay", payload)
    if not isinstance(descriptor, dict):
        raise RuntimeError("manifest simulation_replay descriptor is missing")
    return descriptor


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)

    build = subparsers.add_parser("build", help="Prepare a deterministic local R2 release")
    build.add_argument("--data-root", type=Path, required=True)
    build.add_argument("--manifest", type=Path, required=True)
    build.add_argument("--release-root", type=Path, required=True)
    build.add_argument("--bucket", default="")
    build.add_argument("--shard-symbol-count", type=int, default=100)
    build.add_argument("--expected-universe-count", type=int)
    build.add_argument("--expected-membership-fingerprint")
    build.add_argument("--dry-run", action="store_true")

    verify = subparsers.add_parser("verify", help="Verify a materialized local R2 release")
    verify.add_argument("--release-root", type=Path, required=True)
    verify.add_argument("--receipt", type=Path, required=True)

    plan = subparsers.add_parser(
        "plan",
        help="Print a non-executable upload inventory for the separate publisher",
    )
    plan.add_argument("--release-root", type=Path, required=True)
    plan.add_argument("--receipt", type=Path, required=True)
    plan.add_argument("--bucket", required=True)

    activate = subparsers.add_parser(
        "activate-manifest",
        help="Attach an exact verified R2 receipt to a public manifest",
    )
    activate.add_argument("--manifest", type=Path, required=True)
    activate.add_argument("--release-root", type=Path, required=True)
    activate.add_argument("--receipt", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.action == "build":
            descriptor = _load_descriptor(args.manifest.resolve())
            prepared = prepare_release(
                data_root=args.data_root.resolve(),
                descriptor=descriptor,
                shard_symbol_count=args.shard_symbol_count,
                expected_universe_count=args.expected_universe_count,
                expected_membership_fingerprint=args.expected_membership_fingerprint,
            )
            receipt_path = (
                args.release_root.resolve()
                / "releases"
                / prepared.receipt["release_id"]
                / "release-receipt.json"
            )
            if not args.dry_run:
                receipt_path = materialize_release(prepared, args.release_root)
            inventory = (
                (
                    _upload_inventory(
                        receipt=prepared.receipt,
                        release_root=args.release_root,
                        bucket=args.bucket,
                    )
                    if args.dry_run
                    else build_upload_inventory(
                        release_root=args.release_root,
                        receipt_path=receipt_path,
                        bucket=args.bucket,
                    )
                )
                if args.bucket
                else []
            )
            output = {
                "ok": True,
                "action": "build",
                "dry_run": bool(args.dry_run),
                "release_id": prepared.receipt["release_id"],
                "receipt": str(receipt_path),
                "shard_count": prepared.receipt["shard_count"],
                "universe_count": prepared.receipt["base"]["universe_count"],
                "production_upload_blocked": True,
                "activation_requirement": (
                    "Run scripts/upload_public_r2_release.py with bucket-scoped "
                    "credentials; site activation remains a separate gate"
                ),
                "upload_count": len(inventory),
                "upload_inventory": inventory,
            }
        elif args.action == "verify":
            receipt = verify_local_release(
                release_root=args.release_root,
                receipt_path=args.receipt,
            )
            output = {
                "ok": True,
                "action": "verify",
                "release_id": receipt["release_id"],
                "shard_count": receipt["shard_count"],
                "universe_count": receipt["base"]["universe_count"],
            }
        elif args.action == "plan":
            inventory = build_upload_inventory(
                release_root=args.release_root,
                receipt_path=args.receipt,
                bucket=args.bucket,
            )
            output = {
                "ok": True,
                "action": "plan",
                "production_upload_blocked": True,
                "activation_requirement": (
                    "Run scripts/upload_public_r2_release.py with bucket-scoped "
                    "credentials; site activation remains a separate gate"
                ),
                "upload_count": len(inventory),
                "upload_inventory": inventory,
            }
        else:
            output = {
                **activate_manifest_r2(
                    manifest_path=args.manifest,
                    release_root=args.release_root,
                    receipt_path=args.receipt,
                ),
                "action": "activate-manifest",
            }
    except (OSError, RuntimeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
