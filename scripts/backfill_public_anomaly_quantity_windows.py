"""Backfill 5/20-session short-sale quantities from sealed anomaly history.

This is a contract projection only. It does not call Kiwoom, change scores, or
rewrite the immutable point-in-time archive.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.anomaly.rest_snapshot_application import (
    validate_anomaly_scoring_snapshot,
    validate_anomaly_summary,
    write_anomaly_scoring_snapshot_atomic,
    write_anomaly_summary_atomic,
)


def _read_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError(f"anomaly payload must be an object: {path}")
    return payload


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        content = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        temporary.write_bytes(content.encode("utf-8"))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _update_public_manifest(data_root: Path, summary_path: Path) -> bool:
    manifest_path = data_root / "manifest.json"
    if not manifest_path.is_file():
        return False
    manifest = _read_object(manifest_path)
    artifact_hashes = manifest.get("artifact_hashes")
    if not isinstance(artifact_hashes, dict):
        raise ValueError("public manifest artifact hashes are invalid")
    content = summary_path.read_bytes()
    artifact_hashes["data/anomaly-summary.json"] = {
        "path": "data/anomaly-summary.json",
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    _write_json_atomic(manifest_path, manifest)
    return True


def _window_sum(history: list[dict[str, Any]], index: int, window: int) -> int | None:
    observed = [row.get("short_trade_qty") for row in history[max(0, index - window + 1) : index + 1]]
    if len(observed) != window or any(value is None for value in observed):
        return None
    quantities = [int(value) for value in observed]
    if any(value < 0 for value in quantities):
        raise ValueError("short-sale quantity cannot be negative")
    return sum(quantities)


def backfill_quantity_windows(
    scoring: dict[str, Any],
    summary: dict[str, Any],
) -> dict[str, int]:
    scoring_snapshot = scoring.get("snapshot") or {}
    summary_snapshot = summary.get("snapshot") or {}
    identity_fields = ("snapshot_id", "as_of_date", "collected_at", "universe_fingerprint")
    if any(scoring_snapshot.get(field) != summary_snapshot.get(field) for field in identity_fields):
        raise ValueError("anomaly summary and scoring snapshot identities do not match")

    latest_by_code: dict[str, dict[str, Any]] = {}
    rows = scoring.get("rows")
    if not isinstance(rows, list):
        raise ValueError("anomaly scoring rows are invalid")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("anomaly scoring row is invalid")
        code = str(row.get("code") or "")
        history = row.get("history")
        if not isinstance(history, list) or any(not isinstance(item, dict) for item in history):
            raise ValueError(f"anomaly scoring history is invalid: {code}")
        dates = [str(item.get("date") or "") for item in history]
        if dates != sorted(dates) or len(dates) != len(set(dates)):
            raise ValueError(f"anomaly scoring history order is invalid: {code}")
        for index, item in enumerate(history):
            item["short_trade_qty_5d"] = _window_sum(history, index, 5)
            item["short_trade_qty_20d"] = _window_sum(history, index, 20)
        latest_by_code[code] = history[-1] if history else {}

    for section in ("short_pressure", "risk_pressure"):
        section_rows = summary.get(section)
        if not isinstance(section_rows, list):
            raise ValueError(f"anomaly summary section is invalid: {section}")
        for row in section_rows:
            if not isinstance(row, dict):
                raise ValueError(f"anomaly summary row is invalid: {section}")
            latest = latest_by_code.get(str(row.get("code") or ""), {})
            row["short_trade_qty_5d"] = latest.get("short_trade_qty_5d")
            row["short_trade_qty_20d"] = latest.get("short_trade_qty_20d")

    validate_anomaly_scoring_snapshot(scoring)
    expected_count = int(summary_snapshot.get("universe_count") or 0)
    validate_anomaly_summary(
        summary,
        expected_universe_count=expected_count,
        min_short_coverage_ratio=0.90,
    )
    risk_rows = summary.get("risk_pressure") or []
    return {
        "scoring_rows": len(rows),
        "risk_rows": len(risk_rows),
        "quantity_5d_rows": sum(row.get("short_trade_qty_5d") is not None for row in risk_rows),
        "quantity_20d_rows": sum(row.get("short_trade_qty_20d") is not None for row in risk_rows),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.project_root.resolve()
    scoring_path = root / "cache" / "anomaly_scoring_latest.json"
    summary_path = root / "cache" / "public_anomaly_summary.json"
    public_path = root / "public-web" / "public" / "data" / "anomaly-summary.json"
    scoring = _read_object(scoring_path)
    summary = _read_object(summary_path)
    result = backfill_quantity_windows(scoring, summary)
    write_anomaly_scoring_snapshot_atomic(scoring_path, scoring)
    write_anomaly_summary_atomic(summary_path, summary)
    _write_json_atomic(public_path, summary)
    manifest_updated = _update_public_manifest(public_path.parent, public_path)
    print(
        json.dumps(
            {"ok": True, "manifest_updated": manifest_updated, **result},
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
