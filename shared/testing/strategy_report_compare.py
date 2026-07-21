from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ReportRegressionThresholds:
    min_average_r_delta: float = -0.05
    min_win_rate_delta_pct: float = -5.0
    max_trade_count_drop_pct: float = 40.0
    max_signal_count_drop_pct: float = 50.0
    min_max_loss_r_delta: float = -0.25


@dataclass(frozen=True)
class ReportRegression:
    code: str
    metric: str
    reason: str
    baseline: float
    current: float
    delta: float


@dataclass(frozen=True)
class ReportComparison:
    ok: bool
    regressions: list[ReportRegression] = field(default_factory=list)
    deltas: dict[str, dict[str, float]] = field(default_factory=dict)
    missing_current_codes: list[str] = field(default_factory=list)
    new_current_codes: list[str] = field(default_factory=list)


def _by_code(reports: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item.get("code") or "").strip(): item for item in reports if str(item.get("code") or "").strip()}


def _float(item: dict[str, Any], key: str) -> float:
    try:
        return float(item.get(key, 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _drop_pct(*, baseline: float, current: float) -> float:
    if baseline <= 0:
        return 0.0
    return max(0.0, (baseline - current) / baseline * 100.0)


def compare_report_sets(
    *,
    current_reports: list[dict[str, Any]],
    baseline_reports: list[dict[str, Any]],
    thresholds: ReportRegressionThresholds | None = None,
) -> ReportComparison:
    limits = thresholds or ReportRegressionThresholds()
    current_by_code = _by_code(current_reports)
    baseline_by_code = _by_code(baseline_reports)

    regressions: list[ReportRegression] = []
    deltas: dict[str, dict[str, float]] = {}
    missing_current_codes = sorted(code for code in baseline_by_code if code not in current_by_code)
    new_current_codes = sorted(code for code in current_by_code if code not in baseline_by_code)

    for code, baseline in baseline_by_code.items():
        current = current_by_code.get(code)
        if current is None:
            regressions.append(
                ReportRegression(
                    code=code,
                    metric="missing",
                    reason=f"{code} missing from current report",
                    baseline=1.0,
                    current=0.0,
                    delta=-1.0,
                )
            )
            continue

        base_avg_r = _float(baseline, "average_r")
        cur_avg_r = _float(current, "average_r")
        base_win_rate = _float(baseline, "win_rate_pct")
        cur_win_rate = _float(current, "win_rate_pct")
        base_trades = _float(baseline, "total_trades")
        cur_trades = _float(current, "total_trades")
        base_signals = _float(baseline, "total_signals")
        cur_signals = _float(current, "total_signals")
        base_max_loss = _float(baseline, "max_loss_r")
        cur_max_loss = _float(current, "max_loss_r")

        avg_r_delta = round(cur_avg_r - base_avg_r, 6)
        win_rate_delta = round(cur_win_rate - base_win_rate, 6)
        trade_drop_pct = round(_drop_pct(baseline=base_trades, current=cur_trades), 6)
        signal_drop_pct = round(_drop_pct(baseline=base_signals, current=cur_signals), 6)
        max_loss_delta = round(cur_max_loss - base_max_loss, 6)

        deltas[code] = {
            "average_r_delta": avg_r_delta,
            "win_rate_delta_pct": win_rate_delta,
            "trade_count_drop_pct": trade_drop_pct,
            "signal_count_drop_pct": signal_drop_pct,
            "max_loss_r_delta": max_loss_delta,
        }

        if avg_r_delta < limits.min_average_r_delta:
            regressions.append(
                ReportRegression(
                    code=code,
                    metric="average_r",
                    reason=f"{code} average_r delta {avg_r_delta:.4f} below {limits.min_average_r_delta:.4f}",
                    baseline=base_avg_r,
                    current=cur_avg_r,
                    delta=avg_r_delta,
                )
            )
        if win_rate_delta < limits.min_win_rate_delta_pct:
            regressions.append(
                ReportRegression(
                    code=code,
                    metric="win_rate_pct",
                    reason=f"{code} win_rate_pct delta {win_rate_delta:.2f} below {limits.min_win_rate_delta_pct:.2f}",
                    baseline=base_win_rate,
                    current=cur_win_rate,
                    delta=win_rate_delta,
                )
            )
        if trade_drop_pct > limits.max_trade_count_drop_pct:
            regressions.append(
                ReportRegression(
                    code=code,
                    metric="trade_count",
                    reason=f"{code} trade_count drop {trade_drop_pct:.2f}% above {limits.max_trade_count_drop_pct:.2f}%",
                    baseline=base_trades,
                    current=cur_trades,
                    delta=-trade_drop_pct,
                )
            )
        if signal_drop_pct > limits.max_signal_count_drop_pct:
            regressions.append(
                ReportRegression(
                    code=code,
                    metric="signal_count",
                    reason=f"{code} signal_count drop {signal_drop_pct:.2f}% above {limits.max_signal_count_drop_pct:.2f}%",
                    baseline=base_signals,
                    current=cur_signals,
                    delta=-signal_drop_pct,
                )
            )
        if max_loss_delta < limits.min_max_loss_r_delta:
            regressions.append(
                ReportRegression(
                    code=code,
                    metric="max_loss_r",
                    reason=f"{code} max_loss_r delta {max_loss_delta:.4f} below {limits.min_max_loss_r_delta:.4f}",
                    baseline=base_max_loss,
                    current=cur_max_loss,
                    delta=max_loss_delta,
                )
            )

    return ReportComparison(
        ok=not regressions,
        regressions=regressions,
        deltas=deltas,
        missing_current_codes=missing_current_codes,
        new_current_codes=new_current_codes,
    )


def comparison_to_dict(comparison: ReportComparison) -> dict[str, Any]:
    return {
        "ok": comparison.ok,
        "regressions": [
            {
                "code": item.code,
                "metric": item.metric,
                "reason": item.reason,
                "baseline": item.baseline,
                "current": item.current,
                "delta": item.delta,
            }
            for item in comparison.regressions
        ],
        "deltas": comparison.deltas,
        "missing_current_codes": comparison.missing_current_codes,
        "new_current_codes": comparison.new_current_codes,
    }
