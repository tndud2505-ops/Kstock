from __future__ import annotations

import contextlib
import gzip
import hashlib
import io
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts import public_r2_release
from scripts import upload_public_r2_release as public_r2_upload


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _membership_fingerprint(codes: list[str]) -> str:
    return _sha256_bytes("\n".join(sorted(codes)).encode("ascii"))


class _FakeS3Error(Exception):
    def __init__(self, *, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.response = {
            "ResponseMetadata": {"HTTPStatusCode": status},
            "Error": {"Code": code},
        }


class _FakeS3Client:
    def __init__(self, *, supports_if_none_match: bool = True) -> None:
        members = {"IfNoneMatch": object()} if supports_if_none_match else {}
        input_shape = SimpleNamespace(members=members)
        operation = SimpleNamespace(input_shape=input_shape)
        service_model = SimpleNamespace(operation_model=lambda _name: operation)
        self.meta = SimpleNamespace(service_model=service_model)
        self.objects: dict[tuple[str, str], dict[str, object]] = {}
        self.put_calls: list[dict[str, object]] = []

    def put_object(self, **kwargs: object) -> dict[str, object]:
        self.put_calls.append(dict(kwargs))
        if kwargs.get("IfNoneMatch") != "*":
            raise AssertionError("create-only upload condition is missing")
        key = (str(kwargs["Bucket"]), str(kwargs["Key"]))
        if key in self.objects:
            raise _FakeS3Error(status=412, code="PreconditionFailed")
        body = kwargs["Body"]
        data = body.read() if hasattr(body, "read") else bytes(body)  # type: ignore[arg-type]
        self.objects[key] = {
            "data": data,
            "ContentType": kwargs.get("ContentType"),
            "CacheControl": kwargs.get("CacheControl"),
            "Metadata": dict(kwargs.get("Metadata") or {}),
        }
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def head_object(self, **kwargs: object) -> dict[str, object]:
        stored = self.objects[(str(kwargs["Bucket"]), str(kwargs["Key"]))]
        data = bytes(stored["data"])
        return {
            "ContentLength": len(data),
            "ContentType": stored["ContentType"],
            "CacheControl": stored["CacheControl"],
            "ContentEncoding": stored.get("ContentEncoding"),
            "Metadata": stored["Metadata"],
        }

    def get_object(self, **kwargs: object) -> dict[str, object]:
        stored = self.objects[(str(kwargs["Bucket"]), str(kwargs["Key"]))]
        return {"Body": io.BytesIO(bytes(stored["data"]))}


class _ConflictOnceS3Client(_FakeS3Client):
    def __init__(self) -> None:
        super().__init__()
        self.conflicted = False

    def put_object(self, **kwargs: object) -> dict[str, object]:
        if not self.conflicted:
            self.conflicted = True
            self.put_calls.append(dict(kwargs))
            raise _FakeS3Error(status=409, code="ConditionalRequestConflict")
        return super().put_object(**kwargs)


class _UnknownAfterWriteS3Client(_FakeS3Client):
    def __init__(self) -> None:
        super().__init__()
        self.raised_unknown = False

    def put_object(self, **kwargs: object) -> dict[str, object]:
        result = super().put_object(**kwargs)
        if not self.raised_unknown:
            self.raised_unknown = True
            raise TimeoutError("simulated response timeout")
        return result


class _AlwaysConflictS3Client(_FakeS3Client):
    def put_object(self, **kwargs: object) -> dict[str, object]:
        self.put_calls.append(dict(kwargs))
        raise _FakeS3Error(status=409, code="ConditionalRequestConflict")


class _FailSecondPutOnceS3Client(_FakeS3Client):
    def __init__(self) -> None:
        super().__init__()
        self.failed = False

    def put_object(self, **kwargs: object) -> dict[str, object]:
        if len(self.put_calls) == 1 and not self.failed:
            self.failed = True
            self.put_calls.append(dict(kwargs))
            raise _FakeS3Error(status=403, code="AccessDenied")
        return super().put_object(**kwargs)


def _write_replay_fixture(
    root: Path,
    *,
    codes: list[str] | None = None,
    encoding: str = "identity",
    anomaly_codes: list[str] | None = None,
    schema_version: int = 5,
) -> tuple[Path, dict[str, object], dict[str, object]]:
    selected_codes = codes or ["000001", "000002", "000003", "000004", "000005"]
    base_id = "a" * 64
    payload: dict[str, object] = {
        "schema_version": schema_version,
        "max_window": "1y",
        "base_id": base_id,
        "symbol_meta": [
            {"code": code, "name": f"stock-{code}"}
            for code in selected_codes
        ],
        "replays": [
            {
                "code": code,
                "rows": [
                    {
                        "date": "20260102",
                        "open": 1000 + index,
                        "high": 1010 + index,
                        "low": 990 + index,
                        "close": 1005 + index,
                        "rs_gap": 1.0,
                        "similarity": 0.5,
                    }
                ],
            }
            for index, code in enumerate(reversed(selected_codes))
        ],
        "anomaly_history": [
            {"code": code, "rows": [{"date": "20260102", "penalty": 0.0}]}
            for code in reversed(
                selected_codes if anomaly_codes is None else anomaly_codes
            )
        ],
        "meta": {
            "membership_fingerprint": _membership_fingerprint(selected_codes),
            "universe_count": len(selected_codes),
            "snapshot_scanned_at": "2026-01-02T15:30:00+09:00",
        },
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    suffix = ".json.gz" if encoding == "gzip" else ".json"
    public_path = f"data/simulation/shortterm-replay-{base_id[:16]}{suffix}"
    source_path = root / public_path.removeprefix("data/")
    source_path.parent.mkdir(parents=True, exist_ok=True)
    stored = gzip.compress(raw, compresslevel=6, mtime=0) if encoding == "gzip" else raw
    source_path.write_bytes(stored)
    descriptor: dict[str, object] = {
        "path": public_path,
        "bytes": len(stored),
        "sha256": _sha256_bytes(stored),
        "encoding": encoding,
        "schema_version": schema_version,
        "base_id": base_id,
        "membership_fingerprint": payload["meta"]["membership_fingerprint"],  # type: ignore[index]
        "universe_count": len(selected_codes),
        "replay_count": len(selected_codes),
    }
    if encoding == "gzip":
        descriptor["uncompressed_bytes"] = len(raw)
    return source_path, descriptor, payload


class PublicR2ReleaseTest(unittest.TestCase):
    def test_prepare_preserves_supported_replay_schema_and_rejects_next_unknown_schema(self) -> None:
        for schema_version in (5, 6):
            with self.subTest(schema_version=schema_version), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                _, descriptor, _ = _write_replay_fixture(
                    root,
                    schema_version=schema_version,
                )

                prepared = public_r2_release.prepare_release(
                    data_root=root,
                    descriptor=descriptor,
                    shard_symbol_count=2,
                )
                release_root = root / "r2"
                receipt_path = public_r2_release.materialize_release(prepared, release_root)
                verified = public_r2_release.verify_local_release(
                    release_root=release_root,
                    receipt_path=receipt_path,
                )

                self.assertEqual(prepared.receipt["base"]["schema_version"], schema_version)
                self.assertEqual(verified["base"]["schema_version"], schema_version)
                for item in prepared.objects:
                    shard = json.loads(gzip.decompress(item.content))
                    self.assertEqual(shard["source_schema_version"], schema_version)

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(root, schema_version=7)

            with self.assertRaisesRegex(RuntimeError, "schema/window is unsupported"):
                public_r2_release.prepare_release(
                    data_root=root,
                    descriptor=descriptor,
                    shard_symbol_count=2,
                )

    def test_activate_manifest_embeds_only_a_matching_verified_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root, encoding="gzip")
            descriptor["snapshot_scanned_at"] = "2026-01-02T15:30:00+09:00"
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            manifest_path = data_root / "manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "common_universe_count": descriptor["universe_count"],
                        "simulation_replay": descriptor,
                    },
                    separators=(",", ":"),
                )
                + "\n",
                encoding="utf-8",
            )

            activated = public_r2_release.activate_manifest_r2(
                manifest_path=manifest_path,
                release_root=release_root,
                receipt_path=receipt_path,
            )
            self.assertTrue(activated["changed"])
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["simulation_replay"]["r2"], prepared.receipt)

            second = public_r2_release.activate_manifest_r2(
                manifest_path=manifest_path,
                release_root=release_root,
                receipt_path=receipt_path,
            )
            self.assertFalse(second["changed"])

            manifest["simulation_replay"].pop("r2")
            manifest["simulation_replay"]["sha256"] = "f" * 64
            manifest_path.write_text(
                json.dumps(manifest, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            before = manifest_path.read_bytes()
            with self.assertRaisesRegex(RuntimeError, "receipt identity mismatch"):
                public_r2_release.activate_manifest_r2(
                    manifest_path=manifest_path,
                    release_root=release_root,
                    receipt_path=receipt_path,
                )
            self.assertEqual(manifest_path.read_bytes(), before)

    def test_prepare_is_deterministic_and_uses_code_boundary_shards(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(root)

            first = public_r2_release.prepare_release(
                data_root=root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            second = public_r2_release.prepare_release(
                data_root=root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )

            self.assertEqual(first.receipt, second.receipt)
            self.assertEqual(first.objects, second.objects)
            self.assertEqual(first.receipt["shard_count"], 3)
            self.assertEqual(
                first.receipt["base"]["meta"],
                {
                    "membership_fingerprint": _membership_fingerprint(
                        ["000001", "000002", "000003", "000004", "000005"]
                    ),
                    "universe_count": 5,
                    "snapshot_scanned_at": "2026-01-02T15:30:00+09:00",
                },
            )
            canonical_meta = json.dumps(
                first.receipt["base"]["meta"],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            self.assertEqual(
                first.receipt["base"]["meta_canonical_json"],
                canonical_meta,
            )
            self.assertEqual(
                first.receipt["base"]["meta_sha256"],
                _sha256_bytes(canonical_meta.encode("utf-8")),
            )
            self.assertEqual(
                [row["symbol_count"] for row in first.receipt["shards"]],
                [2, 2, 1],
            )
            release_id = first.receipt["release_id"]
            self.assertRegex(release_id, r"^[0-9a-f]{64}$")
            for prepared_object, row in zip(first.objects, first.receipt["shards"], strict=True):
                self.assertTrue(
                    row["object_key"].startswith(
                        f"releases/{release_id}/simulation/"
                    )
                )
                self.assertEqual(row["bytes"], len(prepared_object.content))
                self.assertEqual(row["sha256"], _sha256_bytes(prepared_object.content))
                raw = gzip.decompress(prepared_object.content)
                self.assertEqual(row["uncompressed_bytes"], len(raw))
                self.assertEqual(row["uncompressed_sha256"], _sha256_bytes(raw))
                shard = json.loads(raw)
                self.assertEqual(shard["codes"], [item["code"] for item in shard["symbol_meta"]])
                self.assertEqual(shard["codes"], [item["code"] for item in shard["replays"]])
                self.assertEqual(shard["codes"], [item["code"] for item in shard["anomaly_history"]])

    def test_gzip_source_is_accepted_and_produces_the_same_shard_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            identity_root = root / "identity"
            gzip_root = root / "gzip"
            _, identity_descriptor, _ = _write_replay_fixture(identity_root)
            _, gzip_descriptor, _ = _write_replay_fixture(gzip_root, encoding="gzip")

            identity = public_r2_release.prepare_release(
                data_root=identity_root,
                descriptor=identity_descriptor,
                shard_symbol_count=2,
            )
            compressed = public_r2_release.prepare_release(
                data_root=gzip_root,
                descriptor=gzip_descriptor,
                shard_symbol_count=2,
            )

            self.assertNotEqual(identity.receipt["release_id"], compressed.receipt["release_id"])
            self.assertEqual(
                [item.content for item in identity.objects],
                [item.content for item in compressed.objects],
            )

    def test_materialize_and_local_verify_reject_tampering_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )

            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            observed = public_r2_release.verify_local_release(
                release_root=release_root,
                receipt_path=receipt_path,
            )
            self.assertEqual(observed, prepared.receipt)
            self.assertEqual(
                public_r2_release.materialize_release(prepared, release_root),
                receipt_path,
            )

            first_object = release_root / prepared.objects[0].relative_path
            first_object.write_bytes(first_object.read_bytes() + b"tampered")
            with self.assertRaisesRegex(RuntimeError, "byte count|SHA-256"):
                public_r2_release.verify_local_release(
                    release_root=release_root,
                    receipt_path=receipt_path,
                )
            with self.assertRaisesRegex(RuntimeError, "byte count|SHA-256"):
                public_r2_release.materialize_release(prepared, release_root)

    def test_descriptor_hash_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(root)
            descriptor["sha256"] = "0" * 64

            with self.assertRaisesRegex(RuntimeError, "descriptor SHA-256"):
                public_r2_release.prepare_release(
                    data_root=root,
                    descriptor=descriptor,
                    shard_symbol_count=2,
                )

    def test_universe_above_current_safe_cap_is_fail_closed_before_decoding(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(root)
            descriptor["universe_count"] = 2000

            with self.assertRaisesRegex(RuntimeError, "universe safety cap"):
                public_r2_release.prepare_release(
                    data_root=root,
                    descriptor=descriptor,
                    shard_symbol_count=100,
                )

    def test_current_946_symbol_universe_remains_inside_the_explicit_cap(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            codes = [f"{index:06d}" for index in range(946)]
            _, descriptor, _ = _write_replay_fixture(root, codes=codes)

            prepared = public_r2_release.prepare_release(
                data_root=root,
                descriptor=descriptor,
                shard_symbol_count=200,
                expected_universe_count=946,
                expected_membership_fingerprint=_membership_fingerprint(codes),
            )

            self.assertEqual(prepared.receipt["base"]["universe_count"], 946)
            self.assertEqual(
                [row["symbol_count"] for row in prepared.receipt["shards"]],
                [200, 200, 200, 200, 146],
            )

    def test_gzip_declared_and_observed_uncompressed_caps_block_bombs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(root, encoding="gzip")
            actual_compressed = int(descriptor["bytes"])
            with mock.patch.object(
                public_r2_release,
                "MAX_SOURCE_COMPRESSED_BYTES",
                actual_compressed - 1,
            ):
                with self.assertRaisesRegex(RuntimeError, "compressed.*safety cap"):
                    public_r2_release.prepare_release(
                        data_root=root,
                        descriptor=descriptor,
                        shard_symbol_count=2,
                    )

            actual_uncompressed = int(descriptor["uncompressed_bytes"])
            with mock.patch.object(
                public_r2_release,
                "MAX_SOURCE_UNCOMPRESSED_BYTES",
                actual_uncompressed - 1,
            ):
                with self.assertRaisesRegex(RuntimeError, "uncompressed.*safety cap"):
                    public_r2_release.prepare_release(
                        data_root=root,
                        descriptor=descriptor,
                        shard_symbol_count=2,
                    )

            lied_descriptor = dict(descriptor)
            lied_descriptor["uncompressed_bytes"] = 64
            with mock.patch.object(
                public_r2_release,
                "MAX_SOURCE_UNCOMPRESSED_BYTES",
                64,
            ):
                with self.assertRaisesRegex(RuntimeError, "decompression safety cap"):
                    public_r2_release.prepare_release(
                        data_root=root,
                        descriptor=lied_descriptor,
                        shard_symbol_count=2,
                    )

    def test_strict_positive_integer_rejects_float_shard_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(root)
            with self.assertRaisesRegex(RuntimeError, "positive integer"):
                public_r2_release.prepare_release(
                    data_root=root,
                    descriptor=descriptor,
                    shard_symbol_count=2.5,  # type: ignore[arg-type]
                )

    def test_expected_membership_inputs_are_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(root)
            with self.assertRaisesRegex(RuntimeError, "expected universe_count"):
                public_r2_release.prepare_release(
                    data_root=root,
                    descriptor=descriptor,
                    shard_symbol_count=2,
                    expected_universe_count=4,
                )
            with self.assertRaisesRegex(RuntimeError, "expected membership_fingerprint"):
                public_r2_release.prepare_release(
                    data_root=root,
                    descriptor=descriptor,
                    shard_symbol_count=2,
                    expected_membership_fingerprint="0" * 64,
                )

    def test_optional_anomaly_history_stays_with_its_code_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            _, descriptor, _ = _write_replay_fixture(
                root,
                anomaly_codes=["000001", "000004"],
            )

            prepared = public_r2_release.prepare_release(
                data_root=root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )

            anomaly_codes_by_shard = [
                [row["code"] for row in json.loads(gzip.decompress(item.content))["anomaly_history"]]
                for item in prepared.objects
            ]
            self.assertEqual(anomaly_codes_by_shard, [["000001"], ["000004"], []])

    def test_upload_inventory_has_required_create_only_headers_but_no_executable_put(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)

            inventory = public_r2_release.build_upload_inventory(
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )

            self.assertEqual(len(inventory), 4)
            serialized = json.dumps(inventory)
            self.assertNotIn("token", serialized.lower())
            self.assertNotIn("delete", serialized.lower())
            self.assertNotIn("command", serialized.lower())
            for item in inventory:
                self.assertTrue(item["production_upload_blocked"])
                self.assertEqual(item["required_condition"], {"If-None-Match": "*"})
                self.assertNotIn("Content-Encoding", item["required_headers"])
            self.assertEqual(
                [item["kind"] for item in inventory],
                ["replay-shard", "replay-shard", "replay-shard", "release-receipt"],
            )
            self.assertEqual(
                inventory[-1]["required_headers"]["Content-Type"],
                "application/json; charset=utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "create-only|If-None-Match"):
                public_r2_release.build_wrangler_upload_plan(
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )

    def test_create_only_upload_verifies_bytes_and_uploads_receipt_last(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _FakeS3Client()

            first = public_r2_upload.upload_release_create_only(
                client=client,
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )

            self.assertEqual(first["created_count"], 4)
            self.assertEqual(first["reused_count"], 0)
            self.assertTrue(first["remote_verified"])
            keys = [str(call["Key"]) for call in client.put_calls]
            self.assertTrue(keys[-1].endswith("/release-receipt.json"))
            self.assertTrue(all(call["IfNoneMatch"] == "*" for call in client.put_calls))
            self.assertEqual(
                first["receipt_object_key"],
                f"releases/{prepared.receipt['release_id']}/release-receipt.json",
            )

            second = public_r2_upload.upload_release_create_only(
                client=client,
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )
            self.assertEqual(second["created_count"], 0)
            self.assertEqual(second["reused_count"], 4)
            self.assertTrue(second["remote_verified"])

    def test_create_only_upload_rejects_existing_mismatched_object_before_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _FakeS3Client()
            first = prepared.receipt["shards"][0]
            first_key = str(first["object_key"])
            client.objects[("kstock-public-data", first_key)] = {
                "data": b"wrong",
                "ContentType": "application/gzip",
                "CacheControl": public_r2_release.DEFAULT_CACHE_CONTROL,
                "Metadata": {"sha256": str(first["sha256"])},
            }

            with self.assertRaisesRegex(RuntimeError, "remote.*byte|remote.*SHA-256"):
                public_r2_upload.upload_release_create_only(
                    client=client,
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )

            receipt_key = (
                f"releases/{prepared.receipt['release_id']}/release-receipt.json"
            )
            self.assertNotIn(("kstock-public-data", receipt_key), client.objects)

    def test_create_only_upload_rejects_existing_content_encoding_before_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            inventory = public_r2_release.build_upload_inventory(
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )
            first = inventory[0]
            client = _FakeS3Client()
            client.objects[("kstock-public-data", str(first["object_key"]))] = {
                "data": Path(str(first["local_path"])).read_bytes(),
                "ContentType": first["required_headers"]["Content-Type"],
                "CacheControl": first["required_headers"]["Cache-Control"],
                "ContentEncoding": "gzip",
                "Metadata": {
                    "sha256": str(first["sha256"]),
                    "release-id": str(prepared.receipt["release_id"]),
                    "kind": str(first["kind"]),
                },
            }

            with self.assertRaisesRegex(RuntimeError, "Content-Encoding"):
                public_r2_upload.upload_release_create_only(
                    client=client,
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )

            receipt_key = (
                f"releases/{prepared.receipt['release_id']}/release-receipt.json"
            )
            self.assertNotIn(("kstock-public-data", receipt_key), client.objects)

    def test_create_only_upload_fails_before_writes_when_sdk_lacks_condition(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _FakeS3Client(supports_if_none_match=False)

            with self.assertRaisesRegex(RuntimeError, "IfNoneMatch"):
                public_r2_upload.upload_release_create_only(
                    client=client,
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )
            self.assertEqual(client.put_calls, [])

    def test_create_only_upload_retries_409_without_dropping_condition(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _ConflictOnceS3Client()

            result = public_r2_upload.upload_release_create_only(
                client=client,
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )

            self.assertTrue(result["remote_verified"])
            self.assertEqual(result["created_count"], 4)
            self.assertEqual(len(client.put_calls), 5)
            self.assertTrue(all(call["IfNoneMatch"] == "*" for call in client.put_calls))

    def test_create_only_upload_fails_after_bounded_409_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _AlwaysConflictS3Client()

            with self.assertRaisesRegex(RuntimeError, "conflict persisted"):
                public_r2_upload.upload_release_create_only(
                    client=client,
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )

            self.assertEqual(
                len(client.put_calls),
                public_r2_upload.MAX_CONDITIONAL_PUT_ATTEMPTS,
            )
            self.assertTrue(all(call["IfNoneMatch"] == "*" for call in client.put_calls))

    def test_unknown_put_result_is_accepted_only_after_exact_remote_verify(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _UnknownAfterWriteS3Client()

            result = public_r2_upload.upload_release_create_only(
                client=client,
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )

            self.assertEqual(result["verified_after_unknown_result_count"], 1)
            self.assertEqual(result["created_count"], 3)
            self.assertTrue(result["remote_verified"])

    def test_mid_shard_failure_leaves_no_receipt_and_rerun_converges(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _FailSecondPutOnceS3Client()
            receipt_key = (
                f"releases/{prepared.receipt['release_id']}/release-receipt.json"
            )

            with self.assertRaisesRegex(RuntimeError, "conditional upload failed"):
                public_r2_upload.upload_release_create_only(
                    client=client,
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )
            self.assertNotIn(("kstock-public-data", receipt_key), client.objects)

            result = public_r2_upload.upload_release_create_only(
                client=client,
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )
            self.assertTrue(result["remote_verified"])
            self.assertEqual(result["reused_count"], 1)
            self.assertIn(("kstock-public-data", receipt_key), client.objects)

    def test_receipt_412_mismatch_is_terminal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            client = _FakeS3Client()
            public_r2_upload.upload_release_create_only(
                client=client,
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )
            receipt_key = (
                f"releases/{prepared.receipt['release_id']}/release-receipt.json"
            )
            stored = client.objects[("kstock-public-data", receipt_key)]
            original = bytes(stored["data"])
            stored["data"] = b"x" + original[1:]

            with self.assertRaisesRegex(RuntimeError, "remote SHA-256 mismatch"):
                public_r2_upload.upload_release_create_only(
                    client=client,
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )

    def test_remote_body_size_failures_always_close_the_stream(self) -> None:
        for payload, expected in ((b"abc", 2), (b"abc", 4)):
            with self.subTest(payload_bytes=len(payload), expected=expected):
                body = io.BytesIO(payload)
                with self.assertRaisesRegex(RuntimeError, "byte count"):
                    public_r2_upload._read_remote_body(
                        body,
                        expected_bytes=expected,
                        object_key="fixture",
                    )
                self.assertTrue(body.closed)

    def test_upload_rechecks_reparse_points_immediately_before_read(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            receipt_path = public_r2_release.materialize_release(prepared, release_root)
            inventory = public_r2_release.build_upload_inventory(
                release_root=release_root,
                receipt_path=receipt_path,
                bucket="kstock-public-data",
            )
            source_path = Path(str(inventory[0]["local_path"]))
            original_check = public_r2_release._is_link_or_junction
            original_inventory = public_r2_upload._verified_inventory
            verified = False

            def verify_then_swap(**kwargs: object) -> tuple[dict[str, object], list[dict[str, object]]]:
                nonlocal verified
                result = original_inventory(**kwargs)  # type: ignore[arg-type]
                verified = True
                return result

            def simulated_swap(candidate: Path) -> bool:
                return (verified and candidate == source_path) or original_check(candidate)

            client = _FakeS3Client()
            with mock.patch.object(
                public_r2_upload,
                "_verified_inventory",
                side_effect=verify_then_swap,
            ), mock.patch.object(
                public_r2_release,
                "_is_link_or_junction",
                side_effect=simulated_swap,
            ), self.assertRaisesRegex(RuntimeError, "symbolic or junction"):
                public_r2_upload.upload_release_create_only(
                    client=client,
                    release_root=release_root,
                    receipt_path=receipt_path,
                    bucket="kstock-public-data",
                )
            self.assertEqual(client.put_calls, [])

    def test_explicit_empty_environment_does_not_fall_back_to_ambient_secrets(self) -> None:
        ambient = {
            "KIWOM_PUBLIC_R2_ACCOUNT_ID": "a" * 32,
            "KIWOM_PUBLIC_R2_ACCESS_KEY_ID": "ambient-access-key",
            "KIWOM_PUBLIC_R2_SECRET_ACCESS_KEY": "ambient-secret-key",
        }
        with mock.patch.dict(os.environ, ambient, clear=False), self.assertRaisesRegex(
            RuntimeError,
            "account ID",
        ):
            public_r2_upload.create_r2_s3_client_from_env({})

    def test_r2_client_disables_automatic_checksum_trailers_and_metadata_lookup(self) -> None:
        try:
            import boto3  # noqa: F401
            import botocore.args  # noqa: F401
        except ImportError:
            self.skipTest("optional R2 publisher dependency is not installed")
        client = _FakeS3Client()
        environment = {
            "KIWOM_PUBLIC_R2_ACCOUNT_ID": "a" * 32,
            "KIWOM_PUBLIC_R2_ACCESS_KEY_ID": "fixture-access-key",
            "KIWOM_PUBLIC_R2_SECRET_ACCESS_KEY": "fixture-secret-key",
        }
        with mock.patch.dict(
            os.environ,
            {"AWS_EC2_METADATA_DISABLED": "false"},
            clear=False,
        ), mock.patch("botocore.config.Config") as config_builder, mock.patch(
            "boto3.client",
            return_value=client,
        ) as client_builder:
            config = object()
            config_builder.return_value = config

            created = public_r2_upload.create_r2_s3_client_from_env(environment)

            self.assertIs(created, client)
            self.assertEqual(os.environ["AWS_EC2_METADATA_DISABLED"], "true")
            config_builder.assert_called_once_with(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            )
            client_builder.assert_called_once_with(
                service_name="s3",
                endpoint_url=f"https://{'a' * 32}.r2.cloudflarestorage.com",
                aws_access_key_id="fixture-access-key",
                aws_secret_access_key="fixture-secret-key",
                region_name="auto",
                config=config,
            )

    def test_real_botocore_put_request_has_no_automatic_checksum_or_chunked_headers(self) -> None:
        try:
            import boto3
            from botocore.config import Config
        except ImportError:
            self.skipTest("optional R2 publisher dependency is not installed")

        client = boto3.client(
            "s3",
            endpoint_url=f"https://{'a' * 32}.r2.cloudflarestorage.com",
            aws_access_key_id="fixture-access-key",
            aws_secret_access_key="fixture-secret-key",
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 0, "mode": "standard"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
        captured_headers: dict[str, str] = {}

        class _RequestCaptured(RuntimeError):
            pass

        def capture_request(request: object, **_kwargs: object) -> None:
            headers = getattr(request, "headers")
            captured_headers.update(
                {str(key).lower(): str(value) for key, value in headers.items()}
            )
            raise _RequestCaptured("request captured before network")

        client.meta.events.register("before-send.s3.PutObject", capture_request)
        with self.assertRaises(_RequestCaptured):
            client.put_object(
                Bucket="kstock-public-data",
                Key="releases/fixture/object.json.gz",
                Body=b"fixture",
                ContentLength=7,
                ContentType="application/gzip",
                CacheControl=public_r2_release.DEFAULT_CACHE_CONTROL,
                IfNoneMatch="*",
            )

        self.assertIn("content-length", captured_headers)
        self.assertNotIn("content-encoding", captured_headers)
        self.assertNotIn("transfer-encoding", captured_headers)
        self.assertNotIn("x-amz-trailer", captured_headers)
        self.assertNotIn("x-amz-sdk-checksum-algorithm", captured_headers)

    def test_cli_bucket_must_match_isolated_environment(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "does not match"):
            public_r2_upload._assert_bucket_matches_environment(
                "wrong-bucket",
                {"KIWOM_PUBLIC_R2_BUCKET": "kstock-public-data"},
            )

    def test_cli_redacts_access_key_and_secret_from_failures(self) -> None:
        access_key = "fixture-access-key-to-hide"
        secret_key = "fixture-secret-key-to-hide"
        with tempfile.TemporaryDirectory() as temp_dir:
            credential_file = Path(temp_dir) / "public_r2.env"
            credential_file.write_text(
                "\n".join(
                    (
                        f"KIWOM_PUBLIC_R2_ACCOUNT_ID={'a' * 32}",
                        f"KIWOM_PUBLIC_R2_ACCESS_KEY_ID={access_key}",
                        f"KIWOM_PUBLIC_R2_SECRET_ACCESS_KEY={secret_key}",
                        "KIWOM_PUBLIC_R2_BUCKET=kstock-public-data",
                    )
                ),
                encoding="utf-8",
            )
            credential_file.chmod(0o600)
            stdout = io.StringIO()
            with mock.patch.object(
                public_r2_upload,
                "create_r2_s3_client_from_env",
                side_effect=RuntimeError(f"failed {access_key} {secret_key}"),
            ), contextlib.redirect_stdout(stdout):
                exit_code = public_r2_upload.main(
                    [
                        "upload",
                        "--release-root",
                        "unused-release-root",
                        "--receipt",
                        "unused-receipt.json",
                        "--bucket",
                        "kstock-public-data",
                        "--credential-file",
                        str(credential_file),
                        "--confirm-create-only-upload",
                    ]
                )

            self.assertEqual(exit_code, 1)
            self.assertNotIn(access_key, stdout.getvalue())
            self.assertNotIn(secret_key, stdout.getvalue())
            self.assertEqual(
                json.loads(stdout.getvalue())["error"],
                "failed [REDACTED] [REDACTED]",
            )

    def test_credential_file_allows_only_publisher_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            credential_file = Path(temp_dir) / "public_r2.env"
            credential_file.write_text(
                "\n".join(
                    (
                        f"KIWOM_PUBLIC_R2_ACCOUNT_ID={'a' * 32}",
                        "KIWOM_PUBLIC_R2_ACCESS_KEY_ID=fixture-access",
                        "KIWOM_PUBLIC_R2_SECRET_ACCESS_KEY=fixture-secret",
                        "KIWOM_PUBLIC_R2_BUCKET=kstock-public-data",
                        "KIWOM_LINUX_AUTOTRADE_ENABLED=1",
                    )
                ),
                encoding="utf-8",
            )
            credential_file.chmod(0o600)

            with self.assertRaisesRegex(RuntimeError, "key is not allowed"):
                public_r2_upload._load_credential_file(credential_file)

    def test_materialize_rejects_backslash_drive_and_parent_destination_escapes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )
            release_id = prepared.receipt["release_id"]
            attacks = (
                f"releases/{release_id}/../escape.json.gz",
                f"releases/{release_id}/simulation\\..\\..\\escape.json.gz",
                f"releases/{release_id}/C:\\escape.json.gz",
            )
            for attack in attacks:
                poisoned = replace(
                    prepared,
                    objects=(
                        replace(prepared.objects[0], relative_path=attack),
                        *prepared.objects[1:],
                    ),
                )
                with self.subTest(attack=attack), self.assertRaisesRegex(
                    RuntimeError,
                    "unsafe|outside|escape|destination",
                ):
                    public_r2_release.materialize_release(poisoned, release_root)
            self.assertFalse((root / "escape.json.gz").exists())

    def test_materialize_rejects_existing_releases_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            outside = root / "outside"
            outside.mkdir()
            release_root.mkdir()
            real_link_created = True
            try:
                (release_root / "releases").symlink_to(outside, target_is_directory=True)
            except OSError:
                real_link_created = False
            _, descriptor, _ = _write_replay_fixture(data_root)
            prepared = public_r2_release.prepare_release(
                data_root=data_root,
                descriptor=descriptor,
                shard_symbol_count=2,
            )

            original_link_check = public_r2_release._is_link_or_junction
            link_guard = (
                contextlib.nullcontext()
                if real_link_created
                else mock.patch.object(
                    public_r2_release,
                    "_is_link_or_junction",
                    side_effect=lambda path: (
                        path == release_root / "releases" or original_link_check(path)
                    ),
                )
            )
            with link_guard, self.assertRaisesRegex(
                RuntimeError,
                "releases.*escape|symbolic|junction",
            ):
                public_r2_release.materialize_release(prepared, release_root)
            self.assertEqual(list(outside.iterdir()), [])

    def test_windows_reparse_attribute_is_treated_as_a_junction(self) -> None:
        fake_stat = mock.MagicMock(st_file_attributes=0x0400)
        candidate = mock.MagicMock(spec=Path)
        candidate.is_symlink.return_value = False
        candidate.is_junction = None
        with mock.patch.object(public_r2_release.os, "lstat", return_value=fake_stat):
            self.assertTrue(public_r2_release._is_link_or_junction(candidate))

    def test_shard_source_metadata_must_match_the_sealed_base(self) -> None:
        base = {
            "schema_version": 5,
            "max_window": "1y",
            "snapshot_scanned_at": "2026-01-02T15:30:00+09:00",
        }
        valid = {
            "source_schema_version": 5,
            "max_window": "1y",
            "snapshot_scanned_at": "2026-01-02T15:30:00+09:00",
        }
        public_r2_release._validate_shard_source_metadata(valid, base, "fixture")
        for field, forged in (
            ("source_schema_version", 4),
            ("max_window", "3m"),
            ("snapshot_scanned_at", "2026-01-03T15:30:00+09:00"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(
                RuntimeError,
                f"source metadata mismatch: fixture:{field}",
            ):
                public_r2_release._validate_shard_source_metadata(
                    {**valid, field: forged},
                    base,
                    "fixture",
                )

    def test_cli_dry_run_performs_no_write_subprocess_or_network_and_redacts_environment(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            data_root = root / "data"
            release_root = root / "r2"
            _, descriptor, _ = _write_replay_fixture(data_root)
            manifest_path = data_root / "manifest.json"
            manifest_path.write_text(
                json.dumps({"simulation_replay": descriptor}),
                encoding="utf-8",
            )
            secret = "do-not-print-this-r2-token"
            stdout = io.StringIO()
            with mock.patch.dict(os.environ, {"KIWOM_PUBLIC_R2_API_TOKEN": secret}), mock.patch(
                "subprocess.run"
            ) as subprocess_run, mock.patch(
                "urllib.request.urlopen"
            ) as urlopen, contextlib.redirect_stdout(stdout):
                exit_code = public_r2_release.main(
                    [
                        "build",
                        "--data-root",
                        str(data_root),
                        "--manifest",
                        str(manifest_path),
                        "--release-root",
                        str(release_root),
                        "--bucket",
                        "kstock-public-data",
                        "--shard-symbol-count",
                        "2",
                        "--dry-run",
                    ]
                )

            self.assertEqual(exit_code, 0)
            subprocess_run.assert_not_called()
            urlopen.assert_not_called()
            self.assertFalse(release_root.exists())
            self.assertNotIn(secret, stdout.getvalue())
            output = json.loads(stdout.getvalue())
            self.assertTrue(output["dry_run"])
            self.assertEqual(output["upload_count"], 4)
            self.assertTrue(output["production_upload_blocked"])
            self.assertNotIn("command", stdout.getvalue().lower())


if __name__ == "__main__":
    unittest.main()
