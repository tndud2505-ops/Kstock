from __future__ import annotations

from dataclasses import asdict
from dataclasses import dataclass, field

from .strategy_replay import ReplayResult, ReplayRow


@dataclass(frozen=True)
class ReplayTrade:
    code: str
    setup: str
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    r_multiple: float
    outcome: str
    holding_bars: int


@dataclass(frozen=True)
class ReplayReport:
    code: str
    name: str
    total_signals: int
    total_trades: int
    win_count: int
    loss_count: int
    scratch_count: int
    win_rate_pct: float
    average_r: float
    max_loss_r: float
    setup_breakdown: dict[str, dict[str, float | int]] = field(default_factory=dict)
    trades: list[ReplayTrade] = field(default_factory=list)


def _bar_high(row: ReplayRow) -> float:
    return float(row.high if row.high is not None else row.close)


def _bar_low(row: ReplayRow) -> float:
    return float(row.low if row.low is not None else row.close)


def _is_actionable_long(row: ReplayRow, *, min_total_score: float) -> bool:
    if row.trade_side != "long":
        return False
    if row.trade_setup not in {"pullback", "breakout", "rebound"}:
        return False
    if row.execution_status != "now":
        return False
    if float(row.total_score or 0.0) < float(min_total_score):
        return False
    if row.entry_min is None or row.entry_max is None or row.stop_loss is None or row.target_1 is None:
        return False
    return float(row.entry_min) <= float(row.close) <= float(row.entry_max)


def _classify_outcome(r_multiple: float) -> str:
    if r_multiple > 0:
        return "win"
    if r_multiple < 0:
        return "loss"
    return "scratch"


def _simulate_trade(
    *,
    code: str,
    entry_row: ReplayRow,
    future_rows: list[ReplayRow],
    max_holding_bars: int,
) -> ReplayTrade | None:
    entry_price = float(entry_row.close)
    stop_loss = float(entry_row.stop_loss) if entry_row.stop_loss is not None else None
    target_1 = float(entry_row.target_1) if entry_row.target_1 is not None else None
    if stop_loss is None or target_1 is None:
        return None
    risk_per_share = entry_price - stop_loss
    if risk_per_share <= 0:
        return None

    max_bars = max(1, int(max_holding_bars))
    observed = future_rows[:max_bars]
    if not observed:
        return None

    exit_row = observed[-1]
    exit_price = float(exit_row.close)
    r_multiple = (exit_price - entry_price) / risk_per_share

    for index, row in enumerate(observed, start=1):
        # Conservative same-bar ordering: if both target and stop are touched,
        # count the stop first to avoid overstating historical edge.
        if _bar_low(row) <= stop_loss:
            exit_row = row
            exit_price = stop_loss
            r_multiple = -1.0
            return ReplayTrade(
                code=code,
                setup=entry_row.trade_setup,
                entry_date=entry_row.date,
                exit_date=exit_row.date,
                entry_price=round(entry_price, 4),
                exit_price=round(exit_price, 4),
                r_multiple=round(r_multiple, 4),
                outcome="loss",
                holding_bars=index,
            )
        if _bar_high(row) >= target_1:
            exit_row = row
            exit_price = target_1
            r_multiple = (target_1 - entry_price) / risk_per_share
            return ReplayTrade(
                code=code,
                setup=entry_row.trade_setup,
                entry_date=entry_row.date,
                exit_date=exit_row.date,
                entry_price=round(entry_price, 4),
                exit_price=round(exit_price, 4),
                r_multiple=round(r_multiple, 4),
                outcome=_classify_outcome(r_multiple),
                holding_bars=index,
            )

    return ReplayTrade(
        code=code,
        setup=entry_row.trade_setup,
        entry_date=entry_row.date,
        exit_date=exit_row.date,
        entry_price=round(entry_price, 4),
        exit_price=round(exit_price, 4),
        r_multiple=round(r_multiple, 4),
        outcome=_classify_outcome(r_multiple),
        holding_bars=len(observed),
    )


def _empty_report(replay: ReplayResult, total_signals: int) -> ReplayReport:
    return ReplayReport(
        code=replay.code,
        name=replay.name,
        total_signals=total_signals,
        total_trades=0,
        win_count=0,
        loss_count=0,
        scratch_count=0,
        win_rate_pct=0.0,
        average_r=0.0,
        max_loss_r=0.0,
        setup_breakdown={},
        trades=[],
    )


def build_replay_report(
    replay: ReplayResult,
    *,
    max_holding_bars: int = 20,
    min_total_score: float = 0.0,
    allow_overlap: bool = False,
) -> ReplayReport:
    rows = list(replay.rows)
    total_signals = sum(1 for row in rows if _is_actionable_long(row, min_total_score=min_total_score))
    trades: list[ReplayTrade] = []

    index = 0
    while index < len(rows) - 1:
        row = rows[index]
        if not _is_actionable_long(row, min_total_score=min_total_score):
            index += 1
            continue
        trade = _simulate_trade(
            code=replay.code,
            entry_row=row,
            future_rows=rows[index + 1 :],
            max_holding_bars=max_holding_bars,
        )
        if trade is None:
            index += 1
            continue
        trades.append(trade)
        index += 1 if allow_overlap else max(1, trade.holding_bars)

    if not trades:
        return _empty_report(replay, total_signals)

    win_count = sum(1 for trade in trades if trade.outcome == "win")
    loss_count = sum(1 for trade in trades if trade.outcome == "loss")
    scratch_count = sum(1 for trade in trades if trade.outcome == "scratch")
    r_values = [float(trade.r_multiple) for trade in trades]

    setup_breakdown: dict[str, dict[str, float | int]] = {}
    for trade in trades:
        bucket = setup_breakdown.setdefault(
            trade.setup,
            {"trades": 0, "wins": 0, "losses": 0, "scratch": 0, "average_r": 0.0, "max_loss_r": 0.0},
        )
        bucket["trades"] = int(bucket["trades"]) + 1
        if trade.outcome == "win":
            bucket["wins"] = int(bucket["wins"]) + 1
        elif trade.outcome == "loss":
            bucket["losses"] = int(bucket["losses"]) + 1
        else:
            bucket["scratch"] = int(bucket["scratch"]) + 1

    for setup, bucket in setup_breakdown.items():
        setup_r = [trade.r_multiple for trade in trades if trade.setup == setup]
        bucket["average_r"] = round(sum(setup_r) / len(setup_r), 4)
        bucket["max_loss_r"] = round(min(setup_r), 4)

    return ReplayReport(
        code=replay.code,
        name=replay.name,
        total_signals=total_signals,
        total_trades=len(trades),
        win_count=win_count,
        loss_count=loss_count,
        scratch_count=scratch_count,
        win_rate_pct=round(win_count / len(trades) * 100.0, 2),
        average_r=round(sum(r_values) / len(r_values), 4),
        max_loss_r=round(min(r_values), 4),
        setup_breakdown=setup_breakdown,
        trades=trades,
    )


def replay_report_to_dict(report: ReplayReport, *, include_trades: bool = False) -> dict:
    payload = asdict(report)
    if not include_trades:
        payload.pop("trades", None)
    return payload
