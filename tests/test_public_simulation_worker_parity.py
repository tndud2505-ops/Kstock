from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from domains.recommendation.simulation_service import summarize_shortterm_simulation_base


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


def _base_fixture() -> dict[str, object]:
    codes = ("000001", "000002")
    symbol_meta = [
        {"code": "000001", "name": "RS 종목", "group_key": "테스트", "rs_score": 80.0},
        {"code": "000002", "name": "차트 종목", "group_key": "테스트", "rs_score": 50.0},
    ]
    replays = []
    anomaly_history = []
    for code_index, code in enumerate(codes):
        rows = []
        anomaly_rows = []
        for index in range(1, 26):
            date = f"202601{index:02d}"
            base_price = 100.0 + code_index * 20.0 + index
            active = index in {5, 6, 7, 11, 12, 13, 18, 19, 20}
            rows.append(
                {
                    "date": date,
                    "open": base_price,
                    "high": base_price + 3.0,
                    "low": base_price - 2.0,
                    "close": base_price + (1.0 if code_index == 0 else -0.5),
                    "trade_setup": "breakout" if active else "none",
                    "trade_side": "long" if active else "",
                    "total_score": 0.0,
                    "pattern_score": 40.0 if code_index == 0 else 90.0,
                    "rs_score": 85.0 if code_index == 0 else 45.0,
                    "rs_gap": 80.0 if code_index == 0 else 20.0,
                    "similarity": 0.1 if code_index == 0 else 0.9,
                    "quality_score": 60.0,
                    "gap20": 1.5,
                    "gap60": 2.0,
                    "atr": 1.0,
                    "vol_ratio": 1.2,
                    "stop_loss": base_price - 5.0,
                    "target_1": base_price + 8.0,
                }
            )
            anomaly_rows.append(
                {
                    "date": date,
                    "short_trade_ratio": 38.0 if code_index == 0 else 5.0,
                    "short_trade_ratio_5d": 35.0 if code_index == 0 else 5.0,
                    "short_trade_ratio_20d": 30.0 if code_index == 0 else 5.0,
                    "loan_change_5d_pct": 40.0 if code_index == 0 else 0.0,
                    "availability_status": "derived_unverified",
                }
            )
        replays.append({"code": code, "name": symbol_meta[code_index]["name"], "rows": rows})
        anomaly_history.append({"code": code, "rows": anomaly_rows})
    return {
        "schema_version": 5,
        "base_id": "a" * 64,
        "max_window": "1y",
        "symbol_meta": symbol_meta,
        "replays": replays,
        "anomaly_history": anomaly_history,
        "meta": {
            "base_id": "a" * 64,
            "simulation_logic_version": "shortterm-pit-next-open-v1",
            "rs_scoring_version": "group-laggard-follow-pit-v1",
            "universe_id": "public_scan_common_equity_v1",
            "universe_count": 2,
            "membership_fingerprint": "b" * 64,
            "membership_mode": "current_core_replayed",
            "selection_mode": "date_local_full_universe",
            "signal_price_cutoff": "close",
            "execution_price_basis": "next_session_open",
            "anomaly_history_mode": "derived_unverified_scored",
            "anomaly_scoring_version": "short-loan-composite-risk-v2",
            "anomaly_history_row_count": 50,
            "replay_row_count": 50,
            "rs_component_row_count": 50,
            "rs_component_coverage_ratio": 1.0,
            "snapshot_scanned_at": "2026-01-25T06:00:00+09:00",
            "simulation_filter_version": 1,
        },
    }


def _browser_summary(tmp_path: Path, base: dict[str, object], query: dict[str, object]) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path / "compiled"
    subprocess.run(
        [
            "node",
            str(PUBLIC_WEB / "node_modules" / "typescript" / "bin" / "tsc"),
            "-p",
            str(PUBLIC_WEB / "tsconfig.json"),
            "--noEmit",
            "false",
            "--outDir",
            str(output),
        ],
        cwd=PUBLIC_WEB,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    engine_path = next(output.rglob("shorttermSimulationEngine.js"))
    script = """
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const engine = await import(process.argv[1]);
process.stdout.write(JSON.stringify(engine.summarizeShorttermSimulationBase(input.base, input.query)));
"""
    completed = subprocess.run(
        ["node", "--input-type=module", "-e", script, engine_path.as_uri()],
        input=json.dumps({"base": base, "query": query}, ensure_ascii=False),
        cwd=PUBLIC_WEB,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return json.loads(completed.stdout)


def test_browser_worker_matches_canonical_python_simulation(tmp_path: Path) -> None:
    base = _base_fixture()
    query = {
        "window": "1m",
        "industry": "all",
        "top_n": 1,
        "min_total_score": 50.0,
        "score_preset": "custom",
        "score_weights": {"rs": 70.0, "chart": 20.0, "quality": 10.0},
        "quality_weights": {"atr": 20.0, "gap20": 30.0, "gap60": 30.0, "vol_ratio": 20.0},
        "rs_score_parameters": {"gap_weight": 65.0, "similarity_weight": 35.0, "score_max": 100.0},
        "anomaly_risk_weights": {"max_penalty": 8.0},
    }
    expected = summarize_shortterm_simulation_base(
        base,
        window="1m",
        industry="all",
        top_n=1,
        min_total_score=50.0,
        score_preset="custom",
        score_weights=query["score_weights"],
        quality_weights=query["quality_weights"],
        rs_score_parameters=query["rs_score_parameters"],
        anomaly_risk_weights=query["anomaly_risk_weights"],
    )
    observed = _browser_summary(tmp_path, base, query)
    for field in ("filters", "coverage", "models", "trade_rows", "methodology"):
        assert observed[field] == expected[field]


def test_browser_worker_recomputes_when_rs_weight_changes(tmp_path: Path) -> None:
    base = _base_fixture()
    rs_query = {
        "window": "1m",
        "top_n": 1,
        "min_total_score": 50.0,
        "score_preset": "custom",
        "score_weights": {"rs": 80.0, "chart": 10.0, "quality": 10.0},
    }
    chart_query = {
        **rs_query,
        "score_weights": {"rs": 10.0, "chart": 80.0, "quality": 10.0},
    }
    rs_summary = _browser_summary(tmp_path / "rs", base, rs_query)
    chart_summary = _browser_summary(tmp_path / "chart", base, chart_query)
    assert rs_summary["trade_rows"] != chart_summary["trade_rows"]

def test_browser_worker_recomputes_when_rs_formula_weights_change(tmp_path: Path) -> None:
    base = _base_fixture()
    gap_query = {
        "window": "1m",
        "top_n": 1,
        "min_total_score": 50.0,
        "score_preset": "custom",
        "score_weights": {"rs": 100.0, "chart": 0.0, "quality": 0.0},
        "rs_score_parameters": {"gap_weight": 90.0, "similarity_weight": 10.0, "score_max": 100.0},
    }
    similarity_query = {
        **gap_query,
        "rs_score_parameters": {"gap_weight": 10.0, "similarity_weight": 90.0, "score_max": 100.0},
    }
    gap_summary = _browser_summary(tmp_path / "gap", base, gap_query)
    similarity_summary = _browser_summary(tmp_path / "similarity", base, similarity_query)
    assert gap_summary["trade_rows"]
    assert similarity_summary["trade_rows"]
    assert gap_summary["trade_rows"][0]["code"] == "000001"
    assert similarity_summary["trade_rows"][0]["code"] == "000002"
