from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable

import pandas as pd

from shared.testing.strategy_replay import ReplayResult, ReplayRow, replay_dataframe
from shared.testing.strategy_report import build_replay_report


PERIOD_BARS: dict[str, int] = {
    "5d": 5,
    "20d": 20,
    "60d": 60,
    "1y": 252,
}

PRESET_CONFIGS: dict[str, dict[str, Any]] = {
    "default": {"label": "기본", "min_total_score": 55.0},
    "strict": {"label": "엄격", "min_total_score": 60.0},
    "focused": {"label": "집중", "min_total_score": 65.0},
}

_ACTIONABLE_SETUPS = {"pullback", "breakout", "rebound"}


@dataclass(frozen=True)
class _SignalOutcome:
    code: str
    group_key: str
    trade_setup: str
    returns_by_period: dict[str, float]
    drawdowns_by_period: dict[str, float]
    trend_by_period: dict[str, list[float]]


def _bar_high(row: ReplayRow) -> float:
    return float(row.high if row.high is not None else row.close)


def _bar_low(row: ReplayRow) -> float:
    return float(row.low if row.low is not None else row.close)


def _is_actionable_long(row: ReplayRow, *, min_total_score: float) -> bool:
    if row.trade_side != "long":
        return False
    if row.trade_setup not in _ACTIONABLE_SETUPS:
        return False
    if row.execution_status != "now":
        return False
    if float(row.total_score or 0.0) < float(min_total_score):
        return False
    if row.entry_min is None or row.entry_max is None or row.stop_loss is None or row.target_1 is None:
        return False
    return float(row.entry_min) <= float(row.close) <= float(row.entry_max)


def _is_recommendation_signal(row: ReplayRow, *, min_total_score: float) -> bool:
    if row.trade_side != "long":
        return False
    if row.trade_setup not in _ACTIONABLE_SETUPS:
        return False
    return float(row.total_score or 0.0) >= float(min_total_score)


def _period_filters() -> list[dict[str, Any]]:
    labels = {"5d": "5일", "20d": "20일", "60d": "60일", "1y": "1년"}
    return [{"key": key, "label": labels[key], "bars": bars} for key, bars in PERIOD_BARS.items()]


def _preset_filters() -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "label": str(config["label"]),
            "min_total_score": float(config["min_total_score"]),
        }
        for key, config in PRESET_CONFIGS.items()
    ]


def _empty_actual_period_payload(*, bars: int) -> dict[str, Any]:
    return {
        "bars": bars,
        "recommendation_count": 0,
        "average_return_pct": 0.0,
        "positive_rate_pct": 0.0,
        "max_drawdown_pct": 0.0,
        "trend": [],
        "setup_rows": [],
    }


def _empty_replay_period_payload(*, bars: int) -> dict[str, Any]:
    return {
        "bars": bars,
        "total_signals": 0,
        "total_trades": 0,
        "win_rate_pct": 0.0,
        "average_r": 0.0,
        "max_loss_r": 0.0,
        "setup_rows": [],
    }


def _extract_signal_outcomes(replay: ReplayResult, *, min_total_score: float) -> list[_SignalOutcome]:
    outcomes: list[_SignalOutcome] = []
    rows = list(replay.rows)
    for index, row in enumerate(rows[:-1]):
        if not _is_recommendation_signal(row, min_total_score=min_total_score):
            continue
        future_rows = rows[index + 1 :]
        entry_price = float(row.close)
        returns_by_period: dict[str, float] = {}
        drawdowns_by_period: dict[str, float] = {}
        trend_by_period: dict[str, list[float]] = {}
        for period_key, bars in PERIOD_BARS.items():
            observed = future_rows[:bars]
            if len(observed) < bars:
                continue
            exit_price = float(observed[-1].close)
            returns_by_period[period_key] = round((exit_price - entry_price) / entry_price * 100.0, 4)
            floor_price = min(_bar_low(item) for item in observed)
            drawdowns_by_period[period_key] = round((floor_price - entry_price) / entry_price * 100.0, 4)
            trend_by_period[period_key] = [
                round((float(item.close) - entry_price) / entry_price * 100.0, 4)
                for item in observed
            ]
        if returns_by_period:
            outcomes.append(
                _SignalOutcome(
                    code=replay.code,
                    group_key=str(getattr(row, "group_key", "") or ""),
                    trade_setup=str(row.trade_setup or "none"),
                    returns_by_period=returns_by_period,
                    drawdowns_by_period=drawdowns_by_period,
                    trend_by_period=trend_by_period,
                )
            )
    return outcomes


def _actual_summary_for_period(signal_outcomes: list[_SignalOutcome], *, period_key: str, bars: int) -> dict[str, Any]:
    available = [item for item in signal_outcomes if period_key in item.returns_by_period]
    if not available:
        return _empty_actual_period_payload(bars=bars)

    returns = [item.returns_by_period[period_key] for item in available]
    drawdowns = [item.drawdowns_by_period[period_key] for item in available if period_key in item.drawdowns_by_period]
    trend: list[dict[str, Any]] = []
    for day_index in range(bars):
        samples = [
            item.trend_by_period[period_key][day_index]
            for item in available
            if len(item.trend_by_period.get(period_key, [])) > day_index
        ]
        if not samples:
            continue
        trend.append(
            {
                "day": day_index + 1,
                "average_return_pct": round(sum(samples) / len(samples), 4),
                "sample_count": len(samples),
            }
        )

    setup_buckets: dict[str, list[_SignalOutcome]] = defaultdict(list)
    for item in available:
        setup_buckets[item.trade_setup].append(item)

    setup_rows = []
    for setup, items in sorted(setup_buckets.items(), key=lambda entry: (-len(entry[1]), entry[0])):
        setup_returns = [item.returns_by_period[period_key] for item in items]
        setup_drawdowns = [item.drawdowns_by_period[period_key] for item in items if period_key in item.drawdowns_by_period]
        positive = sum(1 for value in setup_returns if value > 0)
        setup_rows.append(
            {
                "setup": setup,
                "recommendation_count": len(items),
                "average_return_pct": round(sum(setup_returns) / len(setup_returns), 4),
                "positive_rate_pct": round(positive / len(items) * 100.0, 2),
                "max_drawdown_pct": round(min(setup_drawdowns), 4) if setup_drawdowns else 0.0,
            }
        )

    positive_total = sum(1 for value in returns if value > 0)
    return {
        "bars": bars,
        "recommendation_count": len(available),
        "average_return_pct": round(sum(returns) / len(returns), 4),
        "positive_rate_pct": round(positive_total / len(available) * 100.0, 2),
        "max_drawdown_pct": round(min(drawdowns), 4) if drawdowns else 0.0,
        "trend": trend,
        "setup_rows": setup_rows,
    }


def _aggregate_replay_reports(reports: list[Any], *, bars: int) -> dict[str, Any]:
    if not reports:
        return _empty_replay_period_payload(bars=bars)

    total_signals = sum(int(report.total_signals) for report in reports)
    trades = [trade for report in reports for trade in report.trades]
    if not trades:
        return {
            "bars": bars,
            "total_signals": total_signals,
            "total_trades": 0,
            "win_rate_pct": 0.0,
            "average_r": 0.0,
            "max_loss_r": 0.0,
            "setup_rows": [],
        }

    win_count = sum(1 for trade in trades if trade.outcome == "win")
    r_values = [float(trade.r_multiple) for trade in trades]
    setup_rows = []
    setup_buckets: dict[str, list[Any]] = defaultdict(list)
    for trade in trades:
        setup_buckets[str(trade.setup or "none")].append(trade)
    for setup, setup_trades in sorted(setup_buckets.items(), key=lambda entry: (-len(entry[1]), entry[0])):
        setup_values = [float(trade.r_multiple) for trade in setup_trades]
        setup_wins = sum(1 for trade in setup_trades if trade.outcome == "win")
        setup_rows.append(
            {
                "setup": setup,
                "total_trades": len(setup_trades),
                "win_count": setup_wins,
                "average_r": round(sum(setup_values) / len(setup_values), 4),
                "max_loss_r": round(min(setup_values), 4),
            }
        )

    return {
        "bars": bars,
        "total_signals": total_signals,
        "total_trades": len(trades),
        "win_rate_pct": round(win_count / len(trades) * 100.0, 2),
        "average_r": round(sum(r_values) / len(r_values), 4),
        "max_loss_r": round(min(r_values), 4),
        "setup_rows": setup_rows,
    }


def build_shortterm_simulation_summary(
    *,
    snapshot_rows: list[dict[str, Any]],
    load_daily_df: Callable[[str], pd.DataFrame],
) -> dict[str, Any]:
    bullish_rows = [
        row
        for row in snapshot_rows
        if str(row.get("signal_state") or "").strip() == "BULLISH_CANDIDATE"
        and str(row.get("code") or "").strip()
    ]

    replays: list[ReplayResult] = []
    for row in bullish_rows:
        code = str(row.get("code") or "").strip()
        df = load_daily_df(code)
        if df is None or len(df) == 0:
            continue
        replay = replay_dataframe(
            df=df,
            code=code,
            name=str(row.get("name") or code),
            group_key=str(row.get("group_key") or "other"),
            rs_score=float(row.get("rs_score") or 60.0),
        )
        if replay.rows:
            replays.append(replay)

    actual_by_preset: dict[str, Any] = {}
    replay_by_preset: dict[str, Any] = {}
    for preset_key, config in PRESET_CONFIGS.items():
        threshold = float(config["min_total_score"])
        signal_outcomes = [
            outcome
            for replay in replays
            for outcome in _extract_signal_outcomes(replay, min_total_score=threshold)
        ]
        actual_by_preset[preset_key] = {
            "label": str(config["label"]),
            "min_total_score": threshold,
            "by_period": {
                period_key: _actual_summary_for_period(signal_outcomes, period_key=period_key, bars=bars)
                for period_key, bars in PERIOD_BARS.items()
            },
        }
        replay_reports = {
            period_key: [
                build_replay_report(replay, max_holding_bars=bars, min_total_score=threshold)
                for replay in replays
            ]
            for period_key, bars in PERIOD_BARS.items()
        }
        replay_by_preset[preset_key] = {
            "label": str(config["label"]),
            "min_total_score": threshold,
            "by_period": {
                period_key: _aggregate_replay_reports(reports, bars=bars)
                for period_key, (bars, reports) in (
                    (key, (PERIOD_BARS[key], replay_reports[key])) for key in PERIOD_BARS
                )
            },
        }

    return {
        "filters": {
            "periods": _period_filters(),
            "presets": _preset_filters(),
        },
        "meta": {
            "bullish_snapshot_count": len(bullish_rows),
            "source_code_count": len(replays),
        },
        "actual_outcomes": {
            "by_preset": actual_by_preset,
        },
        "rule_replay": {
            "by_preset": replay_by_preset,
        },
        "disclosure": {
            "rule_replay_research_only": True,
            "message": "룰 기반 리플레이는 연구용 가정 결과이며 실제 사용자 체결 결과가 아닙니다.",
        },
    }
