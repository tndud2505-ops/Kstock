from __future__ import annotations

import hashlib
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

from domains.risk.premarket_parameter_policy import build_public_parameter_defaults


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


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _file_descriptor(path: Path, public_path: str) -> dict[str, object]:
    return {
        "path": public_path,
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def _checked_in_score_weights() -> dict[str, float]:
    outer = build_public_parameter_defaults()["shortterm"]["score"]["outer"]
    return {
        "rs": float(outer["rs"]),
        "pattern": float(outer["pattern"]),
        "quality": float(outer["quality"]),
    }


def _weighted_total(*, rs: float, pattern: float, quality: float) -> float:
    weights = _checked_in_score_weights()
    return round(
        weights["rs"] / 100.0 * rs
        + weights["pattern"] / 100.0 * pattern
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


def _simulation_summary_fixture(
    scanned_at: str,
    codes: tuple[str, ...] = ("000001", "000002"),
    *,
    anomaly_history_mode: str = "unavailable_not_scored",
) -> dict[str, object]:
    universe_count = len(codes)
    base_id = "a" * 64
    membership_fingerprint = hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()
    meta = {
        "base_id": base_id,
        "simulation_logic_version": "shortterm-pit-next-open-v2",
        "rs_scoring_version": "industry-lead-lag-daily-role-max-v1",
        "universe_id": "public_scan_common_equity_v1",
        "universe_count": universe_count,
        "membership_fingerprint": membership_fingerprint,
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "execution_price_basis": "next_session_open",
        "anomaly_history_mode": anomaly_history_mode,
        "anomaly_scoring_version": "short-value-loan-composite-risk-v3",
        "anomaly_history_row_count": (
            12 if anomaly_history_mode == "derived_unverified_scored" else 0
        ),
        "replay_row_count": universe_count,
        "rs_component_row_count": 0,
        "rs_component_coverage_ratio": 0.0,
        "snapshot_scanned_at": scanned_at,
        "simulation_filter_version": 3,
        "raw_row_count": universe_count,
        "raw_bullish_count": 0,
        "included_row_count": universe_count,
        "included_bullish_count": 0,
        "excluded_row_count": 0,
        "excluded_bullish_count": 0,
    }
    empty_model = {
        "cumulative_return_pct": 0.0,
        "max_drawdown_pct": 0.0,
        "win_rate_pct": 0.0,
        "average_trade_return_pct": 0.0,
        "median_hold_days": 0,
        "trade_count": 0,
        "equity_curve": [
            {
                "date": "20260701",
                "daily_return_pct": 0.0,
                "cumulative_return_pct": 0.0,
                "open_position_count": 0,
            }
        ],
        "trade_rows": [],
    }
    return {
        "filters": {
            "window": "1m",
            "industry": "all",
            "top_n": 10,
            "start_date": "20260701",
            "end_date": "20260702",
            "available_start_date": "20260701",
            "available_end_date": "20260702",
            "date_options": ["20260701", "20260702"],
            "score_preset": "custom",
            "score_weights": {
                "rs": _checked_in_score_weights()["rs"],
                "chart": _checked_in_score_weights()["pattern"],
                "quality": _checked_in_score_weights()["quality"],
            },
            "quality_weights": {"atr": 25.0, "gap20": 25.0, "gap60": 25.0, "vol_ratio": 25.0},
            "window_options": [{"key": "1m", "label": "1m"}],
            "industry_options": [{"key": "all", "label": "all"}],
            "top_n_min": 1,
            "top_n_max": 30,
        },
        "coverage": {
            "source_symbols": universe_count,
            "simulated_symbols": universe_count,
            "excluded_symbols": 0,
            "recommendation_episodes": 0,
            "completed_trades": 0,
        },
        "models": {
            "recommendation_lifecycle": dict(empty_model),
            "recommendation_plan_guard": dict(empty_model),
        },
        "trade_rows": [],
        "methodology": {
            "entry_rule": "signal close, next open",
            "exit_rule": "next open",
            "reentry_rule": "new_trade_after_signal_returns",
            "portfolio_rule": "top_n_per_day_equal_weight",
            "price_basis": "next_session_open",
            "fees_slippage_included": False,
            "selection_mode": "date_local_full_universe",
            "membership_mode": "current_core_replayed",
            "anomaly_history_mode": anomaly_history_mode,
        },
        "meta": meta,
    }


def _simulation_base_fixture(
    scanned_at: str,
    codes: tuple[str, ...] = ("000001", "000002"),
    *,
    anomaly_history_mode: str = "unavailable_not_scored",
) -> dict[str, object]:
    summary = _simulation_summary_fixture(
        scanned_at,
        codes,
        anomaly_history_mode=anomaly_history_mode,
    )
    meta = dict(summary["meta"])
    anomaly_history = []
    if anomaly_history_mode == "derived_unverified_scored":
        anomaly_history = [
            {
                "code": code,
                "rows": [
                    {
                        "date": f"202607{day:02d}",
                        "short_trade_ratio": 7.5,
                        "short_trade_ratio_5d": 6.0,
                        "short_trade_ratio_20d": 5.0,
                        "loan_change_5d_pct": 4.2,
                    }
                    for day in range(1, 7)
                ],
            }
            for code in codes
        ]
    return {
        "schema_version": 5,
        "base_id": meta["base_id"],
        "max_window": "1y",
        "meta": meta,
        "symbol_meta": [
            {"code": code, "name": f"Stock {index}", "group_key": "group", "rs_score": 70.0}
            for index, code in enumerate(codes, start=1)
        ],
        "replays": [
            {
                "code": code,
                "name": f"Stock {index}",
                "rows": [
                    {
                        "date": "20260701",
                        "open": 100.0,
                        "high": 102.0,
                        "low": 99.0,
                        "close": 101.0,
                        "trade_setup": "none",
                        "trade_side": "avoid",
                        "total_score": 50.0,
                        "pattern_score": 40.0,
                        "rs_score": 70.0,
                        "rs_gap": None,
                        "similarity": None,
                        "quality_score": 60.0,
                        "gap20": 1.5,
                        "gap60": 2.0,
                        "atr": 1.0,
                        "vol_ratio": 1.2,
                        "stop_loss": None,
                        "target_1": None,
                    }
                ],
            }
            for index, code in enumerate(codes, start=1)
        ],
        "anomaly_history": anomaly_history,
    }


def _candidate_grid_weights() -> list[dict[str, float]]:
    combinations: list[dict[str, float]] = []
    seen: set[tuple[float, float, float]] = set()

    def add(rs: float, pattern: float, quality: float) -> None:
        weights = {"rs": rs, "pattern": pattern, "quality": quality}
        key = (rs, pattern, quality)
        if key not in seen:
            seen.add(key)
            combinations.append(weights)

    add(50.0, 35.0, 15.0)
    for quality in (10.0, 15.0, 20.0):
        for rs in range(30, 75, 5):
            pattern = 100.0 - float(rs) - quality
            if 15.0 <= pattern <= 60.0:
                add(float(rs), pattern, quality)
    return combinations


def _weight_grid_fixture(
    scanned_at: str,
    codes: tuple[str, ...],
    *,
    anomaly_history_mode: str = "unavailable_not_scored",
) -> dict[str, object]:
    summary = _simulation_summary_fixture(
        scanned_at,
        codes,
        anomaly_history_mode=anomaly_history_mode,
    )
    meta = {
        **dict(summary["meta"]),
        "fees_slippage_included": False,
        "price_basis": "next_session_open",
    }
    return {
        "grid_version": "candidate-main-v1",
        "window": "3m",
        "results": [
            {
                "weights": weights,
                "metrics": {
                    "cumulative_return_pct": 0.0,
                    "max_drawdown_pct": 0.0,
                    "average_trade_return_pct": 0.0,
                    "win_rate_pct": 0.0,
                    "trade_count": 0.0,
                },
                "filters": {"window": "3m"},
            }
            for weights in _candidate_grid_weights()
        ],
        "meta": meta,
        "promotion_eligible": False,
    }


def _candidate_weight_policy_fixture(
    scanned_at: str,
    codes: tuple[str, ...],
    *,
    anomaly_history_mode: str = "unavailable_not_scored",
) -> dict[str, object]:
    grid = _weight_grid_fixture(
        scanned_at,
        codes,
        anomaly_history_mode=anomaly_history_mode,
    )
    meta = dict(grid["meta"])
    selected_weights = {"rs": 50.0, "pattern": 35.0, "quality": 15.0}
    generated_at_dt = datetime.now(timezone.utc)
    generated_at = generated_at_dt.isoformat()
    session_date = generated_at_dt.astimezone(timezone(timedelta(hours=9))).date().isoformat()
    identity = {
        "window": "3m",
        "base_id": meta["base_id"],
        "membership_fingerprint": meta["membership_fingerprint"],
        "selected_weights": selected_weights,
    }
    policy_meta_fields = (
        "universe_id",
        "universe_count",
        "membership_mode",
        "selection_mode",
        "signal_price_cutoff",
        "simulation_logic_version",
        "rs_scoring_version",
        "anomaly_history_mode",
        "anomaly_scoring_version",
        "anomaly_history_row_count",
        "price_basis",
        "fees_slippage_included",
        "base_id",
        "membership_fingerprint",
        "snapshot_scanned_at",
    )
    return {
        "schema_version": 2,
        "policy_id": hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
        "window": "3m",
        "generated_at": generated_at,
        "session_date": session_date,
        "display_performance_window": "1m",
        "research_only": True,
        "live_authority": False,
        "candidate_score_source": "public_3m_research_replay",
        "selection_objective": "max_recommendation_plan_guard_cumulative_return_pct",
        "selected_weights": selected_weights,
        "selected_metrics": dict(grid["results"][0]["metrics"]),
        "evaluated_count": len(_candidate_grid_weights()),
        "research_timing": {
            "status": "not_recorded_legacy_artifact",
            "clock": "not_recorded",
            "combination_count": len(_candidate_grid_weights()),
            "completed_count": 0,
            "attempt_count": 0,
            "total_duration_seconds": None,
            "sum_combination_duration_seconds": None,
            "average_combination_duration_seconds": None,
            "min_combination_duration_seconds": None,
            "max_combination_duration_seconds": None,
            "projected_total_duration_seconds": None,
            "combinations": [],
        },
        "promotion_eligible": False,
        "evidence_status": "needs_evidence",
        "limitations": {
            "point_in_time_membership_included": False,
            "fees_slippage_included": False,
            "historical_anomaly_scoring_included": (
                anomaly_history_mode == "derived_unverified_scored"
            ),
        },
        "meta": {field: meta.get(field) for field in policy_meta_fields},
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
    anomaly_history_mode: str = "unavailable_not_scored",
) -> None:
    now = datetime.now(timezone.utc).astimezone()
    scanner_as_of = (now - timedelta(hours=scanner_age_hours)).isoformat()
    longterm_as_of = (now - timedelta(days=longterm_age_days)).isoformat()
    codes = ("000001", "000002")
    anomaly_payload = _anomaly_fixture(universe_count=len(codes))
    parameter_defaults = build_public_parameter_defaults()
    candidate_weight_policy = _candidate_weight_policy_fixture(
        scanner_as_of,
        codes,
        anomaly_history_mode=anomaly_history_mode,
    )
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
                rs=40 + index,
                pattern=20 + index,
                quality=30 + index,
            ),
            "rs_score": 40 + index,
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
        row["reason"] = f"{row['signal_state']} / {row['pattern_name']} / RS 점수 {float(row['rs_score']):.0f}"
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
                "membership_fingerprint": candidate_weight_policy["meta"]["membership_fingerprint"],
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
    simulation_summary = _simulation_summary_fixture(
        scanner_as_of,
        codes,
        anomaly_history_mode=anomaly_history_mode,
    )
    simulation_meta = simulation_summary["meta"]
    _write_json(data_root / "shortterm-simulation-summary.json", simulation_summary)
    _write_json(data_root / "anomaly-summary.json", anomaly_payload)
    _write_json(data_root / "candidate-weight-policy.json", candidate_weight_policy)
    _write_json(
        data_root / "parameter-defaults.json",
        parameter_defaults,
    )
    simulation_base = _simulation_base_fixture(
        scanner_as_of,
        codes,
        anomaly_history_mode=anomaly_history_mode,
    )
    simulation_base["schema_version"] = 6
    replay_public_path = f"data/simulation/shortterm-replay-{str(simulation_meta['base_id'])[:16]}.json"
    replay_path = data_root / replay_public_path.removeprefix("data/")
    _write_json(replay_path, simulation_base)
    replay_descriptor = {
        **_file_descriptor(replay_path, replay_public_path),
        "schema_version": 6,
        "base_id": simulation_meta["base_id"],
        "membership_fingerprint": simulation_meta["membership_fingerprint"],
        "universe_count": len(codes),
        "snapshot_scanned_at": scanner_as_of,
        "replay_count": len(codes),
        "replay_row_count": len(codes),
        "rs_component_row_count": 0,
        "rs_component_coverage_ratio": 0.0,
        "anomaly_history_row_count": simulation_meta["anomaly_history_row_count"],
    }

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
        "simulation_policy": {
            "window": "1m",
            "display_performance_window": "1m",
            "weight_selection_window": "3m",
            "selection_mode": "date_local_full_universe",
            "membership_mode": "current_core_replayed",
            "anomaly_history_mode": anomaly_history_mode,
            "anomaly_scoring_version": simulation_meta["anomaly_scoring_version"],
            "anomaly_history_row_count": simulation_meta["anomaly_history_row_count"],
            "execution_price_basis": "next_session_open",
            "fees_slippage_included": False,
            "research_only": True,
            "live_authority": False,
            "research_display_weights": candidate_weight_policy["selected_weights"],
            "research_artifact_base_id": candidate_weight_policy["meta"]["base_id"],
            "research_artifact_generated_at": candidate_weight_policy["generated_at"],
            "effective_profile_weights": applied_weights,
            "candidate_score_source": "public_3m_research_replay",
            "candidate_weight_policy_id": candidate_weight_policy["policy_id"],
            "reference_weights": {"rs": 50.0, "pattern": 35.0, "quality": 15.0},
        },
    }
    artifact_hashes = {
        public_path: _file_descriptor(data_root / filename, public_path)
        for filename, public_path in (
            ("scan-snapshot.json", "data/scan-snapshot.json"),
            ("anomaly-summary.json", "data/anomaly-summary.json"),
            ("shortterm-simulation-summary.json", "data/shortterm-simulation-summary.json"),
            ("candidate-weight-policy.json", "data/candidate-weight-policy.json"),
            ("parameter-defaults.json", "data/parameter-defaults.json"),
            ("longterm-summary.json", "data/longterm-summary.json"),
            ("longterm-taxonomy.json", "data/longterm-taxonomy.json"),
            ("longterm-theme-map.json", "data/longterm-theme-map.json"),
            ("longterm-evidence.json", "data/longterm-evidence.json"),
        )
    }
    artifact_hashes[replay_public_path] = _file_descriptor(replay_path, replay_public_path)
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
        "weekly_search_date": parameter_defaults["selection"].get(
            "weekly_search_date"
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
            "simulation_provenance": {
                "base_id": simulation_meta["base_id"],
                "simulation_logic_version": simulation_meta["simulation_logic_version"],
                "rs_scoring_version": simulation_meta["rs_scoring_version"],
                "universe_id": simulation_meta["universe_id"],
                "universe_count": simulation_meta["universe_count"],
                "membership_fingerprint": simulation_meta["membership_fingerprint"],
                "membership_mode": simulation_meta["membership_mode"],
                "selection_mode": simulation_meta["selection_mode"],
                "anomaly_history_mode": simulation_meta["anomaly_history_mode"],
                "anomaly_scoring_version": simulation_meta["anomaly_scoring_version"],
                "anomaly_history_row_count": simulation_meta["anomaly_history_row_count"],
                "snapshot_scanned_at": simulation_meta["snapshot_scanned_at"],
                "window": "1m",
                "score_weights": {
                    "rs": _checked_in_score_weights()["rs"],
                    "chart": _checked_in_score_weights()["pattern"],
                    "quality": _checked_in_score_weights()["quality"],
                },
            },
            "candidate_weight_policy": candidate_weight_policy,
            "simulation_replay": replay_descriptor,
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


def test_successful_export_replaces_old_anomaly_with_validated_rest_snapshot(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc).astimezone()
    scanned_at = now.isoformat()
    codes = ("000001", "000002")
    rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "group_key": "group",
            "signal_state": "NEUTRAL",
            "pattern_name": "WEAK_MIXED",
            "primary_chart_state": "WEAK_MIXED",
            "scanned_at": scanned_at,
            "total_score": 50 + index,
            "rs_score": 40 + index,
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
    simulation_summary = _simulation_summary_fixture(scanned_at, codes)
    simulation_meta = simulation_summary["meta"]
    simulation_base = {
        "schema_version": 5,
        "base_id": simulation_meta["base_id"],
        "max_window": "1y",
        "meta": simulation_meta,
        "symbol_meta": [
            {"code": code, "name": row["name"], "group_key": "group", "rs_score": 70.0}
            for code, row in zip(codes, rows, strict=True)
        ],
        "replays": [
            {
                "code": code,
                "name": row["name"],
                "rows": [
                    {
                        "date": now.date().strftime("%Y%m%d"),
                        "open": 100.0,
                        "high": 102.0,
                        "low": 99.0,
                        "close": 101.0,
                        "trade_setup": "none",
                        "trade_side": "avoid",
                        "total_score": 50.0,
                        "pattern_score": 40.0,
                        "rs_score": 70.0,
                        "rs_gap": None,
                        "similarity": None,
                        "quality_score": 60.0,
                        "gap20": 1.5,
                        "gap60": 2.0,
                        "atr": 1.0,
                        "vol_ratio": 1.2,
                        "stop_loss": None,
                        "target_1": None,
                    }
                ],
            }
            for code, row in zip(codes, rows, strict=True)
        ],
        "anomaly_history": [],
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
        "/api/simulation/shortterm/summary": simulation_summary,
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
    for code in codes:
        cache_path = tmp_path / "cache" / "daily" / f"{code}.pkl"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(b"fixture")
    _write_json(
        tmp_path / "cache" / "public_shortterm_simulation_replay_export.json",
        simulation_base,
    )
    _write_json(
        tmp_path / "cache" / "public_shortterm_weight_grid_3m.json",
        _weight_grid_fixture(scanned_at, codes),
    )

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
    assert "news" not in published_anomaly
    assert not (public_data / "sentinel.json").exists()
    manifest = json.loads((public_data / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["preserved_files"] == []
    assert manifest["data_as_of"]["anomaly"] == published_anomaly["snapshot"]["collected_at"]
    anomaly_exports = [item for item in manifest["exports"] if item["path"] == "/api/anomaly/summary"]
    assert anomaly_exports == [
        {
            "path": "/api/anomaly/summary",
            "output": "data/anomaly-summary.json",
            "bytes": (public_data / "anomaly-summary.json").stat().st_size,
        }
    ]


def test_linux_export_keeps_full_simulation_replay_server_side(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("public_static_export_contract", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = "2025-07-03T18:00:00+09:00"
    codes = ("000001", "000002")
    anomaly_history_mode = "derived_unverified_scored"
    simulation_summary = _simulation_summary_fixture(
        scanned_at,
        codes,
        anomaly_history_mode=anomaly_history_mode,
    )
    simulation_meta = simulation_summary["meta"]
    simulation_base = {
        "schema_version": 5,
        "base_id": simulation_meta["base_id"],
        "max_window": "1y",
        "meta": simulation_meta,
        "symbol_meta": [
            {"code": "000001", "name": "Stock 1", "group_key": "group", "rs_score": 70.0},
            {"code": "000002", "name": "Stock 2", "group_key": "group", "rs_score": 68.0},
        ],
        "replays": [
            {
                "code": code,
                "name": f"Stock {index}",
                "rows": [
                    {
                        "date": "20250703",
                        "open": 100.0,
                        "high": 102.0,
                        "low": 99.0,
                        "close": 101.0,
                        "trade_setup": "none",
                        "trade_side": "avoid",
                        "total_score": 50.0,
                        "pattern_score": 40.0,
                        "rs_score": 70.0,
                        "rs_gap": None,
                        "similarity": None,
                        "quality_score": 60.0,
                        "gap20": 1.5,
                        "gap60": 2.0,
                        "atr": 1.0,
                        "vol_ratio": 1.2,
                        "stop_loss": None,
                        "target_1": None,
                    }
                ],
            }
            for index, code in enumerate(("000001", "000002"), start=1)
        ],
        "anomaly_history": _simulation_base_fixture(
            scanned_at,
            codes,
            anomaly_history_mode=anomaly_history_mode,
        )["anomaly_history"],
    }
    scan_rows = [
        {"code": "000001", "name": "Stock 1", "group_key": "group"},
        {"code": "000002", "name": "Stock 2", "group_key": "group"},
    ]

    def fake_fetch(_base: str, endpoint: str, _timeout: int):
        if endpoint == "/health":
            return {"ok": True}
        if endpoint == "/api/scan/snapshot":
            return {"snapshot": {"scanned_at": scanned_at}, "rows": scan_rows}
        if endpoint == "/api/anomaly/summary":
            return {"snapshot": {"collected_at": scanned_at}}
        if endpoint.startswith("/api/simulation/shortterm/summary?"):
            return simulation_summary

        if endpoint == "/api/longterm/summary":
            return {"snapshot_scanned_at": scanned_at, "candidates": [{"code": "000001"}]}
        if endpoint in {"/api/longterm/taxonomy", "/api/longterm/theme-map", "/api/longterm/evidence"}:
            return {}
        if endpoint.startswith("/api/stocks/") and "/chart" in endpoint:
            code = endpoint.split("/")[3]
            return {"code": code, "candles": []}
        if endpoint.startswith("/api/stocks/"):
            return {"code": endpoint.rsplit("/", 1)[-1]}
        raise AssertionError(f"unexpected endpoint: {endpoint}")

    research_grid = _weight_grid_fixture(
        "2025-06-29T18:00:00+09:00",
        ("100001", "100002", "100003"),
        anomaly_history_mode=anomaly_history_mode,
    )
    research_grid["meta"]["base_id"] = "b" * 64

    original_fetch = module._fetch_json
    original_validate = module.validate_public_data
    module._fetch_json = fake_fetch
    module.validate_public_data = lambda *_args, **_kwargs: {"ok": True}
    try:
        result = module.export_bundle(
            project_root=tmp_path,
            api_base="http://public-api.test",
            deployment_mode="production",
            stock_detail_limit=2,
            chart_period=120,
            min_scan_rows=2,
            expected_stock_count=2,
            timeout=1,
            max_workers=1,
            progress_every=1,
            allow_in_place_fallback=False,
            simulation_replay_loader=lambda: simulation_base,
            weight_grid_loader=lambda: research_grid,
        )
    finally:
        module._fetch_json = original_fetch
        module.validate_public_data = original_validate

    replay_descriptor = result["manifest"]["simulation_replay"]
    replay_path = tmp_path / "public-web" / "public" / replay_descriptor["path"]
    assert replay_path.is_file()
    assert hashlib.sha256(replay_path.read_bytes()).hexdigest() == replay_descriptor["sha256"]
    assert any(
        item["path"] == "internal:public_shortterm_simulation_replay_base"
        for item in result["manifest"]["exports"]
    )
    candidate_policy = result["manifest"]["candidate_weight_policy"]
    assert candidate_policy["meta"]["anomaly_history_mode"] == anomaly_history_mode
    assert candidate_policy["meta"]["universe_count"] == 3
    assert candidate_policy["meta"]["base_id"] != simulation_meta["base_id"]
    assert candidate_policy["limitations"]["historical_anomaly_scoring_included"] is True
    assert result["manifest"]["simulation_provenance"]["anomaly_history_mode"] == anomaly_history_mode
    assert (
        result["manifest"]["deployment_contract"]["simulation_policy"]["anomaly_history_mode"]
        == anomaly_history_mode
    )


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
    grid = _weight_grid_fixture(scanned_at, codes)
    for item in grid["results"]:
        item["metrics"]["cumulative_return_pct"] = 1.0
        item["metrics"]["trade_count"] = 4.0
        if item["weights"] == {"rs": 30.0, "pattern": 60.0, "quality": 10.0}:
            item["metrics"].update(
                {
                    "cumulative_return_pct": 5.0,
                    "max_drawdown_pct": -2.0,
                    "average_trade_return_pct": 0.8,
                    "win_rate_pct": 60.0,
                    "trade_count": 5.0,
                }
            )
    research_policy = exporter._build_candidate_weight_policy(
        grid,
        expected_universe_codes=set(codes),
    )
    parameter_defaults = build_public_parameter_defaults()
    scan = {
        "snapshot": {"scanned_at": scanned_at, "total_scanned": 2},
        "rows": [
            {
                "code": "000001",
                "signal_state": "NEUTRAL",
                "pattern_name": "TEST",
                "rs_score": 100.0,
                "pattern_score": 0.0,
                "quality_score": 0.0,
            },
            {
                "code": "000002",
                "signal_state": "NEUTRAL",
                "pattern_name": "TEST",
                "rs_score": 0.0,
                "pattern_score": 100.0,
                "quality_score": 0.0,
            },
        ],
    }

    applied = exporter._apply_runtime_profile_to_scan(scan, parameter_defaults)

    assert research_policy["selected_weights"] == {"rs": 30.0, "pattern": 60.0, "quality": 10.0}
    assert parameter_defaults["shortterm"]["score"]["outer"] == (
        _checked_in_score_weights()
    )
    assert [row["code"] for row in applied["rows"]] == ["000001", "000002"]
    assert [row["total_score"] for row in applied["rows"]] == [45.0, 40.0]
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

def test_weight_grid_cache_is_precomputed_per_combination_with_timing(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("public_static_weight_grid_cache_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = _iso_now()
    codes = ("000001", "000002")
    calls: list[str] = []

    def fake_fetch(_base: str, endpoint: str, _timeout: int):
        calls.append(endpoint)
        if endpoint == "/api/scan/snapshot":
            return {"scanned_at": scanned_at, "rows": [{"code": code} for code in codes]}
        summary = _simulation_summary_fixture(scanned_at, codes)
        summary["filters"]["window"] = "3m"
        summary["filters"]["top_n"] = 5
        return summary

    original_fetch = module._fetch_json
    module._fetch_json = fake_fetch
    try:
        result = module.refresh_weight_grid_cache(
            project_root=tmp_path,
            api_base="http://public-api.test",
            timeout=1,
        )
    finally:
        module._fetch_json = original_fetch

    assert result["ok"] is True
    assert calls[0] == "/api/scan/snapshot"
    assert len(calls) == 1 + len(_candidate_grid_weights())
    assert all(call.startswith("/api/simulation/shortterm/summary?") for call in calls[1:])
    cached = module._load_cached_weight_grid(tmp_path)
    assert datetime.fromisoformat(cached["artifact_generated_at"]).tzinfo is not None
    assert cached["timing"]["status"] == "complete"
    assert cached["timing"]["combination_count"] == len(_candidate_grid_weights())
    assert cached["timing"]["completed_count"] == len(_candidate_grid_weights())
    assert len(cached["timing"]["combinations"]) == len(_candidate_grid_weights())
    assert all(float(row["duration_seconds"]) >= 0.0 for row in cached["results"])
    progress = json.loads((tmp_path / "tmp" / "public_shortterm_weight_grid_3m.progress.json").read_text(encoding="utf-8"))
    assert progress["status"] == "complete"
    assert progress["timing"]["completed_count"] == len(_candidate_grid_weights())


def test_large_weight_grid_uses_partitioned_summary_instead_of_public_api(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "public_static_partitioned_weight_grid_test", PYTHON_EXPORT_SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = _iso_now()
    codes = tuple(f"{index:06d}" for index in range(1, 1_002))
    descriptor_path = tmp_path / "cache" / "public_feature_tape_set_descriptor.json"
    descriptor_path.parent.mkdir(parents=True)
    descriptor_path.write_text("{}", encoding="utf-8")
    summary = _simulation_summary_fixture(scanned_at, codes)
    summary["filters"]["window"] = "3m"
    summary["filters"]["top_n"] = 5
    partitioned_calls: list[dict[str, object]] = []

    def fake_fetch(_base: str, endpoint: str, _timeout: int):
        if endpoint == "/api/scan/snapshot":
            return {"scanned_at": scanned_at, "rows": [{"code": code} for code in codes]}
        raise AssertionError("large weight grid must not call the public simulation API")

    def fake_partitioned(**kwargs):
        partitioned_calls.append(kwargs)
        return summary

    module._fetch_json = fake_fetch
    module._summarize_partitioned_feature_tape = fake_partitioned
    module._compile_partitioned_summary_runtime = lambda **_kwargs: (
        tmp_path / "loader.js",
        tmp_path / "engine.js",
    )
    result = module.refresh_weight_grid_cache(
        project_root=tmp_path,
        api_base="http://public-api.test",
        timeout=1,
    )

    assert result["ok"] is True
    assert len(partitioned_calls) == len(_candidate_grid_weights())
    assert all(call["query"]["window"] == "3m" for call in partitioned_calls)
    compiled_modules = {call["compiled_modules"] for call in partitioned_calls}
    assert len(compiled_modules) == 1


def test_weight_grid_progress_resumes_after_a_failed_combination(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("public_static_weight_grid_resume_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = _iso_now()
    codes = ("000001", "000002")
    first_summary_calls = 0

    def summary_payload() -> dict[str, object]:
        summary = _simulation_summary_fixture(scanned_at, codes)
        summary["filters"]["window"] = "3m"
        summary["filters"]["top_n"] = 5
        return summary

    def failing_fetch(_base: str, endpoint: str, _timeout: int):
        nonlocal first_summary_calls
        if endpoint == "/api/scan/snapshot":
            return {"scanned_at": scanned_at, "rows": [{"code": code} for code in codes]}
        first_summary_calls += 1
        if first_summary_calls == 3:
            raise RuntimeError("synthetic combination failure")
        return summary_payload()

    module._fetch_json = failing_fetch
    try:
        module.refresh_weight_grid_cache(
            project_root=tmp_path,
            api_base="http://public-api.test",
            timeout=1,
        )
    except RuntimeError as exc:
        assert str(exc) == "synthetic combination failure"
    else:
        raise AssertionError("synthetic weight combination failure was not raised")

    progress_path = tmp_path / "tmp" / "public_shortterm_weight_grid_3m.progress.json"
    failed_progress = json.loads(progress_path.read_text(encoding="utf-8"))
    assert failed_progress["status"] == "failed"
    assert failed_progress["timing"]["completed_count"] == 2

    resumed_calls: list[str] = []

    def resumed_fetch(_base: str, endpoint: str, _timeout: int):
        resumed_calls.append(endpoint)
        if endpoint == "/api/scan/snapshot":
            return {"scanned_at": scanned_at, "rows": [{"code": code} for code in codes]}
        return summary_payload()

    module._fetch_json = resumed_fetch
    result = module.refresh_weight_grid_cache(
        project_root=tmp_path,
        api_base="http://public-api.test",
        timeout=1,
    )
    assert result["ok"] is True
    # Revalidate one existing combination against the current replay before
    # trusting the other completed rows; the rest still resumes in place.
    assert len(resumed_calls) == 2 + len(_candidate_grid_weights()) - 2
    completed_progress = json.loads(progress_path.read_text(encoding="utf-8"))
    assert completed_progress["attempt_count"] == 2
    assert completed_progress["timing"]["completed_count"] == len(_candidate_grid_weights())


def test_weight_grid_same_scan_rechecks_calculation_before_reusing_complete_progress(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("public_grid_identity_recheck", PYTHON_EXPORT_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at, codes = _iso_now(), ("000001", "000002")
    identity = "a" * 64
    calls = []

    def fetch(_base, endpoint, _timeout):
        calls.append(endpoint)
        if endpoint == "/api/scan/snapshot":
            return {"scanned_at": scanned_at, "rows": [{"code": code} for code in codes]}
        summary = _simulation_summary_fixture(scanned_at, codes)
        summary["filters"].update(window="3m", top_n=5)
        summary["meta"]["simulation_calculation_identity"] = identity
        return summary

    module._fetch_json = fetch
    module.refresh_weight_grid_cache(project_root=tmp_path, api_base="http://public-api.test", timeout=1)
    calls.clear()
    module.refresh_weight_grid_cache(project_root=tmp_path, api_base="http://public-api.test", timeout=1)
    assert len(calls) == 2  # Scan and one actual current replay, not all profiles.
    identity = "b" * 64
    calls.clear()
    module.refresh_weight_grid_cache(project_root=tmp_path, api_base="http://public-api.test", timeout=1)
    assert len(calls) == 1 + len(_candidate_grid_weights())
    progress = json.loads((tmp_path / "tmp/public_shortterm_weight_grid_3m.progress.json").read_text())
    assert progress["meta"]["simulation_calculation_identity"] == identity

def test_public_research_weight_grid_is_stable_and_complete() -> None:
    spec = importlib.util.spec_from_file_location(
        "public_static_weight_grid_contract_test",
        PYTHON_EXPORT_SCRIPT,
    )
    assert spec is not None and spec.loader is not None
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)

    assert exporter._expected_candidate_weight_grid() == _candidate_grid_weights()

def test_candidate_weight_policy_keeps_per_combination_research_timing() -> None:
    spec = importlib.util.spec_from_file_location("public_static_weight_grid_timing_policy_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    codes = ("000001", "000002")
    grid = _weight_grid_fixture(_iso_now(), codes)
    durations = []
    for index, row in enumerate(grid["results"], start=1):
        duration = float(index)
        row["combination_index"] = index
        row["duration_seconds"] = duration
        durations.append(duration)
    grid["timing"] = {
        "clock": "monotonic",
        "status": "complete",
        "combination_count": len(durations),
        "completed_count": len(durations),
        "attempt_count": 2,
        "total_duration_seconds": sum(durations) + 1.0,
    }

    policy = exporter._build_candidate_weight_policy(
        grid,
        expected_universe_codes=set(codes),
    )

    timing = policy["research_timing"]
    assert timing["status"] == "complete"
    assert timing["attempt_count"] == 2
    assert timing["total_duration_seconds"] == sum(durations) + 1.0
    assert timing["average_combination_duration_seconds"] == sum(durations) / len(durations)
    assert len(timing["combinations"]) == len(_candidate_grid_weights())
    assert timing["combinations"][0] == {
        "combination_index": 1,
        "weights": _candidate_grid_weights()[0],
        "duration_seconds": 1.0,
    }

def test_candidate_weight_grid_rejects_partial_duplicate_unexpected_and_nonfinite_rows() -> None:
    spec = importlib.util.spec_from_file_location("public_static_weight_grid_contract_test", PYTHON_EXPORT_SCRIPT)
    assert spec is not None and spec.loader is not None
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    scanned_at = "2026-07-29T09:00:00+09:00"
    codes = ("000001", "000002")

    for case in ("partial", "duplicate", "unexpected", "missing_metric", "nan_metric"):
        grid = _weight_grid_fixture(scanned_at, codes)
        if case == "partial":
            grid["results"].pop()
        elif case == "duplicate":
            grid["results"][-1] = json.loads(json.dumps(grid["results"][0]))
        elif case == "unexpected":
            grid["results"][0]["weights"] = {"rs": 20.0, "pattern": 70.0, "quality": 10.0}
        elif case == "missing_metric":
            grid["results"][0]["metrics"].pop("trade_count")
        else:
            grid["results"][0]["metrics"]["cumulative_return_pct"] = float("nan")
        try:
            exporter._build_candidate_weight_policy(grid, expected_universe_codes=set(codes))
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"invalid candidate grid was accepted: {case}")


def test_candidate_weight_grid_rejects_unknown_anomaly_history_mode() -> None:
    spec = importlib.util.spec_from_file_location(
        "public_static_weight_grid_anomaly_mode_test",
        PYTHON_EXPORT_SCRIPT,
    )
    assert spec is not None and spec.loader is not None
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    codes = ("000001", "000002")
    grid = _weight_grid_fixture(_iso_now(), codes)
    grid["meta"]["anomaly_history_mode"] = "invented_mode"

    try:
        exporter._build_candidate_weight_policy(
            grid,
            expected_universe_codes=set(codes),
        )
    except RuntimeError as exc:
        assert str(exc) == "candidate weight grid metadata mismatch: anomaly_history_mode"
    else:
        raise AssertionError("unknown anomaly history mode was accepted")


def test_candidate_weight_policy_id_is_stable_across_generation_times() -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location("public_static_policy_identity_stability_test", validator_path)
    assert spec is not None and spec.loader is not None
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    scanned_at = _iso_now()
    codes = ("000001", "000002")
    first = _candidate_weight_policy_fixture(scanned_at, codes)
    second = _candidate_weight_policy_fixture(scanned_at, codes)
    second["generated_at"] = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()

    assert first["policy_id"] == second["policy_id"]
    validator._validate_candidate_weight_policy(
        second,
        expected_universe_codes=set(codes),
        simulation_summary=_simulation_summary_fixture(scanned_at, codes),
    )

def test_candidate_weight_policy_age_is_advisory_for_static_release() -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location("public_static_policy_freshness_test", validator_path)
    assert spec is not None and spec.loader is not None
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    scanned_at = _iso_now()
    codes = ("000001", "000002")
    policy = _candidate_weight_policy_fixture(scanned_at, codes)
    retained_at = datetime.now(timezone.utc) - timedelta(days=6)
    policy["generated_at"] = retained_at.isoformat()
    policy["session_date"] = retained_at.astimezone(
        timezone(timedelta(hours=9))
    ).date().isoformat()

    validator._validate_candidate_weight_policy(policy)

    expired_at = datetime.now(timezone.utc) - timedelta(hours=193)
    policy["generated_at"] = expired_at.isoformat()
    policy["session_date"] = expired_at.astimezone(
        timezone(timedelta(hours=9))
    ).date().isoformat()
    validator._validate_candidate_weight_policy(policy)

def test_public_refresh_wrapper_only_invokes_the_canonical_python_writer() -> None:
    refresh_script = REFRESH_SCRIPT.read_text(encoding="utf-8")
    assert "export_public_pages_static_snapshots.py" in refresh_script
    assert 'export_public_pages_static_snapshots.ps1"' not in refresh_script
    run_scan_script = (ROOT / "scripts" / "run_real_scan.py").read_text(encoding="utf-8")
    assert "canonical_exporter_path" in run_scan_script
    assert "writer_path" in run_scan_script

def test_linux_export_reuses_existing_public_event_payload_without_detail_refresh(tmp_path: Path) -> None:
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
            "pattern_score": 60.0 + index,
            "quality_score": 60.0 + index,
            "scanned_at": scanned_at,
        }
        for index, code in enumerate(codes, start=1)
    ]
    current_data_root = tmp_path / "public-web" / "public" / "data"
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
        if endpoint.startswith("/api/simulation/shortterm/summary?"):
            return _simulation_summary_fixture(scanned_at, codes)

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
            allow_in_place_fallback=False,
            simulation_replay_loader=lambda: _simulation_base_fixture(scanned_at, codes),
            weight_grid_loader=lambda: _weight_grid_fixture(scanned_at, codes),
        )
    finally:
        module._fetch_json = original_fetch
        module.validate_public_data = original_validate

    detail = json.loads(
        (tmp_path / "public-web" / "public" / "data" / "stocks" / "000001.json").read_text(encoding="utf-8")
    )
    assert detail["total_score"] == 61.0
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
                "total_score": 45.5,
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


def test_validator_accepts_derived_unverified_anomaly_history_identity(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    _write_static_fixture(
        data_root,
        anomaly_history_mode="derived_unverified_scored",
    )

    result = _run_validator(data_root)

    assert result.returncode == 0, result.stdout + result.stderr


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
            rs=float(row["rs_score"]),
            pattern=float(row["pattern_score"]),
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
    simulation_path = data_root / "shortterm-simulation-summary.json"
    simulation = json.loads(simulation_path.read_text(encoding="utf-8"))
    for model in simulation["models"].values():
        model["equity_curve"] = [
            {
                "date": "20260701",
                "daily_return_pct": 0.0,
                "cumulative_return_pct": 0.0,
                "open_position_count": 0,
            }
        ]
    _write_json(simulation_path, simulation)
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


def test_simulation_quality_accepts_reused_tape_for_same_latest_session() -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location(
        "incremental_simulation_quality_test",
        validator_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    codes = ("000001", "000002")
    payload = _simulation_summary_fixture(
        "2026-07-02T16:00:00+09:00",
        codes,
    )

    module._validate_simulation(
        payload,
        strict_freshness=True,
        expected_universe_codes=set(codes),
        expected_snapshot_scanned_at="2026-07-03T09:00:00+09:00",
        expected_latest_session=date(2026, 7, 2),
        expected_weights=_checked_in_score_weights(),
    )


def test_simulation_quality_rejects_legacy_rs_formula() -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location(
        "legacy_rs_simulation_quality_test", validator_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    codes = ("000001", "000002")
    payload = _simulation_summary_fixture("2026-07-02T16:00:00+09:00", codes)
    payload["meta"]["rs_scoring_version"] = "official-industry-laggard-follow-pit-v2"

    with pytest.raises(module.QualityError, match=r"simulation\.meta\.rs_scoring_version mismatch"):
        module._validate_simulation(
            payload,
            strict_freshness=True,
            expected_universe_codes=set(codes),
            expected_snapshot_scanned_at="2026-07-02T16:00:00+09:00",
            expected_latest_session=date(2026, 7, 2),
            expected_weights=_checked_in_score_weights(),
        )


@pytest.mark.parametrize("scanner_session", [date(2026, 7, 3), date(2026, 8, 3)])
def test_simulation_quality_accepts_safe_public_replay_after_market_session_advances(scanner_session) -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location(
        "stale_incremental_simulation_quality_test",
        validator_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    codes = ("000001", "000002")
    payload = _simulation_summary_fixture(
        "2026-07-02T16:00:00+09:00",
        codes,
    )
    payload["meta"].update(
        {
            "orders_authorized": False,
            "shadow_only": True,
            "static_replay": True,
        }
    )

    warnings = module._validate_simulation(
        payload,
        strict_freshness=True,
        expected_universe_codes=set(codes),
        expected_snapshot_scanned_at=f"{scanner_session.isoformat()}T16:00:00+09:00",
        expected_latest_session=scanner_session,
        expected_weights=_checked_in_score_weights(),
    )

    assert warnings == [
        "public simulation uses a sealed prior-session replay: "
        f"simulation=20260702 scanner={scanner_session:%Y%m%d} "
        f"lag_days={(scanner_session - date(2026, 7, 2)).days}"
    ]


@pytest.mark.parametrize("orders_authorized,scanner_session", [
    (True, date(2026, 7, 3)), (False, date(2026, 7, 1)),
])
def test_simulation_quality_rejects_prior_session_replay_with_order_authority(orders_authorized, scanner_session) -> None:
    validator_path = ROOT / "scripts" / "verify_public_data_quality.py"
    spec = importlib.util.spec_from_file_location(
        "unsafe_incremental_simulation_quality_test",
        validator_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    codes = ("000001", "000002")
    payload = _simulation_summary_fixture(
        "2026-07-02T16:00:00+09:00",
        codes,
    )
    payload["meta"].update(
        {
            "orders_authorized": orders_authorized,
            "shadow_only": not orders_authorized,
            "static_replay": True,
        }
    )

    with pytest.raises(
        module.QualityError,
        match="simulation latest session does not match the scanner chart session",
    ):
        module._validate_simulation(
            payload,
            strict_freshness=True,
            expected_universe_codes=set(codes),
            expected_snapshot_scanned_at="2026-07-03T16:00:00+09:00",
            expected_latest_session=scanner_session,
            expected_weights=_checked_in_score_weights(),
        )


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


def test_static_export_copies_exact_partitioned_simulation_inventory(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "partitioned_public_export_test",
        PYTHON_EXPORT_SCRIPT,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    codes = {"000001", "000002"}
    membership = hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()
    set_id = "a" * 64
    relative = f"simulation/feature-tape-sets/{set_id}/manifest.json"
    source = tmp_path / "public-web" / "public" / "data" / relative
    source.parent.mkdir(parents=True)
    source.write_bytes(b"sealed-set-manifest\n")
    descriptor = {
        "schema_version": "public-shortterm-feature-tape-set-v1",
        "delivery": "pages-feature-tape-set-v1",
        "public_simulation_only": True,
        "orders_authorized": False,
        "set_id": set_id,
        "active_universe_artifact_id": "b" * 64,
        "source_shadow_artifact_fingerprint": "c" * 64,
        "universe_count": len(codes),
        "membership_fingerprint": membership,
        "session_count": 2,
        "row_count": 4,
        "partition_count": 2,
        "partition_semantics": "storage_only_global_session_reducer_required",
        "objects": [
            {
                "relative_path": "manifest.json",
                "path": f"data/{relative}",
                "bytes": source.stat().st_size,
                "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            }
        ],
    }
    descriptor["descriptor_id"] = hashlib.sha256(
        json.dumps(
            descriptor,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    _write_json(tmp_path / "cache" / "public_feature_tape_set_descriptor.json", descriptor)
    staging = tmp_path / "staging"
    staging.mkdir()

    observed, exported = module._copy_partitioned_simulation_set(
        project_root=tmp_path,
        staging=staging,
        expected_codes=codes,
    )

    assert observed == descriptor
    assert exported[0]["path"] == f"data/{relative}"
    assert (staging / relative).read_bytes() == source.read_bytes()


def test_static_export_validates_partitioned_summary_against_set_metadata(
    tmp_path: Path,
) -> None:
    spec = importlib.util.spec_from_file_location(
        "partitioned_public_export_end_to_end_test",
        PYTHON_EXPORT_SCRIPT,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scanned_at = "2026-08-11T18:00:00+09:00"
    codes = ("000001", "000002")
    summary = _simulation_summary_fixture(scanned_at, codes)
    scan_rows = [
        {
            "code": code,
            "name": f"Stock {index}",
            "group_key": "group",
            "signal_state": "NEUTRAL",
            "total_score": 60.0,
            "rs_score": 60.0,
            "pattern_score": 60.0,
            "quality_score": 60.0,
            "scanned_at": scanned_at,
        }
        for index, code in enumerate(codes, start=1)
    ]
    set_id = "partitioned-test-set"
    relative = f"simulation/feature-tape-sets/{set_id}/manifest.json"
    source = tmp_path / "public-web" / "public" / "data" / relative
    _write_json(
        source,
        {
            "set_id": set_id,
            "global_simulation_meta": summary["meta"],
        },
    )
    membership = hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()
    descriptor = {
        "schema_version": "public-shortterm-feature-tape-set-v1",
        "delivery": "pages-feature-tape-set-v1",
        "public_simulation_only": True,
        "orders_authorized": False,
        "set_id": set_id,
        "active_universe_artifact_id": "b" * 64,
        "source_shadow_artifact_fingerprint": "c" * 64,
        "universe_count": len(codes),
        "membership_fingerprint": membership,
        "session_count": 2,
        "row_count": 4,
        "partition_count": 2,
        "partition_semantics": "storage_only_global_session_reducer_required",
        "objects": [
            {
                "relative_path": "manifest.json",
                **_file_descriptor(source, f"data/{relative}"),
            }
        ],
    }
    descriptor["descriptor_id"] = hashlib.sha256(
        json.dumps(
            descriptor,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    _write_json(
        tmp_path / "cache" / "public_feature_tape_set_descriptor.json",
        descriptor,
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
        if endpoint in {
            "/api/longterm/taxonomy",
            "/api/longterm/theme-map",
            "/api/longterm/evidence",
        }:
            return {}
        if endpoint.startswith("/api/stocks/") and "/chart" in endpoint:
            return {"code": endpoint.split("/")[3], "candles": []}
        if endpoint.startswith("/api/stocks/"):
            return {"code": endpoint.rsplit("/", 1)[-1]}
        raise AssertionError(f"unexpected endpoint: {endpoint}")

    original_fetch = module._fetch_json
    original_validate = module.validate_public_data
    original_summary = module._summarize_partitioned_feature_tape
    module._fetch_json = fake_fetch
    module.validate_public_data = lambda *_args, **_kwargs: {"ok": True}
    module._summarize_partitioned_feature_tape = lambda **_kwargs: summary
    try:
        result = module.export_bundle(
            project_root=tmp_path,
            api_base="http://public-api.test",
            deployment_mode="production",
            stock_detail_limit=2,
            chart_period=120,
            min_scan_rows=2,
            expected_stock_count=1_001,
            timeout=1,
            max_workers=1,
            progress_every=1,
            allow_in_place_fallback=False,
            weight_grid_loader=lambda: _weight_grid_fixture(scanned_at, codes),
        )
    finally:
        module._fetch_json = original_fetch
        module.validate_public_data = original_validate
        module._summarize_partitioned_feature_tape = original_summary

    assert result["manifest"]["common_universe_count"] == len(codes)
    assert result["manifest"]["simulation_feature_tape_set"]["set_id"] == set_id
    assert result["manifest"]["simulation_provenance"]["base_id"] == summary["meta"]["base_id"]


def test_local_bundle_sync_atomically_installs_and_retains_last_valid_bundle(tmp_path: Path) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    _write_static_fixture(source)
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
        assert not (target / "sentinel.json").exists()
        installed_manifest = (target / "manifest.json").read_bytes()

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
