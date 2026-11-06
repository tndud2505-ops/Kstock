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
    _write_json(root / "scan-snapshot.json", {
        "snapshot": {"scanned_at": "2026-07-31T16:00:00+09:00"},
        "rows": [{"code": code} for code in codes],
    })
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
        "longterm-evidence.json",
        "longterm-summary.json",
        "longterm-taxonomy.json",
        "longterm-theme-map.json",
        "parameter-defaults.json",
    ):
        _write_json(root / name, {"fixture": name})
    for code in codes:
        _write_json(root / "stocks" / f"{code}.json", {"code": code, "close": 1000})
        _write_json(root / "stocks" / f"{code}-chart.json", {"code": code, "candles": []})
    def descriptor(path: Path) -> dict[str, object]:
        import hashlib

        return {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }

    _write_json(
        root / "manifest.json",
        {
            "public_simulation_removed": True,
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


@pytest.mark.parametrize("lane", ["fundamentals", "financials"])
def test_company_information_is_optional_but_sealed_and_public_only(tmp_path: Path, lane: str) -> None:
    import hashlib
    from importlib import import_module
    project = getattr(import_module(f"domains.market_data.public_company_{lane}"), f"project_public_company_{lane}")

    source = tmp_path / "source"
    _static_tree(source)
    company_path = source / f"company-{lane}.json"
    _write_json(company_path, project(None, ["000001", "000002", "000003"]))
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    def update_descriptor():
        raw = company_path.read_bytes()
        manifest.setdefault("artifact_hashes", {})[f"data/company-{lane}.json"] = {
            "path": f"data/company-{lane}.json", "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        }
        _write_json(manifest_path, manifest)
    update_descriptor()
    receipt = tmp_path / "receipt.json"
    write_receipt(source, receipt)
    verify_receipt(source, receipt)

    payload = json.loads(company_path.read_text(encoding="utf-8"))
    payload["stocks"]["000001"]["account_no"] = "must-not-publish"
    _write_json(company_path, payload)
    update_descriptor()
    with pytest.raises((RuntimeError, ValueError)):
        write_receipt(source, tmp_path / "unsafe-receipt.json")


def test_static_release_receipt_verifies_an_exact_copied_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "source"
    dist = tmp_path / "dist"
    receipt = tmp_path / "receipt.json"
    _static_tree(source)

    written = write_receipt(source, receipt)
    shutil.copytree(source, dist)
    def unexpected_recalculation(*args, **kwargs):
        raise AssertionError("copy verification must not rerun chart calculations")
    monkeypatch.setattr("scripts.public_static_release_receipt.build_receipt", unexpected_recalculation)
    observed = verify_receipt(dist, receipt)

    assert written["file_count"] == 14
    assert observed["tree_sha256"] == written["tree_sha256"]
    assert observed["universe_count"] == 3


@pytest.mark.parametrize("field", ["universe_count", "universe_fingerprint", "anomaly_snapshot_id",
                                  "anomaly_as_of_date", "file_count", "tree_sha256", "unsafe_path", "duplicate_path"])
def test_static_copy_verification_rejects_receipt_identity_or_inventory_tampering(tmp_path: Path, field: str) -> None:
    source, receipt = tmp_path / "source", tmp_path / "receipt.json"
    _static_tree(source)
    expected = write_receipt(source, receipt)
    if field == "unsafe_path":
        expected["files"][0]["path"] = "../outside.json"
    elif field == "duplicate_path":
        expected["files"].append(dict(expected["files"][0]))
    else:
        expected[field] = "tampered"
    _write_json(receipt, expected)
    with pytest.raises(RuntimeError, match="receipt mismatch"):
        verify_receipt(source, receipt)


def test_static_copy_verification_keeps_private_boundary_even_with_rewritten_hashes(tmp_path: Path) -> None:
    import hashlib
    source, receipt = tmp_path / "source", tmp_path / "receipt.json"
    _static_tree(source)
    expected = write_receipt(source, receipt)
    _write_json(source / "stocks/000001.json", {"code": "000001", "account_no": "never-public"})
    tree = hashlib.sha256()
    for row in expected["files"]:
        raw = (source / row["path"]).read_bytes()
        row.update(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        tree.update(f"{row['path']}\0{row['size']}\0{row['sha256']}\n".encode())
    expected["tree_sha256"] = tree.hexdigest()
    _write_json(receipt, expected)
    with pytest.raises(RuntimeError, match="private trading field"):
        verify_receipt(source, receipt)


def _add_chart_analysis(root: Path) -> dict:
    from scripts.precompute_public_chart_analysis import precompute_chart_analysis

    analysis = precompute_chart_analysis(root)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["chart_analysis"] = analysis
    manifest["artifact_hashes"] = {"data/chart-analysis.json": analysis["descriptor"]}
    manifest["artifact_hashes"][analysis["search_history"]["path"]] = analysis["search_history"]
    _write_json(manifest_path, manifest)
    return analysis


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_static_release_receipt_seals_generated_analysis_with_partial_coverage(tmp_path: Path) -> None:
    source, dist, receipt = tmp_path / "source", tmp_path / "dist", tmp_path / "receipt.json"
    _make_partial_tree(source, ["000001", "000002"])
    analysis = _add_chart_analysis(source)

    written = write_receipt(source, receipt)
    shutil.copytree(source, dist)
    assert verify_receipt(dist, receipt)["tree_sha256"] == written["tree_sha256"]
    paths = {row["path"] for row in written["files"]}
    assert "chart-analysis.json" in paths
    assert all(row["path"].removeprefix("data/") in paths for row in analysis["details"])
    assert analysis["receipt"]["unavailable"] == 1


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
@pytest.mark.parametrize("damage", ["missing", "tampered", "undeclared", "unsafe_path", "index_hash", "private"])
def test_static_release_receipt_rejects_damaged_analysis(tmp_path: Path, damage: str) -> None:
    import hashlib

    source, receipt = tmp_path / "source", tmp_path / "receipt.json"
    _static_tree(source)
    analysis = _add_chart_analysis(source)
    detail = source / analysis["details"][0]["path"].removeprefix("data/")
    if damage == "missing":
        detail.unlink()
    elif damage == "tampered":
        detail.write_bytes(detail.read_bytes() + b" ")
    elif damage == "undeclared":
        _write_json(source / "chart-analysis" / "extra.json", {})
    else:
        manifest_path = source / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if damage == "unsafe_path":
            manifest["chart_analysis"]["details"][0]["path"] = "data/../outside.json"
        elif damage == "index_hash":
            manifest["chart_analysis"]["descriptor"]["sha256"] = "0" * 64
        else:
            index_path = source / "chart-analysis.json"
            index = json.loads(index_path.read_text(encoding="utf-8"))
            index["account_no"] = "private-fixture"
            _write_json(index_path, index)
            descriptor = {"path": "data/chart-analysis.json", "bytes": index_path.stat().st_size,
                          "sha256": hashlib.sha256(index_path.read_bytes()).hexdigest()}
            manifest["chart_analysis"]["descriptor"] = descriptor
            manifest["artifact_hashes"]["data/chart-analysis.json"] = descriptor
        _write_json(manifest_path, manifest)

    with pytest.raises(RuntimeError, match="chart analysis|inventory mismatch|private trading field"):
        write_receipt(source, receipt)


def test_static_release_receipt_accepts_declared_partial_stock_subset(tmp_path: Path) -> None:
    source = tmp_path / "source"
    dist = tmp_path / "dist"
    receipt = tmp_path / "receipt.json"
    _make_partial_tree(source, ["000001", "000002"])

    written = write_receipt(source, receipt)
    shutil.copytree(source, dist)
    observed = verify_receipt(dist, receipt)

    assert written["file_count"] == 12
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


@pytest.mark.parametrize("size", [24 * 1024 * 1024 + 1, 25 * 1024 * 1024, 25 * 1024 * 1024 + 1])
def test_public_download_and_receipt_share_pages_actual_file_boundary(tmp_path: Path, size: int) -> None:
    import hashlib
    from scripts.verify_public_data_quality import QualityError, _validate_artifact_descriptor

    source = tmp_path / "source"
    _static_tree(source)
    path = source / "longterm-evidence.json"
    prefix, suffix = b'{"note":"', b'"}\n'
    content = prefix + b"x" * (size - len(prefix) - len(suffix)) + suffix
    path.write_bytes(content)
    descriptor = {"path": "data/longterm-evidence.json", "bytes": size,
                  "sha256": hashlib.sha256(content).hexdigest()}
    if size <= 25 * 1024 * 1024:
        assert _validate_artifact_descriptor(source, descriptor) == path
        write_receipt(source, tmp_path / "receipt.json")
        # A legal size still requires the exact sealed content.
        descriptor["sha256"] = "0" * 64
        with pytest.raises(QualityError, match="SHA-256 mismatch"):
            _validate_artifact_descriptor(source, descriptor)
    else:
        with pytest.raises(QualityError, match="per-file limit"):
            _validate_artifact_descriptor(source, descriptor)
        with pytest.raises(RuntimeError, match="per-file limit"):
            write_receipt(source, tmp_path / "receipt.json")
