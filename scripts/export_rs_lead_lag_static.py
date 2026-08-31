from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.rs.rs_lead_lag_store import (  # noqa: E402
    load_rs_lead_lag_payload,
    rs_lead_lag_industry_detail,
    rs_lead_lag_manifest,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _artifact_descriptor(path: Path, *, data_root: Path) -> dict[str, object]:
    public_path = f"data/{path.relative_to(data_root).as_posix()}"
    return {
        "path": public_path,
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def _update_manifest_inventory(data_root: Path, artifact_paths: list[Path]) -> None:
    manifest_path = data_root / "manifest.json"
    if not manifest_path.is_file():
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    artifact_hashes = manifest.get("artifact_hashes") if isinstance(manifest, dict) else None
    if not isinstance(artifact_hashes, dict):
        raise RuntimeError("public manifest artifact_hashes inventory is unavailable")
    for key in [key for key in artifact_hashes if key == "data/rs-analysis.json" or key.startswith("data/rs-analysis/")]:
        artifact_hashes.pop(key)
    for path in artifact_paths:
        descriptor = _artifact_descriptor(path, data_root=data_root)
        artifact_hashes[str(descriptor["path"])] = descriptor
    _write_json(manifest_path, manifest)


def main() -> int:
    parser = argparse.ArgumentParser(description="Split one validated RS lead-lag artifact for static delivery.")
    parser.add_argument("--input", type=Path, default=ROOT / "cache" / "latest_rs_analysis.json")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web" / "public" / "data")
    args = parser.parse_args()

    payload = load_rs_lead_lag_payload(args.input)
    artifact_paths = [args.data_root / "rs-analysis.json"]
    _write_json(artifact_paths[0], rs_lead_lag_manifest(payload))
    for industry in payload["industries"]:
        key = str(industry["industry_key"])
        detail_path = args.data_root / "rs-analysis" / f"{key}.json"
        _write_json(
            detail_path,
            rs_lead_lag_industry_detail(payload, key),
        )
        artifact_paths.append(detail_path)
    _update_manifest_inventory(args.data_root, artifact_paths)
    print(json.dumps({
        "manifest": str((args.data_root / "rs-analysis.json").resolve()),
        "industry_count": len(payload["industries"]),
        "as_of_date": payload["as_of_date"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
