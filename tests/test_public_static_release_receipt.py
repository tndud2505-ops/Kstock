from __future__ import annotations

import json
import gzip
import shutil
from pathlib import Path

import pytest

from scripts.public_static_release_receipt import verify_receipt, write_receipt
from scripts.package_public_simulation_replay import package_replay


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


def _make_partial_tree(root: Path, accepted_codes: list[str]) -> None:
    _static_tree(root)
    source_codes = ["000001", "000002", "000003"]
    accepted = set(accepted_codes)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["stock_exports"] = [
        row for row in manifest["stock_exports"] if row["code"] in accepted
    ]
    manifest["partial_release"] = {
        "policy": "partial-stock-release-v1",
        "status": "complete" if len(accepted) == len(source_codes) else "partial",
        "source_count": len(source_codes),
        "accepted_count": len(accepted),
        "rejected_count": len(source_codes) - len(accepted),
        "coverage_ratio": round(len(accepted) / len(source_codes), 8),
        "minimum_coverage_ratio": 0.0,
        "rejected": [
            {"code": code, "reason": "fixture_quarantine"}
            for code in source_codes
            if code not in accepted
        ],
    }
    _write_json(manifest_path, manifest)
    for code in source_codes:
        if code not in accepted:
            (root / "stocks" / f"{code}.json").unlink()
            (root / "stocks" / f"{code}-chart.json").unlink()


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


def test_static_release_receipt_accepts_declared_partial_stock_subset(tmp_path: Path) -> None:
    source = tmp_path / "source"
    dist = tmp_path / "dist"
    receipt = tmp_path / "receipt.json"
    _make_partial_tree(source, ["000001", "000002"])

    written = write_receipt(source, receipt)
    shutil.copytree(source, dist)
    observed = verify_receipt(dist, receipt)

    assert written["file_count"] == 15
    assert observed["universe_count"] == 3
    assert observed["tree_sha256"] == written["tree_sha256"]


def test_static_release_receipt_preserves_scanner_order_for_rejection_metadata(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _make_partial_tree(source, ["000001"])
    scan_path = source / "scan-snapshot.json"
    _write_json(
        scan_path,
        {"rows": [{"code": code} for code in ("000003", "000001", "000002")]},
    )
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["partial_release"]["rejected"] = [
        {"code": "000003", "reason": "fixture_quarantine"},
        {"code": "000002", "reason": "fixture_quarantine"},
    ]
    _write_json(manifest_path, manifest)

    observed = write_receipt(source, receipt)

    assert observed["universe_count"] == 3


def test_static_release_receipt_rejects_zero_accepted_stock_subset(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _make_partial_tree(source, [])

    with pytest.raises(RuntimeError, match="zero accepted stocks"):
        write_receipt(source, receipt)


def test_static_release_receipt_rejects_accepted_code_outside_scanner_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["stock_exports"][0]["code"] = "999999"
    _write_json(manifest_path, manifest)

    with pytest.raises(RuntimeError, match="outside source universe"):
        write_receipt(source, receipt)


def test_static_release_receipt_rejects_partial_metadata_drift(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _make_partial_tree(source, ["000001", "000002"])
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["partial_release"]["accepted_count"] = 3
    _write_json(manifest_path, manifest)

    with pytest.raises(RuntimeError, match="partial release metadata mismatch"):
        write_receipt(source, receipt)


def test_static_release_receipt_rejects_undeclared_or_missing_partial_stock_file(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _make_partial_tree(source, ["000001", "000002"])

    _write_json(source / "stocks" / "000003.json", {"code": "000003"})
    with pytest.raises(RuntimeError, match="file inventory mismatch"):
        write_receipt(source, receipt)

    (source / "stocks" / "000003.json").unlink()
    (source / "stocks" / "000002.json").unlink()
    with pytest.raises(RuntimeError, match="stock artifact is missing"):
        write_receipt(source, receipt)


def test_static_release_receipt_rejects_private_field_in_accepted_partial_file(
    tmp_path: Path,
) -> None:
    import hashlib

    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _make_partial_tree(source, ["000001", "000002"])
    detail_path = source / "stocks" / "000001.json"
    _write_json(detail_path, {"code": "000001", "account_no": "123-456"})
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    export = next(row for row in manifest["stock_exports"] if row["code"] == "000001")
    export["detail_bytes"] = detail_path.stat().st_size
    export["detail_sha256"] = hashlib.sha256(detail_path.read_bytes()).hexdigest()
    _write_json(manifest_path, manifest)

    with pytest.raises(RuntimeError, match="private trading field"):
        write_receipt(source, receipt)


def test_static_release_receipt_accepts_exact_partitioned_simulation_set(
    tmp_path: Path,
) -> None:
    import hashlib

    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    (source / "simulation" / "shortterm-replay-aaaaaaaaaaaaaaaa.json").unlink()
    set_id = "b" * 64
    object_paths = [
        f"simulation/feature-tape-sets/{set_id}/manifest.json",
        f"simulation/feature-tape-sets/{set_id}/partitions/part-0000/blocks/block-0000.bin.gz",
    ]
    objects = []
    for index, relative in enumerate(object_paths):
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"sealed-{index}".encode("ascii"))
        objects.append(
            {
                "relative_path": relative.split(f"{set_id}/", 1)[1],
                "path": f"data/{relative}",
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("simulation_replay")
    manifest["simulation_feature_tape_set"] = {
        "schema_version": "public-shortterm-feature-tape-set-v1",
        "public_simulation_only": True,
        "orders_authorized": False,
        "objects": objects,
    }
    _write_json(manifest_path, manifest)

    written = write_receipt(source, receipt)
    observed = verify_receipt(source, receipt)

    assert written["file_count"] == 18
    assert observed["tree_sha256"] == written["tree_sha256"]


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


def test_cache_only_packaging_gzips_oversized_replay_and_reseals_tree(tmp_path: Path) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    replay_path = source / "simulation" / "shortterm-replay-aaaaaaaaaaaaaaaa.json"
    _write_json(
        replay_path,
        {"schema_version": 5, "base_id": "a" * 64, "padding": "x" * 10_000},
    )
    import hashlib

    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    public_path = "data/simulation/shortterm-replay-aaaaaaaaaaaaaaaa.json"
    descriptor = {
        "path": public_path,
        "bytes": replay_path.stat().st_size,
        "sha256": hashlib.sha256(replay_path.read_bytes()).hexdigest(),
    }
    manifest["simulation_replay"].update(descriptor)
    manifest["artifact_hashes"] = {public_path: descriptor}
    _write_json(manifest_path, manifest)
    write_receipt(source, receipt)

    result = package_replay(data_root=source, receipt_path=receipt, max_bytes=512)

    assert result["changed"] is True
    assert result["encoding"] == "gzip"
    assert result["bytes"] < 512
    assert not replay_path.exists()
    gzip_path = replay_path.with_suffix(".json.gz")
    assert gzip_path.is_file()
    assert json.loads(gzip.decompress(gzip_path.read_bytes()))["base_id"] == "a" * 64
    packaged_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert packaged_manifest["simulation_replay"]["path"].endswith(".json.gz")
    assert packaged_manifest["simulation_replay"]["encoding"] == "gzip"
    assert set(packaged_manifest["artifact_hashes"]) == {
        "data/simulation/shortterm-replay-aaaaaaaaaaaaaaaa.json.gz"
    }
    verify_receipt(source, receipt)


def test_static_release_receipt_rejects_artifact_over_public_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)
    monkeypatch.setattr("scripts.public_static_release_receipt.PUBLIC_ARTIFACT_MAX_BYTES", 10)

    with pytest.raises(RuntimeError, match="per-file limit"):
        write_receipt(source, receipt)
