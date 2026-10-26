"""Read the verified search-history artifact, retaining legacy inline support."""
from __future__ import annotations
import base64
import gzip
import hashlib
import json
import re
from pathlib import Path

def read_search_histories(data_root: Path, index: dict) -> dict | None:
    payload = index.get("search_history_payload")
    descriptor = index.get("search_history_artifact")
    if descriptor is not None:
        public_path = descriptor.get("path", "") if isinstance(descriptor, dict) else ""
        if not re.fullmatch(r"data/chart-analysis/search-history-[a-f0-9]{64}\.json", public_path):
            raise ValueError("Invalid search-history artifact path")
        path = data_root / public_path.removeprefix("data/")
        if path.is_symlink() or not path.resolve().is_relative_to(data_root.resolve()):
            raise ValueError("Search-history artifact must stay within data root")
        raw = path.read_bytes()
        if len(raw) != descriptor.get("bytes") or hashlib.sha256(raw).hexdigest() != descriptor.get("sha256"):
            raise ValueError("Search-history artifact integrity mismatch")
        payload = json.loads(raw)["search_history_payload"]
    if payload is None:
        return None
    raw = gzip.decompress(base64.b64decode(payload))
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError("Search-history expanded size exceeded")
    histories = json.loads(raw)
    if not isinstance(histories, dict):
        raise ValueError("Search-history must be an object")
    return histories

def write_search_histories(data_root: Path, index: dict, histories: dict) -> dict:
    payload = base64.b64encode(gzip.compress(json.dumps(histories, separators=(",", ":"), allow_nan=False).encode(), mtime=0)).decode()
    raw = json.dumps({"search_history_payload": payload}, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    public_path = f"data/chart-analysis/search-history-{digest}.json"
    target = data_root / public_path.removeprefix("data/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    descriptor = {"path": public_path, "bytes": len(raw), "sha256": digest}
    index.pop("search_history_payload", None)
    index["search_history_artifact"] = descriptor
    return descriptor
