"""Repackage an oversized sealed replay as one browser-decompressed gzip file."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from scripts.public_static_release_receipt import verify_receipt, write_receipt


PUBLIC_ARTIFACT_MAX_BYTES = 24 * 1024 * 1024
REPLAY_PATH = re.compile(r"^data/simulation/shortterm-replay-[0-9a-f]{16}\.json$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: Any) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _copy_or_link(source: str, target: str) -> str:
    try:
        os.link(source, target)
        return target
    except OSError:
        return shutil.copy2(source, target)


def _load_manifest(data_root: Path) -> dict[str, Any]:
    payload = json.loads((data_root / "manifest.json").read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise RuntimeError("public manifest must be an object")
    return payload


def package_replay(
    *,
    data_root: Path,
    receipt_path: Path,
    max_bytes: int = PUBLIC_ARTIFACT_MAX_BYTES,
) -> dict[str, Any]:
    root = data_root.resolve()
    receipt = receipt_path.resolve()
    verify_receipt(root, receipt, allow_oversized_legacy_replay=True)
    manifest = _load_manifest(root)
    replay = manifest.get("simulation_replay")
    if not isinstance(replay, dict):
        raise RuntimeError("public manifest simulation_replay is missing")
    public_path = str(replay.get("path") or "")
    source = root / public_path.removeprefix("data/")
    if str(replay.get("encoding") or "identity") == "gzip":
        if not public_path.endswith(".json.gz") or source.stat().st_size > max_bytes:
            raise RuntimeError("packaged replay does not satisfy the public file-size contract")
        return {
            "ok": True,
            "changed": False,
            "path": public_path,
            "bytes": source.stat().st_size,
            "encoding": "gzip",
            "max_bytes": max_bytes,
        }
    if not REPLAY_PATH.fullmatch(public_path):
        raise RuntimeError(f"public replay path is not packageable: {public_path}")
    if not source.is_file():
        raise RuntimeError(f"public replay is missing: {source}")
    source_bytes = source.stat().st_size
    if int(replay.get("bytes") or -1) != source_bytes or str(replay.get("sha256") or "") != _sha256(source):
        raise RuntimeError("public replay descriptor does not match its sealed file")
    if source_bytes <= max_bytes:
        return {
            "ok": True,
            "changed": False,
            "path": public_path,
            "bytes": source_bytes,
            "encoding": "identity",
            "max_bytes": max_bytes,
        }

    parent = root.parent
    staging = parent / f".data-replay-package-{uuid.uuid4().hex}"
    backup = parent / f".data-replay-backup-{uuid.uuid4().hex}"
    previous_receipt = receipt.read_bytes()
    root_moved = False
    try:
        shutil.copytree(root, staging, copy_function=_copy_or_link)
        staged_source = staging / public_path.removeprefix("data/")
        staged_gzip = staged_source.with_suffix(staged_source.suffix + ".gz")
        temporary = staged_gzip.with_name(f".{staged_gzip.name}.{uuid.uuid4().hex}.tmp")
        with staged_source.open("rb") as source_handle, temporary.open("wb") as target_handle:
            with gzip.GzipFile(fileobj=target_handle, mode="wb", compresslevel=6, mtime=0) as compressed:
                shutil.copyfileobj(source_handle, compressed, length=1024 * 1024)
        os.replace(temporary, staged_gzip)
        compressed_bytes = staged_gzip.stat().st_size
        if compressed_bytes > max_bytes:
            raise RuntimeError(
                "gzip replay still exceeds the Cloudflare Pages per-file limit: "
                f"{compressed_bytes}>{max_bytes}"
            )
        compressed_public_path = public_path + ".gz"
        compressed_descriptor = {
            "path": compressed_public_path,
            "bytes": compressed_bytes,
            "sha256": _sha256(staged_gzip),
        }
        replay.update(
            {
                **compressed_descriptor,
                "encoding": "gzip",
                "uncompressed_bytes": source_bytes,
                "compression_ratio": round(compressed_bytes / source_bytes, 6),
                "public_artifact_max_bytes": max_bytes,
            }
        )
        artifact_hashes = manifest.get("artifact_hashes")
        if not isinstance(artifact_hashes, dict) or public_path not in artifact_hashes:
            raise RuntimeError("public manifest replay hash inventory is incomplete")
        artifact_hashes.pop(public_path)
        artifact_hashes[compressed_public_path] = compressed_descriptor
        exports = manifest.get("exported")
        if isinstance(exports, list):
            for row in exports:
                if isinstance(row, dict) and row.get("output") == public_path:
                    row.update(
                        {
                            "output": compressed_public_path,
                            "bytes": compressed_bytes,
                            "sha256": compressed_descriptor["sha256"],
                        }
                    )
        _write_json_atomic(staging / "manifest.json", manifest)
        staged_source.unlink()

        os.replace(root, backup)
        root_moved = True
        os.replace(staging, root)
        try:
            write_receipt(root, receipt)
            verify_receipt(root, receipt)
        except Exception:
            failed = parent / f".data-replay-failed-{uuid.uuid4().hex}"
            os.replace(root, failed)
            os.replace(backup, root)
            receipt.write_bytes(previous_receipt)
            shutil.rmtree(failed, ignore_errors=True)
            root_moved = False
            raise
        shutil.rmtree(backup)
        root_moved = False
        return {
            "ok": True,
            "changed": True,
            "path": compressed_public_path,
            "bytes": compressed_bytes,
            "uncompressed_bytes": source_bytes,
            "compression_ratio": round(compressed_bytes / source_bytes, 6),
            "encoding": "gzip",
            "max_bytes": max_bytes,
        }
    finally:
        if root_moved and backup.exists():
            if root.exists():
                failed = parent / f".data-replay-failed-{uuid.uuid4().hex}"
                os.replace(root, failed)
                shutil.rmtree(failed, ignore_errors=True)
            os.replace(backup, root)
            receipt.write_bytes(previous_receipt)
        shutil.rmtree(staging, ignore_errors=True)
        if backup.exists() and root.exists():
            shutil.rmtree(backup, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--max-bytes", type=int, default=PUBLIC_ARTIFACT_MAX_BYTES)
    args = parser.parse_args()
    if args.max_bytes <= 0:
        raise SystemExit("--max-bytes must be positive")
    result = package_replay(
        data_root=args.data_root,
        receipt_path=args.receipt,
        max_bytes=args.max_bytes,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
