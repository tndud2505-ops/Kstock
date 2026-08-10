from __future__ import annotations

import gzip
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import public_r2_feature_tape_release as feature_release
from scripts import upload_public_r2_feature_tape_release as uploader
from scripts import upload_public_r2_release as legacy_uploader
from tests.test_public_r2_feature_tape_release import _prepare


class _FakeS3Error(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.response = {
            "ResponseMetadata": {"HTTPStatusCode": status},
            "Error": {"Code": code},
        }


class _FakeS3Client:
    def __init__(self, *, supports_if_none_match: bool = True) -> None:
        members = {"IfNoneMatch": object()} if supports_if_none_match else {}
        operation = SimpleNamespace(input_shape=SimpleNamespace(members=members))
        self.meta = SimpleNamespace(
            service_model=SimpleNamespace(operation_model=lambda _name: operation)
        )
        self.objects: dict[tuple[str, str], dict[str, object]] = {}
        self.put_calls: list[dict[str, object]] = []
        self.head_calls: list[dict[str, object]] = []
        self.get_calls: list[dict[str, object]] = []

    def put_object(self, **kwargs: object) -> dict[str, object]:
        self.put_calls.append(dict(kwargs))
        assert kwargs.get("IfNoneMatch") == "*"
        assert "ContentEncoding" not in kwargs
        key = (str(kwargs["Bucket"]), str(kwargs["Key"]))
        if key in self.objects:
            raise _FakeS3Error(412, "PreconditionFailed")
        body = kwargs["Body"]
        data = body.read() if hasattr(body, "read") else bytes(body)  # type: ignore[arg-type]
        self.objects[key] = {
            "data": data,
            "ContentType": kwargs["ContentType"],
            "CacheControl": kwargs["CacheControl"],
            "Metadata": dict(kwargs["Metadata"]),
        }
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def head_object(self, **kwargs: object) -> dict[str, object]:
        self.head_calls.append(dict(kwargs))
        key = (str(kwargs["Bucket"]), str(kwargs["Key"]))
        if key not in self.objects:
            raise _FakeS3Error(404, "NoSuchKey")
        stored = self.objects[key]
        data = bytes(stored["data"])
        return {
            "ContentLength": len(data),
            "ContentType": stored["ContentType"],
            "CacheControl": stored["CacheControl"],
            "Metadata": stored["Metadata"],
        }

    def get_object(self, **kwargs: object) -> dict[str, object]:
        self.get_calls.append(dict(kwargs))
        key = (str(kwargs["Bucket"]), str(kwargs["Key"]))
        if key not in self.objects:
            raise _FakeS3Error(404, "NoSuchKey")
        return {"Body": io.BytesIO(bytes(self.objects[key]["data"]))}


class _FailSecondPutOnceClient(_FakeS3Client):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False

    def put_object(self, **kwargs: object) -> dict[str, object]:
        if len(self.put_calls) == 1 and not self.failed:
            self.failed = True
            self.put_calls.append(dict(kwargs))
            raise _FakeS3Error(403, "AccessDenied")
        return super().put_object(**kwargs)


def _materialized(tmp_path: Path) -> tuple[Path, Path, dict[str, object]]:
    prepared, base, identity, evidence = _prepare(tmp_path)
    release_root = tmp_path / "release-root"
    receipt_path = feature_release.materialize_feature_tape_release(
        prepared,
        release_root,
    )
    return release_root, receipt_path, {
        "base_payload": base,
        "expected_base_identity": identity,
        "expected_tape_id": evidence["receipt"]["tape_id"],
        "selected_profile": evidence["profile"],
        "profile_window_sessions": 21,
        "bucket": "preview-bucket",
    }


def _upload(
    client: _FakeS3Client,
    release_root: Path,
    receipt_path: Path,
    evidence: dict[str, object],
) -> dict[str, object]:
    return uploader.upload_feature_tape_release_create_only(
        client=client,
        release_root=release_root,
        receipt_path=receipt_path,
        **evidence,  # type: ignore[arg-type]
    )


def _write_cli_evidence(
    tmp_path: Path,
    evidence: dict[str, object],
) -> tuple[Path, Path, Path]:
    base_gzip = tmp_path / "base.json.gz"
    base_gzip.write_bytes(
        gzip.compress(
            json.dumps(evidence["base_payload"], allow_nan=False).encode("utf-8"),
            mtime=0,
        )
    )
    identity_path = tmp_path / "identity.json"
    identity_path.write_text(
        json.dumps(evidence["expected_base_identity"], allow_nan=False),
        encoding="utf-8",
    )
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(
        json.dumps(evidence["selected_profile"], allow_nan=False),
        encoding="utf-8",
    )
    return base_gzip, identity_path, profile_path


def test_create_only_upload_is_receipt_last_and_idempotent(tmp_path: Path) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    client = _FakeS3Client()

    first = _upload(client, release_root, receipt_path, evidence)
    first_keys = [str(call["Key"]) for call in client.put_calls]

    assert first["created_count"] == first["object_count"]
    assert first["reused_count"] == 0
    assert first_keys[-1] == first["receipt_object_key"]
    assert all(
        key.startswith(f"previews/feature-tape/{first['release_id']}/")
        for key in first_keys
    )
    assert all(call["IfNoneMatch"] == "*" for call in client.put_calls)
    assert all("ContentEncoding" not in call for call in client.put_calls)
    assert first["site_switched"] is False
    assert first["manifest_attached"] is False

    second = _upload(client, release_root, receipt_path, evidence)

    assert second["created_count"] == 0
    assert second["reused_count"] == second["object_count"]
    assert [str(call["Key"]) for call in client.put_calls[-second["object_count"] :]][
        -1
    ] == second["receipt_object_key"]


def test_existing_mismatched_payload_fails_before_receipt(tmp_path: Path) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    receipt, inventory = uploader._verified_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        **evidence,  # type: ignore[arg-type]
    )
    client = _FakeS3Client()
    first = inventory[0]
    client.objects[(first["bucket"], first["object_key"])] = {
        "data": b"mismatch",
        "ContentType": first["required_headers"]["Content-Type"],
        "CacheControl": first["required_headers"]["Cache-Control"],
        "Metadata": {
            "sha256": first["sha256"],
            "release-id": receipt["release_id"],
            "kind": first["kind"],
        },
    }

    with pytest.raises(legacy_uploader._RemoteMismatch):
        _upload(client, release_root, receipt_path, evidence)

    receipt_key = (str(evidence["bucket"]), inventory[-1]["object_key"])
    assert receipt_key not in client.objects


def test_mid_upload_failure_leaves_no_receipt_and_retry_converges(
    tmp_path: Path,
) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    client = _FailSecondPutOnceClient()

    with pytest.raises(RuntimeError, match="conditional upload failed"):
        _upload(client, release_root, receipt_path, evidence)

    receipt, inventory = uploader._verified_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        **evidence,  # type: ignore[arg-type]
    )
    assert (str(evidence["bucket"]), inventory[-1]["object_key"]) not in client.objects

    result = _upload(client, release_root, receipt_path, evidence)
    assert result["remote_verified"] is True
    assert (str(evidence["bucket"]), inventory[-1]["object_key"]) in client.objects
    assert result["reused_count"] >= 1
    assert result["release_id"] == receipt["release_id"]


def test_client_without_if_none_match_fails_before_any_put(tmp_path: Path) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    client = _FakeS3Client(supports_if_none_match=False)

    with pytest.raises(RuntimeError, match="lacks PutObject IfNoneMatch"):
        _upload(client, release_root, receipt_path, evidence)

    assert client.put_calls == []


def test_verify_remote_uses_only_head_and_get(tmp_path: Path) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    client = _FakeS3Client()
    uploaded = _upload(client, release_root, receipt_path, evidence)
    client.put_calls.clear()

    result = uploader.verify_remote_feature_tape_release(
        client=client,
        release_root=release_root,
        receipt_path=receipt_path,
        **evidence,  # type: ignore[arg-type]
    )

    assert result["remote_verified"] is True
    assert result["preview_uploaded"] is False
    assert len(client.head_calls) >= uploaded["object_count"]
    assert len(client.get_calls) >= uploaded["object_count"]
    assert client.put_calls == []


def test_invalid_external_pin_is_rejected_before_credentials_or_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    base_gzip, identity_path, profile_path = _write_cli_evidence(tmp_path, evidence)
    calls: list[str] = []
    monkeypatch.setattr(
        uploader,
        "_load_feature_credential_file",
        lambda _path: calls.append("credentials"),
    )
    monkeypatch.setattr(
        uploader,
        "create_feature_r2_s3_client",
        lambda _env: calls.append("client"),
    )

    status = uploader.main(
        [
            "verify-remote",
            "--release-root",
            str(release_root),
            "--receipt",
            str(receipt_path),
            "--base-payload-gzip",
            str(base_gzip),
            "--expected-base-identity",
            str(identity_path),
            "--expected-tape-id",
            "0" * 64,
            "--selected-profile",
            str(profile_path),
            "--profile-window-sessions",
            "21",
            "--bucket",
            str(evidence["bucket"]),
            "--credential-file",
            str(tmp_path / "missing.env"),
        ]
    )

    assert status == 1
    assert calls == []
    output = capsys.readouterr().out
    assert "external" in output or "tape" in output


def test_upload_requires_verified_release_id_confirmation_before_credentials(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    base_gzip, identity_path, profile_path = _write_cli_evidence(tmp_path, evidence)
    calls: list[str] = []
    monkeypatch.setattr(
        uploader,
        "_load_feature_credential_file",
        lambda _path: calls.append("credentials"),
    )

    status = uploader.main(
        [
            "upload",
            "--release-root",
            str(release_root),
            "--receipt",
            str(receipt_path),
            "--base-payload-gzip",
            str(base_gzip),
            "--expected-base-identity",
            str(identity_path),
            "--expected-tape-id",
            str(evidence["expected_tape_id"]),
            "--selected-profile",
            str(profile_path),
            "--profile-window-sessions",
            "21",
            "--bucket",
            str(evidence["bucket"]),
            "--credential-file",
            str(tmp_path / "missing.env"),
            "--confirm-create-only-upload",
            "--confirm-release-id",
            "0" * 64,
        ]
    )

    assert status == 1
    assert calls == []
    assert "matching the verified release" in capsys.readouterr().out


def test_feature_credentials_are_exact_and_do_not_use_ambient_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("KIWOM_PUBLIC_R2_ACCOUNT_ID", "f" * 32)
    credential = tmp_path / "feature.env"
    credential.write_text(
        "\n".join(
            [
                f"{uploader.FEATURE_R2_ENV_KEYS['account_id']}={'a' * 32}",
                f"{uploader.FEATURE_R2_ENV_KEYS['access_key_id']}=feature-access",
                f"{uploader.FEATURE_R2_ENV_KEYS['secret_access_key']}=feature-secret",
                f"{uploader.FEATURE_R2_ENV_KEYS['bucket']}=feature-bucket",
            ]
        ),
        encoding="utf-8",
    )
    if os.name != "nt":
        credential.chmod(0o600)

    loaded = uploader._load_feature_credential_file(credential)
    mapped = uploader._legacy_client_environment(loaded)

    assert mapped[legacy_uploader.R2_ENV_KEYS["account_id"]] == "a" * 32
    assert mapped[legacy_uploader.R2_ENV_KEYS["bucket"]] == "feature-bucket"
    assert mapped["AWS_EC2_METADATA_DISABLED"] == "true"
    assert set(loaded) == {
        uploader.FEATURE_R2_ENV_KEYS["account_id"],
        uploader.FEATURE_R2_ENV_KEYS["access_key_id"],
        uploader.FEATURE_R2_ENV_KEYS["secret_access_key"],
        uploader.FEATURE_R2_ENV_KEYS["bucket"],
    }

    with credential.open("a", encoding="utf-8") as stream:
        stream.write("\nKIWOM_PUBLIC_R2_PUBLIC_ORIGIN=https://example.invalid\n")
    with pytest.raises(RuntimeError, match="key is not allowed"):
        uploader._load_feature_credential_file(credential)


def test_redaction_covers_feature_access_and_secret() -> None:
    environment = {
        uploader.FEATURE_R2_ENV_KEYS["access_key_id"]: "feature-access",
        uploader.FEATURE_R2_ENV_KEYS["secret_access_key"]: "feature-secret",
    }
    result = uploader._redacted_error(
        "feature-access failed with feature-secret",
        environment,
    )
    assert result == "[REDACTED] failed with [REDACTED]"


def test_reparse_recheck_blocks_local_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release_root, receipt_path, evidence = _materialized(tmp_path)
    _receipt, inventory = uploader._verified_inventory(
        release_root=release_root,
        receipt_path=receipt_path,
        **evidence,  # type: ignore[arg-type]
    )
    target = Path(inventory[0]["local_path"])
    original = feature_release._is_link_or_reparse
    monkeypatch.setattr(
        feature_release,
        "_is_link_or_reparse",
        lambda path: Path(path) == target or original(Path(path)),
    )

    with pytest.raises((RuntimeError, ValueError), match="symbolic|reparse"):
        uploader._verified_local_bytes(inventory[0], release_root=release_root)


def test_module_exposes_no_destructive_or_site_pointer_operations() -> None:
    source = Path(uploader.__file__).read_text(encoding="utf-8")
    for forbidden in (
        ".delete_object(",
        ".copy_object(",
        ".list_objects(",
        ".list_objects_v2(",
        "site pointer",
        "manifest pointer",
    ):
        if forbidden.startswith("."):
            assert forbidden not in source
