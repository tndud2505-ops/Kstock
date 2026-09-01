from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.scoring_logic_domain import compute_quality_score  # noqa: E402
from domains.recommendation import simulation_service as simulation  # noqa: E402
from domains.rs.rs_industry_taxonomy import resolve_rs_industry  # noqa: E402
from domains.rs.rs_lead_lag_domain import compute_industry_lead_lag  # noqa: E402
from domains.rs.rs_lead_lag_service import _load_daily_frames  # noqa: E402
from domains.universe.tradable_core import load_tradable_core_universe  # noqa: E402


DEFAULT_REPLAY = (
    ROOT
    / "public-web"
    / "public"
    / "data"
    / "simulation"
    / "shortterm-replay-d5c914f8752ac1d6.json.gz"
)
DEFAULT_OUTPUT_DIR = Path(r"C:\DeVelop\KIWOM_Data\rs_lead_lag\2026-08-31")
FOLLOWER_BONUS_STATUSES = {"waiting", "reaction_start"}


def _load_json(path: Path) -> dict[str, Any]:
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            payload = json.load(stream)
    else:
        payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("replay payload must be an object")
    return payload


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _role_bonus_map(result: Any, *, leader_cap: float, follower_cap: float) -> dict[str, dict[str, Any]]:
    selected_leaders: dict[str, float] = {}
    selected_codes: set[str] = set()
    for detail in result.industry_details:
        for leader in detail.leaders:
            if not leader.is_valid or leader.leader_score is None:
                continue
            selected_codes.add(leader.code)
            selected_leaders[leader.code] = max(
                float(leader.leader_score),
                selected_leaders.get(leader.code, float("-inf")),
            )

    follower_relations: dict[str, Any] = {}
    for pair in result.pairs:
        if pair.leader_code not in selected_codes or pair.follower_score is None:
            continue
        current = follower_relations.get(pair.follower_code)
        if current is None or float(pair.follower_score) > float(current.follower_score or -1.0):
            follower_relations[pair.follower_code] = pair

    output: dict[str, dict[str, Any]] = {}
    for code in sorted(set(selected_leaders) | set(follower_relations)):
        leader_score = selected_leaders.get(code)
        pair = follower_relations.get(code)
        follower_score = float(pair.follower_score) if pair is not None and pair.follower_score is not None else None
        leader_bonus = (
            max(0.0, min(100.0, leader_score)) / 100.0 * max(0.0, min(5.0, leader_cap))
            if leader_score is not None
            else 0.0
        )
        follower_bonus = 0.0
        if (
            pair is not None
            and pair.relation_confirmed
            and pair.status in FOLLOWER_BONUS_STATUSES
            and follower_score is not None
        ):
            follower_bonus = (
                max(0.0, min(100.0, follower_score))
                / 100.0
                * max(0.0, min(5.0, follower_cap))
            )
        bonus = min(5.0, max(leader_bonus, follower_bonus))
        output[code] = {
            "bonus": _round(bonus, 2),
            "role": "leader" if leader_bonus >= follower_bonus and bonus > 0.0 else "follower" if bonus > 0.0 else None,
            "leader_score": _round(leader_score, 2) if leader_score is not None else None,
            "follower_score": _round(follower_score, 2) if follower_score is not None else None,
            "follower_status": pair.status if pair is not None else None,
        }
    return output


def _quality_without_volume(row: Any) -> float:
    return compute_quality_score(
        atr=simulation._safe_float(row.atr),
        gap20=simulation._safe_float(row.gap20),
        gap60=simulation._safe_float(row.gap60),
        vol_ratio=simulation._safe_float(row.vol_ratio),
        parameters={
            "atr_weight": 25.0,
            "gap20_weight": 25.0,
            "gap60_weight": 25.0,
            "volume_weight": 0.0,
        },
    )


def _selected_candidates(
    *,
    replays: dict[str, Any],
    symbol_meta: dict[str, Any],
    signal_dates: set[str],
    score_config: Any,
    role_bonuses: dict[str, dict[str, Any]] | None,
    top_n: int,
    minimum_score: float,
) -> dict[str, dict[str, Any]]:
    candidates_by_date: dict[str, list[Any]] = {}
    overlay = role_bonuses is not None
    for code, replay in replays.items():
        meta = symbol_meta.get(code)
        if meta is None:
            continue
        for row in replay.rows:
            if row.date not in signal_dates or not simulation._is_recommendation_signal(row):
                continue
            scored_row = replace(row, quality_score=_quality_without_volume(row)) if overlay else row
            score = simulation._simulation_entry_score(scored_row, meta, score_config)
            if overlay:
                score += float((role_bonuses or {}).get(code, {}).get("bonus") or 0.0)
            score = _round(max(0.0, score), 4)
            if score < minimum_score:
                continue
            candidates_by_date.setdefault(row.date, []).append(
                simulation._SignalCandidate(
                    code=code,
                    name=meta.name,
                    group_key=meta.group_key,
                    date=row.date,
                    entry_score=score,
                    trade_setup=str(row.trade_setup or "none"),
                    close=float(row.close),
                    high=simulation._bar_high(row),
                    low=simulation._bar_low(row),
                    stop_loss=simulation._safe_float(row.stop_loss),
                    target_1=simulation._safe_float(row.target_1),
                )
            )
    return {
        date: {
            item.code: item
            for item in sorted(items, key=lambda item: (-item.entry_score, item.code))[:top_n]
        }
        for date, items in candidates_by_date.items()
    }


def _net_trades(trades: list[Any], *, round_trip_cost_bps: float) -> list[Any]:
    half_cost_fraction = max(0.0, float(round_trip_cost_bps)) / 20_000.0
    output: list[Any] = []
    for trade in trades:
        entry_price = float(trade.entry_price) * (1.0 + half_cost_fraction)
        exit_price = float(trade.exit_price) * (1.0 - half_cost_fraction)
        return_pct = ((exit_price / entry_price) - 1.0) * 100.0 if entry_price > 0 else 0.0
        output.append(
            replace(
                trade,
                entry_price=_round(entry_price, 4),
                exit_price=_round(exit_price, 4),
                return_pct=_round(return_pct, 4),
            )
        )
    return output


def _evaluate_arm(
    *,
    dates: list[str],
    row_maps: dict[str, dict[str, Any]],
    selected_by_date: dict[str, dict[str, Any]],
    round_trip_cost_bps: float,
) -> dict[str, Any]:
    gross_trades = simulation._simulate_lifecycle_trades(
        dates=dates,
        row_maps=row_maps,
        selected_by_date=selected_by_date,
    )
    net_trades = _net_trades(gross_trades, round_trip_cost_bps=round_trip_cost_bps)
    summary = simulation._summarize_model(trades=net_trades, dates=dates, row_maps=row_maps)
    summary["selected_signal_rows"] = sum(len(items) for items in selected_by_date.values())
    summary["round_trip_cost_bps"] = float(round_trip_cost_bps)
    return summary


def _combined_metrics(folds: list[dict[str, Any]], arm: str) -> dict[str, float]:
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    for fold in folds:
        for row in fold[arm]["equity_curve"]:
            equity *= 1.0 + float(row["daily_return_pct"]) / 100.0
            peak = max(peak, equity)
            drawdown = ((equity / peak) - 1.0) * 100.0 if peak else 0.0
            max_drawdown = min(max_drawdown, drawdown)
    return {
        "net_return_pct": _round((equity - 1.0) * 100.0, 4),
        "max_drawdown_pct": _round(max_drawdown, 4),
    }


def evaluate(
    *,
    replay_path: Path,
    output_dir: Path,
    fold_sessions: int,
    top_n: int,
    minimum_score: float,
    round_trip_cost_bps: float,
) -> dict[str, Any]:
    payload = _load_json(replay_path)
    symbol_meta, replays = simulation._load_replays_from_base(payload, window="1y")
    all_dates = simulation._iter_dates(replays)
    required_dates = fold_sessions * 3 + 1
    if len(all_dates) < required_dates + 1:
        raise RuntimeError(f"at least {required_dates + 1} replay sessions are required")
    evaluation_dates = all_dates[-required_dates:-1]
    final_buffer_date = all_dates[-1]

    metas = load_tradable_core_universe()
    meta_map = {str(meta.code): meta for meta in metas}
    if set(meta_map) != set(symbol_meta):
        raise RuntimeError("replay and current-core membership differ")
    assignments = {str(meta.code): resolve_rs_industry(meta) for meta in metas}
    daily_frames = _load_daily_frames(sorted(meta_map), ROOT / "cache" / "daily")
    score_config = simulation._resolve_score_config(score_preset="default")

    folds: list[dict[str, Any]] = []
    for fold_index in range(3):
        start_index = fold_index * fold_sessions
        signal_dates = evaluation_dates[start_index : start_index + fold_sessions]
        start_date = signal_dates[0]
        end_date = signal_dates[-1]
        cutoff_index = all_dates.index(start_date) - 1
        if cutoff_index < 0:
            raise RuntimeError("replay does not contain a pre-fold cutoff session")
        cutoff_date = all_dates[cutoff_index]
        buffer_date = (
            evaluation_dates[start_index + fold_sessions]
            if start_index + fold_sessions < len(evaluation_dates)
            else final_buffer_date
        )
        fold_dates = signal_dates + [buffer_date]
        scoped_replays = simulation._slice_replays_by_date_range(
            replays,
            start_date=start_date,
            end_date=buffer_date,
        )
        row_maps = simulation._build_row_maps(scoped_replays)

        lead_lag = compute_industry_lead_lag(
            daily_frames,
            meta_map,
            assignments=assignments,
            as_of_date=cutoff_date,
        )
        role_bonuses = _role_bonus_map(lead_lag, leader_cap=3.0, follower_cap=3.0)
        signal_date_set = set(signal_dates)
        baseline_selected = _selected_candidates(
            replays=scoped_replays,
            symbol_meta=symbol_meta,
            signal_dates=signal_date_set,
            score_config=score_config,
            role_bonuses=None,
            top_n=top_n,
            minimum_score=minimum_score,
        )
        overlay_selected = _selected_candidates(
            replays=scoped_replays,
            symbol_meta=symbol_meta,
            signal_dates=signal_date_set,
            score_config=score_config,
            role_bonuses=role_bonuses,
            top_n=top_n,
            minimum_score=minimum_score,
        )
        baseline = _evaluate_arm(
            dates=fold_dates,
            row_maps=row_maps,
            selected_by_date=baseline_selected,
            round_trip_cost_bps=round_trip_cost_bps,
        )
        overlay = _evaluate_arm(
            dates=fold_dates,
            row_maps=row_maps,
            selected_by_date=overlay_selected,
            round_trip_cost_bps=round_trip_cost_bps,
        )
        fold = {
            "fold": fold_index + 1,
            "cutoff_date": cutoff_date,
            "start_date": start_date,
            "end_date": end_date,
            "buffer_date": buffer_date,
            "role_bonus_code_count": sum(1 for item in role_bonuses.values() if item["bonus"] > 0),
            "selected_leader_count": sum(len(detail.leaders) for detail in lead_lag.industry_details),
            "baseline": baseline,
            "lead_lag_overlay": overlay,
        }
        fold["net_return_improved"] = (
            float(overlay["cumulative_return_pct"])
            > float(baseline["cumulative_return_pct"])
        )
        folds.append(fold)

    baseline_combined = _combined_metrics(folds, "baseline")
    overlay_combined = _combined_metrics(folds, "lead_lag_overlay")
    improved_fold_count = sum(1 for fold in folds if fold["net_return_improved"])
    drawdown_degradation = max(
        0.0,
        abs(float(overlay_combined["max_drawdown_pct"]))
        - abs(float(baseline_combined["max_drawdown_pct"])),
    )
    threshold_checks = {
        "two_of_three_folds_improved": improved_fold_count >= 2,
        "aggregate_net_return_not_lower": (
            overlay_combined["net_return_pct"] >= baseline_combined["net_return_pct"]
        ),
        "max_drawdown_degradation_within_5pp": drawdown_degradation <= 5.0,
    }
    performance_passed = all(threshold_checks.values())
    result = {
        "schema_version": 1,
        "analysis_model_version": "industry_lead_lag_v1",
        "verdict": "performance_threshold_passed_research_only" if performance_passed else "performance_threshold_failed",
        "promotion_eligible": False,
        "methodology": {
            "membership_mode": "current_core_replayed",
            "fold_count": 3,
            "fold_sessions": fold_sessions,
            "lead_lag_fit": "sealed once at the session before each fold; unchanged inside the fold",
            "selection": f"TOP{top_n}, minimum score {minimum_score}",
            "entry_exit_basis": "signal at close; execution at next available session open; lifecycle clear at next open",
            "round_trip_cost_bps": round_trip_cost_bps,
            "historical_anomaly": "excluded from both arms because publication-time identity is unverified",
            "baseline_quality": "ATR/gap20/gap60/volume",
            "overlay_quality": "ATR/gap20/gap60 re-normalized; volume excluded; strongest role bonus added",
        },
        "folds": folds,
        "combined": {
            "baseline": baseline_combined,
            "lead_lag_overlay": overlay_combined,
            "improved_fold_count": improved_fold_count,
            "max_drawdown_degradation_pp": _round(drawdown_degradation, 4),
            "threshold_checks": threshold_checks,
            "performance_threshold_passed": performance_passed,
        },
        "limitations": [
            "Historical constituent membership is current-core replay, so survivorship bias remains.",
            "Lead-lag evidence is sealed once per fold rather than recomputed every session.",
            "Historical anomaly publication identity is unavailable and therefore excluded from both arms.",
            "Passing these thresholds alone cannot authorize server scores, autotrade, orders, or deployment.",
        ],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "three-fold-replay.json"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    csv_path = output_dir / "three-fold-replay.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "fold",
                "cutoff_date",
                "start_date",
                "end_date",
                "baseline_net_return_pct",
                "overlay_net_return_pct",
                "baseline_max_drawdown_pct",
                "overlay_max_drawdown_pct",
                "baseline_trade_count",
                "overlay_trade_count",
                "net_return_improved",
            ],
        )
        writer.writeheader()
        for fold in folds:
            writer.writerow(
                {
                    "fold": fold["fold"],
                    "cutoff_date": fold["cutoff_date"],
                    "start_date": fold["start_date"],
                    "end_date": fold["end_date"],
                    "baseline_net_return_pct": fold["baseline"]["cumulative_return_pct"],
                    "overlay_net_return_pct": fold["lead_lag_overlay"]["cumulative_return_pct"],
                    "baseline_max_drawdown_pct": fold["baseline"]["max_drawdown_pct"],
                    "overlay_max_drawdown_pct": fold["lead_lag_overlay"]["max_drawdown_pct"],
                    "baseline_trade_count": fold["baseline"]["trade_count"],
                    "overlay_trade_count": fold["lead_lag_overlay"]["trade_count"],
                    "net_return_improved": fold["net_return_improved"],
                }
            )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a sealed three-fold RS lead-lag overlay replay.")
    parser.add_argument("--replay", type=Path, default=DEFAULT_REPLAY)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--fold-sessions", type=int, default=20)
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--minimum-score", type=float, default=55.0)
    parser.add_argument("--round-trip-cost-bps", type=float, default=40.0)
    args = parser.parse_args()
    if args.fold_sessions < 5:
        raise SystemExit("fold-sessions must be at least 5")
    if args.top_n < 1:
        raise SystemExit("top-n must be positive")
    if not math.isfinite(args.minimum_score) or not math.isfinite(args.round_trip_cost_bps):
        raise SystemExit("numeric arguments must be finite")
    result = evaluate(
        replay_path=args.replay,
        output_dir=args.output_dir,
        fold_sessions=args.fold_sessions,
        top_n=args.top_n,
        minimum_score=args.minimum_score,
        round_trip_cost_bps=args.round_trip_cost_bps,
    )
    print(json.dumps(result["combined"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
