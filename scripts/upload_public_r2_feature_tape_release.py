"""Create-only uploader for one verified R2 feature-tape preview release.

This script can only PutObject, HeadObject, and GetObject under the immutable
``previews/feature-tape/<release_id>/`` prefix.  It cannot delete, copy, list,
change the public site pointer, or activate the research-only preview runtime.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import stat
from pathlib import Path
from typing import Any, Mapping

from scripts import public_r2_feature_tape_release as feature_release
from scripts import public_r2_release
from scripts import upload_public_r2_release as legacy_upload


FEATURE_R2_ENV_KEYS = {
    "account_id": "KIWOM_FEATURE_TAPE_PREVIEW_R2_ACCOUNT_ID",
    "access_key_id": "KIWOM_FEATURE_TAPE_PREVIEW_R2_ACCESS_KEY_ID",
    "secret_access_key": "KIWOM_FEATURE_TAPE_PREVIEW_R2_SECRET_ACCESS_KEY",
    "jurisdiction": "KIWOM_FEATURE_TAPE_PREVIEW_R2_JURISDICTION",
    "bucket": "KIWOM_FEATURE_TAPE_PREVIEW_R2_BUCKET",
}
FEATURE_R2_CREDENTIAL_FILE_ALLOWED_KEYS = frozenset(FEATURE_R2_ENV_KEYS.values())
MAX_CREDENTIAL_FILE_BYTES = 16 * 1024
MAX_BASE_GZIP_BYTES = 32 * 1024 * 1024
MAX_BASE_JSON_BYTES = 128 * 1024 * 1024
MAX_EVIDENCE_JSON_BYTES = 2 * 1024 * 1024
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _load_feature_credential_file(path: Path) -> dict[str, str]:
    lexical = Path(path).absolute()
    feature_release._assert_lexical_path_no_reparse(
        lexical,
        "feature-tape R2 credential file",
    )
    candidate = lexical.resolve()
    if not candidate.is_file() or feature_release._is_link_or_reparse(candidate):
        raise RuntimeError(
            "feature-tape R2 credential file is missing, symbolic, or a junction"
        )
    size = candidate.stat().st_size
    if size < 1 or size > MAX_CREDENTIAL_FILE_BYTES:
        raise RuntimeError("feature-tape R2 credential file size is invalid")
    if os.name != "nt" and stat.S_IMODE(candidate.stat().st_mode) & 0o077:
        raise RuntimeError(
            "feature-tape R2 credential file must have owner-only permissions (mode 600)"
        )
    try:
        content = candidate.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise RuntimeError(
            "feature-tape R2 credential file is not readable UTF-8"
        ) from exc

    environment: dict[str, str] = {}
    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise RuntimeError(
                f"feature-tape R2 credential file line {line_number} is invalid"
            )
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key not in FEATURE_R2_CREDENTIAL_FILE_ALLOWED_KEYS:
            raise RuntimeError(
                f"feature-tape R2 credential file key is not allowed: {key}"
            )
        if key in environment:
            raise RuntimeError(
                f"feature-tape R2 credential file key is duplicated: {key}"
            )
        environment[key] = value

    required = {
        FEATURE_R2_ENV_KEYS["account_id"],
        FEATURE_R2_ENV_KEYS["access_key_id"],
        FEATURE_R2_ENV_KEYS["secret_access_key"],
        FEATURE_R2_ENV_KEYS["bucket"],
    }
    missing = sorted(key for key in required if not environment.get(key))
    if missing:
        raise RuntimeError(
            "feature-tape R2 credential file is missing required keys: "
            + ", ".join(missing)
        )
    return environment


def _legacy_client_environment(environment: Mapping[str, str]) -> dict[str, str]:
    mapped = {
        legacy_upload.R2_ENV_KEYS["account_id"]: str(
            environment.get(FEATURE_R2_ENV_KEYS["account_id"]) or ""
        ),
        legacy_upload.R2_ENV_KEYS["access_key_id"]: str(
            environment.get(FEATURE_R2_ENV_KEYS["access_key_id"]) or ""
        ),
        legacy_upload.R2_ENV_KEYS["secret_access_key"]: str(
            environment.get(FEATURE_R2_ENV_KEYS["secret_access_key"]) or ""
        ),
        legacy_upload.R2_ENV_KEYS["jurisdiction"]: str(
            environment.get(FEATURE_R2_ENV_KEYS["jurisdiction"]) or "default"
        ),
        legacy_upload.R2_ENV_KEYS["bucket"]: str(
            environment.get(FEATURE_R2_ENV_KEYS["bucket"]) or ""
        ),
        "AWS_EC2_METADATA_DISABLED": "true",
    }
    return mapped


def create_feature_r2_s3_client(environment: Mapping[str, str]) -> Any:
    """Create a client only from an explicit, feature-scoped environment."""

    return legacy_upload.create_r2_s3_client_from_env(
        _legacy_client_environment(environment)
    )


def _assert_bucket_matches_environment(
    bucket: str,
    environment: Mapping[str, str],
) -> None:
    configured = str(environment.get(FEATURE_R2_ENV_KEYS["bucket"]) or "").strip()
    if not configured:
        raise RuntimeError("KIWOM_FEATURE_TAPE_PREVIEW_R2_BUCKET is required")
    if configured != bucket:
        raise RuntimeError(
            "R2 --bucket does not match KIWOM_FEATURE_TAPE_PREVIEW_R2_BUCKET"
        )


def _json_without_duplicates(payload: bytes, label: str) -> dict[str, Any]:
    def pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"{label} contains a duplicate JSON field: {key}")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError(f"{label} contains a non-finite number: {value}")

    try:
        decoded = json.loads(
            payload.decode("utf-8-sig"),
            object_pairs_hook=pairs_hook,
            parse_constant=reject_constant,
        )
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} is invalid UTF-8 JSON") from exc
    if not isinstance(decoded, dict):
        raise ValueError(f"{label} must be a JSON object")
    return decoded


def _read_evidence_json(path: Path, label: str) -> dict[str, Any]:
    lexical = Path(path).absolute()
    feature_release._assert_lexical_path_no_reparse(lexical, label)
    payload = feature_release._read_regular_file(
        lexical.resolve(),
        byte_cap=MAX_EVIDENCE_JSON_BYTES,
        label=label,
    )
    return _json_without_duplicates(payload, label)


def _read_base_payload_gzip(path: Path) -> dict[str, Any]:
    lexical = Path(path).absolute()
    feature_release._assert_lexical_path_no_reparse(
        lexical,
        "feature-tape base payload gzip",
    )
    compressed = feature_release._read_regular_file(
        lexical.resolve(),
        byte_cap=MAX_BASE_GZIP_BYTES,
        label="feature-tape base payload gzip",
    )
    chunks: list[bytes] = []
    observed = 0
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as source:
            while True:
                chunk = source.read(min(1024 * 1024, MAX_BASE_JSON_BYTES + 1 - observed))
                if not chunk:
                    break
                observed += len(chunk)
                if observed > MAX_BASE_JSON_BYTES:
                    raise ValueError("feature-tape base payload exceeds its byte cap")
                chunks.append(chunk)
    except (OSError, EOFError) as exc:
        raise ValueError("feature-tape base payload gzip is invalid") from exc
    return _json_without_duplicates(b"".join(chunks), "feature-tape base payload")


def _verified_local_bytes(item: dict[str, Any], *, release_root: Path) -> bytes:
    object_key = str(item["object_key"])
    release_id = str(item["release_id"])
    parts = feature_release._safe_parts(object_key, "feature-tape R2 object key")
    expected_prefix = ("previews", "feature-tape", release_id)
    if len(parts) <= len(expected_prefix) or parts[:3] != expected_prefix:
        raise RuntimeError(
            f"feature-tape R2 source is outside its immutable release: {object_key}"
        )
    lexical_root = Path(release_root).absolute()
    feature_release._assert_lexical_path_no_reparse(
        lexical_root,
        "feature-tape R2 local release root",
    )
    root = lexical_root.resolve()
    expected_path = root.joinpath(*parts)
    path = Path(str(item["local_path"]))
    if path != expected_path:
        raise RuntimeError(f"feature-tape R2 source path changed: {object_key}")
    feature_release._assert_within(root, path, "feature-tape R2 local source")
    cursor = root
    if feature_release._is_link_or_reparse(cursor):
        raise RuntimeError(f"feature-tape R2 source root is symbolic: {root}")
    for part in parts:
        cursor /= part
        if feature_release._is_link_or_reparse(cursor):
            raise RuntimeError(
                f"feature-tape R2 source is symbolic or reparse: {object_key}"
            )
    if not path.is_file():
        raise RuntimeError(f"feature-tape R2 source is missing: {object_key}")
    expected_bytes = int(item["bytes"])
    try:
        with path.open("rb") as source:
            data = source.read(expected_bytes + 1)
    except OSError as exc:
        raise RuntimeError(f"feature-tape R2 source read failed: {object_key}") from exc
    if len(data) != expected_bytes:
        raise RuntimeError(f"feature-tape R2 byte count changed: {object_key}")
    if _sha256_bytes(data) != str(item["sha256"]):
        raise RuntimeError(f"feature-tape R2 SHA-256 changed: {object_key}")
    return data


def _verified_inventory(
    *,
    release_root: Path,
    receipt_path: Path,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
    bucket: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    receipt = feature_release.verify_local_feature_tape_release(
        release_root=release_root,
        receipt_path=receipt_path,
        base_payload=base_payload,
        expected_base_identity=expected_base_identity,
        expected_tape_id=expected_tape_id,
        selected_profile=selected_profile,
        profile_window_sessions=profile_window_sessions,
    )
    receipt_bytes = feature_release._read_regular_file(
        Path(receipt_path),
        byte_cap=feature_release.MAX_RELEASE_RECEIPT_BYTES,
        label="R2 feature-tape release receipt",
    )
    release_id = str(receipt.get("release_id") or "")
    if not SHA256_PATTERN.fullmatch(release_id):
        raise RuntimeError("feature-tape R2 release_id is invalid")
    objects = [
        *receipt["objects"],
        {
            "kind": "release-receipt",
            "object_key": receipt["receipt_object_key"],
            "pages_mirror_path": receipt["receipt_pages_mirror_path"],
            "content_encoding": "identity",
            "bytes": len(receipt_bytes),
            "sha256": _sha256_bytes(receipt_bytes),
            "uncompressed_bytes": len(receipt_bytes),
            "uncompressed_sha256": _sha256_bytes(receipt_bytes),
        },
    ]
    order = receipt.get("publication_order")
    if (
        not isinstance(objects, list)
        or not objects
        or objects[-1].get("kind") != "release-receipt"
        or not isinstance(order, list)
        or order != [row.get("object_key") for row in objects]
    ):
        raise RuntimeError("feature-tape R2 inventory is not receipt-last")

    root = Path(release_root).absolute().resolve()
    prefix = f"{feature_release.OBJECT_PREVIEW_PREFIX}/{release_id}/"
    inventory: list[dict[str, Any]] = []
    for raw in objects:
        if not isinstance(raw, dict):
            raise RuntimeError("feature-tape R2 object descriptor is invalid")
        item = dict(raw)
        object_key = str(item.get("object_key") or "")
        if not object_key.startswith(prefix):
            raise RuntimeError("feature-tape R2 object prefix is invalid")
        parts = feature_release._safe_parts(object_key, "feature-tape R2 object key")
        content_encoding = str(item.get("content_encoding") or "")
        if content_encoding not in {"gzip", "identity"}:
            raise RuntimeError("feature-tape R2 content encoding is invalid")
        if (item.get("kind") == "feature-tape-block") != (
            content_encoding == "gzip"
        ):
            raise RuntimeError("feature-tape R2 block encoding is invalid")
        inventory.append(
            {
                **item,
                "bucket": bucket,
                "release_id": release_id,
                "local_path": str(root.joinpath(*parts)),
                "required_headers": {
                    "Content-Type": (
                        "application/gzip"
                        if content_encoding == "gzip"
                        else "application/json"
                    ),
                    "Cache-Control": public_r2_release.DEFAULT_CACHE_CONTROL,
                },
            }
        )
    return dict(receipt), inventory


def _upload_verified_inventory(
    *,
    client: Any,
    release_root: Path,
    receipt: Mapping[str, Any],
    inventory: list[dict[str, Any]],
) -> dict[str, Any]:
    legacy_upload._assert_conditional_put_supported(client)
    statuses: list[str] = []
    for item in inventory:
        data = _verified_local_bytes(item, release_root=release_root)
        statuses.append(legacy_upload._put_create_only(client, item, data))
    return {
        "ok": True,
        "release_id": receipt["release_id"],
        "preview_uploaded": True,
        "remote_verified": True,
        "object_count": len(inventory),
        "created_count": statuses.count("created"),
        "reused_count": statuses.count("reused"),
        "verified_after_unknown_result_count": statuses.count(
            "verified_after_unknown_result"
        ),
        "receipt_object_key": inventory[-1]["object_key"],
        "site_switched": False,
        "manifest_attached": False,
    }


def _verify_remote_inventory(
    *,
    client: Any,
    receipt: Mapping[str, Any],
    inventory: list[dict[str, Any]],
) -> dict[str, Any]:
    for item in inventory:
        legacy_upload._verify_remote_object(client, item)
    return {
        "ok": True,
        "release_id": receipt["release_id"],
        "preview_uploaded": False,
        "remote_verified": True,
        "object_count": len(inventory),
        "receipt_object_key": inventory[-1]["object_key"],
        "site_switched": False,
        "manifest_attached": False,
    }


def upload_feature_tape_release_create_only(
    *,
    client: Any,
    release_root: Path,
    receipt_path: Path,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
    bucket: str,
) -> dict[str, Any]:
    receipt, inventory = _verified_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        base_payload=base_payload,
        expected_base_identity=expected_base_identity,
        expected_tape_id=expected_tape_id,
        selected_profile=selected_profile,
        profile_window_sessions=profile_window_sessions,
        bucket=bucket,
    )
    return _upload_verified_inventory(
        client=client,
        release_root=release_root,
        receipt=receipt,
        inventory=inventory,
    )


def verify_remote_feature_tape_release(
    *,
    client: Any,
    release_root: Path,
    receipt_path: Path,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
    bucket: str,
) -> dict[str, Any]:
    receipt, inventory = _verified_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        base_payload=base_payload,
        expected_base_identity=expected_base_identity,
        expected_tape_id=expected_tape_id,
        selected_profile=selected_profile,
        profile_window_sessions=profile_window_sessions,
        bucket=bucket,
    )
    return _verify_remote_inventory(client=client, receipt=receipt, inventory=inventory)


def _redacted_error(message: str, environment: Mapping[str, str]) -> str:
    redacted = str(message)
    for key in (
        FEATURE_R2_ENV_KEYS["access_key_id"],
        FEATURE_R2_ENV_KEYS["secret_access_key"],
    ):
        value = str(environment.get(key) or "")
        if len(value) >= 4:
            redacted = redacted.replace(value, "[REDACTED]")
    return redacted


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("upload", "verify-remote"))
    parser.add_argument("--release-root", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--base-payload-gzip", type=Path, required=True)
    parser.add_argument("--expected-base-identity", type=Path, required=True)
    parser.add_argument("--expected-tape-id", required=True)
    parser.add_argument("--selected-profile", type=Path, required=True)
    parser.add_argument("--profile-window-sessions", type=int, required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--credential-file", type=Path, required=True)
    parser.add_argument("--confirm-create-only-upload", action="store_true")
    parser.add_argument("--confirm-release-id")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    isolated_environment: dict[str, str] = {}
    try:
        if args.action == "upload" and not args.confirm_create_only_upload:
            raise RuntimeError("upload requires --confirm-create-only-upload")
        if args.profile_window_sessions < 1 or args.profile_window_sessions > 252:
            raise RuntimeError("--profile-window-sessions must be between 1 and 252")
        if not SHA256_PATTERN.fullmatch(str(args.expected_tape_id)):
            raise RuntimeError("--expected-tape-id must be a lowercase SHA-256")

        # Deliberately finish all local/external-pin verification before reading
        # credentials, constructing a client, or permitting any network call.
        base_payload = _read_base_payload_gzip(args.base_payload_gzip)
        expected_base_identity = _read_evidence_json(
            args.expected_base_identity,
            "feature-tape expected base identity",
        )
        selected_profile = _read_evidence_json(
            args.selected_profile,
            "feature-tape selected profile",
        )
        receipt, inventory = _verified_inventory(
            release_root=args.release_root,
            receipt_path=args.receipt,
            base_payload=base_payload,
            expected_base_identity=expected_base_identity,
            expected_tape_id=args.expected_tape_id,
            selected_profile=selected_profile,
            profile_window_sessions=args.profile_window_sessions,
            bucket=args.bucket,
        )
        release_id = str(receipt["release_id"])
        if args.action == "upload":
            if args.confirm_release_id != release_id:
                raise RuntimeError(
                    "upload requires --confirm-release-id matching the verified release"
                )

        isolated_environment = _load_feature_credential_file(args.credential_file)
        _assert_bucket_matches_environment(args.bucket, isolated_environment)
        client = create_feature_r2_s3_client(isolated_environment)
        if args.action == "upload":
            output = _upload_verified_inventory(
                client=client,
                release_root=args.release_root,
                receipt=receipt,
                inventory=inventory,
            )
        else:
            output = _verify_remote_inventory(
                client=client,
                receipt=receipt,
                inventory=inventory,
            )
        output = {**output, "action": args.action}
    except (OSError, RuntimeError, ValueError) as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": _redacted_error(str(exc), isolated_environment),
                },
                ensure_ascii=False,
            )
        )
        return 1
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
