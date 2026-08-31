from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("kiwom_rs_lead_lag_public_api", ROOT / "platform" / "api" / "public_api.py")
assert SPEC is not None and SPEC.loader is not None
public_api = module_from_spec(SPEC)
SPEC.loader.exec_module(public_api)


def _payload(codes: list[str]) -> dict:
    fingerprint = hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()
    formula = hashlib.sha256(b"industry_lead_lag_v1").hexdigest()
    return {
        "schema_version": 1,
        "analysis_model_version": "industry_lead_lag_v1",
        "status": "ready",
        "as_of_date": "2026-08-31",
        "source_snapshot_scanned_at": "2026-08-31T16:00:00+09:00",
        "universe_fingerprint": fingerprint,
        "formula_fingerprint": formula,
        "default_weights": {},
        "industries": [{"industry_key": "semiconductor", "industry_label": "반도체"}],
        "score_inputs": {"leaders": [], "pairs": []},
        "industry_details": {
            "semiconductor": {"industry_key": "semiconductor", "leaders": [], "followers": []}
        },
    }


def test_public_rs_analysis_preserves_manifest_detail_split(tmp_path, monkeypatch):
    codes = ["000001", "000002", "000003"]
    path = tmp_path / "latest_rs_analysis.json"
    path.write_text(json.dumps(_payload(codes), ensure_ascii=False), encoding="utf-8")
    rows = [
        {"code": code, "scanned_at": "2026-08-31T16:00:00+09:00"}
        for code in codes
    ]
    monkeypatch.setattr(public_api, "_RS_LEAD_LAG_ANALYSIS_PATH", path)
    monkeypatch.setattr(public_api, "_public_scan_rows_from_snapshot", lambda: rows)

    manifest = public_api.rs_lead_lag_analysis()["data"]
    detail = public_api.rs_lead_lag_industry("semiconductor")["data"]

    assert "industry_details" not in manifest
    assert detail["industry_key"] == "semiconductor"


def test_public_rs_analysis_fails_closed_on_universe_mismatch(tmp_path, monkeypatch):
    path = tmp_path / "latest_rs_analysis.json"
    path.write_text(json.dumps(_payload(["000001", "000002", "000003"])), encoding="utf-8")
    monkeypatch.setattr(public_api, "_RS_LEAD_LAG_ANALYSIS_PATH", path)
    monkeypatch.setattr(
        public_api,
        "_public_scan_rows_from_snapshot",
        lambda: [{"code": "999999", "scanned_at": "2026-08-31T16:00:00+09:00"}],
    )

    with pytest.raises(public_api.ApiError, match="universe differs"):
        public_api.rs_lead_lag_analysis()


def test_static_analysis_export_preserves_saved_scores_and_autotrade_candidates(tmp_path):
    artifact_path = tmp_path / "latest_rs_analysis.json"
    artifact_path.write_text(
        json.dumps(_payload(["000001", "000002", "000003"]), ensure_ascii=False),
        encoding="utf-8",
    )
    data_root = tmp_path / "data"
    data_root.mkdir()
    scan_path = data_root / "scan-snapshot.json"
    autotrade_path = data_root / "autotrade-candidates.json"
    manifest_path = data_root / "manifest.json"
    scan_bytes = b'{"rows":[{"code":"000001","rs_score":77.25,"total_score":81.5}]}'
    autotrade_bytes = b'{"candidates":[{"code":"000001","score":88.0}]}'
    scan_path.write_bytes(scan_bytes)
    autotrade_path.write_bytes(autotrade_bytes)
    manifest_path.write_text(
        json.dumps({"artifact_hashes": {"data/scan-snapshot.json": {"path": "data/scan-snapshot.json"}}}),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "export_rs_lead_lag_static.py"),
            "--input",
            str(artifact_path),
            "--data-root",
            str(data_root),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert scan_path.read_bytes() == scan_bytes
    assert autotrade_path.read_bytes() == autotrade_bytes
    assert (data_root / "rs-analysis.json").is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert "data/scan-snapshot.json" in manifest["artifact_hashes"]
    assert "data/rs-analysis.json" in manifest["artifact_hashes"]
    assert "data/rs-analysis/semiconductor.json" in manifest["artifact_hashes"]


def test_site_harness_keeps_the_new_rs_contract_and_blocks_legacy_controls():
    source = (ROOT / "scripts" / "verify_kstock_public_site_browser.py").read_text(
        encoding="utf-8"
    )

    for token in (
        "def _verify_rs_lead_lag_surface(",
        'analysis.get("analysis_model_version") != "industry_lead_lag_v1"',
        'page.get_by_text("선행주·후행주 분석 데이터가 없습니다", exact=True)',
        '"선행주 최대 3개"',
        '"선행주 종합"',
        '"현재 RS"',
        '"확인 후행주"',
        '"선행주→후행주"',
        '"후행주 기회"',
        '"최적 시차"',
        '"과거 관계"',
        '"aria-pressed"',
        '"independent_lower_table"',
        '"rs_lead_lag_surface"',
    ):
        assert token in source
    assert 'input[aria-label="20일 수익률 격차"]' not in source
    assert 'input[aria-label="일간수익률 상관"]' not in source
    assert 'has_text="RS 산식"' not in source

    quality_source = (ROOT / "scripts" / "verify_public_data_quality.py").read_text(
        encoding="utf-8"
    )
    for token in (
        'payload.get("industry_taxonomy_version") != "rs_industry_taxonomy_v2"',
        'float(coverage_ratio) < 0.95',
        'minimum_industry_size < 5',
        'analysis_count + len(excluded) != source_count',
    ):
        assert token in quality_source
