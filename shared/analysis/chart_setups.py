"""Overlapping legacy setup predicates; priority is a compatibility projection.

These are the existing numeric rules, not geometric patterns or new scores.
Do not substitute MA changes for the close-regression slope inputs.
"""
from __future__ import annotations

from shared.analysis.signal_helpers import is_nan

LEGACY_SETUP_PRIORITY = (
    "EXTENDED", "EARLY_TURN", "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL", "WEAK_MIXED",
)


def evaluate_chart_setups(
    *, ma_status: str, cur: float, ma5: float | None, ma20: float | None,
    ma60: float | None, slope20: float, slope60: float, gap_ma20_pct: float,
    gap_ma60_pct: float, atr: float, pullback_from_20d_high_pct: float,
    rebound_from_20d_low_pct: float, vol_ratio_5_20: float,
) -> tuple[str, ...]:
    """Return every satisfied rule in the original representative priority order."""
    vals = [cur, slope20, slope60, gap_ma20_pct, gap_ma60_pct, atr,
            pullback_from_20d_high_pct, rebound_from_20d_low_pct]
    if any(is_nan(v) for v in vals):
        return ()
    found: list[str] = []
    if gap_ma20_pct > 12.0:
        found.append("EXTENDED")
    if (ma_status == "MIXED" and slope20 > 0.03 and slope60 >= 0.0
            and -2.5 <= gap_ma20_pct <= 4.0 and gap_ma60_pct >= -3.0
            and rebound_from_20d_low_pct >= 5.0 and atr < 3.0):
        found.append("EARLY_TURN")
    if (slope20 > 0.02 and slope60 >= 0.0 and -2.0 <= gap_ma20_pct <= 3.0
            and 3.0 <= pullback_from_20d_high_pct <= 12.0 and atr < 1.8):
        found.append("TIGHT_BASE")
    if (slope20 >= 0.0 and slope60 >= 0.0
            and 0.0 <= pullback_from_20d_high_pct <= 4.0 and gap_ma20_pct >= -1.0
            and vol_ratio_5_20 is not None and not is_nan(vol_ratio_5_20) and vol_ratio_5_20 >= 0.9):
        found.append("BREAKOUT_READY")
    if slope20 > 0.03 and slope60 > 0.01 and -1.5 <= gap_ma20_pct <= 8.0 and atr < 3.8:
        found.append("UP_CHANNEL")
    if ma_status == "MIXED":
        found.append("WEAK_MIXED")
    return tuple(found)
