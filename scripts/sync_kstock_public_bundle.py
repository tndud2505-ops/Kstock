"""Download and atomically install the verified deployed KSTOCK data bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.verify_public_data_quality import validate_public_data  # noqa: E402


ROOT_FILES = {
    "anomaly-summary.json",
    "longterm-evidence.json",
    "longterm-summary.json",
    "longterm-taxonomy.json",
    "longterm-theme-map.json",
    "manifest.json",
    "parameter-defaults.json",
    "scan-snapshot.json",
}
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _download(base_url: str, public_path: str, timeout: int) -> bytes:
    url = urljoin(base_url.rstrip("/") + "/", public_path)
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "KSTOCK-local-bundle-sync/1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f"HTTP {response.status}: {url}")
            return response.read()
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {url}") from exc
    except URLError as exc:
        raise RuntimeError(f"download failed: {url}: {exc.reason}") from exc


def _safe_relative(public_path: Any) -> Path:
    text = str(public_path or "").strip()
    if not text.startswith("data/"):
        raise RuntimeError(f"bundle path must start with data/: {text}")
    relative = Path(text.removeprefix("data/"))
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise RuntimeError(f"bundle path is unsafe: {text}")
    return relative


def _descriptor(path: Any, size: Any, digest: Any) -> dict[str, Any]:
    public_path = str(path or "")
    expected_size = int(size)
    expected_digest = str(digest or "")
    _safe_relative(public_path)
    if expected_size <= 0 or not SHA256_PATTERN.fullmatch(expected_digest):
        raise RuntimeError(f"bundle descriptor is invalid: {public_path}")
    return {"path": public_path, "bytes": expected_size, "sha256": expected_digest}


def _manifest_descriptors(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    artifact_hashes = manifest.get("artifact_hashes")
    if not isinstance(artifact_hashes, dict):
        raise RuntimeError("deployed manifest is missing artifact_hashes")
    descriptors: dict[str, dict[str, Any]] = {}
    for public_path, raw in artifact_hashes.items():
        if not isinstance(raw, dict) or raw.get("path") != public_path:
            raise RuntimeError(f"deployed artifact descriptor mismatch: {public_path}")
        descriptors[public_path] = _descriptor(raw.get("path"), raw.get("bytes"), raw.get("sha256"))

    stock_exports = manifest.get("stock_exports")
    if not isinstance(stock_exports, list) or not stock_exports:
        raise RuntimeError("deployed manifest stock_exports is empty")
    for row in stock_exports:
        if not isinstance(row, dict):
            raise RuntimeError("deployed manifest contains an invalid stock export")
        for kind in ("detail", "chart"):
            item = _descriptor(row.get(kind), row.get(f"{kind}_bytes"), row.get(f"{kind}_sha256"))
            if item["path"] in descriptors:
                raise RuntimeError(f"duplicate bundle artifact path: {item['path']}")
            descriptors[item["path"]] = item

    analysis = manifest.get("chart_analysis")
    if analysis is not None:
        if not isinstance(analysis, dict) or not isinstance(analysis.get("details"), list):
            raise RuntimeError("chart analysis artifact inventory is invalid")
        for raw in analysis["details"]:
            item = _descriptor(raw.get("path"), raw.get("bytes"), raw.get("sha256"))
            if not re.fullmatch(r"data/chart-analysis/[0-9]{6}-[a-f0-9]{64}\.json", item["path"]) or item["path"] in descriptors:
                raise RuntimeError("chart analysis artifact path is invalid or duplicated")
            descriptors[item["path"]] = item
    history = manifest.get("chart_history")
    if history is not None:
        if (not isinstance(history, dict) or history.get("schema_version") != 1
                or history.get("years") != 5 or not isinstance(history.get("stocks"), dict)):
            raise RuntimeError("chart history artifact inventory is invalid")
        accepted_codes = {row.get("code") for row in stock_exports}
        for code, raw in history["stocks"].items():
            if not isinstance(raw, dict) or code not in accepted_codes or not re.fullmatch(r"[0-9]{6}", code):
                raise RuntimeError("chart history artifact membership is invalid")
            item = _descriptor(raw.get("path"), raw.get("bytes"), raw.get("sha256"))
            if item["path"] != f"data/chart-history/{code}-{item['sha256']}.json" or item["path"] in descriptors:
                raise RuntimeError("chart history artifact path is invalid or duplicated")
            descriptors[item["path"]] = item
    expected_roots = {f"data/{name}" for name in ROOT_FILES if name != "manifest.json"}
    missing_roots = expected_roots - set(descriptors)
    if missing_roots:
        raise RuntimeError(f"deployed manifest hash inventory is incomplete: {sorted(missing_roots)}")
    return descriptors


def _verify_bytes(raw: bytes, descriptor: dict[str, Any]) -> None:
    if len(raw) != descriptor["bytes"]:
        raise RuntimeError(f"downloaded artifact byte count mismatch: {descriptor['path']}")
    if hashlib.sha256(raw).hexdigest() != descriptor["sha256"]:
        raise RuntimeError(f"downloaded artifact SHA-256 mismatch: {descriptor['path']}")


def sync_bundle(
    *,
    base_url: str,
    data_root: Path,
    timeout: int,
    max_workers: int,
    strict_freshness: bool = True,
) -> dict[str, Any]:
    parsed_url = urlparse(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise RuntimeError("source base URL must be an absolute HTTP(S) URL")
    target = data_root.resolve()
    parent = target.parent
    # Tape descendants already contain long SHA names. Short atomic siblings
    # keep Windows worktrees within the same path budget as the final bundle.
    staging = parent / f".s-{uuid.uuid4().hex[:8]}"
    backup = parent / f".b-{uuid.uuid4().hex[:8]}"
    staging.mkdir(parents=True, exist_ok=False)
    swapped = False
    try:
        manifest_raw = _download(base_url, "data/manifest.json", timeout)
        try:
            manifest = json.loads(manifest_raw.decode("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("deployed manifest is not valid UTF-8 JSON") from exc
        if not isinstance(manifest, dict):
            raise RuntimeError("deployed manifest must be an object")
        descriptors = _manifest_descriptors(manifest)

        def download_one(item: tuple[str, dict[str, Any]]) -> tuple[str, bytes]:
            public_path, descriptor = item
            cached = target / _safe_relative(public_path)
            if cached.is_file():
                try:
                    raw = cached.read_bytes()
                    _verify_bytes(raw, descriptor)
                    return public_path, raw
                except (OSError, RuntimeError):
                    pass  # Repair changed or corrupt artifacts independently.
            raw = _download(base_url, public_path, timeout)
            _verify_bytes(raw, descriptor)
            return public_path, raw

        from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, disclosure_index_descriptors
        if DISCLOSURE_INDEX_PATH in descriptors:
            _, raw = download_one((DISCLOSURE_INDEX_PATH, descriptors[DISCLOSURE_INDEX_PATH]))
            disclosure_descriptors = disclosure_index_descriptors(json.loads(raw.decode("utf-8-sig")))
            accepted_codes = {row.get("code") for row in manifest["stock_exports"]}
            for public_path in disclosure_descriptors:
                if public_path in descriptors or Path(public_path).stem not in accepted_codes:
                    raise RuntimeError("disclosure index artifact is duplicated or outside accepted membership")
            descriptors.update(disclosure_descriptors)
            index_path = staging / "disclosures/index.json"
            index_path.parent.mkdir(parents=True, exist_ok=True)
            index_path.write_bytes(raw)
        with ThreadPoolExecutor(max_workers=max(1, min(max_workers, 32))) as executor:
            futures = [executor.submit(download_one, item) for item in descriptors.items()
                       if item[0] != DISCLOSURE_INDEX_PATH]
            for future in as_completed(futures):
                public_path, raw = future.result()
                destination = staging / _safe_relative(public_path)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(raw)
        (staging / "manifest.json").write_bytes(manifest_raw)

        chart_period = int(manifest.get("chart_period") or 120)
        quality = validate_public_data(
            staging,
            expected_count=0,
            min_scan_rows=0,
            chart_period=chart_period,
            strict_freshness=strict_freshness,
            strict_quality=True,
        )

        if target.exists():
            os.replace(target, backup)
        try:
            os.replace(staging, target)
            swapped = True
        except Exception:
            if backup.exists() and not target.exists():
                os.replace(backup, target)
            raise
        if backup.exists():
            shutil.rmtree(backup)
        return {
            "ok": True,
            "source": base_url.rstrip("/"),
            "data_root": str(target),
            "generated_at": manifest.get("generated_at"),
            "scanner_as_of": (manifest.get("data_as_of") or {}).get("scanner"),
            "universe_count": manifest.get("common_universe_count"),
            "artifact_count": len(descriptors),
            "public_simulation_removed": True,
            "quality": quality,
        }
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if backup.exists() and not swapped and not target.exists():
            os.replace(backup, target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-base", default="https://www.kstockclock.com")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web" / "public" / "data")
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--max-workers", type=int, default=12)
    parser.add_argument(
        "--allow-stale-scan",
        action="store_true",
        help="install a hash-verified deployed bundle for repair even when its scanner timestamp is stale",
    )
    args = parser.parse_args()
    try:
        result = sync_bundle(
            base_url=args.source_base,
            data_root=args.data_root,
            timeout=max(10, args.timeout),
            max_workers=args.max_workers,
            strict_freshness=not args.allow_stale_scan,
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
