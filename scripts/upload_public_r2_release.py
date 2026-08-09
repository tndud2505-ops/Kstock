"""Upload and verify one immutable public replay release in Cloudflare R2.

This publisher only performs create-only PutObject plus HeadObject/GetObject.
It never deletes, copies, overwrites, or changes the public Pages manifest.
The stable site pointer is intentionally a separate, later deployment gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any, Mapping

from scripts import public_r2_release


ACCOUNT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
REMOTE_READ_CHUNK_BYTES = 1024 * 1024
MAX_CONDITIONAL_PUT_ATTEMPTS = 3
R2_ENV_KEYS = {
    "account_id": "KIWOM_PUBLIC_R2_ACCOUNT_ID",
    "access_key_id": "KIWOM_PUBLIC_R2_ACCESS_KEY_ID",
    "secret_access_key": "KIWOM_PUBLIC_R2_SECRET_ACCESS_KEY",
    "jurisdiction": "KIWOM_PUBLIC_R2_JURISDICTION",
    "bucket": "KIWOM_PUBLIC_R2_BUCKET",
}
R2_CREDENTIAL_FILE_ALLOWED_KEYS = frozenset(
    {
        *R2_ENV_KEYS.values(),
        "KIWOM_PUBLIC_R2_PUBLIC_ORIGIN",
        "KIWOM_PUBLIC_R2_SHARD_SYMBOL_COUNT",
        "AWS_EC2_METADATA_DISABLED",
    }
)
MAX_CREDENTIAL_FILE_BYTES = 16 * 1024


class _RemoteMissing(RuntimeError):
    pass


class _RemoteMismatch(RuntimeError):
    pass


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _error_status(exc: BaseException) -> tuple[int | None, str]:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return None, ""
    metadata = response.get("ResponseMetadata")
    error = response.get("Error")
    status = (
        metadata.get("HTTPStatusCode")
        if isinstance(metadata, dict)
        else None
    )
    code = str(error.get("Code") or "") if isinstance(error, dict) else ""
    return (int(status) if isinstance(status, int) else None), code


def _assert_conditional_put_supported(client: Any) -> None:
    try:
        members = (
            client.meta.service_model.operation_model("PutObject")
            .input_shape.members
        )
    except (AttributeError, KeyError, TypeError) as exc:
        raise RuntimeError(
            "R2 S3 client cannot prove PutObject IfNoneMatch support"
        ) from exc
    if "IfNoneMatch" not in members:
        raise RuntimeError(
            "R2 S3 client model lacks PutObject IfNoneMatch; upgrade boto3/botocore"
        )


def _strict_endpoint(account_id: str, jurisdiction: str) -> str:
    if not ACCOUNT_ID_PATTERN.fullmatch(account_id):
        raise RuntimeError("R2 account ID must be 32 lowercase hexadecimal characters")
    suffixes = {
        "default": "r2.cloudflarestorage.com",
        "eu": "eu.r2.cloudflarestorage.com",
        "fedramp": "fedramp.r2.cloudflarestorage.com",
    }
    suffix = suffixes.get(jurisdiction)
    if suffix is None:
        raise RuntimeError("R2 jurisdiction must be default, eu, or fedramp")
    return f"https://{account_id}.{suffix}"


def _load_credential_file(path: Path) -> dict[str, str]:
    candidate = path.resolve()
    if public_r2_release._is_link_or_junction(path) or not candidate.is_file():
        raise RuntimeError("R2 credential file is missing, symbolic, or a junction")
    file_size = candidate.stat().st_size
    if file_size <= 0 or file_size > MAX_CREDENTIAL_FILE_BYTES:
        raise RuntimeError("R2 credential file size is invalid")
    if os.name != "nt" and stat.S_IMODE(candidate.stat().st_mode) & 0o077:
        raise RuntimeError("R2 credential file must have owner-only permissions (mode 600)")
    try:
        content = candidate.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise RuntimeError("R2 credential file is not readable UTF-8") from exc
    environment: dict[str, str] = {}
    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise RuntimeError(f"R2 credential file line {line_number} is invalid")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key not in R2_CREDENTIAL_FILE_ALLOWED_KEYS:
            raise RuntimeError(f"R2 credential file key is not allowed: {key}")
        if key in environment:
            raise RuntimeError(f"R2 credential file key is duplicated: {key}")
        environment[key] = value
    required = {
        R2_ENV_KEYS["account_id"],
        R2_ENV_KEYS["access_key_id"],
        R2_ENV_KEYS["secret_access_key"],
        R2_ENV_KEYS["bucket"],
    }
    missing = sorted(key for key in required if not environment.get(key))
    if missing:
        raise RuntimeError(
            "R2 credential file is missing required keys: " + ", ".join(missing)
        )
    environment["AWS_EC2_METADATA_DISABLED"] = "true"
    return environment


def create_r2_s3_client_from_env(
    environment: Mapping[str, str] | None = None,
) -> Any:
    env = os.environ if environment is None else environment
    account_id = str(env.get(R2_ENV_KEYS["account_id"]) or "").strip()
    access_key_id = str(env.get(R2_ENV_KEYS["access_key_id"]) or "").strip()
    secret_access_key = str(
        env.get(R2_ENV_KEYS["secret_access_key"]) or ""
    ).strip()
    jurisdiction = str(
        env.get(R2_ENV_KEYS["jurisdiction"]) or "default"
    ).strip().lower()
    endpoint = _strict_endpoint(account_id, jurisdiction)
    if not access_key_id or not secret_access_key:
        raise RuntimeError(
            "bucket-scoped R2 Access Key ID and Secret Access Key are required"
        )
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise RuntimeError(
            "boto3>=1.36.0,<2 is required for conditional R2 upload"
        ) from exc
    os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
    try:
        client_config = Config(
            signature_version="s3v4",
            retries={"max_attempts": 3, "mode": "standard"},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        )
    except TypeError as exc:
        raise RuntimeError(
            "boto3/botocore lacks required R2 checksum controls; upgrade "
            "boto3>=1.36.0,<2"
        ) from exc
    client = boto3.client(
        service_name="s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        region_name="auto",
        config=client_config,
    )
    _assert_conditional_put_supported(client)
    return client


def _normalized_metadata(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key).lower(): str(item) for key, item in value.items()}


def _read_remote_body(body: Any, *, expected_bytes: int, object_key: str) -> bytes:
    chunks: list[bytes] = []
    observed = 0
    try:
        while True:
            remaining = expected_bytes + 1 - observed
            if remaining <= 0:
                raise _RemoteMismatch(
                    f"R2 remote byte count exceeds receipt: {object_key}"
                )
            chunk = body.read(min(REMOTE_READ_CHUNK_BYTES, remaining))
            if not chunk:
                break
            if not isinstance(chunk, (bytes, bytearray)):
                raise _RemoteMismatch(f"R2 remote body is not bytes: {object_key}")
            normalized = bytes(chunk)
            chunks.append(normalized)
            observed += len(normalized)
    finally:
        close = getattr(body, "close", None)
        if callable(close):
            close()
    if observed != expected_bytes:
        raise _RemoteMismatch(
            f"R2 remote byte count mismatch: {object_key}"
        )
    return b"".join(chunks)


def _verify_remote_object(client: Any, item: dict[str, Any]) -> None:
    bucket = str(item["bucket"])
    object_key = str(item["object_key"])
    expected_bytes = int(item["bytes"])
    expected_sha256 = str(item["sha256"])
    headers = item["required_headers"]
    try:
        head = client.head_object(Bucket=bucket, Key=object_key)
    except Exception as exc:
        status, code = _error_status(exc)
        if status == 404 or code in {"NoSuchKey", "NotFound"}:
            raise _RemoteMissing(f"R2 remote object is missing: {object_key}") from exc
        raise RuntimeError(f"R2 remote HEAD failed: {object_key}") from exc
    if int(head.get("ContentLength") or -1) != expected_bytes:
        raise _RemoteMismatch(f"R2 remote byte count mismatch: {object_key}")
    if str(head.get("ContentType") or "") != str(headers["Content-Type"]):
        raise _RemoteMismatch(f"R2 remote Content-Type mismatch: {object_key}")
    if str(head.get("CacheControl") or "") != str(headers["Cache-Control"]):
        raise _RemoteMismatch(f"R2 remote Cache-Control mismatch: {object_key}")
    if str(head.get("ContentEncoding") or ""):
        raise _RemoteMismatch(f"R2 remote Content-Encoding mismatch: {object_key}")
    metadata = _normalized_metadata(head.get("Metadata"))
    expected_metadata = {
        "sha256": expected_sha256,
        "release-id": str(item["release_id"]),
        "kind": str(item["kind"]),
    }
    if metadata != expected_metadata:
        raise _RemoteMismatch(f"R2 remote metadata mismatch: {object_key}")
    try:
        response = client.get_object(Bucket=bucket, Key=object_key)
        body = response["Body"]
    except Exception as exc:
        status, code = _error_status(exc)
        if status == 404 or code in {"NoSuchKey", "NotFound"}:
            raise _RemoteMissing(f"R2 remote object is missing: {object_key}") from exc
        raise RuntimeError(f"R2 remote GET failed: {object_key}") from exc
    remote_bytes = _read_remote_body(
        body,
        expected_bytes=expected_bytes,
        object_key=object_key,
    )
    if _sha256_bytes(remote_bytes) != expected_sha256:
        raise _RemoteMismatch(f"R2 remote SHA-256 mismatch: {object_key}")


def _verified_local_bytes(
    item: dict[str, Any],
    *,
    release_root: Path,
) -> bytes:
    object_key = str(item["object_key"])
    release_id = str(item["release_id"])
    object_parts = public_r2_release._safe_relative_parts(
        object_key,
        "R2 local upload object key",
    )
    if len(object_parts) < 3 or object_parts[:2] != ("releases", release_id):
        raise RuntimeError(
            f"R2 local upload source is outside its immutable release: {object_key}"
        )
    root = release_root.resolve()
    path = Path(str(item["local_path"]))
    expected_path = root.joinpath(*object_parts)
    if path != expected_path:
        raise RuntimeError(f"R2 local upload source path changed: {object_key}")
    public_r2_release._assert_within(root, path, "R2 local upload source")
    cursor = root
    if public_r2_release._is_link_or_junction(cursor):
        raise RuntimeError(f"R2 local upload root is symbolic or junction: {root}")
    for part in object_parts:
        cursor = cursor / part
        if public_r2_release._is_link_or_junction(cursor):
            raise RuntimeError(
                f"R2 local upload source is symbolic or junction: {object_key}"
            )
    if not path.is_file():
        raise RuntimeError(f"R2 local upload source is missing or symbolic: {object_key}")
    expected_bytes = int(item["bytes"])
    try:
        with path.open("rb") as source:
            data = source.read(expected_bytes + 1)
    except OSError as exc:
        raise RuntimeError(f"R2 local upload source read failed: {object_key}") from exc
    if len(data) != expected_bytes:
        raise RuntimeError(f"R2 local byte count changed before upload: {object_key}")
    if _sha256_bytes(data) != str(item["sha256"]):
        raise RuntimeError(f"R2 local SHA-256 changed before upload: {object_key}")
    return data


def _put_create_only(client: Any, item: dict[str, Any], data: bytes) -> str:
    headers = item["required_headers"]
    kwargs = {
        "Bucket": str(item["bucket"]),
        "Key": str(item["object_key"]),
        "Body": data,
        "ContentLength": len(data),
        "ContentType": str(headers["Content-Type"]),
        "CacheControl": str(headers["Cache-Control"]),
        "Metadata": {
            "sha256": str(item["sha256"]),
            "release-id": str(item["release_id"]),
            "kind": str(item["kind"]),
        },
        "IfNoneMatch": "*",
    }
    for attempt in range(1, MAX_CONDITIONAL_PUT_ATTEMPTS + 1):
        try:
            client.put_object(**kwargs)
        except Exception as exc:
            status, code = _error_status(exc)
            if status == 412 or code == "PreconditionFailed":
                _verify_remote_object(client, item)
                return "reused"
            if status == 409 or code == "ConditionalRequestConflict":
                if attempt < MAX_CONDITIONAL_PUT_ATTEMPTS:
                    continue
                raise RuntimeError(
                    f"R2 conditional upload conflict persisted: {item['object_key']}"
                ) from exc
            if status is None:
                try:
                    _verify_remote_object(client, item)
                    return "verified_after_unknown_result"
                except _RemoteMissing:
                    if attempt < MAX_CONDITIONAL_PUT_ATTEMPTS:
                        continue
            raise RuntimeError(
                f"R2 conditional upload failed: {item['object_key']}"
            ) from exc
        _verify_remote_object(client, item)
        return "created"
    raise RuntimeError(f"R2 conditional upload attempts exhausted: {item['object_key']}")


def _verified_inventory(
    *,
    release_root: Path,
    receipt_path: Path,
    bucket: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    receipt = public_r2_release.verify_local_release(
        release_root=release_root,
        receipt_path=receipt_path,
    )
    inventory = public_r2_release.build_upload_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        bucket=bucket,
    )
    if not inventory or inventory[-1].get("kind") != "release-receipt":
        raise RuntimeError("R2 upload inventory must end with the release receipt")
    release_id = str(receipt["release_id"])
    normalized = [{**item, "release_id": release_id} for item in inventory]
    return receipt, normalized


def verify_remote_release(
    *,
    client: Any,
    release_root: Path,
    receipt_path: Path,
    bucket: str,
) -> dict[str, Any]:
    receipt, inventory = _verified_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        bucket=bucket,
    )
    for item in inventory:
        _verify_remote_object(client, item)
    return {
        "ok": True,
        "release_id": receipt["release_id"],
        "remote_verified": True,
        "object_count": len(inventory),
        "receipt_object_key": inventory[-1]["object_key"],
        "site_switched": False,
    }


def upload_release_create_only(
    *,
    client: Any,
    release_root: Path,
    receipt_path: Path,
    bucket: str,
) -> dict[str, Any]:
    receipt, inventory = _verified_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        bucket=bucket,
    )
    _assert_conditional_put_supported(client)
    statuses: list[str] = []
    for item in inventory:
        data = _verified_local_bytes(item, release_root=release_root)
        statuses.append(_put_create_only(client, item, data))
    return {
        "ok": True,
        "release_id": receipt["release_id"],
        "remote_verified": True,
        "object_count": len(inventory),
        "created_count": statuses.count("created"),
        "reused_count": statuses.count("reused"),
        "verified_after_unknown_result_count": statuses.count(
            "verified_after_unknown_result"
        ),
        "receipt_object_key": inventory[-1]["object_key"],
        "site_switched": False,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("upload", "verify-remote"))
    parser.add_argument("--release-root", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--credential-file", type=Path, required=True)
    parser.add_argument("--confirm-create-only-upload", action="store_true")
    return parser


def _assert_bucket_matches_environment(
    bucket: str,
    environment: Mapping[str, str] | None = None,
) -> None:
    env = os.environ if environment is None else environment
    configured = str(env.get(R2_ENV_KEYS["bucket"]) or "").strip()
    if not configured:
        raise RuntimeError("KIWOM_PUBLIC_R2_BUCKET is required")
    if configured != bucket:
        raise RuntimeError("R2 --bucket does not match KIWOM_PUBLIC_R2_BUCKET")


def _redacted_error(message: str, environment: Mapping[str, str]) -> str:
    redacted = str(message)
    for key in (R2_ENV_KEYS["access_key_id"], R2_ENV_KEYS["secret_access_key"]):
        value = str(environment.get(key) or "")
        if len(value) >= 4:
            redacted = redacted.replace(value, "[REDACTED]")
    return redacted


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    isolated_environment: dict[str, str] = {}
    try:
        if args.action == "upload" and not args.confirm_create_only_upload:
            raise RuntimeError(
                "upload requires --confirm-create-only-upload after local verification"
            )
        isolated_environment = _load_credential_file(args.credential_file)
        _assert_bucket_matches_environment(args.bucket, isolated_environment)
        client = create_r2_s3_client_from_env(isolated_environment)
        operation = (
            upload_release_create_only
            if args.action == "upload"
            else verify_remote_release
        )
        output = operation(
            client=client,
            release_root=args.release_root.resolve(),
            receipt_path=args.receipt.resolve(),
            bucket=args.bucket,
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
