"""Read-only BUY attribution from the existing live order/position identities.

This is a metadata projection, never evidence that an order or holding filled.
Unknown quantity, ownership, or episode boundaries produce no attribution.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from math import isfinite

from domains.execution.strategy_instance_ledger import LEGACY, _identity, order_owner

_KST = timezone(timedelta(hours=9))


def _quantity(value):
    try:
        number = float(value)
        if not isinstance(value, bool) and isfinite(number) and number >= 0 and number.is_integer():
            return int(number)
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def _timestamp(value):
    try:
        stamp = datetime.fromisoformat(str(value))
        return stamp.replace(tzinfo=_KST) if stamp.tzinfo is None else stamp.astimezone(_KST)
    except (TypeError, ValueError):
        return None


def _owner(row):
    scope = str(row.get("strategy_scope") or "").lower()
    key = _identity(row)
    if scope == "longterm":
        if key.startswith("strategy/") or row.get("engine_id") not in (None, "", LEGACY, "longterm"):
            raise ValueError("conflicting long-term owner")
        return "longterm"
    return order_owner(row)


def _fill_interval(row):
    """Submission/observation bound a fill; neither is its execution timestamp."""
    raw_day = str(row.get("broker_fill_session") or row.get("order_date") or row.get("ts") or "")
    compact = raw_day[:10].replace("-", "")[:8]
    try:
        day = datetime.strptime(compact, "%Y%m%d").date()
    except ValueError:
        return None
    start = datetime.combine(day, time.min, _KST)
    end = start + timedelta(days=1)
    submitted = _timestamp(row.get("ts"))
    # PARTIAL/CANCELLED cumulative quantities can span multiple observations.
    # broker_fill_observed_at is the FIRST positive observation, so it cannot
    # bound the eventual cumulative quantity of a partial order.
    final_observation = row.get("filled_at") if str(row.get("status") or "").upper() == "FILLED" else None
    observed = _timestamp(row.get("last_sync_at") or final_observation)
    lower = max(start, submitted) if submitted else start
    upper = min(end, observed) if observed else end
    return (lower, upper) if lower <= upper else None


def _anchored_prior_evidence(holding, previous, fills, *, account, expected):
    """Keep a proven same-cycle baseline when only bounded context is available."""
    previous = previous or {}
    anchor = holding.get("position_entry_key")
    cutoff = _timestamp(previous.get("synced_at"))
    baseline = _quantity(previous.get("qty"))
    prior_owner = "longterm" if previous.get("strategy_scope") == "longterm" else previous.get("engine_id")
    if (not anchor or anchor != previous.get("position_entry_key") or not cutoff or not baseline
            or previous.get("account_no") != account or not expected or prior_owner != expected):
        return []
    refs = set(previous.get("entry_evidence_ids") or [])
    # Only new submitted orders can change a synchronized baseline this way.
    # A later cumulative update of an older order needs its original quantity
    # reconciliation and cannot be guessed from a bounded context.
    recent = [fill for fill in fills if fill["submitted"] and fill["submitted"] > cutoff]
    remaining = baseline
    # A conservative total-SELL bound proves that no ordering could flatten.
    if sum(fill["qty"] for fill in recent if fill["side"] == "SELL") >= baseline:
        return []
    for fill in recent:
        if fill["owner"] != expected:
            return []
        remaining += fill["qty"] if fill["side"] == "BUY" else -fill["qty"]
        if fill["side"] == "BUY" and fill["ref"]:
            refs.add(fill["ref"])
    return sorted(refs) if remaining == _quantity(holding.get("qty")) else []


def holding_entry_evidence(holding, orders, *, account_no, previous=None, history_complete=True):
    """All contributing BUY refs in the provable current flat-to-flat episode.

    Cumulative observations are deduplicated by the existing account/day/broker
    order/side/symbol identity (canonical intent fallback). Overlapping fill
    intervals are processed together, without imposing hash or receipt order.
    A group that could contain a flat/reentry boundary remains unattributed.
    """
    account = str(account_no or "").strip()
    code = str(holding.get("code") or "").upper().removeprefix("A")
    holding_qty = _quantity(holding.get("qty"))
    if not account or not code or not holding_qty or holding.get("account_no") not in (None, "", account):
        return []
    selected = {}
    for row in orders:
        if (str(row.get("code") or "").upper().removeprefix("A") != code
                or str(row.get("account_no") or "").strip() != account
                or row.get("broker_mode") != "real"
                or str(row.get("action") or "").upper() not in {"BUY", "SELL"}):
            continue
        qty = _quantity(row.get("broker_confirmed_filled_qty")
                        if "broker_confirmed_filled_qty" in row else row.get("filled_qty"))
        status = str(row.get("normalized_status") or row.get("status") or "").upper()
        if qty == 0 or (qty is None and status not in {"FILLED", "PARTIAL"}):
            continue
        # The old quantity-only account sync is not independent fill evidence.
        if row.get("sync_source") == "legacy_mark_filled" and not row.get("broker_confirmed_filled_qty"):
            return []
        if qty is None:
            return []
        interval = _fill_interval(row)
        try:
            owner, intent = _owner(row), _identity(row)
        except ValueError:
            return []
        if interval is None:
            return []
        day = str(row.get("order_date") or row.get("ts") or "")[:10].replace("-", "")[:8]
        broker = str(row.get("order_no") or "").strip()
        if broker.isdigit() and int(broker) > 0:
            key = (day, str(int(broker)), code, str(row["action"]).upper())
        elif intent:
            key = (intent,)
        else:
            return []
        ref = row.get("entry_evidence_id") if str(row["action"]).upper() == "BUY" else None
        current = {"qty": qty, "side": str(row["action"]).upper(), "owner": owner,
                   "ref": ref, "intent": intent, "interval": interval, "submitted": _timestamp(row.get("ts"))}
        prior = selected.get(key)
        if prior:
            if (prior["owner"] != owner or (prior["ref"] and ref and prior["ref"] != ref)
                    or (prior["intent"] and intent and prior["intent"] != intent)):
                return []
            current["qty"] = max(qty, prior["qty"])
            current["ref"] = ref or prior["ref"]
            current["intent"] = intent or prior["intent"]
            current["interval"] = (min(interval[0], prior["interval"][0]),
                                   max(interval[1], prior["interval"][1]))
            if prior["submitted"] != current["submitted"]:
                current["submitted"] = None
        selected[key] = current

    groups = []
    for fill in sorted(selected.values(), key=lambda item: item["interval"][0]):
        lower, upper = fill["interval"]
        if not groups or lower > groups[-1][0]:
            groups.append([upper, [fill]])
        else:
            groups[-1][0] = max(groups[-1][0], upper)
            groups[-1][1].append(fill)

    expected = ("longterm" if holding.get("strategy_scope") == "longterm"
                else holding.get("engine_id"))
    if not history_complete:
        prior_refs = _anchored_prior_evidence(
            holding, previous, selected.values(), account=account, expected=expected)
        if prior_refs:
            return prior_refs

    refs, owners, intents = set(), set(), set()
    remaining, ambiguous = 0, False
    for _, group in groups:
        buys = [fill for fill in group if fill["side"] == "BUY"]
        bought = sum(fill["qty"] for fill in buys)
        sold = sum(fill["qty"] for fill in group if fill["side"] == "SELL")
        after = remaining + bought - sold
        if after < 0:
            return []  # The recorded quantities do not match this holding.
        if buys and sold and remaining <= sold:
            ambiguous = True  # A possible order can flatten then reenter.
        owners.update(fill["owner"] for fill in group)
        refs.update(fill["ref"] for fill in buys if fill["ref"])
        intents.update(fill["intent"] for fill in buys if fill["intent"])
        remaining = after
        if remaining == 0:
            # Every possible ordering is flat at this boundary. Older episodes
            # cannot supply refs or ambiguity to a subsequent entry.
            refs, owners, intents = set(), set(), set()
            ambiguous = False
    if ambiguous or remaining != holding_qty or len(owners) != 1 or (expected and expected not in owners):
        return []
    anchor = holding.get("position_entry_key")
    if owners - {LEGACY, "longterm"} and not anchor:
        return []
    if anchor and anchor not in intents:
        return []
    return sorted(refs)
