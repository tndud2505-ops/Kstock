"""Canonical operational ceilings for the short-term execution lane.

These values are hard safety ceilings, not targets.  Dynamic market, capital,
candidate, account, group, and execution gates may reduce them to zero or a
smaller value.  Keeping the ceilings in one module prevents a configuration
value from silently widening one consumer while another consumer retains an
older limit.
"""

from __future__ import annotations


# Live-policy ceiling for concurrent short-term positions.  This does not
# authorize filling the portfolio; the normal risk and allocation gates still
# decide whether a candidate can be opened.
MAX_OPEN_POSITIONS = 20

# Absolute daily ceiling for new short-term BUY positions.  The market overlay
# and stabilization rules are applied before this final clamp.
MAX_DAILY_NEW_BUYS = 6

# Per-cycle ceiling.  Preclose has a separate, stricter two-selection contract.
MAX_NEW_BUYS_PER_CYCLE = 4

# The weekly internal relative-winner canary is deliberately narrower than
# the live-policy ceiling.  It is a research/safety lane and never authorizes
# broker orders.
INTERNAL_CANARY_MAX_OPEN_POSITIONS = 4
INTERNAL_CANARY_MAX_DAILY_NEW_BUYS = 1
INTERNAL_CANARY_MAX_NEW_BUYS_PER_CYCLE = 1
