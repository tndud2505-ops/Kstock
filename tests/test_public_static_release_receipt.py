from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts.public_static_release_receipt import verify_receipt, write_receipt


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _static_tree(root: Path) -> None:
    codes = ["000001", "000002", "000003"]
    import hashlib

    fingerprint = hashlib.sha256("\n".join(codes).encode("ascii")).hexdigest()
    _write_json(root / "scan-snapshot.json", {"rows": [{"code": code} for code in codes]})
    _write_json(
        root / "anomaly-summary.json",
        {
            "snapshot": {
                "snapshot_id": "snapshot-1",
                "as_of_date": "2026-07-31",
                "universe_count": len(codes),
                "universe_fingerprint": fingerprint,
            }
        },
    )
    for name in (
        "candidate-weight-policy.json",
        "longterm-evidence.json",
        "longterm-summary.json",
        "longterm-taxonomy.json",
        "longterm-theme-map.json",
        "parameter-defaults.json",
        "shortterm-simulation-summary.json",
    ):
        _write_json(root / name, {"fixture": name})
    for code in codes:
        _write_json(root / "stocks" / f"{code}.json", {"code": code, "close": 1000})
        _write_json(root / "stocks" / f"{code}-chart.json", {"code": code, "rows": []})
    replay_path = root / "simulation" / "shortterm-replay-aaaaaaaaaaaaaaaa.json"
    _write_json(replay_path, {"schema_version": 5, "base_id": "a" * 64})

    def descriptor(path: Path) -> dict[str, object]:
        import hashlib

        return {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }

    _write_json(
        root / "manifest.json",
        {
            "simulation_replay": {
                "path": "data/simulation/shortterm-replay-aaaaaaaaaaaaaaaa.json",
                **descriptor(replay_path),
            },
            "stock_exports": [
                {
                    "code": code,
                    "detail": f"data/stocks/{code}.json",
                    "chart": f"data/stocks/{code}-chart.json",
                    "detail_bytes": descriptor(root / "stocks" / f"{code}.json")["bytes"],
                    "detail_sha256": descriptor(root / "stocks" / f"{code}.json")["sha256"],
                    "chart_bytes": descriptor(root / "stocks" / f"{code}-chart.json")["bytes"],
                    "chart_sha256": descriptor(root / "stocks" / f"{code}-chart.json")["sha256"],
                }
                for code in codes
            ],
        },
    )


def test_static_release_receipt_verifies_an_exact_copied_tree(tmp_path: Path) -> None:
    source = tmp_path / "source"
    dist = tmp_path / "dist"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)

    written = write_receipt(source, receipt)
    shutil.copytree(source, dist)
    observed = verify_receipt(dist, receipt)

    assert written["file_count"] == 17
    assert observed["tree_sha256"] == written["tree_sha256"]
    assert observed["universe_count"] == 3


def test_static_release_receipt_rejects_any_file_change_or_membership_drift(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    write_receipt(source, receipt)

    _write_json(source / "stocks" / "000002.json", {"code": "000002", "close": 1001})
    with pytest.raises(RuntimeError, match="hash mismatch|receipt mismatch"):
        verify_receipt(source, receipt)


def test_static_release_receipt_rejects_anomaly_scanner_fingerprint_mismatch(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    anomaly = json.loads((source / "anomaly-summary.json").read_text(encoding="utf-8"))
    anomaly["snapshot"]["universe_fingerprint"] = "0" * 64
    _write_json(source / "anomaly-summary.json", anomaly)

    with pytest.raises(RuntimeError, match="anomaly fingerprint"):
        write_receipt(source, receipt)


def test_static_release_receipt_rejects_symbolic_links(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    outside = tmp_path / "outside.json"
    outside.write_text('{"secret": true}', encoding="utf-8")
    link = source / "stocks" / "linked.json"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symbolic links are unavailable for this test user")

    with pytest.raises(RuntimeError, match="symbolic links"):
        write_receipt(source, receipt)


def test_static_release_receipt_rejects_unexpected_publishable_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    (source / "secret.txt").write_text("must not publish", encoding="utf-8")

    with pytest.raises(RuntimeError, match="file inventory mismatch"):
        write_receipt(source, receipt)


def test_static_release_receipt_rejects_manifest_path_or_duplicate_drift(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["stock_exports"][0]["detail"] = "data/stocks/wrong.json"
    _write_json(manifest_path, manifest)
    with pytest.raises(RuntimeError, match="detail path"):
        write_receipt(source, receipt)

    _static_tree(source)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["stock_exports"].append(dict(manifest["stock_exports"][0]))
    _write_json(manifest_path, manifest)
    with pytest.raises(RuntimeError, match="duplicate"):
        write_receipt(source, receipt)
