"""Bind a served local preview to the exact sealed public release receipt."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any, Mapping
import urllib.request
from urllib.parse import quote, urlsplit


MARKER_FIELDS = (
    "version",
    "git_commit",
    "deployment_mode",
    "validation_profile",
    "data_sha256",
    "asset_sha256",
    "asset_file_count",
    "asset_files",
)


def _local_base_url(value: str) -> str:
    parsed = urlsplit(str(value or "").strip())
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("sealed preview base URL must be a loopback HTTP origin")
    return str(value).rstrip("/")


def _fetch(url: str, *, timeout_seconds: float, maximum_bytes: int) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"Accept": "*/*", "Cache-Control": "no-store", "User-Agent": "KSTOCK-sealed-release-check/1"},
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        if int(response.status) != 200:
            raise RuntimeError(f"sealed preview returned HTTP {response.status}: {url}")
        payload = response.read(maximum_bytes + 1)
    if len(payload) > maximum_bytes:
        raise RuntimeError(f"sealed preview response exceeded its sealed size: {url}")
    return payload


def _asset_path(value: Any) -> str:
    raw = str(value or "")
    path = PurePosixPath(raw)
    if not raw or path.is_absolute() or ".." in path.parts or "\\" in raw:
        raise RuntimeError("sealed preview asset path is invalid")
    return path.as_posix()


def verify_preview(
    *,
    base_url: str,
    receipt: Mapping[str, Any],
    timeout_seconds: float = 10,
) -> dict[str, Any]:
    base = _local_base_url(base_url)
    marker_bytes = _fetch(
        f"{base}/release-marker.json",
        timeout_seconds=timeout_seconds,
        maximum_bytes=1024 * 1024,
    )
    try:
        marker = json.loads(marker_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("served release marker is unreadable") from exc
    if not isinstance(marker, dict):
        raise RuntimeError("served release marker must be an object")
    for field in MARKER_FIELDS:
        if marker.get(field) != receipt.get(field):
            raise RuntimeError(f"served release marker {field} mismatch")

    assets = receipt.get("asset_files")
    if not isinstance(assets, list) or not assets:
        raise RuntimeError("sealed release receipt has no browser assets")
    verified_assets: list[dict[str, Any]] = []
    for descriptor in assets:
        if not isinstance(descriptor, Mapping):
            raise RuntimeError("sealed release asset descriptor is invalid")
        path = _asset_path(descriptor.get("path"))
        expected_size = int(descriptor.get("bytes", -1))
        expected_sha256 = str(descriptor.get("sha256") or "")
        if expected_size < 0 or len(expected_sha256) != 64:
            raise RuntimeError(f"sealed release asset descriptor is invalid: {path}")
        payload = _fetch(
            f"{base}/{quote(path, safe='/')}",
            timeout_seconds=timeout_seconds,
            maximum_bytes=expected_size,
        )
        observed_sha256 = hashlib.sha256(payload).hexdigest()
        if len(payload) != expected_size or observed_sha256 != expected_sha256:
            raise RuntimeError(f"served release asset does not match the seal: {path}")
        verified_assets.append(
            {"path": path, "bytes": len(payload), "sha256": observed_sha256}
        )
    return {
        "ok": True,
        "base_url": base,
        "git_commit": str(receipt.get("git_commit") or ""),
        "asset_sha256": str(receipt.get("asset_sha256") or ""),
        "verified_assets": verified_assets,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--timeout-seconds", type=float, default=10)
    args = parser.parse_args()
    try:
        receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
        if not isinstance(receipt, dict):
            raise RuntimeError("sealed release receipt must be an object")
        result = verify_preview(
            base_url=args.base_url,
            receipt=receipt,
            timeout_seconds=args.timeout_seconds,
        )
    except Exception as exc:  # noqa: BLE001 - one concise release-gate error is intentional.
        print(f"{type(exc).__name__}: {exc}", file=__import__("sys").stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
