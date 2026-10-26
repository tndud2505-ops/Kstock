from __future__ import annotations

import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from domains.scan.analysis_logic_domain import classify_pattern
from scripts.precompute_public_chart_analysis import precompute_chart_analysis, project_chart_facts
from scripts.verify_chart_analysis import validate_chart_analysis
from shared.analysis.chart_setups import evaluate_chart_setups
from scripts.public_search_history import build_search_history

def test_search_artifact_round_trip_and_tamper(tmp_path):
    from scripts.public_search_artifact import read_search_histories, write_search_histories
    history = {"005930": {"dates": ["20261023"], "columns": {"macd_histogram": [0.0004]}}}
    index = {}
    descriptor = write_search_histories(tmp_path, index, history)
    assert read_search_histories(tmp_path, index) == history
    (tmp_path / descriptor["path"].removeprefix("data/")).write_text("{}")
    with pytest.raises(ValueError, match="integrity"):
        read_search_histories(tmp_path, index)
    index["search_history_artifact"]["path"] = "data/../outside.json"
    with pytest.raises(ValueError, match="path"):
        read_search_histories(tmp_path, index)


def test_dated_atr_matches_every_canonical_prefix():
    import math
    import pandas as pd
    from scripts.public_search_history import _dated_atr
    from shared.analysis.price_features import _wilder_atr_pct

    rng = random.Random(20420)
    rows = [{"date": str(day.date()).replace("-", ""),
             "high": 105 + rng.random() * 20, "low": 85 + rng.random() * 10,
             "close": 100 + rng.random() * 10}
            for day in pd.bdate_range("2025-01-01", periods=160)]
    rows[17]["high"] = None
    rows[34]["low"] *= -1
    rows[48]["close"] = 0
    rows[49]["high"] = None
    full = pd.DataFrame(rows)
    actual = _dated_atr(full)
    for end in range(1, len(full) + 1):
        expected = _wilder_atr_pct(full.iloc[:end])
        observed = actual[full.iloc[end - 1]["date"]]
        assert math.isnan(observed) if math.isnan(expected) else observed == expected


def test_search_history_uses_dated_prefixes_and_canonical_atr(tmp_path):
    import pandas as pd
    from shared.analysis.price_features import compute_feature_bundle
    bars = [{"date": (date(2025, 1, 1) + timedelta(days=i)).strftime("%Y%m%d"),
             "open": 100 + i / 10, "close": 100 + i / 10 + (i % 7), "high": 108 + i / 10, "low": 95 + i / 10,
             "volume": 100 + i} for i in range(220)]
    cache = tmp_path / "000001.pkl"
    full = pd.DataFrame(bars)
    full.to_pickle(cache)
    chart = {"candles": bars[-120:], "indicator_history": bars[-180:-120]}
    source = {"atr": compute_feature_bundle(full)["atr_pct"], "atr_definition": "wilder_true_range_14_v1"}
    history = build_search_history(chart, source, daily_cache=cache)
    assert len(history["dates"]) == 22
    assert all(v is not None for v in history["columns"]["ma120_change_60"])
    for offset in (-1, -7, -22):
        end = len(bars) + offset + 1
        expected = compute_feature_bundle(full.iloc[:end])
        i = history["dates"].index(bars[end-1]["date"])
        for public, canonical in (("atr", "atr_pct"), ("slope20", "slope_ma20_pct"), ("gap20", "gap_ma20_pct"), ("vol_ratio", "vol_ratio_5_20"), ("ma20_slope", "ma20_slope_pct")):
            assert history["columns"][public][i] == pytest.approx(expected[canonical], abs=1e-6)
    absent = build_search_history(chart, {})
    assert all(v is None for v in absent["columns"]["atr"])
    assert absent["columns"]["ma120_change_60"][0] is None
    assert build_search_history(chart, source, scanner_date="20250101")["dates"] == []
    cache.write_bytes(b"broken")
    assert build_search_history(chart, source, daily_cache=cache)["columns"]["gap20"] == absent["columns"]["gap20"]
    later = {"candles": bars[-120:] + [{**bars[-1], "date": "20270101", "close": 9999}], "indicator_history": bars[-180:-120]}
    future = build_search_history(later, {})
    for key in ("gap20", "slope60", "box_width_pct", "volume5_60"):
        assert future["columns"][key][-2] == absent["columns"][key][-1]


def test_search_history_keeps_atr_history_when_latest_public_atr_differs(tmp_path):
    import pandas as pd
    from shared.analysis.price_features import ATR_DEFINITION

    bars = [{
        "date": (date(2025, 1, 1) + timedelta(days=i)).strftime("%Y%m%d"),
        "open": 100 + i / 10,
        "close": 101 + i / 10,
        "high": 104 + i / 10 + (i % 3),
        "low": 98 + i / 10,
        "volume": 1000 + i,
    } for i in range(220)]
    cache = tmp_path / "000001.pkl"
    pd.DataFrame(bars).to_pickle(cache)
    chart = {"candles": bars[-120:], "indicator_history": bars[-180:-120]}
    history = build_search_history(
        chart,
        {"atr": 999.0, "atr_definition": ATR_DEFINITION},
        daily_cache=cache,
    )
    assert history["atr_history_status"] == "canonical"
    assert all(value is not None for value in history["columns"]["atr"])


def frozen_legacy_reference(**v):
    # Frozen pre-migration rules; independent from the extracted predicates.
    if any(v[k] != v[k] for k in ("cur", "slope20", "slope60", "gap_ma20_pct", "gap_ma60_pct", "atr", "pullback_from_20d_high_pct", "rebound_from_20d_low_pct")):
        return "NONE"
    s20, s60, g20, g60, atr, pb, rb, vol = (v[k] for k in ("slope20", "slope60", "gap_ma20_pct", "gap_ma60_pct", "atr", "pullback_from_20d_high_pct", "rebound_from_20d_low_pct", "vol_ratio_5_20"))
    if g20 > 12: return "EXTENDED"
    if v["ma_status"] == "MIXED" and s20 > .03 and s60 >= 0 and -2.5 <= g20 <= 4 and g60 >= -3 and rb >= 5 and atr < 3: return "EARLY_TURN"
    if s20 > .02 and s60 >= 0 and -2 <= g20 <= 3 and 3 <= pb <= 12 and atr < 1.8: return "TIGHT_BASE"
    if s20 >= 0 and s60 >= 0 and 0 <= pb <= 4 and g20 >= -1 and vol == vol and vol >= .9: return "BREAKOUT_READY"
    if s20 > .03 and s60 > .01 and -1.5 <= g20 <= 8 and atr < 3.8: return "UP_CHANNEL"
    return "WEAK_MIXED" if v["ma_status"] == "MIXED" else "NONE"


def test_legacy_priority_boundary_and_random_parity():
    rng = random.Random(19371)
    boundary = [-3, -2.5, -2, -1.5, -1, 0, .01, .02, .03, .9, 1.8, 3, 3.8, 4, 5, 8, 12, float("nan")]
    for _ in range(12000):
        v = {k: rng.choice(boundary) if rng.random() < .65 else rng.uniform(-5, 20)
             for k in ("slope20", "slope60", "gap_ma20_pct", "gap_ma60_pct", "atr", "pullback_from_20d_high_pct", "rebound_from_20d_low_pct", "vol_ratio_5_20")}
        v.update(ma_status=rng.choice(["MIXED", "BULLISH", "BEARISH"]), cur=100, ma5=None, ma20=None, ma60=None)
        assert classify_pattern(**v) == frozen_legacy_reference(**v)


def test_overlapping_rules_are_not_exclusive():
    v = dict(ma_status="MIXED", cur=100, ma5=99, ma20=99, ma60=90, slope20=.1, slope60=.1,
             gap_ma20_pct=1, gap_ma60_pct=1, atr=1, pullback_from_20d_high_pct=3,
             rebound_from_20d_low_pct=6, vol_ratio_5_20=1)
    assert evaluate_chart_setups(**v) == ("EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL", "WEAK_MIXED")
    assert classify_pattern(**v) == "EARLY_TURN"


def fixture_data(root):
    (root / "stocks").mkdir(parents=True, exist_ok=True)
    rows = [{"code": c, "current_price": 100, "ma_status": "BULLISH", "slope20": .1, "slope60": .05,
             "gap20": 1, "gap60": 2, "atr": 1, "pullback20": 6, "rebound20": 6, "vol_ratio": 1, "pattern_name": "TIGHT_BASE"}
            for c in ("000001", "000002", "000003")]
    (root / "scan-snapshot.json").write_text(json.dumps({"snapshot": {"scanned_at": "2026-09-18T16:00:00+09:00"}, "rows": rows}), encoding="utf-8")
    for c, length in (("000001", 120), ("000002", 35)):
        bars = [{"date": str(date(2025, 1, 1) + timedelta(days=i)), "open": 100 + i / 10,
                 "high": 101 + i / 10, "low": 99 + i / 10, "close": 100 + i / 10, "volume": 100} for i in range(length)]
        (root / "stocks" / f"{c}-chart.json").write_text(json.dumps({"code": c, "candles": bars}), encoding="utf-8")
    return rows


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_saved_outputs_reuse_and_input_repair(tmp_path):
    rows = fixture_data(tmp_path)
    first = precompute_chart_analysis(tmp_path)
    assert first["receipt"]["computed"] == 2
    assert first["receipt"]["unavailable"] == 1
    assert validate_chart_analysis(tmp_path)["details"] == 2
    index = json.loads((tmp_path / "chart-analysis.json").read_text(encoding="utf-8"))
    assert index["market_calendar"]["time_zone"] == "Asia/Seoul"
    assert index["market_calendar"]["closed_dates"]
    assert index["rows"]["000001"]["windows"]["240"]["status"] == "insufficient"
    assert index["rows"]["000002"]["windows"]["60"]["status"] == "insufficient"
    assert index["rows"]["000001"]["facts"] == project_chart_facts(rows[0])
    second = precompute_chart_analysis(tmp_path)
    assert second["receipt"]["reused"] == 2
    assert first["descriptor"] == second["descriptor"], "reuse receipts must not invalidate identical published results"
    path = tmp_path / "stocks/000001-chart.json"
    chart = json.loads(path.read_text(encoding="utf-8"))
    chart["candles"][-1]["volume"] += 1
    path.write_text(json.dumps(chart), encoding="utf-8")
    with pytest.raises(ValueError, match="chart input hash mismatch"):
        validate_chart_analysis(tmp_path)
    receipt = precompute_chart_analysis(tmp_path)["receipt"]
    assert receipt["reused"] == 1 and receipt["computed"] == 1
    assert validate_chart_analysis(tmp_path)["ok"]


def test_missing_features_are_unknown():
    facts = project_chart_facts({"code": "000001", "pattern_name": "EXTENDED"})
    assert facts["status"] == "insufficient" and facts["setups"] == []
    assert facts["source"]["slope20"] is None and facts["legacy_primary"] == "EXTENDED"


def test_browser_no_longer_detects_and_factory_precedes_quality():
    root = Path(__file__).resolve().parents[1]
    for file in ("public-web/src/features/chartPatterns/usePatternScan.ts", "public-web/src/pages/public/PublicStockFullChartView.tsx"):
        assert "analyzeClassicPatterns" not in (root / file).read_text(encoding="utf-8")
    text = (root / "scripts/export_public_pages_static_snapshots.py").read_text(encoding="utf-8")
    assert text.index("chart_analysis = precompute_chart_analysis(") < text.index("quality = validate_public_data(")


@pytest.mark.skipif(shutil.which("node") is None, reason="Node not installed")
def test_late_stock_quarantine_keeps_saved_analysis_coherent(tmp_path):
    from scripts.quarantine_public_pages_dist import quarantine_dist
    data = tmp_path / "dist/data"
    fixture_data(data)
    manifest = {"stock_exports": [{"code": "000001"}, {"code": "000002"}], "artifact_hashes": {}}
    manifest_path = data / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    result = precompute_chart_analysis(data)
    manifest["chart_analysis"] = result
    manifest["artifact_hashes"]["data/chart-analysis.json"] = result["descriptor"]
    manifest["artifact_hashes"][result["search_history"]["path"]] = result["search_history"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    index_before = json.loads((data / "chart-analysis.json").read_text(encoding="utf-8"))
    kept_path = tmp_path / "dist" / index_before["rows"]["000001"]["detail"]["path"]
    removed_path = tmp_path / "dist" / index_before["rows"]["000002"]["detail"]["path"]
    kept_bytes = kept_path.read_bytes()
    report = tmp_path / "quality.json"
    report.write_text(json.dumps({"ok": True, "partial_release": {
        "accepted_count": 1, "accepted_codes": ["000001"], "rejected_count": 1,
    }}), encoding="utf-8")
    quarantine = quarantine_dist(tmp_path / "dist", report)
    assert quarantine["quarantined_codes"] == ["000002"]
    assert removed_path.relative_to(tmp_path / "dist").as_posix() in quarantine["removed_files"]
    assert not removed_path.exists()
    assert kept_path.read_bytes() == kept_bytes
    checked = validate_chart_analysis(data)
    assert checked["details"] == 1 and checked["unavailable"] == 2
    index = json.loads((data / "chart-analysis.json").read_text(encoding="utf-8"))
    assert index["rows"]["000002"]["detail"] is None
    assert all(not item["matches"] for item in index["rows"]["000002"]["windows"].values())


def test_comparison_uses_completed_session_not_calendar_scan_date():
    from scripts.precompute_public_chart_analysis import comparison_session_date
    assert comparison_session_date("2026-09-21T06:37:50+09:00") == "20260918"
    assert comparison_session_date("2026-09-21T16:00:00+09:00") == "20260921"
    assert comparison_session_date("2026-09-20T16:00:00+09:00") == "20260918"
    assert comparison_session_date(None) is None


def test_shared_factors_completed_cutoff_cache_and_missing(tmp_path):
    import pandas as pd
    from shared.analysis.chart_factors import compute_chart_factor_batch
    bars = [{"date": day.strftime("%Y%m%d"), "open": 100 + i, "high": 103 + i,
             "low": 98 + i, "close": 101 + i, "volume": 1000 + i}
            for i, day in enumerate(pd.bdate_range("2025-01-01", periods=121))]
    day = bars[-2]["date"]
    result = compute_chart_factor_batch({"full": bars, "short": bars[1:]}, as_of=day, cache_root=tmp_path)
    assert result["full"]["status"] == "ok"
    assert result["short"]["status"] == "insufficient" and result["short"]["chartScore"] is None
    altered_future = [*bars[:-1], {**bars[-1], "close": 999999}]
    assert compute_chart_factor_batch({"x": altered_future}, as_of=day, cache_root=tmp_path)["x"] == result["full"]
    corrected = [dict(bar) for bar in bars]
    corrected[-3]["close"] += 1
    assert compute_chart_factor_batch({"x": corrected}, as_of=day, cache_root=tmp_path)["x"]["input_id"] != result["full"]["input_id"]
    stale = compute_chart_factor_batch({"x": bars[:-2]}, as_of=day, cache_root=tmp_path)["x"]
    assert stale["chartScore"] is None
    # A corrupt cache must be repaired from bars, never accepted as a live score.
    for file in tmp_path.glob("*.json"):
        file.write_text("{}", encoding="utf-8")
    assert compute_chart_factor_batch({"x": bars}, as_of=day, cache_root=tmp_path)["x"] == result["full"]


def test_factory_retains_only_canonical_score_input_but_preserves_history(tmp_path, monkeypatch):
    import pandas as pd
    from scripts import precompute_public_chart_analysis as factory
    from shared.analysis.chart_factors import completed_candles, compute_chart_factor_batch

    fixture_data(tmp_path)
    bars = [{"date": day.strftime("%Y%m%d"), "open": 100 + i, "high": 103 + i,
             "low": 98 + i, "close": 101 + i, "volume": 1000 + i}
            for i, day in enumerate(pd.bdate_range(end="2026-09-21", periods=421))]
    chart = {"code": "000001", "indicator_history": bars[:-120], "candles": bars[-120:]}
    (tmp_path / "stocks/000001-chart.json").write_text(json.dumps(chart), encoding="utf-8")
    baseline = compute_chart_factor_batch({"baseline": bars}, as_of="20260918", cache_root=tmp_path / "factor-cache")["baseline"]
    seen = {}
    real_history = factory.build_search_history

    def history(source, *args, **kwargs):
        if source.get("code") == "000001":
            seen["history_bars"] = len(source["indicator_history"]) + len(source["candles"])
        return real_history(source, *args, **kwargs)

    def score(sources, *, as_of):
        canonical = sources["000001"]
        assert canonical == completed_candles(bars, as_of)
        assert len(canonical) <= 120
        assert all(set(row) == {"date", "open", "high", "low", "close", "volume"} for row in canonical)
        result = compute_chart_factor_batch(sources, as_of=as_of, cache_root=tmp_path / "factor-cache")
        assert result["000001"] == baseline
        seen["scored"] = True
        return result

    monkeypatch.setattr(factory, "build_search_history", history)
    monkeypatch.setattr(factory, "compute_chart_factor_batch", score)
    factory.precompute_chart_analysis(tmp_path)
    assert seen == {"history_bars": len(bars), "scored": True}


def test_chart_policy_identity_is_portable_between_windows_and_linux(tmp_path, monkeypatch):
    from shared.analysis import chart_factors
    monkeypatch.setattr(chart_factors, "ROOT", tmp_path)
    monkeypatch.setattr(chart_factors, "SOURCE_PATHS", ("policy.ts",))
    source = tmp_path / "policy.ts"
    source.write_bytes(b"first\r\nsecond\r\n")
    windows = chart_factors.scoring_identity()
    source.write_bytes(b"first\nsecond\n")
    assert chart_factors.scoring_identity() == windows
    source.write_bytes(b"changed\nsecond\n")
    assert chart_factors.scoring_identity() != windows


def test_scan_recommendation_snapshot_replay_factor_parity(tmp_path, monkeypatch):
    import pandas as pd
    from domains.scan.scan_service_application import ScanService
    from domains.recommendation.recommendation_service_application import RecommendationService
    from shared.models import CollectedSymbolData, SymbolMeta
    from shared.analysis.chart_factors import has_chart_factors
    from shared.testing.strategy_replay import replay_dataframe
    from storage.snapshot_store import save_snapshot_json, load_snapshot_json
    bars = pd.DataFrame([{"date": day.strftime("%Y%m%d"), "open": 100 + i, "high": 103 + i,
                         "low": 98 + i, "close": 101 + i, "volume": 1000 + i}
                        for i, day in enumerate(pd.bdate_range("2025-01-01", periods=125))])
    day = bars.iloc[-1]["date"]
    monkeypatch.setattr("domains.scan.scan_service_application.latest_completed_session_date", lambda now: day)
    scan = ScanService(None, include_foreign_metrics=False)
    collected = CollectedSymbolData(code="000001", name="fixture", meta=SymbolMeta(code="000001", name="fixture"), daily_df=bars, ok=True)
    item = scan.build_scan_item_result(collected)
    row = scan.build_all_main_rows({"000001": item})[0]
    assert has_chart_factors(row)
    row.rs_scoring_version = "industry-lead-lag-daily-role-max-v1"
    row.rs_score = 60.0
    service = RecommendationService(watchlist_store=object())
    recommendations = service.build_recommendations([row], watchlist_codes=set())
    result = recommendations[0]
    assert (result.chart_type_score, result.trend_structure_score) == (row.chart_type_score, row.trend_structure_score)
    path = tmp_path / "snapshot.json"
    save_snapshot_json(service.build_snapshot(recommendations), path)
    loaded = load_snapshot_json(path).items[0]
    assert has_chart_factors(loaded)
    replay = replay_dataframe(df=bars, code="000001", name="fixture", group_key="test", target_sessions={day})
    assert replay.rows[0].chart_type_score == row.chart_type_score
    assert replay.rows[0].trend_structure_score == row.trend_structure_score
    row.chart_type_score = None
    unavailable = service.build_recommendations([row], watchlist_codes=set())[0]
    assert unavailable.total_score is None
    row.score_model_version = "candidate-four-factor-v1"
    assert not has_chart_factors(row)
