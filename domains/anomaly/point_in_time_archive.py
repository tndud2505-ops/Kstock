from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import uuid
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


KST = timezone(timedelta(hours=9))
ARCHIVE_SCHEMA_VERSION = 1


def _canonical_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _content_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_bytes(payload)).hexdigest()


def _encoded_json(payload: dict[str, Any]) -> bytes:
    return _canonical_bytes(payload) + b"\n"


def _required_snapshot(payload: dict[str, Any], *, label: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError(f"{label} anomaly payload must be an object")
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict):
        raise ValueError(f"{label} anomaly snapshot is missing")
    return snapshot


def _snapshot_identity(snapshot: dict[str, Any], *, label: str) -> dict[str, Any]:
    identity: dict[str, Any] = {}
    for field in (
        "as_of_date",
        "collected_at",
        "snapshot_id",
        "universe_fingerprint",
        "universe_count",
    ):
        value = snapshot.get(field)
        if value in (None, ""):
            raise ValueError(f"{label} anomaly snapshot is missing {field}")
        identity[field] = value
    try:
        identity["universe_count"] = int(identity["universe_count"])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} anomaly universe_count is invalid") from exc
    if identity["universe_count"] <= 0:
        raise ValueError(f"{label} anomaly universe_count must be positive")
    as_of_date = str(identity["as_of_date"])
    try:
        parsed_as_of_date = date.fromisoformat(as_of_date)
    except ValueError as exc:
        raise ValueError(
            f"{label} anomaly as_of_date must be YYYY-MM-DD"
        ) from exc
    if (
        parsed_as_of_date.isoformat() != as_of_date
        or Path(as_of_date).name != as_of_date
        or "/" in as_of_date
        or "\\" in as_of_date
    ):
        raise ValueError(f"{label} anomaly as_of_date must be YYYY-MM-DD")
    identity["as_of_date"] = as_of_date
    return identity


def _parse_timestamp(value: datetime | str | None) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif value is None:
        parsed = datetime.now(KST)
    else:
        text = str(value).strip()
        if not text:
            raise ValueError("publication_available_at is empty")
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("publication_available_at is invalid") from exc
    if parsed.tzinfo is None:
        raise ValueError("publication_available_at must include a timezone")
    return parsed.astimezone(KST)


def _membership(payload: dict[str, Any], *, field: str, label: str) -> list[str]:
    rows = payload.get(field)
    if not isinstance(rows, list):
        raise ValueError(f"{label} anomaly rows are missing")
    codes: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"{label} anomaly rows contain an invalid row")
        code = str(row.get("code") or "")
        if not re.fullmatch(r"[0-9]{6}", code):
            raise ValueError(f"{label} anomaly rows contain an invalid stock code")
        codes.append(code)
    if len(set(codes)) != len(codes):
        raise ValueError(f"{label} anomaly rows contain duplicate stock codes")
    return codes


def _validate_exact_membership(
    *,
    public_payload: dict[str, Any],
    scoring_payload: dict[str, Any],
    identity: dict[str, Any],
) -> None:
    public_codes = _membership(
        public_payload,
        field="risk_pressure",
        label="public",
    )
    scoring_codes = _membership(
        scoring_payload,
        field="rows",
        label="scoring",
    )
    expected_count = int(identity["universe_count"])
    if len(public_codes) != expected_count or len(scoring_codes) != expected_count:
        raise ValueError("anomaly archive rows do not cover the full universe")
    if set(public_codes) != set(scoring_codes):
        raise ValueError("anomaly archive pair has different universe membership")
    fingerprint = hashlib.sha256(
        "\n".join(sorted(scoring_codes)).encode("ascii")
    ).hexdigest()
    if str(identity["universe_fingerprint"]) != fingerprint:
        raise ValueError("anomaly archive universe fingerprint is invalid")


def _existing_archive_matches(
    archive_dir: Path,
    expected_files: dict[str, bytes],
) -> bool:
    if not archive_dir.is_dir():
        return False
    try:
        actual_names = {item.name for item in archive_dir.iterdir()}
        return actual_names == set(expected_files) and all(
            (archive_dir / name).is_file()
            and (archive_dir / name).read_bytes() == encoded
            for name, encoded in expected_files.items()
        )
    except OSError as exc:
        raise RuntimeError(f"Unable to read anomaly archive: {archive_dir}") from exc


def _remove_owned_temporary_directory(
    path: Path,
    *,
    snapshot_id: str,
    expected_parent: Path,
) -> None:
    expected_prefix = f".{snapshot_id}.archive-tmp-"
    if (
        path.parent.resolve() == expected_parent.resolve()
        and path.name.startswith(expected_prefix)
        and re.fullmatch(
            rf"\.{re.escape(snapshot_id)}\.archive-tmp-[0-9a-f]{{32}}",
            path.name,
        )
        and path.is_dir()
    ):
        shutil.rmtree(path)


def _fsync_directory(path: Path) -> bool:
    """Persist a directory entry when the host supports directory fsync.

    Windows commonly rejects opening directories through ``os.open``. Only
    errors that explicitly mean this operation is unsupported are ignored;
    ordinary I/O failures still abort publication.
    """

    unsupported_errors = {
        errno.EACCES,
        errno.EBADF,
        errno.EINVAL,
        errno.ENOTSUP,
        getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
    }
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        if exc.errno in unsupported_errors:
            return False
        raise
    try:
        try:
            os.fsync(descriptor)
        except OSError as exc:
            if exc.errno in unsupported_errors:
                return False
            raise
        return True
    finally:
        os.close(descriptor)


def _publish_archive_directory_atomic(
    *,
    archive_dir: Path,
    snapshot_id: str,
    files: dict[str, dict[str, Any]],
) -> None:
    expected_files = {
        name: _encoded_json(payload)
        for name, payload in files.items()
    }
    if archive_dir.exists():
        if _existing_archive_matches(archive_dir, expected_files):
            return
        raise RuntimeError(
            f"Anomaly archive is immutable and already differs: {archive_dir}"
        )

    archive_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary = archive_dir.with_name(
        f".{snapshot_id}.archive-tmp-{uuid.uuid4().hex}"
    )
    temporary.mkdir(mode=0o700, exist_ok=False)
    try:
        for name, encoded in expected_files.items():
            path = temporary / name
            with path.open("xb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
        try:
            os.rename(temporary, archive_dir)
        except OSError:
            if archive_dir.exists() and _existing_archive_matches(
                archive_dir,
                expected_files,
            ):
                return
            if archive_dir.exists():
                raise RuntimeError(
                    f"Anomaly archive is immutable and already differs: {archive_dir}"
                ) from None
            raise
        _fsync_directory(archive_dir.parent)
    finally:
        if temporary.exists():
            _remove_owned_temporary_directory(
                temporary,
                snapshot_id=snapshot_id,
                expected_parent=archive_dir.parent,
            )


def archive_anomaly_snapshot(
    *,
    public_payload: dict[str, Any],
    scoring_payload: dict[str, Any],
    archive_root: str | Path,
    publication_available_at: datetime | str | None = None,
) -> dict[str, Any]:
    """Persist one immutable daily anomaly observation.

    The archive proves when this exact public/private pair became available.
    Historical rows carried inside the provider response remain explicitly
    unverified as point-in-time history; only this captured snapshot is marked
    point-in-time observed.
    """

    public_copy = deepcopy(public_payload)
    scoring_copy = deepcopy(scoring_payload)
    public_identity = _snapshot_identity(
        _required_snapshot(public_copy, label="public"),
        label="public",
    )
    scoring_identity = _snapshot_identity(
        _required_snapshot(scoring_copy, label="scoring"),
        label="scoring",
    )
    for field in (
        "as_of_date",
        "collected_at",
        "snapshot_id",
        "universe_fingerprint",
        "universe_count",
    ):
        if public_identity[field] != scoring_identity[field]:
            raise ValueError(f"Anomaly archive pair differs on {field}")

    _validate_exact_membership(
        public_payload=public_copy,
        scoring_payload=scoring_copy,
        identity=scoring_identity,
    )

    available_at = _parse_timestamp(publication_available_at)
    snapshot_id = str(public_identity["snapshot_id"])
    if not snapshot_id or any(character not in "0123456789abcdef" for character in snapshot_id.lower()):
        raise ValueError("snapshot_id must be a hexadecimal token")
    as_of_date = str(public_identity["as_of_date"])
    archive_dir = Path(archive_root) / as_of_date / snapshot_id
    public_hash = _content_hash(public_copy)
    scoring_hash = _content_hash(scoring_copy)
    manifest = {
        "schema_version": ARCHIVE_SCHEMA_VERSION,
        "snapshot_id": snapshot_id,
        "as_of_date": as_of_date,
        "collected_at": str(public_identity["collected_at"]),
        "publication_available_at": available_at.isoformat(timespec="seconds"),
        "universe_count": public_identity["universe_count"],
        "universe_fingerprint": str(public_identity["universe_fingerprint"]),
        "point_in_time_observed": True,
        "provider_history_point_in_time_verified": False,
        "public_sha256": public_hash,
        "scoring_sha256": scoring_hash,
        "files": {
            "public": "public_anomaly_summary.json",
            "scoring": "anomaly_scoring_snapshot.json",
        },
    }
    _publish_archive_directory_atomic(
        archive_dir=archive_dir,
        snapshot_id=snapshot_id,
        files={
            manifest["files"]["public"]: public_copy,
            manifest["files"]["scoring"]: scoring_copy,
            "manifest.json": manifest,
        },
    )
    return {
        **manifest,
        "archive_dir": str(archive_dir),
        "manifest_path": str(archive_dir / "manifest.json"),
    }
