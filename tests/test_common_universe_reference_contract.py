from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ACTIVE_REFERENCE = ROOT / "data" / "tradable_core_reference_kr.json"
SCANNER_SNAPSHOT = ROOT / "public-web" / "public" / "data" / "scan-snapshot.json"


def test_active_reference_matches_current_scanner_membership() -> None:
    scan = json.loads(SCANNER_SNAPSHOT.read_text(encoding="utf-8-sig"))
    active = json.loads(ACTIVE_REFERENCE.read_text(encoding="utf-8-sig"))
    scan_codes = [str(row.get("code") or "") for row in scan.get("rows") or []]
    active_codes = [str(row.get("code") or "") for row in active]

    assert len(active_codes) == len(scan_codes)
    assert set(active_codes) == set(scan_codes)
    assert len(active_codes) == len(set(active_codes))

def test_daily_static_lanes_follow_current_membership_while_research_is_independent() -> None:
    data_root = ROOT / "public-web" / "public" / "data"
    scan = json.loads(SCANNER_SNAPSHOT.read_text(encoding="utf-8-sig"))
    scan_codes = [str(row.get("code") or "") for row in scan.get("rows") or []]
    expected_count = len(scan_codes)
    expected_set = set(scan_codes)
    expected_fingerprint = hashlib.sha256(
        "\n".join(sorted(expected_set)).encode("ascii")
    ).hexdigest()

    longterm = json.loads(
        (data_root / "longterm-summary.json").read_text(encoding="utf-8-sig")
    )
    longterm_codes = {
        str(row.get("code") or "") for row in longterm.get("candidates") or []
    }
    assert longterm_codes == expected_set

    anomaly = json.loads(
        (data_root / "anomaly-summary.json").read_text(encoding="utf-8-sig")
    )
    assert (
        int((anomaly.get("snapshot") or {}).get("universe_count") or 0)
        == expected_count
    )

    simulation = json.loads(
        (data_root / "shortterm-simulation-summary.json").read_text(encoding="utf-8-sig")
    )
    simulation_meta = simulation.get("meta") or {}
    assert int(simulation_meta.get("universe_count") or 0) == expected_count
    assert simulation_meta.get("membership_fingerprint") == expected_fingerprint

    policy = json.loads(
        (data_root / "candidate-weight-policy.json").read_text(encoding="utf-8-sig")
    )
    policy_meta = policy.get("meta") or {}
    assert int(policy_meta.get("universe_count") or 0) > 0
    assert len(str(policy_meta.get("membership_fingerprint") or "")) == 64
    assert policy.get("research_only") is True
    assert policy.get("live_authority") is False

    manifest = json.loads((data_root / "manifest.json").read_text(encoding="utf-8-sig"))
    manifest_codes = {
        str(row.get("code") or "") for row in manifest.get("stock_exports") or []
    }
    assert int(manifest.get("common_universe_count") or 0) == expected_count
    assert manifest_codes == expected_set


def test_production_paths_do_not_fix_the_active_universe_count() -> None:
    paths = (
        ROOT / "domains" / "universe" / "tradable_core.py",
        ROOT / "scripts" / "run_kstock_site_harness.ps1",
        ROOT / "scripts" / "build_public_pages_bundle.ps1",
        ROOT / "scripts" / "deploy_public_pages_bundle.ps1",
        ROOT / "scripts" / "run_rest_morning_pipeline.py",
        ROOT / "scripts" / "run_linux_morning_pipeline.py",
        ROOT / "scripts" / "export_public_pages_static_snapshots.py",
        ROOT / "platform" / "api" / "public_api.py",
        ROOT / "public_pages.deploy.env.example",
        ROOT / "deployment" / "public_pages.deploy.env.example",
        ROOT / "deployment" / "index.html",
        ROOT / "public-web" / "scripts" / "generate-route-shells.mjs",
        ROOT / "public-web" / "src" / "api" / "staticFallback.ts",
    )
    for path in paths:
        content = path.read_text(encoding="utf-8-sig")
        assert "948" not in content, f"fixed active-universe count remains in {path}"
        assert "946" not in content, f"observed active-universe count remains fixed in {path}"
        assert 'default=900' not in content, f"fixed minimum row count remains in {path}"
        assert "MIN_SCAN_ROWS=900" not in content, f"fixed minimum row count remains in {path}"
        assert "900..948" not in content, f"fixed active-universe range remains in {path}"
