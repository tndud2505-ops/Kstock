from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import shutil
from typing import Any, Sequence
import uuid

from domains.universe.tradable_core import tradable_core_membership_identity


SCHEMA_VERSION = "public-scan-snapshot-release-v1"
POINTER_SCHEMA_VERSION = "public-scan-snapshot-pointer-v1"


def public_scan_snapshot_paths(project_root: Path) -> tuple[Path, Path]:
    cache_root = Path(project_root).resolve() / "cache"
    return (
        cache_root / "public-scan-snapshots" / "releases",
        cache_root / "public_scan_snapshot.release.json",
    )


def _parse_aware_timestamp(value: Any, *, label: str) -> datetime:
    text = str(value or "").strip()
    if not text:
        raise RuntimeError(f"{label} is missing")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError(f"{label} is invalid") from exc
    if parsed.tzinfo is None:
        raise RuntimeError(f"{label} must be timezone-aware")
    return parsed


def _snapshot_identity(raw: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("public scan snapshot is invalid JSON") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("public scan snapshot must be an object")
    items = payload.get("items")
    if not isinstance(items, list) or not items or any(not isinstance(item, dict) for item in items):
        raise RuntimeError("public scan snapshot must contain a non-empty items list")
    scanned_at_text = str(payload.get("scanned_at") or "").strip()
    _parse_aware_timestamp(scanned_at_text, label="public scan snapshot scanned_at")
    codes: list[str] = []
    for index, item in enumerate(items):
        code = str(item.get("code") or "").strip()
        if not code:
            raise RuntimeError(f"public scan snapshot item code is missing: index={index}")
        row_time = str(item.get("scanned_at") or "").strip()
        _parse_aware_timestamp(
            row_time,
            label=f"public scan snapshot row scanned_at: code={code}",
        )
        if row_time != scanned_at_text:
            raise RuntimeError(f"public scan snapshot row timestamp diverges: code={code}")
        codes.append(code)
    membership = tradable_core_membership_identity(codes)
    if int(membership["count"]) != len(items):
        raise RuntimeError("public scan snapshot contains duplicate codes")
    return {
        "snapshot_schema_version": payload.get("schema_version"),
        "scoring_version": payload.get("scoring_version"),
        "scanned_at": scanned_at_text,
        "universe_count": len(items),
        "membership_fingerprint": membership["fingerprint"],
        "codes": list(membership["codes"]),
        "snapshot_sha256": hashlib.sha256(raw).hexdigest(),
        "snapshot_bytes": len(raw),
    }


def _require_expected_membership(identity: dict[str, Any], expected_codes: Sequence[str] | None) -> None:
    if expected_codes is None:
        return
    expected = tradable_core_membership_identity(expected_codes)
    if (
        int(identity["universe_count"]) != int(expected["count"])
        or str(identity["membership_fingerprint"]) != str(expected["fingerprint"])
        or list(identity["codes"]) != list(expected["codes"])
    ):
        raise RuntimeError("public scan snapshot membership mismatch")


def _write_new(path: Path, data: bytes, *, mode: int = 0o444) -> None:
    descriptor = os.open(
        path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
        mode,
    )
    try:
        os.write(descriptor, data)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _atomic_pointer_write(path: Path, data: bytes) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink():
        raise RuntimeError("public scan release pointer must not be a symlink")
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        _write_new(temporary, data, mode=0o600)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _receipt(identity: dict[str, Any]) -> dict[str, Any]:
    release_id = str(identity["snapshot_sha256"])
    return {
        "schema_version": SCHEMA_VERSION,
        "release_id": release_id,
        "producer_stage": "rest_scan_core",
        "snapshot_file": "snapshot.json",
        "snapshot_sha256": identity["snapshot_sha256"],
        "snapshot_bytes": identity["snapshot_bytes"],
        "snapshot_scanned_at": identity["scanned_at"],
        "snapshot_schema_version": identity["snapshot_schema_version"],
        "scoring_version": identity["scoring_version"],
        "universe_count": identity["universe_count"],
        "membership_fingerprint": identity["membership_fingerprint"],
        "public_simulation_only": True,
        "research_only": True,
        "runtime_connected": False,
        "orders_authorized": False,
    }


def seal_public_scan_snapshot_release(
    *,
    source_path: Path,
    release_root: Path,
    pointer_path: Path,
    expected_codes: Sequence[str],
    activate_pointer: bool = True,
) -> dict[str, Any]:
    source = Path(source_path)
    if not source.is_file() or source.is_symlink():
        raise RuntimeError("public scan release source must be a regular non-symlink file")
    raw = source.read_bytes()
    identity = _snapshot_identity(raw)
    _require_expected_membership(identity, expected_codes)
    receipt = _receipt(identity)
    receipt_bytes = (
        json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    releases = Path(release_root)
    releases.mkdir(parents=True, exist_ok=True)
    release = releases / receipt["release_id"]
    if release.exists():
        if release.is_symlink() or not release.is_dir():
            raise RuntimeError("public scan release destination is invalid")
    else:
        temporary = releases / f".release-{uuid.uuid4().hex}.tmp"
        temporary.mkdir(mode=0o700)
        try:
            _write_new(temporary / "snapshot.json", raw)
            _write_new(temporary / "receipt.json", receipt_bytes)
            temporary.chmod(0o555)
            try:
                os.rename(temporary, release)
            except FileExistsError:
                temporary.chmod(0o700)
                shutil.rmtree(temporary)
        finally:
            if temporary.exists():
                temporary.chmod(0o700)
                shutil.rmtree(temporary)
    observed_snapshot = release / "snapshot.json"
    observed_receipt = release / "receipt.json"
    if observed_snapshot.read_bytes() != raw or observed_receipt.read_bytes() != receipt_bytes:
        raise RuntimeError("public scan immutable release collision")
    result = {**receipt, "snapshot_path": str(observed_snapshot)}
    if not activate_pointer:
        return result
    return activate_public_scan_snapshot_release(
        release_root=release_root,
        pointer_path=pointer_path,
        release_id=str(receipt["release_id"]),
        expected_codes=expected_codes,
    )


def _verified_release_directory(
    *,
    release_root: Path,
    release_id: str,
    expected_codes: Sequence[str] | None,
) -> dict[str, Any]:
    releases = Path(release_root).resolve()
    if len(release_id) != 64 or any(character not in "0123456789abcdef" for character in release_id):
        raise RuntimeError("public scan release id is invalid")
    release = (releases / release_id).resolve()
    if release.parent != releases or release.is_symlink() or not release.is_dir():
        raise RuntimeError("public scan release path is invalid")
    snapshot = release / "snapshot.json"
    receipt_file = release / "receipt.json"
    if snapshot.is_symlink() or receipt_file.is_symlink() or not snapshot.is_file() or not receipt_file.is_file():
        raise RuntimeError("public scan immutable release is incomplete")
    raw = snapshot.read_bytes()
    identity = _snapshot_identity(raw)
    _require_expected_membership(identity, expected_codes)
    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("public scan release receipt is invalid") from exc
    expected_receipt = _receipt(identity)
    if receipt != expected_receipt or expected_receipt["release_id"] != release_id:
        raise RuntimeError("public scan release receipt mismatch")
    return {
        **expected_receipt,
        "codes": identity["codes"],
        "snapshot_path": str(snapshot),
    }


def _pointer_for_release(release: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": POINTER_SCHEMA_VERSION,
        "release_id": release["release_id"],
        "snapshot_sha256": release["snapshot_sha256"],
        "snapshot_scanned_at": release["snapshot_scanned_at"],
        "universe_count": release["universe_count"],
        "membership_fingerprint": release["membership_fingerprint"],
        "orders_authorized": False,
    }


def activate_public_scan_snapshot_release(
    *,
    release_root: Path,
    pointer_path: Path,
    release_id: str,
    expected_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    release = _verified_release_directory(
        release_root=release_root,
        release_id=release_id,
        expected_codes=expected_codes,
    )
    pointer_bytes = (
        json.dumps(
            _pointer_for_release(release),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")
    _atomic_pointer_write(pointer_path, pointer_bytes)
    return verify_public_scan_snapshot_release(
        release_root=release_root,
        pointer_path=pointer_path,
        expected_codes=expected_codes,
    )


def verify_public_scan_snapshot_release(
    *,
    release_root: Path,
    pointer_path: Path,
    expected_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    pointer_file = Path(pointer_path)
    if not pointer_file.is_file() or pointer_file.is_symlink():
        raise RuntimeError("public scan release pointer is missing")
    try:
        pointer = json.loads(pointer_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("public scan release pointer is invalid") from exc
    if not isinstance(pointer, dict) or pointer.get("schema_version") != POINTER_SCHEMA_VERSION:
        raise RuntimeError("public scan release pointer schema mismatch")
    release_id = str(pointer.get("release_id") or "")
    expected_receipt = _verified_release_directory(
        release_root=release_root,
        release_id=release_id,
        expected_codes=expected_codes,
    )
    for field in (
        "release_id",
        "snapshot_sha256",
        "snapshot_scanned_at",
        "universe_count",
        "membership_fingerprint",
        "orders_authorized",
    ):
        if pointer.get(field) != expected_receipt.get(field):
            raise RuntimeError(f"public scan release pointer mismatch: {field}")
    return {
        **expected_receipt,
    }


__all__ = [
    "POINTER_SCHEMA_VERSION",
    "SCHEMA_VERSION",
    "activate_public_scan_snapshot_release",
    "public_scan_snapshot_paths",
    "seal_public_scan_snapshot_release",
    "verify_public_scan_snapshot_release",
]
