from __future__ import annotations

import hashlib
import errno
import json
import importlib.util
import shutil
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pytest
import pandas as pd

from domains.risk.premarket_parameter_policy import build_public_parameter_defaults
from shared.analysis.chart_factors import SCORE_MODEL_VERSION
from tests.chart_factor_fixtures import factor_fields


ROOT = Path(__file__).resolve().parents[1]
EXPORT_SCRIPT = ROOT / "scripts" / "export_public_pages_static_snapshots.ps1"
REFRESH_SCRIPT = ROOT / "scripts" / "refresh_public_web_static_data.ps1"
BUILD_SCRIPT = ROOT / "scripts" / "build_public_pages_bundle.ps1"
DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_bundle.ps1"
ENV_DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_from_env.ps1"
DAILY_DEPLOY_SCRIPT = ROOT / "scripts" / "daily_public_pages_deploy.ps1"
PYTHON_EXPORT_SCRIPT = ROOT / "scripts" / "export_public_pages_static_snapshots.py"
QUICK_TUNNEL_DEPLOY_SCRIPT = ROOT / "scripts" / "deploy_public_pages_quick_tunnel.ps1"
ENV_EXAMPLE = ROOT / "public_pages.deploy.env.example"
PACKAGE_JSON = ROOT / "public-web" / "package.json"
ROUTE_GENERATOR = ROOT / "public-web" / "scripts" / "generate-route-shells.mjs"
ADSENSE_APPLY_SCRIPT = ROOT / "public-web" / "scripts" / "apply-adsense-artifacts.mjs"
ADSENSE_APPLY_WRAPPER = ROOT / "scripts" / "apply_public_pages_adsense_from_env.ps1"
VALIDATOR = ROOT / ".workbench" / "sites" / "kiwom-public-web" / "validators" / "validate_public_web_service.ps1"


def _iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def test_indicator_history_keeps_displayed_window_and_short_sources():
    from scripts.public_chart_history import with_indicator_history
    bars = [{"date": str(i)} for i in range(420)]
    chart = with_indicator_history({"candles": bars, "period": 420}, 120)
    assert chart["candles"] == bars[-120:]
    assert chart["indicator_history"] == bars[:300]
    assert chart["period"] == 120
    short = with_indicator_history({"candles": bars[:25]}, 120)
    assert short["candles"] == bars[:25] and short["indicator_history"] == []


def test_indicator_history_rejects_adjusted_overlap_but_keeps_latest_snapshot():
    from scripts.backfill_public_chart_history import aligned_history
    bars = [{"date": str(i), "open": 10, "high": 12, "low": 9, "close": 11, "volume": 100} for i in range(1, 7)]
    published = [dict(bar) for bar in bars[3:]]
    published[-1]["volume"] = 50  # A captured intraday final session is not reused as history.
    assert aligned_history(published, bars) == bars[:3]
    published[0]["close"] = 9
    with pytest.raises(ValueError, match="OHLCV mismatch"):
        aligned_history(published, bars)


def test_static_export_passes_project_daily_cache_to_chart_precompute() -> None:
    text = PYTHON_EXPORT_SCRIPT.read_text(encoding="utf-8")
    start = text.index("chart_analysis = precompute_chart_analysis(")
    end = text.index("generated_at =", start)
    assert 'daily_cache_root=project_root / "cache" / "daily"' in text[start:end]


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


@pytest.mark.parametrize("column,unit", [("trade_value", 1_000_000), ("trading_value", 1), ("거래대금", 1)])
def test_public_turnover_units_and_exact_saved_twenty_session_window(tmp_path: Path, column: str, unit: int) -> None:
    from scripts.public_daily_trade_values import enrich_public_longterm_trade_values

    cache = tmp_path / "daily"
    cache.mkdir()
    dates = pd.bdate_range("2026-09-01", periods=24).strftime("%Y-%m-%d").tolist()
    # A missing old row cannot affect the saved window; later rows cannot enter it.
    frame = pd.DataFrame({"date": dates, column: [None, *[i * 1_000_000 / unit for i in range(1, 24)]]})
    frame.sample(frac=1, random_state=7).to_pickle(cache / "005930.pkl")
    candidate = {"code": "005930", "avg_trading_value_20": None, "longterm_score": 71.25,
                 "liquidity_risk_score": 84, "has_average_trading_value": False}
    summary = {"candidates": [candidate]}
    before = {key: value for key, value in candidate.items() if key != "avg_trading_value_20"}
    receipt = enrich_public_longterm_trade_values(
        summary, source_by_code={"005930": {"price_as_of_date": dates[21]}}, daily_cache_dir=cache,
    )
    assert candidate["avg_trading_value_20"] == 11_500_000
    assert {key: value for key, value in candidate.items() if key != "avg_trading_value_20"} == before
    assert receipt == {"observed": 1, "missing": 0}

    frame.loc[20, column] = None
    frame.to_pickle(cache / "005930.pkl")
    enrich_public_longterm_trade_values(summary, source_by_code={"005930": {"price_as_of_date": dates[21]}}, daily_cache_dir=cache)
    assert candidate["avg_trading_value_20"] is None  # No backfill from outside the 20-session window.

    frame.loc[20, column] = 20_000_000 / unit
    duplicate = pd.concat([frame, pd.DataFrame({"date": [dates[20]], column: [999_000_000 / unit]})], ignore_index=True)
    for rows in (duplicate, duplicate.iloc[::-1]):
        rows.to_pickle(cache / "005930.pkl")
        enrich_public_longterm_trade_values(summary, source_by_code={"005930": {"price_as_of_date": dates[21]}}, daily_cache_dir=cache)
        assert candidate["avg_trading_value_20"] is None


def test_public_turnover_prefers_existing_won_and_retains_missing_evidence(tmp_path: Path) -> None:
    from scripts.public_daily_trade_values import daily_trade_values_krw, enrich_public_longterm_trade_values

    mixed = pd.DataFrame({"trading_value": [2_500_000, None, float("inf"), 0, True],
                          "trade_value": [99, "3,000", None, 99, float("nan")]})
    assert daily_trade_values_krw(mixed) == [2_500_000, 3_000_000_000, None, 0, None]
    summary = {"candidates": [{"code": "005930", "avg_trading_value_20": 0}]}
    for content in (None, b"broken pickle"):
        if content is not None:
            (tmp_path / "005930.pkl").write_bytes(content)
        enrich_public_longterm_trade_values(summary, source_by_code={"005930": {"price_as_of_date": "2026-11-05"}}, daily_cache_dir=tmp_path)
        assert summary["candidates"][0]["avg_trading_value_20"] is None


@pytest.mark.parametrize("legacy_ratio", [None, 0.01])
def test_public_short_value_ratio_uses_real_cached_units_and_sealed_observation_date(tmp_path: Path, legacy_ratio: float | None) -> None:
    from copy import deepcopy
    from scripts.public_daily_trade_values import enrich_public_anomaly_trade_values

    # Read-only production cache sample: Samsung, 2026-11-05, ka10081 millions.
    pd.DataFrame({"date": ["20261106", "20261104", "2026-11-05", "bad"],
                  "trade_value": [6_706_958, 4_802_353, 5_038_715, 1]}).to_pickle(tmp_path / "005930.pkl")
    meta = {"snapshot_id": "same-seal", "universe_fingerprint": "same-universe", "as_of_date": "2026-11-06"}
    latest = {"date": "2026-11-05", "short_trade_value_krw": 132_482_766_000, "short_trade_value_ratio": None}
    scoring = {"snapshot": dict(meta), "rows": [{"code": "005930", "history": [latest]}]}
    row = {"code": "005930", **{key: value for key, value in latest.items() if key != "date"},
           "short_trade_value_ratio": legacy_ratio, "anomaly_risk_score": 37.5,
           "anomaly_risk_coverage_ratio": 0.8725, "anomaly_risk_confidence": "high",
           "risk_policy_version": "short-value-loan-composite-risk-v3",
           "short_trade_ratio": 20, "short_trade_ratio_5d": 15, "short_trade_ratio_20d": 12,
           "short_trade_value_40d_multiple": 3, "loan_change_5d_pct": 25}
    summary = {"snapshot": dict(meta), **{section: [deepcopy(row)] for section in ("risk_pressure", "short_pressure", "loan_pressure")}}
    for section in ("risk_pressure", "short_pressure", "loan_pressure"):
        summary[section][0]["history"] = [{**deepcopy(row), "date": latest["date"]}]
    original_summary = deepcopy(summary)
    original_scoring = deepcopy(scoring)
    receipt = enrich_public_anomaly_trade_values(summary, scoring_snapshot=scoring, daily_cache_dir=tmp_path)
    for section in ("risk_pressure", "short_pressure", "loan_pressure"):
        projected = summary[section][0]
        assert projected["observed_short_trade_value_ratio_pct"] == 2.63  # 132,482,766,000 / 5,038,715,000,000 * 100
        assert projected["short_trade_value_ratio"] == legacy_ratio
        assert projected["anomaly_risk_score"] == 37.5
        assert projected["anomaly_risk_coverage_ratio"] == 0.8725
        assert projected["anomaly_risk_confidence"] == "high"
        assert projected["history"][0]["observed_short_trade_value_ratio_pct"] == 2.63

    def without_display_observation(value):
        if isinstance(value, dict):
            return {key: without_display_observation(item) for key, item in value.items()
                    if key != "observed_short_trade_value_ratio_pct"}
        if isinstance(value, list):
            return [without_display_observation(item) for item in value]
        return value

    # Preserve EVERY original field, including absence/null and all history
    # scoring inputs, rather than checking only serialized risk-score outputs.
    assert without_display_observation(summary) == original_summary
    observations = lambda payload: [item for section in ("risk_pressure", "short_pressure", "loan_pressure")
                                    for row in payload[section] for item in (row, *row["history"])]
    scorer_uri = (ROOT / "ui-shared/utils/anomalySimulationSettings.ts").as_uri()
    script = (
        "import {readFileSync} from 'node:fs';"
        f"import {{computePublicAnomalyPenaltyMetrics,DEFAULT_ANOMALY_SIMULATION_SETTINGS}} from {json.dumps(scorer_uri)};"
        "const groups=JSON.parse(readFileSync(0,'utf8'));"
        "console.log(JSON.stringify(groups.map(rows=>rows.map(row=>computePublicAnomalyPenaltyMetrics(row,DEFAULT_ANOMALY_SIMULATION_SETTINGS)))));"
    )
    result = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", script],
                            input=json.dumps([observations(original_summary), observations(summary)]),
                            capture_output=True, text=True, encoding="utf-8", timeout=20, check=False, cwd=ROOT)
    assert result.returncode == 0, result.stderr
    before_metrics, after_metrics = json.loads(result.stdout)
    assert before_metrics == after_metrics  # Actual browser risk, penalty, coverage and confidence.
    assert scoring == original_scoring and summary["snapshot"] == meta
    assert receipt["matched_scoring_snapshot"] is True

    scoring["snapshot"]["snapshot_id"] = "another-seal"
    enrich_public_anomaly_trade_values(summary, scoring_snapshot=scoring, daily_cache_dir=tmp_path)
    assert summary["short_pressure"][0]["observed_short_trade_value_ratio_pct"] is None
    assert without_display_observation(summary) == original_summary


@pytest.mark.parametrize("turnover", [None, 0, float("inf"), -1])
def test_public_short_value_ratio_keeps_null_when_denominator_unverified(tmp_path: Path, turnover: float | None) -> None:
    from scripts.public_daily_trade_values import enrich_public_anomaly_trade_values

    # Only another day's positive value exists, never carry it forward.
    pd.DataFrame({"date": ["20261104", "20261105"], "trading_value": [1_000_000, turnover]}).to_pickle(tmp_path / "005930.pkl")
    summary = {"snapshot": {"as_of_date": "2026-11-05"},
               "risk_pressure": [{"code": "005930", "date": "2026-11-05", "short_trade_value_krw": 2_000_000,
                                  "short_trade_value_ratio": None, "anomaly_risk_score": 17.25}]}
    enrich_public_anomaly_trade_values(summary, scoring_snapshot=None, daily_cache_dir=tmp_path)
    assert summary["risk_pressure"][0]["observed_short_trade_value_ratio_pct"] is None
    assert summary["risk_pressure"][0]["short_trade_value_ratio"] is None
    assert summary["risk_pressure"][0]["anomaly_risk_score"] == 17.25


def test_company_export_projects_cache_without_leaking_nonaccepted_or_private_fields(tmp_path: Path) -> None:
    from scripts.export_public_pages_static_snapshots import _export_company_fundamentals

    cached = {"schema_version": 1, "source": "kiwoom_rest_ka10001", "updated_at": _iso_now(), "stocks": {
        "000001": {"code": "000001", "name": "one", "market_cap_krw": 1200000000,
                   "per": 0, "pbr": None, "roe": -3.5, "collected_at": _iso_now(), "status": "observed",
                   "account_no": "private"},
        "000002": {"code": "000002", "name": "not accepted", "per": 10},
    }}
    _write_json(tmp_path / "cache" / "public_company_fundamentals.json", cached)
    staging = tmp_path / "stage"
    staging.mkdir()
    descriptor = _export_company_fundamentals(tmp_path, staging, tmp_path / "old", ["000001", "000003"])
    raw = (staging / "company-fundamentals.json").read_bytes()
    payload = json.loads(raw)
    assert set(payload["stocks"]) == {"000001", "000003"}
    assert b"account_no" not in raw and b"private" not in raw
    assert payload["stocks"]["000001"]["roe"] == -3.5
    assert payload["stocks"]["000001"]["per"] == 0
    assert payload["stocks"]["000003"]["per"] is None
    assert descriptor["sha256"] == hashlib.sha256(raw).hexdigest()


def _file_descriptor(path: Path, public_path: str) -> dict[str, object]:
    return {
        "path": public_path,
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def test_financial_export_projects_only_accepted_codes_and_falls_back_to_previous(tmp_path: Path) -> None:
    from domains.market_data.public_company_financials import project_public_company_financials
    from scripts.export_public_pages_static_snapshots import _export_company_financials

    payload = project_public_company_financials(None, ["000001", "000002"])
    payload["stocks"]["000001"]["account_no"] = "private"
    previous, staging = tmp_path / "old", tmp_path / "stage"
    _write_json(previous / "company-financials.json", payload)
    # A damaged or wrong-source optional cache must not mask a previous artifact.
    _write_json(tmp_path / "cache/public_company_financials.json", {"source": "wrong", "stocks": {}})
    staging.mkdir()
    descriptor = _export_company_financials(tmp_path, staging, previous, ["000001", "000003"])
    raw = (staging / "company-financials.json").read_bytes()
    projected = json.loads(raw)
    assert set(projected["stocks"]) == {"000001", "000003"}
    assert b"account_no" not in raw and b"private" not in raw
    assert descriptor == _file_descriptor(staging / "company-financials.json", "data/company-financials.json")


def test_quality_validates_optional_financials_when_present_and_quarantine_reseals_subset(tmp_path: Path) -> None:
    from domains.market_data.public_company_financials import project_public_company_financials
    from scripts.verify_public_data_quality import QualityError, validate_public_data
    from scripts.quarantine_public_pages_dist import quarantine_dist

    dist = tmp_path / "dist"
    data_root = dist / "data"
    _write_static_fixture(data_root, candle_count=120)
    assert validate_public_data(data_root, expected_count=2)["ok"]
    path = data_root / "company-financials.json"
    _write_json(path, project_public_company_financials(None, ["000001", "000002"]))
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifact_hashes"]["data/company-financials.json"] = _file_descriptor(path, "data/company-financials.json")
    _write_json(manifest_path, manifest)
    assert validate_public_data(data_root, expected_count=2)["ok"]
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["stocks"]["000001"]["status"] = "stale"  # No daily staleness in report financials.
    _write_json(path, payload)
    _refresh_manifest_hashes(data_root)
    with pytest.raises(QualityError, match="financials contract"):
        validate_public_data(data_root, expected_count=2)
    _write_json(path, project_public_company_financials(None, ["000001", "000002"]))
    _refresh_manifest_hashes(data_root)
    report = tmp_path / "quality.json"
    _write_json(report, {"ok": True, "partial_release": {"accepted_count": 1, "accepted_codes": ["000001"]}})
    assert quarantine_dist(dist, report)["quarantined_count"] == 1
    assert set(json.loads(path.read_text(encoding="utf-8"))["stocks"]) == {"000001"}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["artifact_hashes"]["data/company-financials.json"] == _file_descriptor(path, "data/company-financials.json")


@pytest.mark.parametrize("bad_file", ["identity", "json", "utf8", "extra_field", "empty"])
def test_optional_disclosure_quality_seal_and_dist_quarantine_preserve_good_stocks(tmp_path: Path, bad_file: str) -> None:
    from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, build_public_disclosure_payload, write_disclosure_index
    from scripts.verify_public_data_quality import validate_public_data
    from scripts.public_static_release_receipt import write_receipt, verify_receipt
    from scripts.quarantine_public_pages_dist import quarantine_dist

    dist, report = tmp_path / "dist", tmp_path / "quality.json"
    root = dist / "data"
    _write_static_fixture(root, candle_count=120)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for code in ("000001", "000002"):
        path = root / "disclosures" / f"{code}.json"
        payload = build_public_disclosure_payload(code=code, name="company", rows=[], updated_at=_iso_now())
        if code == "000002" and bad_file == "identity":
            payload["code"] = "000001"
        if code == "000002" and bad_file == "extra_field":
            payload["evaluation"] = "unexpected"
        _write_json(path, payload)
        if code == "000002" and bad_file in ("json", "utf8", "empty"):
            path.write_bytes({"json": b"{broken", "utf8": b"\xff", "empty": b""}[bad_file])
    manifest["artifact_hashes"][DISCLOSURE_INDEX_PATH] = write_disclosure_index(root, ["data/disclosures/000001.json", "data/disclosures/000002.json"])
    _write_json(manifest_path, manifest)
    quality = validate_public_data(root, expected_count=2)
    assert quality["ok"] and quality["detail_count"] == 2
    assert quality["disclosures"]["accepted"] == ["data/disclosures/000001.json"]
    assert quality["disclosures"]["quarantined"] == [{"artifact": "data/disclosures/000002.json", "reason": "invalid_optional_disclosure_artifact"}]
    receipt = tmp_path / "source-receipt.json"
    sealed = write_receipt(root, receipt)
    verify_receipt(root, receipt)
    assert "disclosures/000002.json" in {item["path"] for item in sealed["files"]}
    assert "disclosures/index.json" in {item["path"] for item in sealed["files"]}
    _write_json(report, quality)
    result = quarantine_dist(dist, report)
    assert result["quarantined_count"] == 0 and result["accepted_count"] == 2
    assert result["removed_files"] == ["data/disclosures/000002.json"]
    assert (root / "disclosures/000001.json").is_file() and not (root / "disclosures/000002.json").exists()
    assert validate_public_data(root, expected_count=2)["ok"]
    final = write_receipt(root, tmp_path / "final-receipt.json")
    assert "disclosures/000002.json" not in {item["path"] for item in final["files"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert "data/disclosures/000002.json" not in manifest["artifact_hashes"]
    assert manifest["artifact_hashes"][DISCLOSURE_INDEX_PATH] == _file_descriptor(root / "disclosures/index.json", DISCLOSURE_INDEX_PATH)
    index = json.loads((root / "disclosures/index.json").read_text(encoding="utf-8"))
    assert set(index["files"]) == {"000001.json"}
    assert any(row.get("artifact") == "data/disclosures/000002.json" for row in manifest["warnings"])


def test_disclosure_dist_quarantine_removes_artifacts_for_rejected_stock(tmp_path: Path) -> None:
    from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, build_public_disclosure_payload, write_disclosure_index
    from scripts.quarantine_public_pages_dist import quarantine_dist
    from scripts.verify_public_data_quality import validate_public_data
    dist, report = tmp_path / "dist", tmp_path / "quality.json"
    root = dist / "data"
    _write_static_fixture(root, candle_count=120)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    path = root / "disclosures/000002.json"
    _write_json(path, build_public_disclosure_payload(code="000002", name="two", rows=[], updated_at=_iso_now()))
    manifest["artifact_hashes"][DISCLOSURE_INDEX_PATH] = write_disclosure_index(root, ["data/disclosures/000002.json"])
    _write_json(manifest_path, manifest)
    detail = root / "stocks/000002.json"
    payload = json.loads(detail.read_text(encoding="utf-8"))
    payload["code"] = "000001"
    _write_json(detail, payload)
    quality = validate_public_data(root, expected_count=2)
    _write_json(report, quality)
    result = quarantine_dist(dist, report)
    assert result["quarantined_codes"] == ["000002"] and "data/disclosures/000002.json" in result["removed_files"]
    assert "data/disclosures/000002.json" not in json.loads(manifest_path.read_text(encoding="utf-8"))["artifact_hashes"]
    assert json.loads((root / "disclosures/index.json").read_text(encoding="utf-8"))["files"] == {}
    assert validate_public_data(root, expected_count=2)["ok"]


@pytest.mark.parametrize("mutation", ["hash", "private", "index_hash"])
def test_disclosure_quality_keeps_integrity_and_private_field_failures_strict(tmp_path: Path, mutation: str) -> None:
    from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, build_public_disclosure_payload, write_disclosure_index
    from scripts.verify_public_data_quality import QualityError, validate_public_data
    root = tmp_path / "data"
    _write_static_fixture(root, candle_count=120)
    path = root / "disclosures/000001.json"
    payload = build_public_disclosure_payload(code="000001", name="one", rows=[], updated_at=_iso_now())
    _write_json(path, payload)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifact_hashes"][DISCLOSURE_INDEX_PATH] = write_disclosure_index(root, ["data/disclosures/000001.json"])
    _write_json(manifest_path, manifest)
    if mutation == "index_hash":
        path = root / "disclosures/index.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["generated_at"] = "2026-11-01T00:00:00+09:00"
    else:
        payload["account_no" if mutation == "private" else "name"] = "changed"
    _write_json(path, payload)
    if mutation == "private":
        _refresh_manifest_hashes(root)
    with pytest.raises(QualityError):
        validate_public_data(root, expected_count=2)


def _checked_in_score_weights() -> dict[str, float]:
    outer = build_public_parameter_defaults()["shortterm"]["score"]["outer"]
    return {
        key: float(outer[key])
        for key in ("lead_lag", "chart_type", "trend_structure", "quality")
    }


def _weighted_total(
    *, lead_lag: float, chart_type: float, trend_structure: float, quality: float,
) -> float:
    weights = _checked_in_score_weights()
    return round(
        weights["lead_lag"] / 100.0 * lead_lag
        + weights["chart_type"] / 100.0 * chart_type
        + weights["trend_structure"] / 100.0 * trend_structure
        + weights["quality"] / 100.0 * quality,
        2,
    )


def test_longterm_export_retries_a_concurrent_research_snapshot_change(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("public_static_longterm_retry_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    research_path = tmp_path / "cache" / "longterm_research.json"
    _write_json(
        research_path,
        {
            "freshness_status": "fresh",
            "snapshot_scanned_at": "2026-08-24T15:31:00+09:00",
            "candidates": [{"code": "000001", "return_3m_pct": 3.0}],
        },
    )
    payloads = iter(
        [
            {"snapshot_scanned_at": "2026-08-24T15:30:00+09:00", "candidates": []},
            {"snapshot_scanned_at": "2026-08-24T15:31:00+09:00", "candidates": []},
        ]
    )
    module._fetch_json = lambda *_args, **_kwargs: next(payloads)
    module.time.sleep = lambda *_args, **_kwargs: None

    payload, metrics = module._fetch_longterm_summary_with_stable_research(
        project_root=tmp_path,
        api_base="http://public-api.test",
        timeout=30,
    )

    assert payload["snapshot_scanned_at"] == "2026-08-24T15:31:00+09:00"
    assert metrics["applied"] is True


def _write_deployment_profile_fixture(project_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from domains.strategy_parameters.deployment_profile import KST, write_sealed_deployment_score_profile
    from scripts import generate_candidate_score_deployment_profile as generator
    from scripts.market_data_lifecycle import latest_completed_session_date

    now = datetime.now(KST)
    monkeypatch.setenv("KSTOCK_SOURCE_COMMIT", "a" * 40)
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context: {
        "schema_version": 1,
        "score_model_version": SCORE_MODEL_VERSION,
        "weights": _checked_in_score_weights(),
        "rationale": ["Deterministic export fixture"],
        "uses_account_state": False,
        "orders_authorized": False,
        "generator_model": "gpt-test",
    })
    snapshot = json.dumps({
        "scanned_at": now.isoformat(),
        "as_of_date": latest_completed_session_date(now),
        "items": [{
            "code": "000001", "gap20": 2,
            "score_model_version": SCORE_MODEL_VERSION,
            "lead_lag_score": 40, "chart_type_score": 10,
            "trend_structure_score": 20, "quality_score": 30,
            **factor_fields(10, 20, as_of=latest_completed_session_date(now)),
        }],
    }).encode("utf-8")
    sealed = generator.generate_deployment_profile(snapshot, source_commit="a" * 40, now=now)
    write_sealed_deployment_score_profile(
        sealed, project_root / "cache" / "candidate_score_deployment_profile.json",
    )


def _anomaly_fixture(
    *,
    collected_age_hours: int = 0,
    as_of_age_days: int = 0,
    universe_count: int = 2,
) -> dict[str, object]:
    now = datetime.now(timezone.utc).astimezone()
    collected_at = (now - timedelta(hours=collected_age_hours)).isoformat()
    as_of_date = (now - timedelta(days=as_of_age_days)).date().isoformat()
    universe_codes = [f"{index:06d}" for index in range(1, universe_count + 1)]
    universe_fingerprint = hashlib.sha256(
        "\n".join(universe_codes).encode("ascii")
    ).hexdigest()
    risk_rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "anomaly_risk_score": 50.0,
            "anomaly_risk_coverage_ratio": 1.0,
            "anomaly_risk_confidence": "high",
            "short_component_status": "observed",
            "short_trade_ratio": 7.5,
            "short_trade_ratio_5d": 6.0,
            "short_trade_ratio_20d": 5.0,
            "short_trade_qty": 300,
            "short_trade_qty_5d": 1_400,
            "short_trade_qty_20d": 5_800,
            "short_trade_value_krw": 3_000_000,
            "short_trade_value_ratio": 7.5,
            "short_trade_value_40d_avg_krw": 2_000_000,
            "short_trade_value_40d_multiple": 1.5,
            "short_avg_price_krw": 10_000,
            "net_short_balance_ratio": None,
            "net_short_balance_change_5d_pct": None,
            "loan_component_status": "not_collected",
            "net_short_component_status": "not_collected",
            "loan_balance": None,
            "loan_change_5d_pct": None,
            "risk_policy_version": "short-value-loan-composite-risk-v3",
            "status": "short trading observed",
            "summary_line": "integrated short-sale risk score",
        }
        for index, code in enumerate(universe_codes, start=1)
    ]
    return {
        "snapshot": {
            "as_of_date": as_of_date,
            "collected_at": collected_at,
            "source_note": "Kiwoom REST previous-close snapshot",
            "source": "kiwoom_rest",
            "source_api_ids": ["ka90012", "ka20068", "ka10014", "ka10015"],
            "freshness_status": "fresh",
            "universe_count": universe_count,
            "collected_count": universe_count,
            "excluded_count": 0,
            "calculation_version": "kiwoom-rest-anomaly-v3",
            "snapshot_id": hashlib.sha256(
                f"{as_of_date}:{universe_fingerprint}:{collected_at}".encode("utf-8")
            ).hexdigest(),
            "universe_fingerprint": universe_fingerprint,
        },
        "loan_pressure": [
            {
                "code": "000001",
                "name": "Stock 1",
                "loan_balance": 1000,
                "loan_change_5d_pct": 4.2,
                "loan_repayment_qty": 50,
                "price_change_5d_pct": 1.3,
                "risk_policy_version": "short-value-loan-composite-risk-v3",
                "anomaly_risk_score": 50.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "anomaly_risk_confidence": "high",
                "net_short_component_status": "not_collected",
                "status": "loan balance increased",
                "summary_line": "verified lending snapshot",
            }
        ],
        "short_pressure": [
            {
                "code": "000002",
                "name": "Stock 2",
                "short_trade_qty": 300,
                "short_trade_ratio": 7.5,
                "short_trade_ratio_5d": 6.0,
                "short_trade_ratio_20d": 5.0,
                "short_trade_qty_5d": 1_400,
                "short_trade_qty_20d": 5_800,
                "short_trade_value_krw": 3_000_000,
                "short_trade_value_ratio": 7.5,
                "short_trade_value_40d_avg_krw": 2_000_000,
                "short_trade_value_40d_multiple": 1.5,
                "short_avg_price_krw": 10_000,
                "volume_ratio": 1.4,
                "price_change_5d_pct": -0.8,
                "risk_policy_version": "short-value-loan-composite-risk-v3",
                "anomaly_risk_score": 50.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "anomaly_risk_confidence": "high",
                "net_short_component_status": "not_collected",
                "status": "short trading share observed",
                "summary_line": "verified short-sale snapshot",
            }
        ],
        "risk_pressure": risk_rows,
    }


def _write_static_fixture(
    data_root: Path,
    *,
    candle_count: int = 20,
    scanner_age_hours: int = 0,
    longterm_age_days: int = 0,
    scanner_is_stale: bool = False,
    longterm_freshness_status: str = "fresh",
    chart_latest_age_days: int = 0,
) -> None:
    now = datetime.now(timezone.utc).astimezone()
    scanner_as_of = (now - timedelta(hours=scanner_age_hours)).isoformat()
    longterm_as_of = (now - timedelta(days=longterm_age_days)).isoformat()
    codes = ("000001", "000002")
    anomaly_payload = _anomaly_fixture(universe_count=len(codes))
    parameter_defaults = build_public_parameter_defaults()
    membership_fingerprint = hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()
    applied_weights = dict(parameter_defaults["shortterm"]["score"]["outer"])
    rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "group_key": "group",
            "signal_state": "NEUTRAL",
            "pattern_name": "WEAK_MIXED",
            "primary_chart_state": "WEAK_MIXED",
            "scanned_at": scanner_as_of,
            "total_score": _weighted_total(
                lead_lag=40 + index,
                chart_type=10 + index,
                trend_structure=20 + index,
                quality=30 + index,
            ),
            "rs_score": 40 + index,
            "lead_lag_score": 40 + index,
            "chart_type_score": 10 + index,
            "trend_structure_score": 20 + index,
            "score_model_version": "candidate-four-factor-v1",
            "leader_code": codes[-1],
            "leader_name": f"Stock {len(codes)}",
            "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
            "lead_lag_status": "leader" if code == codes[-1] else "waiting",
            "lead_lag_days": None if code == codes[-1] else 2,
            "leader_rs_value": None,
            "rs_value": None,
            "rs_gap": None,
            "similarity": None,
            "quality_score": 30 + index,
            "pattern_score": 20 + index,
            "signal_reasons": ["validated fixture reason"],
            "rank": index,
            "score_profile_weights": applied_weights,
            "score_profile_source": "sealed_trading_parameter_profile",
            "score_profile_id": parameter_defaults["selection"]["effective_profile_id"],
        }
        for index, code in enumerate(codes, start=1)
    ]
    risk_by_code = {
        str(row["code"]): row
        for row in anomaly_payload["risk_pressure"]
    }
    projected_fields = (
        "anomaly_risk_score",
        "anomaly_risk_coverage_ratio",
        "anomaly_risk_confidence",
        "short_trade_ratio",
        "short_trade_ratio_5d",
        "short_trade_ratio_20d",
        "short_trade_qty",
        "short_trade_qty_5d",
        "short_trade_qty_20d",
        "short_trade_value_krw",
        "short_trade_value_ratio",
        "short_trade_value_40d_avg_krw",
        "short_trade_value_40d_multiple",
        "short_avg_price_krw",
        "net_short_balance_ratio",
        "net_short_balance_change_5d_pct",
        "loan_balance",
        "loan_change_5d_pct",
        "short_component_status",
        "net_short_component_status",
        "loan_component_status",
    )
    for row in rows:
        risk = risk_by_code[str(row["code"])]
        row.update({field: risk.get(field) for field in projected_fields})
        row["net_short_as_of_date"] = None
        row["short_overheat_component_status"] = "not_collected"
        row["short_overheat_designated"] = None
        row["short_overheat_restriction_start_date"] = None
        row["short_overheat_restriction_end_date"] = None
        row["anomaly_as_of_date"] = anomaly_payload["snapshot"]["as_of_date"]
        row["anomaly_risk_scoring_version"] = risk["risk_policy_version"]
    rows.sort(key=lambda row: float(row["total_score"]), reverse=True)
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
        row["reason"] = f"{row['signal_state']} / {row['pattern_name']} / 선행·후행 {float(row['lead_lag_score']):.0f}"
        row["signal_reasons"] = row["reason"].split(" / ")

    _write_json(
        data_root / "scan-snapshot.json",
        {
            "snapshot": {
                "scanned_at": scanner_as_of,
                "total_scanned": len(rows),
                "universe_total": len(rows),
                "snapshot_is_stale": scanner_is_stale,
                "weights": applied_weights,
                "score_profile_weights": applied_weights,
                "score_profile_applied_at": scanner_as_of,
                "score_profile_source": "sealed_trading_parameter_profile",
                "score_profile_id": parameter_defaults["selection"]["effective_profile_id"],
                "membership_fingerprint": membership_fingerprint,
            },
            "filters": {},
            "rows": rows,
        },
    )
    _write_json(
        data_root / "longterm-summary.json",
        {
            "snapshot_scanned_at": longterm_as_of,
            "updated_at": longterm_as_of,
            "freshness_status": longterm_freshness_status,
            "research_only": True,
            "autotrade_eligible": False,
            "order_enabled": False,
            "candidates": [
                {"code": code, "return_3m_pct": 1.0, "return_6m_pct": 2.0, "linked_themes": []}
                for code in codes
            ],
            "themes": [],
        },
    )
    _write_json(
        data_root / "longterm-evidence.json",
        {
            "counts": {
                "candidates": len(codes),
                "core_review": 0,
                "watch_review": 0,
                "risk_review": 0,
                "data_check": 0,
                "score_input_ready": 0,
                "official_but_not_ready": 0,
                "watch_only": 0,
            }
        },
    )
    _write_json(data_root / "longterm-theme-map.json", {"themes": []})
    _write_json(data_root / "longterm-taxonomy.json", {})
    _write_json(data_root / "anomaly-summary.json", anomaly_payload)
    _write_json(data_root / "parameter-defaults.json", parameter_defaults)

    stock_exports: list[dict[str, object]] = []
    for row in rows:
        code = str(row["code"])
        _write_json(data_root / "stocks" / f"{code}.json", row)
        candles = [
            {
                "date": (now.date() - timedelta(days=chart_latest_age_days + candle_count - day)).isoformat(),
                "open": 100,
                "high": 102,
                "low": 99,
                "close": 101,
                "volume": 1000,
            }
            for day in range(1, candle_count + 1)
        ]
        _write_json(
            data_root / "stocks" / f"{code}-chart.json",
            {
                "code": code,
                "name": row["name"],
                "period": 120,
                "foreign_avg_source": "unavailable",
                "foreign_avg": {"5d": None, "20d": None, "40d": None},
                "candles": candles,
            },
        )
        stock_exports.append(
            {
                "code": code,
                "detail": f"data/stocks/{code}.json",
                "chart": f"data/stocks/{code}-chart.json",
                "detail_bytes": (data_root / "stocks" / f"{code}.json").stat().st_size,
                "chart_bytes": (data_root / "stocks" / f"{code}-chart.json").stat().st_size,
                "detail_sha256": hashlib.sha256((data_root / "stocks" / f"{code}.json").read_bytes()).hexdigest(),
                "chart_sha256": hashlib.sha256((data_root / "stocks" / f"{code}-chart.json").read_bytes()).hexdigest(),
            }
        )

    generated_at = _iso_now()
    anomaly_collected_at = json.loads((data_root / "anomaly-summary.json").read_text(encoding="utf-8"))["snapshot"][
        "collected_at"
    ]
    data_as_of = {"scanner": scanner_as_of, "longterm": longterm_as_of, "anomaly": anomaly_collected_at}
    deployment_contract = {
        "version": 2,
        "common_universe_id": "public_scan_common_equity_v1",
        "common_universe_count": 2,
        "expected_stock_count": 2,
        "expected_stock_count_mode": "exact",
        "max_stock_count": 2,
        "min_scan_rows": 2,
        "stock_detail_limit": 2,
        "allow_partial_stock_details": False,
        "scanner_max_age_hours": 72,
        "longterm_max_age_days": 7,
        "anomaly_max_age_hours": 96,
        "anomaly_max_as_of_age_days": 10,
        "total_stock_count": 2,
        "successful_detail_count": 2,
        "chart_count": 2,
        "generated_at": generated_at,
        "data_as_of": data_as_of,
        "warning_count": 0,
    }
    artifact_hashes = {
        public_path: _file_descriptor(data_root / filename, public_path)
        for filename, public_path in (
            ("scan-snapshot.json", "data/scan-snapshot.json"),
            ("anomaly-summary.json", "data/anomaly-summary.json"),
            ("parameter-defaults.json", "data/parameter-defaults.json"),
            ("longterm-summary.json", "data/longterm-summary.json"),
            ("longterm-taxonomy.json", "data/longterm-taxonomy.json"),
            ("longterm-theme-map.json", "data/longterm-theme-map.json"),
            ("longterm-evidence.json", "data/longterm-evidence.json"),
        )
    }
    parameter_defaults = json.loads(
        (data_root / "parameter-defaults.json").read_text(encoding="utf-8")
    )
    deployment_contract["parameter_profile"] = {
        "schema_version": parameter_defaults["schema_version"],
        "profile_id": parameter_defaults["profile_id"],
        "config_fingerprint": parameter_defaults["config_fingerprint"],
        "effective_profile_id": parameter_defaults["selection"]["effective_profile_id"],
        "shortterm_profile_fingerprint": parameter_defaults["selection"].get(
            "shortterm_profile_fingerprint"
        ),
        "evidence_fingerprint": parameter_defaults["selection"].get(
            "evidence_fingerprint"
        ),
        "deployment_reference_date": parameter_defaults["selection"].get(
            "deployment_reference_date"
        ),
        "selection_status": parameter_defaults["selection"]["status"],
        "public_artifact": "data/parameter-defaults.json",
        "public_artifact_sha256": artifact_hashes["data/parameter-defaults.json"][
            "sha256"
        ],
        "account_values_included": False,
        "live_order_controls_included": False,
    }
    _write_json(
        data_root / "manifest.json",
        {
            "schema_version": 2,
            "common_universe_id": "public_scan_common_equity_v1",
            "common_universe_count": 2,
            "score_model_version": "candidate-four-factor-v1",
            "public_simulation_removed": True,
            "artifact_hashes": artifact_hashes,
            "generated_at": generated_at,
            "data_as_of": data_as_of,
            "total_stock_count": 2,
            "successful_detail_count": 2,
            "chart_count": 2,
            "warning_count": 0,
            "scan_rows": 2,
            "min_scan_rows": 2,
            "stock_detail_limit": 2,
            "chart_period": 120,
            "scan_snapshot_scanned_at": scanner_as_of,
            "longterm_snapshot_scanned_at": longterm_as_of,
            "stock_exports": stock_exports,
            "warnings": [],
            "preserved_files": [],
            "deployment_contract": deployment_contract,
        },
    )


def _run_validator(
    data_root: Path,
    *,
    expected_stock_count: int = 2,
    minimum_coverage_ratio: float = 0.90,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(VALIDATOR),
            "-ProjectRoot",
            str(ROOT),
            "-DataRoot",
            str(data_root),
            "-StaticDataOnly",
            "-MinScanRows",
            "2",
            "-ExpectedStockCount",
            str(expected_stock_count),
            "-MinimumCoverageRatio",
            str(minimum_coverage_ratio),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _refresh_manifest_hashes(data_root: Path) -> None:
    """Keep fixture integrity valid when a test is targeting another rule."""

    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for public_path in list(manifest["artifact_hashes"]):
        artifact_path = data_root / public_path.removeprefix("data/")
        manifest["artifact_hashes"][public_path] = _file_descriptor(artifact_path, public_path)
    for stock_export in manifest["stock_exports"]:
        for kind in ("detail", "chart"):
            artifact_path = data_root / str(stock_export[kind]).removeprefix("data/")
            if not artifact_path.is_file():
                continue
            stock_export[f"{kind}_bytes"] = artifact_path.stat().st_size
            stock_export[f"{kind}_sha256"] = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    _write_json(manifest_path, manifest)


def test_scripts_define_atomic_full_export_and_production_defaults() -> None:
    export_script = EXPORT_SCRIPT.read_text(encoding="utf-8")
    refresh_script = REFRESH_SCRIPT.read_text(encoding="utf-8")
    build_script = BUILD_SCRIPT.read_text(encoding="utf-8")
    deploy_script = DEPLOY_SCRIPT.read_text(encoding="utf-8")
    env_deploy_script = ENV_DEPLOY_SCRIPT.read_text(encoding="utf-8")
    daily_deploy_script = DAILY_DEPLOY_SCRIPT.read_text(encoding="utf-8")
    quick_tunnel_deploy_script = QUICK_TUNNEL_DEPLOY_SCRIPT.read_text(encoding="utf-8")
    env_example = ENV_EXAMPLE.read_text(encoding="utf-8")
    package_json = PACKAGE_JSON.read_text(encoding="utf-8")
    route_generator = ROUTE_GENERATOR.read_text(encoding="utf-8")
    adsense_apply_script = ADSENSE_APPLY_SCRIPT.read_text(encoding="utf-8")
    adsense_apply_wrapper = ADSENSE_APPLY_WRAPPER.read_text(encoding="utf-8")
    validator = VALIDATOR.read_text(encoding="utf-8")
    python_exporter = PYTHON_EXPORT_SCRIPT.read_text(encoding="utf-8")
    python_validator = (ROOT / "scripts" / "verify_public_data_quality.py").read_text(encoding="utf-8")

    assert "[int]$StockDetailLimit = 0" in export_script
    assert "[int]$MinScanRows = 0" in export_script
    assert ".data-staging-" in python_exporter
    assert ".data-backup-" in python_exporter
    assert "data_root.rename(backup)" in python_exporter
    assert "staging.rename(data_root)" in python_exporter
    assert "deployment_contract" in python_exporter
    assert "stock_detail_limit" in python_exporter
    assert "max_stock_count" in python_exporter
    for token in (
        "total_stock_count",
        "successful_detail_count",
        "chart_count",
        "warning_count",
        "data_as_of",
        "anomaly-summary.json",
    ):
        assert token in python_exporter
    assert "validate_public_data(" in python_exporter

    assert '[string]$DeploymentMode = "production"' in refresh_script
    assert "[int]$StockDetailLimit = 0" in refresh_script
    assert "[int]$ExpectedStockCount = 0" in refresh_script
    assert "--minimum-coverage-ratio" in refresh_script
    assert "export_public_pages_static_snapshots.py" in refresh_script

    assert "& $buildScript @buildArgs" not in deploy_script
    assert deploy_script.index("--verify") < deploy_script.index("& npx @deployArgs")
    assert "[ValidateSet(\"preview\", \"production\")]" in deploy_script
    assert 'Production deploys require Branch=main' in deploy_script
    assert 'Preview deploys require a non-main branch' in deploy_script
    assert "Requested deploy branch must match the current Git branch" in deploy_script
    assert "Public Pages deploy requires a clean worktree" in deploy_script
    assert "HEAD must exactly match origin/main after push" in deploy_script
    assert "rebuild with full validation before deploy" in deploy_script
    assert "($output | Out-String).TrimEnd()" in deploy_script
    assert "$expectedStockCount = @($scanSnapshot.rows).Count" in build_script
    assert build_script.count("& $pythonPath @qualityArgs") == 1
    assert build_script.count("npm run build:$BuildProfile") == 1
    assert "seal_public_pages_dist.py" in build_script
    assert '"scanner_max_age_hours": 72' in python_exporter
    assert '"longterm_max_age_days": 7' in python_exporter
    assert '"anomaly_max_age_hours": 96' in python_exporter
    assert '"anomaly_max_as_of_age_days": 10' in python_exporter
    assert "PRODUCTION_EXPECTED_STOCK_COUNT" not in route_generator
    assert "KSTOCK_QUALITY_REPORT" in route_generator
    assert "partial_release?.accepted_codes" in route_generator
    assert "Promise.allSettled" not in route_generator
    assert "route-shell-release-report.json" in route_generator
    assert "longterm-summary.json must have freshness_status=fresh" not in route_generator
    assert "verify-adsense-readiness.mjs --require-google-artifacts" in package_json

    assert 'KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE' in env_deploy_script
    assert 'KIWOM_PUBLIC_PAGES_BRANCH' in env_deploy_script
    assert "KIWOM_PUBLIC_PAGES_DEPLOYMENT_MODE=production" in env_example
    assert "KIWOM_PUBLIC_PAGES_BRANCH=main" in env_example
    assert "KIWOM_PUBLIC_PAGES_STOCK_DETAIL_LIMIT=0" in env_example
    assert "KIWOM_PUBLIC_PAGES_ALLOW_PARTIAL_STOCK_DETAILS=0" in env_example
    assert "[int]$StockDetailLimit = 0" in daily_deploy_script
    assert 'DeploymentMode = "production"' in daily_deploy_script
    assert daily_deploy_script.count("& $buildScript @buildArgs") == 1
    assert "CommitDirty = $true" not in daily_deploy_script
    assert 'DeploymentMode = "preview"' in quick_tunnel_deploy_script
    assert quick_tunnel_deploy_script.count("& $buildScript") == 1
    assert "upsertAdSenseMeta" in adsense_apply_script
    assert "upsertAdSenseScript" not in adsense_apply_script
    assert '"- global script: absent"' in adsense_apply_script
    assert "[System.IO.File]::WriteAllText($indexPath, $indexBefore" in adsense_apply_wrapper

    assert "[int]$ExpectedStockCount = 0" in validator
    assert "verify_public_data_quality.py" in validator
    assert "--minimum-stock-coverage-ratio" in validator
    assert "Get-FileHash" not in validator
    assert "FORBIDDEN_PUBLIC_TRADING_FIELDS" in python_validator
    assert "def _validate_chart" in python_validator


def test_failed_export_keeps_existing_data_and_removes_staging(tmp_path: Path) -> None:
    public_root = tmp_path / "public-web" / "public"
    data_root = public_root / "data"
    sentinel = data_root / "sentinel.json"
    _write_json(sentinel, {"state": "keep"})
    _write_json(data_root / "anomaly-summary.json", {"state": "keep"})

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(EXPORT_SCRIPT),
            "-ProjectRoot",
            str(tmp_path),
            "-ApiBase",
            "http://127.0.0.1:1",
            "-DeploymentMode",
            "preview",
            "-ExpectedStockCount",
            "2",
            "-MinScanRows",
            "2",
            "-StockDetailLimit",
            "2",
            "-SkipApiEnsure",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode != 0
    assert json.loads(sentinel.read_text(encoding="utf-8")) == {"state": "keep"}
    assert not list(public_root.glob(".data-staging-*"))
    assert not list(public_root.glob(".data-backup-*"))


def test_successful_export_replaces_old_anomaly_with_validated_rest_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from copy import deepcopy
    from scripts.export_public_pages_static_snapshots import _bridge_verified_lead_lag_correlation
    from scripts.market_data_lifecycle import latest_completed_session_date
    from scripts.public_scan_snapshot_release import public_scan_snapshot_paths, seal_public_scan_snapshot_release
    _write_deployment_profile_fixture(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc).astimezone()
    scanned_at = now.isoformat()
    codes = ("000001", "000002")
    rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "group_key": "group",
            "rs_group_key": "official_group",
            "signal_state": "NEUTRAL",
            "pattern_name": "WEAK_MIXED",
            "primary_chart_state": "WEAK_MIXED",
            "scanned_at": scanned_at,
            "total_score": 50 + index,
            "rs_score": 40 + index,
            "lead_lag_score": 40 + index,
            "chart_type_score": 10 + index,
            "trend_structure_score": 20 + index,
            "score_model_version": SCORE_MODEL_VERSION,
            "leader_code": codes[-1],
            "leader_name": f"Stock {len(codes)}",
            "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
            "lead_lag_status": "leader" if code == codes[-1] else "waiting",
            "lead_lag_days": None if code == codes[-1] else 2,
            "leader_rs_value": None,
            "rs_value": None,
            "rs_gap": None,
            "similarity": None,
            "quality_score": 30 + index,
            "pattern_score": 20 + index,
            "signal_reasons": ["validated fixture reason"],
            **factor_fields(10 + index, 20 + index, as_of=latest_completed_session_date(now)),
        }
        for index, code in enumerate(codes, start=1)
    ]
    charts = {
        code: {
            "code": code,
            "name": row["name"],
            "period": 120,
            "foreign_avg_source": "unavailable",
            "foreign_avg": {"5d": None, "20d": None, "40d": None},
            "candles": [
                {
                    "date": (now.date() - timedelta(days=19 - offset)).isoformat(),
                    "open": 100,
                    "high": 102,
                    "low": 99,
                    "close": 101,
                    "volume": 1000,
                }
                for offset in range(20)
            ],
        }
        for code, row in zip(codes, rows, strict=True)
    }
    payloads: dict[str, object] = {
        "/health": {"ok": True},
        "/api/scan/snapshot": {
            "snapshot": {
                "scanned_at": scanned_at,
                "total_scanned": 2,
                "universe_total": 2,
                "snapshot_is_stale": False,
            },
            "filters": {},
            "rows": rows,
        },
        "/api/anomaly/summary": _anomaly_fixture(),
        "/api/longterm/summary": {
            "snapshot_scanned_at": scanned_at,
            "freshness_status": "fresh",
            "research_only": True,
            "autotrade_eligible": False,
            "order_enabled": False,
            "candidates": [
                {"code": code, "return_3m_pct": 1.0, "return_6m_pct": 2.0, "linked_themes": []}
                for code in codes
            ],
            "themes": [],
        },
        "/api/longterm/taxonomy": {},
        "/api/longterm/theme-map": {"themes": []},
        "/api/longterm/evidence": {
            "counts": {
                "candidates": len(codes),
                "core_review": 0,
                "watch_review": 0,
                "risk_review": 0,
                "data_check": 0,
                "score_input_ready": 0,
                "official_but_not_ready": 0,
                "watch_only": 0,
            }
        },
    }
    # The retained API drops R; only the collector's sealed raw snapshot has it.
    correlation = 0.7123456789
    raw_items = [{**row, "group_key": "official_group",
                  "lead_lag_correlation": correlation} for row in rows]
    raw_items[0]["lead_lag_score"] -= 0.00004  # API rounding must not lose the pair.
    raw_snapshot = {"scanned_at": scanned_at, "items": raw_items}
    raw_path = tmp_path / "cache/public_scan_snapshot.json"
    _write_json(raw_path, raw_snapshot)
    release_root, pointer_path = public_scan_snapshot_paths(tmp_path)
    release = seal_public_scan_snapshot_release(
        source_path=raw_path, release_root=release_root, pointer_path=pointer_path, expected_codes=codes,
    )
    api_scan = payloads["/api/scan/snapshot"]
    api_scan["snapshot"].update({
        "public_release_verified": True, "public_release_id": release["release_id"],
        "public_release_sha256": release["snapshot_sha256"],
    })
    original_scan = deepcopy(api_scan)
    expected_scan = deepcopy(api_scan)
    expected_scan["rows"][0]["lead_lag_correlation"] = correlation
    assert _bridge_verified_lead_lag_correlation(api_scan, tmp_path) == expected_scan
    assert api_scan == original_scan  # No input mutation or other field/weight changes.

    # Refuse another pair, official group, scan, or materially different score.
    for field, value in {
        "code": "000003", "leader_code": "000003", "lead_lag_days": 3,
        "lead_lag_status": "reaction_start", "rs_group_key": "another_official_group",
        "scanned_at": (now - timedelta(days=1)).isoformat(), "lead_lag_score": 15.0,
    }.items():
        mismatched = deepcopy(api_scan)
        mismatched["rows"][0][field] = value
        assert _bridge_verified_lead_lag_correlation(mismatched, tmp_path) == mismatched, field
    for field, value in {
        "scanned_at": (now - timedelta(days=1)).isoformat(),
        "public_release_id": "0" * 64, "public_release_sha256": "0" * 64,
    }.items():
        mismatched = deepcopy(api_scan)
        mismatched["snapshot"][field] = value
        assert _bridge_verified_lead_lag_correlation(mismatched, tmp_path) == mismatched, field

    # Old collectors omit R; malformed optional observations also stay unavailable.
    sealed_pointer = pointer_path.read_bytes()
    for field, value in (("lead_lag_correlation", None), ("rs_group_key", None),
                         ("lead_lag_correlation", True), ("lead_lag_correlation", float("nan")),
                         ("lead_lag_correlation", float("inf")), ("lead_lag_correlation", -1.01),
                         ("lead_lag_correlation", 1.01)):
        legacy = deepcopy(raw_snapshot)
        if value is None:
            for item in legacy["items"]:
                item.pop(field)
        else:
            legacy["items"][0][field] = value
        _write_json(raw_path, legacy)
        legacy_release = seal_public_scan_snapshot_release(
            source_path=raw_path, release_root=release_root, pointer_path=pointer_path, expected_codes=codes,
        )
        legacy_api = deepcopy(api_scan)
        legacy_api["snapshot"].update({
            "public_release_id": legacy_release["release_id"],
            "public_release_sha256": legacy_release["snapshot_sha256"],
        })
        assert _bridge_verified_lead_lag_correlation(legacy_api, tmp_path) == legacy_api
    # A forged pointer or an unsealed legacy file cannot supply R. Existing API R survives.
    pointer_path.write_text('{"schema_version": "forged"}', encoding="utf-8")
    assert _bridge_verified_lead_lag_correlation(api_scan, tmp_path) == api_scan
    pointer_path.unlink()
    _write_json(raw_path, raw_snapshot)
    assert _bridge_verified_lead_lag_correlation(api_scan, tmp_path) == api_scan
    existing_r = deepcopy(expected_scan)
    existing_r["rows"][0]["lead_lag_correlation"] = 0.6
    assert _bridge_verified_lead_lag_correlation(existing_r, tmp_path) == existing_r
    pointer_path.write_bytes(sealed_pointer)
    assert _bridge_verified_lead_lag_correlation(existing_r, tmp_path) == existing_r

    # Supplement only public display copies. The saved price/short session is
    # yesterday, while a newer daily value and lending snapshot already exist.
    saved_session = (now.date() - timedelta(days=1)).isoformat()
    research = {
        "freshness_status": "fresh", "snapshot_scanned_at": scanned_at,
        "candidates": [{"code": code, "price_as_of_date": saved_session, "avg_trading_value_20": None,
                        "longterm_score": 71.25, "liquidity_risk_score": 84} for code in codes],
    }
    _write_json(tmp_path / "cache/longterm_research.json", research)
    anomaly = payloads["/api/anomaly/summary"]
    scoring = {"snapshot": dict(anomaly["snapshot"]), "rows": [
        {"code": row["code"], "short_trade_value_ratio": row["short_trade_value_ratio"],
         "history": [{"date": saved_session, "short_trade_value_krw": row["short_trade_value_krw"]}]}
        for row in anomaly["risk_pressure"]
    ]}
    _write_json(tmp_path / "cache/anomaly_scoring_latest.json", scoring)
    _write_json(tmp_path / "cache/public_anomaly_summary.json", anomaly)
    for candidate in payloads["/api/longterm/summary"]["candidates"]:
        candidate.update({"avg_trading_value_20": None, "longterm_score": 71.25, "liquidity_risk_score": 84,
                          "anomaly_as_of_date": anomaly["snapshot"]["as_of_date"],
                          "short_trade_value_krw": 3_000_000, "short_trade_value_ratio": 7.5})
    protected_paths = [tmp_path / "cache" / name for name in
                       ("longterm_research.json", "anomaly_scoring_latest.json", "public_anomaly_summary.json")]
    protected_bytes = {path: path.read_bytes() for path in protected_paths}

    for row in rows:
        code = str(row["code"])
        payloads[f"/api/stocks/{code}"] = row
        payloads[f"/api/stocks/{code}/chart"] = charts[code]

    class FixtureHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            payload = payloads.get(path)
            if payload is None:
                self.send_error(404)
                return
            body = json.dumps({"ok": True, "data": payload}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    validator_target = tmp_path / ".workbench" / "sites" / "kiwom-public-web" / "validators" / VALIDATOR.name
    validator_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(VALIDATOR, validator_target)
    public_data = tmp_path / "public-web" / "public" / "data"
    _write_json(public_data / "anomaly-summary.json", {"state": "old-fixture"})
    _write_json(public_data / "sentinel.json", {"state": "keep"})
    for index, code in enumerate(codes):
        cache_path = tmp_path / "cache" / "daily" / f"{code}.pkl"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        column, value = ("trade_value", 20) if index == 0 else ("trading_value", 30_000_000)
        pd.DataFrame({
            "date": [(now.date() - timedelta(days=20 - offset)).isoformat() for offset in range(21)],
            "close": [101] * 21, column: [value] * 20 + [999_000_000],
        }).to_pickle(cache_path)
        protected_bytes[cache_path] = cache_path.read_bytes()
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run(
            [
                sys.executable,
                str(PYTHON_EXPORT_SCRIPT),
                "--project-root",
                str(tmp_path),
                "--api-base",
                f"http://127.0.0.1:{server.server_port}",
                "--deployment-mode",
                "preview",
                "--expected-stock-count",
                "2",
                "--min-scan-rows",
                "2",
                "--stock-detail-limit",
                "2",
                "--chart-period",
                "120",
                "--max-workers",
                "2",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert result.returncode == 0, result.stdout + result.stderr
    published_anomaly = json.loads((public_data / "anomaly-summary.json").read_text(encoding="utf-8"))
    assert published_anomaly["snapshot"]["source"] == "kiwoom_rest"
    public_longterm = json.loads((public_data / "longterm-summary.json").read_text(encoding="utf-8"))
    public_scan = json.loads((public_data / "scan-snapshot.json").read_text(encoding="utf-8"))
    for index, code in enumerate(codes):
        risk = next(row for row in published_anomaly["risk_pressure"] if row["code"] == code)
        scan_row = next(row for row in public_scan["rows"] if row["code"] == code)
        detail = json.loads((public_data / "stocks" / f"{code}.json").read_text(encoding="utf-8"))
        candidate = next(row for row in public_longterm["candidates"] if row["code"] == code)
        assert scan_row.get("lead_lag_correlation") == detail.get("lead_lag_correlation") == (correlation if index == 0 else None)
        assert risk["observed_short_trade_value_ratio_pct"] == scan_row["observed_short_trade_value_ratio_pct"] == detail["observed_short_trade_value_ratio_pct"] == candidate["observed_short_trade_value_ratio_pct"] == (15 if index == 0 else 10)
        assert risk["short_trade_value_ratio"] == scan_row["short_trade_value_ratio"] == detail["short_trade_value_ratio"] == candidate["short_trade_value_ratio"] == 7.5
        assert candidate["avg_trading_value_20"] == (20_000_000 if index == 0 else 30_000_000)
        assert candidate["longterm_score"] == 71.25 and candidate["liquidity_risk_score"] == 84
        assert risk["anomaly_risk_score"] == scan_row["anomaly_risk_score"] == detail["anomaly_risk_score"] == 50.0
        assert risk["anomaly_risk_coverage_ratio"] == 1.0
    assert published_anomaly["short_pressure"][0]["observed_short_trade_value_ratio_pct"] == 10
    assert published_anomaly["short_pressure"][0]["short_trade_value_ratio"] == 7.5
    assert all(path.read_bytes() == original for path, original in protected_bytes.items())
    assert "news" not in published_anomaly
    assert not (public_data / "sentinel.json").exists()
    manifest = json.loads((public_data / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["preserved_files"] == []
    assert manifest["public_simulation_removed"] is True
    assert manifest["score_model_version"] == SCORE_MODEL_VERSION
    assert not {"simulation_replay", "simulation_feature_tape_set", "simulation_provenance", "candidate_weight_policy"} & manifest.keys()
    assert not (public_data / "simulation").exists()
    assert not (public_data / "shortterm-simulation-summary.json").exists()
    assert not (public_data / "candidate-weight-policy.json").exists()
    assert manifest["data_as_of"]["anomaly"] == published_anomaly["snapshot"]["collected_at"]
    assert manifest["public_daily_trade_values"]["risk_scores"] == "stored_snapshot_unchanged"
    anomaly_exports = [item for item in manifest["exports"] if item["path"] == "/api/anomaly/summary"]
    assert anomaly_exports == [
        {
            "path": "/api/anomaly/summary",
            "output": "data/anomaly-summary.json",
            "bytes": (public_data / "anomaly-summary.json").stat().st_size,
        }
    ]


def test_runtime_profile_reweights_scan_without_applying_research_candidate() -> None:
    exporter_spec = importlib.util.spec_from_file_location("public_static_weight_application_test", PYTHON_EXPORT_SCRIPT)
    assert exporter_spec is not None and exporter_spec.loader is not None
    exporter = importlib.util.module_from_spec(exporter_spec)
    exporter_spec.loader.exec_module(exporter)
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    validator_spec = importlib.util.spec_from_file_location("public_static_weight_validator_test", validator_path)
    assert validator_spec is not None and validator_spec.loader is not None
    validator = importlib.util.module_from_spec(validator_spec)
    validator_spec.loader.exec_module(validator)

    scanned_at = "2026-07-29T09:00:00+09:00"
    codes = ("000001", "000002")
    legacy_research_weights = {"rs": 30.0, "pattern": 60.0, "quality": 10.0}
    parameter_defaults = build_public_parameter_defaults()
    scan = {
        "snapshot": {"scanned_at": scanned_at, "total_scanned": 2, "candidate_score_weights": legacy_research_weights},
        "rows": [
            {
                "code": "000001",
                "signal_state": "NEUTRAL",
                "pattern_name": "TEST",
                "rs_score": 100.0,
                "lead_lag_score": 100.0,
                "chart_type_score": 0.0,
                "trend_structure_score": 0.0,
                "score_model_version": "candidate-four-factor-v1",
                "candidate_score_weights": legacy_research_weights,
                "pattern_score": 0.0,
                "quality_score": 0.0,
            },
            {
                "code": "000002",
                "signal_state": "NEUTRAL",
                "pattern_name": "TEST",
                "rs_score": 0.0,
                "lead_lag_score": 0.0,
                "chart_type_score": 100.0,
                "trend_structure_score": 100.0,
                "score_model_version": "candidate-four-factor-v1",
                "candidate_score_weights": legacy_research_weights,
                "pattern_score": 100.0,
                "quality_score": 0.0,
            },
        ],
    }

    applied = exporter._apply_runtime_profile_to_scan(scan, parameter_defaults)

    assert "candidate_score_weights" not in applied["snapshot"]
    assert parameter_defaults["shortterm"]["score"]["outer"] == (
        _checked_in_score_weights()
    )
    assert [row["code"] for row in applied["rows"]] == ["000001", "000002"]
    weights = _checked_in_score_weights()
    assert [row["total_score"] for row in applied["rows"]] == [
        weights["lead_lag"], weights["chart_type"] + weights["trend_structure"],
    ]
    for row in applied["rows"]:
        assert "candidate_score_weights" not in row
        assert row["score_profile_source"] == "sealed_trading_parameter_profile"
    validator._validate_scan_weight_application(
        applied,
        parameter_defaults=parameter_defaults,
        expected_universe_codes=set(codes),
    )

    applied["rows"][0]["total_score"] = 69.0
    try:
        validator._validate_scan_weight_application(
            applied,
            parameter_defaults=parameter_defaults,
            expected_universe_codes=set(codes),
        )
    except validator.QualityError as exc:
        assert "does not use the effective runtime profile" in str(exc)
    else:
        raise AssertionError("runtime-profile score drift was not rejected")

def test_public_refresh_wrapper_only_invokes_the_canonical_python_writer() -> None:
    refresh_script = REFRESH_SCRIPT.read_text(encoding="utf-8")
    assert "export_public_pages_static_snapshots.py" in refresh_script
    assert 'export_public_pages_static_snapshots.ps1"' not in refresh_script
    run_scan_script = (ROOT / "scripts" / "run_real_scan.py").read_text(encoding="utf-8")
    assert "canonical_exporter_path" in run_scan_script
    assert "writer_path" in run_scan_script

@pytest.mark.parametrize("in_place", [False, True])
def test_linux_export_reuses_existing_public_event_payload_without_detail_refresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, in_place: bool) -> None:
    _write_deployment_profile_fixture(tmp_path, monkeypatch)
    spec = importlib.util.spec_from_file_location("public_static_incremental_detail_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = "2026-07-28T18:00:00+09:00"
    codes = ("000001", "000002")
    scan_rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "group_key": "group",
            "signal_state": "NEUTRAL",
            "total_score": 60.0 + index,
            "rs_score": 60.0 + index,
            "lead_lag_score": 60.0 + index,
            "chart_type_score": 60.0 + index,
            "trend_structure_score": 60.0 + index,
            "score_model_version": "candidate-four-factor-v1",
            "pattern_score": 60.0 + index,
            "quality_score": 60.0 + index,
            "atr": 4.9788,
            "atr_definition": "wilder_true_range_14_v1",
            "anomaly_risk_score": 80.0,
            "anomaly_risk_penalty": 8.0,
            "scanned_at": scanned_at,
        }
        for index, code in enumerate(codes, start=1)
    ]
    current_data_root = tmp_path / "public-web" / "public" / "data"
    retired = current_data_root / "simulation" / "replay" / "legacy"
    retired.mkdir(parents=True)
    _write_json(retired / "old.json", {"retired": True})
    unrelated = tmp_path / "unrelated-empty"
    unrelated.mkdir()
    original_rename = Path.rename
    if in_place:
        def mounted_root_rename(path, target):
            if path == current_data_root:
                raise OSError(errno.EBUSY, "fixture bind mount root")
            return original_rename(path, target)
        monkeypatch.setattr(Path, "rename", mounted_root_rename)
    for code in codes:
        _write_json(
            current_data_root / "stocks" / f"{code}.json",
            {
                "code": code,
                "name": f"Old {code}",
                "total_score": 1.0,
                "event_payload": {
                    "code": code,
                    "last_updated_at": "2026-07-27T12:00:00+09:00",
                    "direct_events": [{"title": f"event-{code}"}],
                },
                "top_risks": [f"risk-{code}"],
            },
        )

    def fake_fetch(_base: str, endpoint: str, _timeout: int):
        if endpoint == "/health":
            return {"ok": True}
        if endpoint == "/api/scan/snapshot":
            return {"snapshot": {"scanned_at": scanned_at}, "rows": scan_rows}
        if endpoint == "/api/anomaly/summary":
            return {"snapshot": {"collected_at": scanned_at}}

        if endpoint == "/api/longterm/summary":
            return {"snapshot_scanned_at": scanned_at, "candidates": []}
        if endpoint in {"/api/longterm/taxonomy", "/api/longterm/theme-map", "/api/longterm/evidence"}:
            return {}
        if endpoint.startswith("/api/stocks/") and "/chart" in endpoint:
            code = endpoint.split("/")[3]
            return {"code": code, "candles": []}
        if endpoint.startswith("/api/stocks/"):
            raise AssertionError(f"stock detail refresh should be skipped: {endpoint}")
        raise AssertionError(f"unexpected endpoint: {endpoint}")

    original_fetch = module._fetch_json
    original_validate = module.validate_public_data
    module._fetch_json = fake_fetch
    module.validate_public_data = lambda *_args, **_kwargs: {"ok": True}
    try:
        result = module.export_bundle(
            project_root=tmp_path,
            api_base="http://public-api.test",
            deployment_mode="production",
            stock_detail_limit=3,
            chart_period=120,
            min_scan_rows=2,
            expected_stock_count=3,
            timeout=1,
            max_workers=2,
            progress_every=1,
            allow_in_place_fallback=in_place,
        )
    finally:
        module._fetch_json = original_fetch
        module.validate_public_data = original_validate

    detail = json.loads(
        (tmp_path / "public-web" / "public" / "data" / "stocks" / "000001.json").read_text(encoding="utf-8")
    )
    assert not (current_data_root / "simulation").exists()
    assert unrelated.is_dir()
    assert result["swap_mode"] == ("in_place_windows_fallback" if in_place else "atomic_directory_rename")
    assert detail["total_score"] == 61.0
    assert detail["anomaly_risk_penalty"] == 0.0
    assert detail["atr_definition"] == "wilder_true_range_14_v1"
    assert detail["atr"] == 4.9788
    assert detail["chart_type_score"] == 61.0
    assert detail["trend_structure_score"] == 61.0
    assert detail["scanned_at"] == scanned_at
    assert detail["event_payload"]["direct_events"][0]["title"] == "event-000001"
    assert detail["top_risks"] == ["risk-000001"]
    assert result["manifest"]["stock_detail_source"]["reused_existing"] == 2
    assert result["manifest"]["stock_detail_source"]["api_refreshed"] == 0
    assert result["manifest"]["stock_detail_limit"] == 2
    assert result["manifest"]["deployment_contract"]["stock_detail_limit"] == 2
    assert result["manifest"]["deployment_contract"]["max_stock_count"] == 3
    refresh_status = json.loads((tmp_path / "tmp" / "public_web_refresh.last.json").read_text(encoding="utf-8"))
    assert refresh_status["ok"] is True
    assert refresh_status["status"] == "ok"
    assert refresh_status["scan_rows"] == 2
    assert refresh_status["common_universe_count"] == 2


def test_validator_accepts_the_shared_short_loan_penalty_in_scan_score() -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location("public_static_anomaly_penalty_validator_test", validator_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = _iso_now()
    scan = {
        "snapshot": {
            "scanned_at": scanned_at,
            "total_scanned": 1,
        },
        "rows": [
            {
                "code": "000001",
                "name": "Stock 1",
                "group_key": "group",
                "signal_state": "BULLISH_CANDIDATE",
                "pattern_name": "WEAK_MIXED",
                "primary_chart_state": "WEAK_MIXED",
                "scanned_at": scanned_at,
                "rs_score": 60.0,
                "lead_lag_score": 60.0,
                "chart_type_score": 50.0,
                "trend_structure_score": 50.0,
                "score_model_version": "candidate-four-factor-v1",
                "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
                "lead_lag_status": "leader",
                "lead_lag_days": None,
                "rs_gap": None,
                "rs_value": None,
                "similarity": None,
                "leader_code": "000001",
                "leader_name": "Stock 1",
                "leader_rs_value": None,
                "pattern_score": 50.0,
                "quality_score": 40.0,
                "anomaly_risk_penalty": 8.0,
                "total_score": _weighted_total(lead_lag=60, chart_type=50, trend_structure=50, quality=40) - 8.0,
                "signal_reasons": ["short/loan risk -8.0"],
            }
        ],
    }

    codes, _ = module._validate_scan(
        scan,
        expected_count=1,
        min_rows=1,
        strict_freshness=False,
    )

    assert codes == ["000001"]


def test_python_exporter_restores_the_current_swap_backup_on_failure() -> None:
    exporter = PYTHON_EXPORT_SCRIPT.read_text(encoding="utf-8")

    promotion = exporter.index("data_root.rename(backup)")
    rollback = exporter.index("if swapped and backup.exists() and data_root.exists():")
    assert promotion < rollback
    assert "data_root.rename(failed_new)" in exporter[rollback:]
    assert "backup.rename(data_root)" in exporter[rollback:]
    assert "shutil.rmtree(staging, ignore_errors=True)" in exporter[rollback:]


def test_cli_retries_once_when_scan_snapshot_changes_during_export(monkeypatch, capsys) -> None:
    spec = importlib.util.spec_from_file_location("public_static_export_retry_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    attempts: list[int] = []

    def fake_export_bundle(**_kwargs):
        attempts.append(len(attempts) + 1)
        if len(attempts) == 1:
            raise module.QualityError("stock detail mismatch code=017250 field=scanned_at")
        return {"ok": True, "attempt": len(attempts)}

    monkeypatch.setattr(module, "export_bundle", fake_export_bundle)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(PYTHON_EXPORT_SCRIPT),
            "--project-root",
            ".",
                "--snapshot-retries",
                "1",
                "--expected-stock-count",
                "2",
                "--stock-detail-limit",
                "2",
        ],
    )

    assert module.main() == 0
    assert attempts == [1, 2]
    output = capsys.readouterr().out
    assert '"reason": "scan_snapshot_changed_during_export"' in output


def test_production_harness_export_fails_closed_without_verified_scan_release(
    tmp_path: Path,
    monkeypatch,
) -> None:
    spec = importlib.util.spec_from_file_location("public_static_export_sealed_scan_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def fake_fetch(_api_base, path, _timeout):
        if path == "/health":
            return {"ok": True}
        if path == "/api/scan/snapshot":
            return {
                "snapshot": {"public_release_verified": False},
                "rows": [{"code": "000001"}],
            }
        raise AssertionError(path)

    monkeypatch.setattr(module, "_fetch_json", fake_fetch)
    with pytest.raises(RuntimeError, match="verified public scan release is required"):
        module.export_bundle(
            project_root=tmp_path,
            api_base="http://127.0.0.1:8100",
            deployment_mode="production",
            stock_detail_limit=1,
            chart_period=120,
            min_scan_rows=1,
            expected_stock_count=1,
            timeout=10,
            max_workers=1,
            progress_every=1,
            allow_in_place_fallback=False,
            require_sealed_scan_release=True,
        )


def test_validator_accepts_complete_fresh_contract_and_normal_double_hyphen(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 0, result.stdout + result.stderr


def test_validator_blocks_missing_v3_anomaly_projection_field(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    scan_path = data_root / "scan-snapshot.json"
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    del scan["rows"][0]["short_trade_value_ratio"]
    _write_json(scan_path, scan)
    _refresh_manifest_hashes(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "missing v3 anomaly fields: short_trade_value_ratio" in result.stdout + result.stderr


def test_validator_blocks_fabricated_short_overheat_projection(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    scan_path = data_root / "scan-snapshot.json"
    detail_path = data_root / "stocks" / "000001.json"
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    scan["rows"][0]["short_overheat_component_status"] = "observed"
    scan["rows"][0]["short_overheat_designated"] = True
    detail["short_overheat_component_status"] = "observed"
    detail["short_overheat_designated"] = True
    _write_json(scan_path, scan)
    _write_json(detail_path, detail)
    _refresh_manifest_hashes(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "v3 anomaly projection mismatch: short_overheat_component_status" in result.stdout + result.stderr


def test_validator_quarantines_one_bad_stock_when_coverage_floor_is_met(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    (data_root / "stocks" / "000002-chart.json").write_text("{invalid", encoding="utf-8")

    result = _run_validator(data_root, minimum_coverage_ratio=0.50)

    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["partial_release"]["status"] == "partial"
    assert payload["partial_release"]["accepted_codes"] == ["000001"]
    assert payload["quarantined_stock_count"] == 1


def test_validator_allows_parseable_manifest_count_drift(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["successful_detail_count"] = 1
    _write_json(manifest_path, manifest)

    result = _run_validator(data_root)

    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert any(
        warning.get("field") == "manifest.successful_detail_count"
        for warning in payload["quality_warnings"]
    )


def test_validator_blocks_non_numeric_scanner_score(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    snapshot_path = data_root / "scan-snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["rows"][0]["total_score"] = "not-a-number"
    _write_json(snapshot_path, snapshot)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "scan.rows[0].total_score must be numeric" in result.stdout + result.stderr


def test_validator_blocks_non_numeric_stock_detail_score(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    detail_path = data_root / "stocks" / "000001.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    detail["total_score"] = "not-a-number"
    _write_json(detail_path, detail)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "accepted stock coverage is below minimum" in result.stdout + result.stderr


def test_validator_blocks_missing_stock_file_from_complete_set(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    (data_root / "stocks" / "000002.json").unlink()

    result = _run_validator(data_root)

    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "accepted stock coverage is below minimum" in output


def test_validator_blocks_fewer_than_twenty_valid_candles(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, candle_count=19)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "zero accepted stocks" in result.stdout + result.stderr


def test_validator_blocks_stale_chart_candles(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, chart_latest_age_days=8)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "zero accepted stocks" in result.stdout + result.stderr


def test_validator_blocks_detail_that_does_not_match_scanner_row(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    detail_path = data_root / "stocks" / "000001.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    detail["total_score"] = 99
    _write_json(detail_path, detail)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "accepted stock coverage is below minimum" in result.stdout + result.stderr


def test_validator_blocks_private_trading_fields_in_public_scan(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    scan_path = data_root / "scan-snapshot.json"
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    scan["rows"][0]["preclose_entry_score"] = None
    _write_json(scan_path, scan)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "contains private trading field" in result.stdout + result.stderr


def test_validator_blocks_scanner_at_or_beyond_72_hours(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, scanner_age_hours=73)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "scan.snapshot.scanned_at is stale" in result.stdout + result.stderr


def test_validator_blocks_scanner_marked_stale_by_api(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, scanner_is_stale=True)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "scanner snapshot is marked stale" in result.stdout + result.stderr


def test_validator_blocks_longterm_at_or_beyond_seven_days(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, longterm_age_days=8)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "longterm.snapshot_scanned_at is stale" in result.stdout + result.stderr


def test_validator_blocks_non_fresh_longterm_status(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root, longterm_freshness_status="snapshot_stale")

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "longterm summary must have freshness_status=fresh" in result.stdout + result.stderr


def test_validator_blocks_stale_anomaly_collection(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    _write_json(data_root / "anomaly-summary.json", _anomaly_fixture(collected_age_hours=97))

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "anomaly.snapshot.collected_at is stale" in result.stdout + result.stderr


def test_validator_blocks_old_anomaly_market_date(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    _write_json(data_root / "anomaly-summary.json", _anomaly_fixture(as_of_age_days=11))

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "anomaly as_of_date is stale" in result.stdout + result.stderr


def test_python_quality_allows_null_optional_anomaly_metrics() -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location(
        "nullable_anomaly_metric_quality_test",
        validator_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    payload = _anomaly_fixture()
    payload["loan_pressure"][0]["loan_change_5d_pct"] = None  # type: ignore[index]
    payload["loan_pressure"][0]["loan_repayment_qty"] = None  # type: ignore[index]
    payload["loan_pressure"][0]["price_change_5d_pct"] = None  # type: ignore[index]
    payload["short_pressure"][0]["volume_ratio"] = None  # type: ignore[index]
    payload["short_pressure"][0]["price_change_5d_pct"] = None  # type: ignore[index]

    module._validate_anomaly(
        payload,
        strict_freshness=False,
        expected_universe_count=2,
        expected_codes={"000001", "000002"},
    )


def test_python_quality_validates_loan_growth_without_a_price_return_cap() -> None:
    from scripts.verify_public_data_quality import QualityError, _validate_anomaly

    for value in (-100.0, 0.0, 1001.0, 1984.89, 100_000.0):
        payload = _anomaly_fixture()
        payload["loan_pressure"][0]["loan_change_5d_pct"] = value
        _validate_anomaly(
            payload,
            strict_freshness=False,
            expected_universe_count=2,
            expected_codes={"000001", "000002"},
        )
        assert payload["loan_pressure"][0]["loan_change_5d_pct"] == value

    for value in (-100.01, float("inf"), float("nan"), "not-a-number", True):
        payload = _anomaly_fixture()
        payload["loan_pressure"][0]["loan_change_5d_pct"] = value
        with pytest.raises(QualityError):
            _validate_anomaly(
                payload,
                strict_freshness=False,
                expected_universe_count=2,
                expected_codes={"000001", "000002"},
            )


def test_python_quality_rejects_invalid_non_null_anomaly_price_change() -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location(
        "invalid_anomaly_price_change_quality_test",
        validator_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    cases = (
        ("loan_pressure", "not-a-number", "must be numeric"),
        ("short_pressure", float("inf"), "must be finite"),
        ("loan_pressure", 1001.0, "is outside -100..1000"),
    )
    for section, value, expected_message in cases:
        payload = _anomaly_fixture()
        payload[section][0]["price_change_5d_pct"] = value  # type: ignore[index]
        try:
            module._validate_anomaly(
                payload,
                strict_freshness=False,
                expected_universe_count=2,
                expected_codes={"000001", "000002"},
            )
        except module.QualityError as exc:
            assert expected_message in str(exc)
        else:
            raise AssertionError(f"{section} accepted invalid price_change_5d_pct={value!r}")


def test_python_export_sanitizes_unadjusted_anomaly_price_change() -> None:
    spec = importlib.util.spec_from_file_location(
        "public_static_anomaly_sanitizer_test",
        PYTHON_EXPORT_SCRIPT,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    payload = _anomaly_fixture()
    payload["loan_pressure"][0]["price_change_5d_pct"] = 1151.27  # type: ignore[index]
    payload["short_pressure"][0]["price_change_5d_pct"] = 1151.27  # type: ignore[index]

    sanitized = module._sanitize_public_anomaly_price_changes(payload)

    assert sanitized["loan_pressure"][0]["price_change_5d_pct"] is None
    assert sanitized["short_pressure"][0]["price_change_5d_pct"] is None
    assert sanitized["loan_pressure"][0]["anomaly_risk_score"] == 50.0


def test_python_export_reuses_only_exact_failed_stock_checkpoint(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "public_static_stock_checkpoint_test",
        PYTHON_EXPORT_SCRIPT,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    public_root = tmp_path / "public-web" / "public"
    old_staging = public_root / ".data-staging-old"
    new_staging = public_root / ".data-staging-new"
    fingerprint = "a" * 64
    _write_json(old_staging / module._STOCK_EXPORT_CHECKPOINT_NAME, {
        "version": module._STOCK_EXPORT_CHECKPOINT_VERSION,
        "fingerprint": fingerprint,
    })
    _write_json(old_staging / "stocks" / "000001.json", {"code": "000001", "score": 51})
    _write_json(old_staging / "stocks" / "000001-chart.json", {"code": "000001", "candles": []})
    new_staging.mkdir(parents=True)

    checkpoint = module._load_matching_stock_checkpoint(
        public_root=public_root,
        current_staging=new_staging,
        fingerprint=fingerprint,
    )
    reused = module._reuse_checkpoint_stock_files(
        checkpoint=checkpoint,
        staging=new_staging,
        code="000001",
    )

    assert checkpoint == old_staging
    assert reused is not None
    assert reused["detail_sha256"] == hashlib.sha256(
        (new_staging / "stocks" / "000001.json").read_bytes()
    ).hexdigest()
    assert module._load_matching_stock_checkpoint(
        public_root=public_root,
        current_staging=new_staging,
        fingerprint="b" * 64,
    ) is None


def test_checkpoint_reuses_old_receipt_without_ignoring_input_changes(tmp_path: Path) -> None:
    from scripts import export_public_pages_static_snapshots as module
    import copy

    old = tmp_path / ".data-staging-old"
    current = tmp_path / ".data-staging-current"
    current.mkdir()
    scan = {"snapshot": {"scanned_at": "2026-10-20T07:00:00+09:00",
                          "score_profile_applied_at": "first", "score_profile_id": "profile"},
            "rows": [{"code": "005930", "total_score": 51}]}
    _write_json(old / "scan-snapshot.json", scan)
    _write_json(old / "longterm-summary.json", {"research_updated_at": "same"})
    _write_json(old / "stocks/005930.json", {"code": "005930"})
    inputs = dict(longterm_summary_path=old / "longterm-summary.json", chart_period=120)
    legacy = module._stock_export_checkpoint_fingerprint(scan=scan, **inputs, legacy_application_time=True)
    _write_json(old / module._STOCK_EXPORT_CHECKPOINT_NAME,
                {"version": module._STOCK_EXPORT_CHECKPOINT_VERSION, "fingerprint": legacy})
    resumed = copy.deepcopy(scan)
    resumed["snapshot"]["score_profile_applied_at"] = "second"
    identity = module._stock_export_checkpoint_fingerprint(scan=resumed, **inputs)
    load = lambda fingerprint: module._load_matching_stock_checkpoint(
        public_root=tmp_path, current_staging=current, fingerprint=fingerprint, chart_period=120)
    assert load(identity) == old
    assert scan["snapshot"]["score_profile_applied_at"] == "first"
    for section, key, value in [("snapshot", "scanned_at", "next-session"),
                                ("snapshot", "score_profile_id", "changed")]:
        changed = copy.deepcopy(resumed)
        changed[section][key] = value
        assert load(module._stock_export_checkpoint_fingerprint(scan=changed, **inputs)) is None
    resumed["rows"][0]["total_score"] = 52
    assert load(module._stock_export_checkpoint_fingerprint(scan=resumed, **inputs)) is None
    _write_json(old / module._STOCK_EXPORT_CHECKPOINT_NAME,
                {"version": module._STOCK_EXPORT_CHECKPOINT_VERSION, "fingerprint": "0" * 64})
    assert load(identity) is None


def test_validator_blocks_non_rest_anomaly_source(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    payload = _anomaly_fixture()
    payload["snapshot"]["source"] = "fixture"  # type: ignore[index]
    _write_json(data_root / "anomaly-summary.json", payload)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "anomaly source/freshness contract failed" in result.stdout + result.stderr


def test_validator_blocks_unsupported_anomaly_fields(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    payload = _anomaly_fixture()
    payload["news"] = []
    payload["short_pressure"][0]["short_balance_ratio"] = 3.2  # type: ignore[index]
    _write_json(data_root / "anomaly-summary.json", payload)
    _refresh_manifest_hashes(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "unsupported root fields: news" in result.stdout + result.stderr

    payload.pop("news")
    _write_json(data_root / "anomaly-summary.json", payload)
    _refresh_manifest_hashes(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "short_pressure[0] contains unsupported fields: short_balance_ratio" in result.stdout + result.stderr


def test_validator_blocks_anomaly_manifest_timestamp_mismatch(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["data_as_of"]["anomaly"] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    manifest["deployment_contract"]["data_as_of"]["anomaly"] = manifest["data_as_of"]["anomaly"]
    _write_json(manifest_path, manifest)

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "data_as_of does not match exported anomaly timestamp" in result.stdout + result.stderr


def test_validator_blocks_exact_placeholder_value_without_raw_double_hyphen_false_positive(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    anomaly_path = data_root / "anomaly-summary.json"
    _write_json(anomaly_path, {"normal": "normal--range", "placeholder": "--"})

    result = _run_validator(data_root)

    assert result.returncode == 1
    output = result.stdout + result.stderr
    assert "prohibited placeholder value" in output
    assert "normal--range" not in output


def test_validator_blocks_embedded_korean_not_ready_phrase(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    not_ready = "".join(chr(codepoint) for codepoint in (0xC900, 0xBE44, 0x20, 0xC548, 0xB428))
    _write_json(data_root / "anomaly-summary.json", {"message": f"state: {not_ready}"})

    result = _run_validator(data_root)

    assert result.returncode == 1
    assert "prohibited placeholder value" in result.stdout + result.stderr


def test_validator_allows_legitimate_news_title_containing_preparing_phrase(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    preparing = "".join(chr(codepoint) for codepoint in (0xC900, 0xBE44, 0x20, 0xC911, 0xC778))
    detail_path = data_root / "stocks" / "000001.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8"))
    detail["event_payload"] = {
        "direct_events": [{"title": f"Team is calmly {preparing} for training"}],
    }
    _write_json(detail_path, detail)
    _refresh_manifest_hashes(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 0, result.stdout + result.stderr


def test_validator_accepts_dynamic_common_count_below_stock_cap(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["deployment_contract"]["max_stock_count"] = 3
    _write_json(manifest_path, manifest)

    result = _run_validator(data_root, expected_stock_count=3)

    assert result.returncode == 0, result.stdout + result.stderr


def test_python_quality_validator_accepts_dynamic_common_count_below_stock_cap(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["deployment_contract"]["max_stock_count"] = 3
    _write_json(manifest_path, manifest)
    scan_path = data_root / "scan-snapshot.json"
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    for row in scan["rows"]:
        row["total_score"] = _weighted_total(
            lead_lag=float(row["lead_lag_score"]),
            chart_type=float(row["chart_type_score"]),
            trend_structure=float(row["trend_structure_score"]),
            quality=float(row["quality_score"]),
        )
        detail_path = data_root / "stocks" / f"{row['code']}.json"
        detail = json.loads(detail_path.read_text(encoding="utf-8"))
        detail["total_score"] = row["total_score"]
        _write_json(detail_path, detail)
    _write_json(scan_path, scan)
    longterm_path = data_root / "longterm-summary.json"
    longterm = json.loads(longterm_path.read_text(encoding="utf-8"))
    longterm["research_only"] = True
    longterm["autotrade_eligible"] = False
    longterm["order_enabled"] = False
    longterm["candidates"] = [
        {"code": row["code"], "return_3m_pct": 1.0, "return_6m_pct": 2.0}
        for row in scan["rows"]
    ]
    _write_json(longterm_path, longterm)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for public_path in list(manifest["artifact_hashes"]):
        artifact_path = data_root / public_path.removeprefix("data/")
        manifest["artifact_hashes"][public_path] = _file_descriptor(artifact_path, public_path)
    for export in manifest["stock_exports"]:
        for kind in ("detail", "chart"):
            artifact_path = data_root / str(export[kind]).removeprefix("data/")
            export[f"{kind}_bytes"] = artifact_path.stat().st_size
            export[f"{kind}_sha256"] = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    _write_json(manifest_path, manifest)
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location("dynamic_common_count_quality_test", validator_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    result = module.validate_public_data(
        data_root,
        expected_count=3,
        min_scan_rows=2,
        strict_quality=False,
        allow_synthetic=True,
    )

    assert result["scan_rows"] == 2


def test_validator_allows_domain_readiness_label(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(data_root)
    evidence_path = data_root / "longterm-evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["groups"] = [{"key": "official_but_not_ready", "label": "Official but not ready", "count": 0}]
    _write_json(evidence_path, evidence)
    _refresh_manifest_hashes(data_root)

    result = _run_validator(data_root)

    assert result.returncode == 0, result.stdout + result.stderr


def test_local_bundle_sync_atomically_installs_and_retains_last_valid_bundle(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    _write_static_fixture(source)
    # Optional published history belongs to the sealed inventory too. Missing
    # it must fail validation instead of silently retaining an older bundle.
    from domains.market_data.public_chart_history import normalize
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    code = manifest["stock_exports"][0]["code"]
    chart = json.loads((source / "stocks" / f"{code}-chart.json").read_text(encoding="utf-8"))
    candles = normalize(chart["candles"])
    history_raw = json.dumps({"code": code, "candles": candles}).encode()
    digest = hashlib.sha256(history_raw).hexdigest()
    history_path = source / "chart-history" / f"{code}-{digest}.json"
    history_path.parent.mkdir()
    history_path.write_bytes(history_raw)
    history_public_path = f"data/chart-history/{history_path.name}"
    manifest["chart_history"] = {"schema_version": 1, "years": 5, "stocks": {
        code: {**_file_descriptor(history_path, history_public_path),
               "start": candles[0]["date"], "end": candles[-1]["date"], "bars": len(candles)},
    }, "warnings": []}
    from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, build_public_disclosure_payload, write_disclosure_index
    disclosure_public_path = f"data/disclosures/{code}.json"
    disclosure_path = source / "disclosures" / f"{code}.json"
    _write_json(disclosure_path, build_public_disclosure_payload(code=code, name="company", rows=[], updated_at=_iso_now()))
    manifest["artifact_hashes"][DISCLOSURE_INDEX_PATH] = write_disclosure_index(source, [disclosure_public_path])
    _write_json(manifest_path, manifest)
    target.mkdir(parents=True)
    _write_json(target / "sentinel.json", {"state": "old"})

    sync_path = ROOT / "scripts" / "sync_kstock_public_bundle.py"
    spec = importlib.util.spec_from_file_location("local_public_bundle_sync_test", sync_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def source_download(_base_url: str, public_path: str, _timeout: int) -> bytes:
        return (source / public_path.removeprefix("data/")).read_bytes()

    original_download = module._download
    module._download = source_download
    try:
        result = module.sync_bundle(
            base_url="https://bundle.test",
            data_root=target,
            timeout=10,
            max_workers=2,
        )
        assert result["ok"] is True
        assert result["universe_count"] == 2
        assert (target / "chart-history" / history_path.name).read_bytes() == history_raw
        assert (target / "disclosures" / disclosure_path.name).read_bytes() == disclosure_path.read_bytes()
        assert (target / "disclosures/index.json").read_bytes() == (source / "disclosures/index.json").read_bytes()
        assert not (target / "sentinel.json").exists()
        installed_manifest = (target / "manifest.json").read_bytes()

        downloads = []
        def tracked_download(base_url: str, public_path: str, timeout: int) -> bytes:
            downloads.append(public_path)
            return source_download(base_url, public_path, timeout)
        module._download = tracked_download
        module.sync_bundle(base_url="https://bundle.test", data_root=target, timeout=10, max_workers=2)
        assert downloads == ["data/manifest.json"]

        # A broken cached history is repaired independently with hash checks.
        installed_history = target / "chart-history" / history_path.name
        installed_history.write_bytes(b"corrupt")
        downloads.clear()
        module.sync_bundle(base_url="https://bundle.test", data_root=target, timeout=10, max_workers=2)
        assert sorted(downloads) == sorted(["data/manifest.json", history_public_path])
        assert installed_history.read_bytes() == history_raw

        # The compact manifest discovers children through the verified index;
        # corrupt cached disclosure bytes are repaired without refetching it.
        installed_disclosure = target / "disclosures" / disclosure_path.name
        installed_disclosure.write_bytes(b"corrupt")
        downloads.clear()
        module.sync_bundle(base_url="https://bundle.test", data_root=target, timeout=10, max_workers=2)
        assert sorted(downloads) == sorted(["data/manifest.json", disclosure_public_path])
        assert installed_disclosure.read_bytes() == disclosure_path.read_bytes()

        # A changed sealed artifact must be downloaded, and corrupt replacement
        # bytes must leave the previous valid installation intact.
        scan_path = source / "scan-snapshot.json"
        scan_path.write_text(json.dumps(json.loads(scan_path.read_text(encoding="utf-8")), indent=3), encoding="utf-8")
        _refresh_manifest_hashes(source)

        def corrupt_download(base_url: str, public_path: str, timeout: int) -> bytes:
            raw = source_download(base_url, public_path, timeout)
            return raw + b"corrupt" if public_path == "data/scan-snapshot.json" else raw

        module._download = corrupt_download
        try:
            module.sync_bundle(
                base_url="https://bundle.test",
                data_root=target,
                timeout=10,
                max_workers=2,
            )
        except RuntimeError as exc:
            assert "byte count mismatch" in str(exc) or "SHA-256 mismatch" in str(exc)
        else:
            raise AssertionError("corrupt remote bundle was installed")
        assert (target / "manifest.json").read_bytes() == installed_manifest
    finally:
        module._download = original_download
