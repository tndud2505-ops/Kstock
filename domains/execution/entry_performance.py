"""Deterministic private candidate outcomes and average-cost holding episodes.

Inputs are immutable entry facts plus the EXISTING order/position ledgers.
This module does not submit orders, infer fills from acceptance, or tune policy.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import mean, median
from typing import Any, Mapping

from domains.execution.entry_evidence import EntryEvidenceStore, canonical, evidence_path, identity, json_value
from domains.execution.execution_cost_learning import DEFAULT_ROUND_TRIP_COST_BPS
from domains.execution.strategy_instance_ledger import order_owner
from domains.longterm.entry_risk_policy import (
    ADJUSTED_DAILY_BASIS, NOT_FINAL_SOURCE_BAR, final_session_close, positive, session_date, trading_sessions)

SOURCE_CLOSE_CONFIRMATION = "source_close_confirmation"


def number(value):
    try:
        result = float(value)
        return result if not isinstance(value, bool) and math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def intent_key(row):
    return str(row.get("entry_intent_id") or row.get("intent_idempotency_key")
               or row.get("idempotency_key") or (row.get("metadata") or {}).get("idempotency_key") or "")


def strategy_owner(row):
    scope = str(row.get("strategy_scope") or (row.get("metadata") or {}).get("strategy_scope") or "").lower()
    key = intent_key(row) or str(row.get("position_entry_key") or "")
    if scope == "longterm":
        if key.startswith("strategy/"):
            return "unknown_owner"
        return "longterm"
    normalized = {**row, "idempotency_key": key} if key else dict(row)
    try:
        owner = order_owner(normalized)
        if owner != "legacy":
            return owner
        if scope in {"", "shortterm"} and row.get("engine_id") in {None, "", "legacy"}:
            return "legacy"
    except ValueError:
        pass
    return "unknown_owner"


def order_identity(row):
    meta = row.get("metadata") or {}
    account = str(row.get("account_no") or meta.get("account_no") or "unknown")
    code, side = str(row.get("code") or ""), str(row.get("action") or row.get("side") or "").upper()
    day = str(row.get("order_date") or row.get("ts") or row.get("filled_at") or "")[:10].replace("-", "")
    broker = str(row.get("order_no") or "").strip()
    if broker.isdigit() and int(broker) > 0:
        key = {"account": account, "day": day, "broker_order_no": str(int(broker)), "code": code, "side": side}
    elif intent_key(row):
        key = {"account": account, "intent": intent_key(row), "code": code, "side": side}
    else:
        key = {"account": account, "day": day, "order_id": row.get("order_id"),
               "ts": row.get("ts"), "code": code, "side": side}
    return identity("of", key)


def actual_cost(row):
    total = number(row.get("total_cost"))
    if total is not None and total >= 0:
        return total
    fee = number(row.get("fee") if "fee" in row else row.get("fees") if "fees" in row else row.get("commission"))
    tax = number(row.get("tax"))
    return fee + tax if fee is not None and tax is not None and min(fee, tax) >= 0 else None


def _timestamp(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp.replace(tzinfo=timezone(timedelta(hours=9))) if stamp.tzinfo is None else stamp
    except (ValueError, TypeError):
        return None


def _chronological_fills(rows):
    """Day orders establish sessions, not intraday execution times.

    filled_at in the existing store can be a sync observation. Only disjoint
    submit/observation intervals prove intraday order. Overlapping BUY/SELL
    intervals are processed as one unresolved batch, never as hash chronology.
    """
    by_holding = defaultdict(list)
    minimum = datetime.min.replace(tzinfo=timezone.utc)
    maximum = datetime.max.replace(tzinfo=timezone.utc)
    for original in rows:
        row = dict(original)
        submitted = _timestamp(row.get("ts"))
        raw_session = str(row.get("broker_fill_session") or row.get("order_date") or "")
        if len(raw_session) == 8 and raw_session.isdigit():
            raw_session = f"{raw_session[:4]}-{raw_session[4:6]}-{raw_session[6:]}"
        session = session_date(raw_session) or (submitted.date().isoformat() if submitted else "")
        broker_order_time = str(row.get("order_time") or "").replace(":", "")
        if session and len(broker_order_time) == 6 and broker_order_time.isdigit():
            broker_submitted = _timestamp(f"{session}T{broker_order_time[:2]}:{broker_order_time[2:4]}:{broker_order_time[4:]}+09:00")
            if broker_submitted is not None:
                submitted = broker_submitted
        observations = [stamp for field in ("filled_at", "last_sync_at", "updated_at", "cumulative_observed_at")
                        if (stamp := _timestamp(row.get(field))) is not None]
        observed = max(observations, default=None)
        if session:
            start = datetime.combine(date.fromisoformat(session), time.min, timezone(timedelta(hours=9)))
            end = start + timedelta(days=1)
            lower = max(start, submitted) if submitted and submitted < end else start
            upper = min(end, observed) if observed and observed >= lower else end
        else:
            lower, upper = submitted or minimum, observed or maximum
        row.update(fill_session=session or None, actual_fill_time=None,
                   fill_observed_at=observed.isoformat() if observed else None,
                   first_positive_fill_observed_at=row.get("broker_fill_observed_at"),
                   fill_ordering_basis="order_session_and_submit_observation_bounds" if session else "unknown",
                   ordering_ambiguous=False)
        by_holding[(strategy_owner(row), str(row.get("code")))].append((lower, upper, row))
    result = []
    for key in sorted(by_holding):
        batches, batch, end = [], [], minimum
        for lower, upper, row in sorted(by_holding[key], key=lambda item: item[0]):
            if batch and lower > end:
                batches.append(batch)
                batch = []
            batch.append(row)
            end = max(end, upper) if len(batch) > 1 else upper
        if batch:
            batches.append(batch)
        for batch in batches:
            ambiguous = len({row["action"].upper() for row in batch}) > 1
            if ambiguous:
                # Quantity conservation only; this is explicitly NOT an inferred
                # execution order and no PnL from this batch is eligible.
                batch.sort(key=lambda row: row["action"].upper() != "BUY")
            for row in batch:
                row["ordering_ambiguous"] = ambiguous
                result.append(row)
    return result


def canonical_fills(orders):
    """One cumulative observation per exact order; incomplete fills stay diagnostic.

    The two-list return contract is shared with holding-evidence reconstruction.
    Exclusions contain the original fields so analysis can conserve known quantity.
    """
    selected, excluded = {}, []
    for index, row in enumerate(orders):
        if not isinstance(row, dict) or str(row.get("action") or "").upper() not in {"BUY", "SELL"}:
            continue
        if row.get("broker_mode") not in {None, "", "real"}:
            continue
        qty, price = number(row.get("filled_qty")), positive(row.get("fill_price"))
        valid_qty = qty is not None and qty > 0 and qty.is_integer()
        has_fill_evidence = (str(row.get("normalized_status") or row.get("status") or "").upper() in {"FILLED", "PARTIAL"}
                             or positive(row.get("broker_confirmed_filled_qty")) is not None
                             or positive(row.get("last_fill_qty")) is not None)
        if not valid_qty and not has_fill_evidence:
            continue
        key = order_identity(row)
        observation = _timestamp(row.get("last_sync_at") or row.get("updated_at") or row.get("filled_at") or row.get("ts"))
        rank = (observation or datetime.min.replace(tzinfo=timezone.utc), index)
        selected.setdefault(key, []).append((qty if valid_qty else None, rank,
            {**row, "filled_qty": int(qty) if valid_qty else None, "fill_price": price, "order_ref": key}))
    final = []
    for observations in selected.values():
        known = [item for item in observations if item[0] is not None]
        chosen = max(known, key=lambda item: (item[0], item[1])) if known else max(observations, key=lambda item: item[1])
        row = dict(chosen[2])
        # Equal cumulative snapshots with conflicting prices have no provable
        # winner. Input order is not a correction receipt.
        tied_prices = {item[2]["fill_price"] for item in observations
                       if item[0] == chosen[0] and item[1][0] == chosen[1][0]}
        if len(tied_prices) > 1:
            row["fill_price"] = None
        observed_times = [stamp for item in observations
                          for field in ("filled_at", "last_sync_at", "updated_at")
                          if (stamp := _timestamp(item[2].get(field))) is not None]
        row["cumulative_observed_at"] = max(observed_times).isoformat() if observed_times else None
        row["quantity_complete"] = chosen[0] is not None and not any(
            item[0] is None and item[1] > chosen[1] for item in observations)
        row["fill_complete"] = row["quantity_complete"] and row["fill_price"] is not None
        final.append(row)
    fills = []
    for row in _chronological_fills(final):
        if row["fill_complete"]:
            fills.append(row)
        else:
            excluded.append(json_value({**row, "reason": "actual_fill_quantity_or_price_missing"}))
    return fills, excluded


def trade_performance(orders, positions, *, evidence_by_id=None, round_trip_cost_bps=DEFAULT_ROUND_TRIP_COST_BPS):
    evidence_by_id = evidence_by_id or {}
    fills, excluded = canonical_fills(orders)
    active, episodes, missing_buys, links, residuals = {}, [], [], [], []
    ledger_sum = 0.0
    ledger_by_owner, missing_ledger_values = defaultdict(float), []
    ledger_counts = defaultdict(lambda: {"recorded":0,"missing":0})
    for fill in _chronological_fills([*fills, *excluded]):
        owner, code, side = strategy_owner(fill), str(fill["code"]), str(fill["action"]).upper()
        key = (owner, code)
        qty, price = fill["filled_qty"] or 0, fill["fill_price"]
        cost = actual_cost(fill)
        if side == "SELL":
            ledger_value = number(fill.get("realized_pnl"))
            ledger_sum += ledger_value or 0.0
            ledger_by_owner[owner] += ledger_value or 0.0
            ledger_counts[owner]["recorded" if ledger_value is not None else "missing"] += 1
            if ledger_value is None:
                missing_ledger_values.append(fill["order_ref"])
        episode = active.get(key)
        if side == "BUY":
            if episode is None:
                episode = {"episode_id": identity("he", {"owner": owner, "first_order": fill["order_ref"]}),
                    "strategy_owner": owner, "code": code, "opened_at": None,
                    "opened_session": fill["fill_session"], "first_order_submitted_at": fill.get("ts"),
                    "first_fill_observed_at": fill["fill_observed_at"],
                    "qty": 0.0, "cost_basis": 0.0, "buy_capital": 0.0, "realized_gross": 0.0,
                    "actual_realized_cost": 0.0, "costs_complete": True, "remaining_actual_buy_cost": 0.0,
                    "buy_costs_complete": True, "types": {}, "order_refs": [], "reconciled": True,
                    "pnl_complete": True, "quantity_complete": True, "incomplete_order_refs": [],
                    "ordering_ambiguous": False}
                active[key] = episode
                episodes.append(episode)
            evidence = evidence_by_id.get(fill.get("entry_evidence_id")) or {}
            setup = evidence.get("entry_type") or fill.get("trade_setup") or "unknown"
            policy = evidence.get("policy_version") or "unknown_historical_policy"
            provenance = evidence.get("provenance") or ("observed" if evidence else "restored_order_only")
            type_key = (str(setup), str(policy), provenance)
            bucket = episode["types"].setdefault(type_key, {"entry_type": setup, "policy_version": policy,
                "provenance": provenance, "qty": 0.0, "buy_capital": 0.0, "realized_gross": 0.0,
                "matched_cost_basis": 0.0, "actual_realized_cost": 0.0, "costs_complete": True,
                "entry_evidence_ids": []})
            bucket["qty"] += qty
            bucket["buy_capital"] += qty * (price or 0)
            if fill.get("entry_evidence_id") and fill["entry_evidence_id"] not in bucket["entry_evidence_ids"]:
                bucket["entry_evidence_ids"].append(fill["entry_evidence_id"])
            episode["qty"] += qty
            episode["cost_basis"] += qty * (price or 0)
            episode["buy_capital"] += qty * (price or 0)
            episode["remaining_actual_buy_cost"] += cost or 0.0
            episode["buy_costs_complete"] = episode["buy_costs_complete"] and cost is not None
        elif episode is None or (episode["qty"] <= 0 and episode["quantity_complete"]):
            missing_buys.append({"order_ref": fill["order_ref"], "code": code, "strategy_owner": owner,
                "qty": qty, "ledger_realized_pnl": number(fill.get("realized_pnl")), "reason": "buy_history_missing"})
            continue
        else:
            held = episode["qty"]
            matched = min(float(qty), held)
            average = episode["cost_basis"] / held if held else 0.0
            pnl_known = episode["pnl_complete"] and fill["fill_complete"] and not fill["ordering_ambiguous"]
            gross = matched * (price - average) if pnl_known else 0.0
            buy_cost = episode["remaining_actual_buy_cost"] * matched / held if held else 0.0
            cost_known = cost is not None and episode["buy_costs_complete"] and pnl_known
            allocated_cost = buy_cost + ((cost or 0) * matched / qty if qty else 0.0)
            for bucket in episode["types"].values():
                weight = bucket["qty"] / held if held else 0.0
                sold = matched * weight
                bucket["qty"] -= sold
                bucket["realized_gross"] += gross * weight
                bucket["matched_cost_basis"] += sold * average
                bucket["actual_realized_cost"] += allocated_cost * weight
                bucket["costs_complete"] = bucket["costs_complete"] and cost_known
            episode["qty"] -= matched
            episode["cost_basis"] -= matched * average
            episode["remaining_actual_buy_cost"] -= buy_cost
            episode["realized_gross"] += gross
            episode["actual_realized_cost"] += allocated_cost
            episode["costs_complete"] = episode["costs_complete"] and cost_known
            if matched < qty:
                episode["reconciled"] = False
                missing_buys.append({"order_ref": fill["order_ref"], "code": code, "strategy_owner": owner,
                                    "qty": qty - matched, "reason": "sell_exceeds_reconstructed_holding"})
            residuals.append({"order_ref": fill["order_ref"], "strategy_owner": owner,
                "calculated_realized_gross": round(gross, 6) if pnl_known else None,
                "ledger_realized_pnl": number(fill.get("realized_pnl")),
                "difference": round(gross - float(fill["realized_pnl"]), 6) if pnl_known and number(fill.get("realized_pnl")) is not None else None,
                "reason": "unresolved_ledger_cost_or_history_difference"})
            if episode["qty"] < 1e-8 and episode["quantity_complete"] and fill["quantity_complete"]:
                episode["qty"] = 0
                episode["closed_at"] = None
                episode["closed_session"] = fill["fill_session"]
                active.pop(key)
        episode["quantity_complete"] = episode["quantity_complete"] and fill["quantity_complete"]
        episode["ordering_ambiguous"] = episode["ordering_ambiguous"] or fill["ordering_ambiguous"]
        episode["pnl_complete"] = episode["pnl_complete"] and fill["fill_complete"] and not fill["ordering_ambiguous"]
        if not episode["pnl_complete"]:
            episode["reconciled"] = False
        if not fill["fill_complete"] or fill["ordering_ambiguous"]:
            episode["incomplete_order_refs"].append(fill["order_ref"])
        episode["order_refs"].append(fill["order_ref"])
        links.append({"episode_id": episode["episode_id"], "order_ref": fill["order_ref"],
            "entry_evidence_id": fill.get("entry_evidence_id"), "intent_id": intent_key(fill) or None,
            "episode_entry_evidence_ids": sorted({value for bucket in episode["types"].values()
                                                  for value in bucket["entry_evidence_ids"]}),
            "action": side, "actual_cumulative_filled_qty": fill["filled_qty"] if fill["quantity_complete"] else None,
            "known_cumulative_filled_qty": fill["filled_qty"], "actual_fill_price": price,
            "quantity_complete": fill["quantity_complete"], "fill_complete": fill["fill_complete"],
            "fill_session": fill["fill_session"], "actual_fill_time": None,
            "fill_observed_at": fill["fill_observed_at"], "fill_ordering_basis": fill["fill_ordering_basis"],
            "ordering_ambiguous": fill["ordering_ambiguous"]})
    holding_map = {(strategy_owner(row), str(row.get("code"))): row for row in positions}
    last_episode = {(e["strategy_owner"], e["code"]): e for e in episodes}
    grouped = {}
    for episode in episodes:
        held, cost_basis = episode["qty"], episode["cost_basis"]
        holding = holding_map.get((episode["strategy_owner"], episode["code"]))
        mark = positive((holding or {}).get("current_price"))
        if held > 0 and (holding is None or not math.isclose(number(holding.get("qty")) or 0, held, abs_tol=1e-8)):
            episode["reconciled"] = False
        observed_qty = number((holding or {}).get("qty"))
        unexplained_holding = (last_episode[(episode["strategy_owner"], episode["code"])] is episode
                               and held == 0 and observed_qty is not None and observed_qty > 0)
        if unexplained_holding:
            episode["reconciled"] = False
        episode["observed_holding_qty"] = observed_qty
        episode["closed"] = held == 0 and episode["quantity_complete"] and not unexplained_holding
        episode["unresolved_residual_qty"] = held if episode["quantity_complete"] and not unexplained_holding else None
        episode["unrealized_gross"] = (held * mark - cost_basis) if held > 0 and mark is not None and episode["reconciled"] else (0.0 if held == 0 else None)
        if not episode["pnl_complete"]:
            episode["unrealized_gross"] = None
        episode["total_gross"] = (episode["realized_gross"] + episode["unrealized_gross"]) if episode["unrealized_gross"] is not None else None
        episode["mixed_type_allocation_estimate"] = len(episode["types"]) > 1
        episode["actual_realized_net"] = episode["realized_gross"] - episode["actual_realized_cost"] if episode["costs_complete"] and episode["pnl_complete"] else None
        for type_key, bucket in episode["types"].items():
            group_key = (episode["strategy_owner"], *type_key)
            group = grouped.setdefault(group_key, {"strategy_owner": episode["strategy_owner"],
                "entry_type": bucket["entry_type"], "policy_version": bucket["policy_version"],
                "provenance": bucket["provenance"], "episode_count": 0, "closed_episode_count": 0,
                "open_episode_count": 0, "partial_exit_episode_count": 0, "unreconciled_count": 0,
                "mixed_type_allocation_count": 0, "buy_capital": 0.0, "realized_gross": 0.0,
                "unrealized_gross_known": 0.0, "unrealized_missing_count": 0,
                "estimated_cost": 0.0, "actual_realized_cost": 0.0, "costs_complete": True,
                "pnl_complete": True, "closed_gross_results": []})
            group["pnl_complete"] = group["pnl_complete"] and episode["pnl_complete"]
            group["episode_count"] += 1
            group["closed_episode_count" if episode["closed"] else "open_episode_count"] += 1
            group["partial_exit_episode_count"] += int(not episode["closed"] and bucket["matched_cost_basis"] > 0)
            group["unreconciled_count"] += int(not episode["reconciled"])
            group["mixed_type_allocation_count"] += int(episode["mixed_type_allocation_estimate"])
            group["buy_capital"] += bucket["buy_capital"]
            group["realized_gross"] += bucket["realized_gross"]
            unrl = episode["unrealized_gross"]
            if unrl is None:
                group["unrealized_missing_count"] += 1
            elif held > 0:
                group["unrealized_gross_known"] += unrl * bucket["qty"] / held
            remaining_basis = cost_basis * bucket["qty"] / held if held else 0.0
            group["estimated_cost"] += (bucket["matched_cost_basis"] + remaining_basis) * round_trip_cost_bps / 10000
            group["actual_realized_cost"] += bucket["actual_realized_cost"]
            group["costs_complete"] = group["costs_complete"] and bucket["costs_complete"] and episode["pnl_complete"]
            if episode["closed"] and episode["reconciled"] and bucket["entry_type"] != "unknown" and episode["strategy_owner"] != "unknown_owner":
                group["closed_gross_results"].append(bucket["realized_gross"])
        episode["types"] = list(episode["types"].values())
        episode["realized_gross_known"] = episode["realized_gross"]
        if not episode["pnl_complete"]:
            episode["realized_gross"] = None
            episode["buy_capital_known"] = episode["buy_capital"]
            episode["buy_capital"] = None
            episode["cost_basis_known"] = episode["cost_basis"]
            episode["cost_basis"] = None
            for bucket in episode["types"]:
                for field in ("buy_capital", "realized_gross", "matched_cost_basis"):
                    bucket[field + "_known"] = bucket[field]
                    bucket[field] = None
                bucket["costs_complete"] = False
        if not episode["quantity_complete"]:
            episode["reconstructed_qty_known"] = episode["qty"]
            episode["qty"] = None
    rows = []
    total_buy_capital = sum(row["buy_capital"] for row in grouped.values())
    for key in sorted(grouped):
        group = grouped[key]
        closed = group.pop("closed_gross_results")
        gain, loss = sum(max(v, 0) for v in closed), -sum(min(v, 0) for v in closed)
        unrealized = None if group["unrealized_missing_count"] else group["unrealized_gross_known"]
        total = None if unrealized is None else group["realized_gross"] + unrealized
        group.update(unrealized_gross=unrealized, total_gross=total,
            estimated_total_net=None if total is None else total - group["estimated_cost"],
            actual_realized_net=group["realized_gross"] - group["actual_realized_cost"] if group["costs_complete"] else None,
            closed_statistic_sample_count=len(closed), win_rate_gross=sum(v > 0 for v in closed) / len(closed) if closed else None,
            profit_factor_gross=gain / loss if loss > 0 else None,
            profit_factor_status="no_closed_samples" if not closed else "no_gross_losses" if not loss else "ready",
            buy_capital_share=group["buy_capital"] / total_buy_capital if total_buy_capital else None,
            multiplier_recommendation="maintain_approved_value_pending_review",
            automatic_policy_change=False)
        group["realized_gross_known"] = group["realized_gross"]
        if not group["pnl_complete"]:
            group.update(realized_gross=None, buy_capital_known=group["buy_capital"], buy_capital=None,
                         buy_capital_share=None, estimated_cost=None)
        rows.append(group)
    calculated = sum(row["realized_gross_known"] for row in episodes)
    calculation_complete = all(row["pnl_complete"] for row in episodes) and not missing_buys and not excluded
    owner_calculated = defaultdict(float)
    for episode in episodes:
        owner_calculated[episode["strategy_owner"]] += episode["realized_gross_known"]
    owner_complete = {owner: all(e["pnl_complete"] for e in episodes if e["strategy_owner"] == owner)
                      and not any(row["strategy_owner"] == owner for row in missing_buys)
                      for owner in set(owner_calculated) | set(ledger_by_owner)}
    if not calculation_complete:
        for row in rows:
            row["buy_capital_share"] = None
    return {"schema": "EntryPerformanceV1", "sample_unit": "holding episode; flat then reentry starts a new episode",
        "cost_assumption": {"round_trip_bps": round_trip_cost_bps, "source": "execution_cost_learning.DEFAULT_ROUND_TRIP_COST_BPS",
                            "basis": "matched average-cost capital plus remaining capital; open positions include estimated future exit",
                            "actual_costs_never_imputed_as_zero": True},
        "fill_count": len(fills), "excluded_fill_rows": excluded, "groups": rows, "episodes": episodes,
        "fill_links": links, "missing_buy_sells": missing_buys,
        "reconciliation": {"calculated_realized_gross": calculated if calculation_complete else None,
            "calculated_realized_gross_known": calculated, "ledger_realized_pnl": ledger_sum,
            "residual": calculated - ledger_sum if calculation_complete else None, "per_sell": residuals,
            "ledger_value_missing_order_refs": missing_ledger_values,
            "per_strategy": [{"strategy_owner": owner,
                "calculated_realized_gross": owner_calculated[owner] if owner_complete[owner] else None,
                "calculated_realized_gross_known": owner_calculated[owner], "pnl_complete": owner_complete[owner],
                "ledger_realized_pnl": ledger_by_owner[owner] if ledger_counts[owner]["recorded"] else None,
                "ledger_field_coverage": ledger_counts[owner],
                "residual": owner_calculated[owner] - ledger_by_owner[owner] if ledger_counts[owner]["recorded"] and owner_complete[owner] else None}
                for owner in sorted(set(owner_calculated) | set(ledger_by_owner))],
            "comparison_basis": "recorded realized_pnl fields only; absent fields are missing, never confirmed zero",
            "status": "matched" if calculation_complete and abs(calculated-ledger_sum) < 0.01 and not missing_ledger_values and all(e["reconciled"] for e in episodes) else "unresolved"},
        "capital_share_denominator": total_buy_capital if calculation_complete else None,
        "period": {"first_fill": None, "last_fill": None,
                   "first_fill_session": min((r["fill_session"] for r in [*fills, *excluded] if r["fill_session"]), default=None),
                   "last_fill_session": max((r["fill_session"] for r in [*fills, *excluded] if r["fill_session"]), default=None)},
        "limitations": ["cumulative order snapshots cannot recover unavailable intraday partial-fill timing",
                       "KRX day-order session bounds use broker_fill_session, order_date or original submit session; filled_at is observation only",
                       "overlapping BUY/SELL observation intervals have unknown execution order and no eligible PnL",
                       "mixed types use remaining-quantity proportional allocation, not causal attribution",
                       "unknown historical facts are not reconstructed from current candidates",
                       "gross win rate/PF only for reconciled closed episodes with known type; no annualized/account return"]}


def candidate_outcome(snapshot, horizon, frame, *, as_of, benchmark=None, confirmation=None):
    source = session_date(snapshot.get("source_session_date"))
    result = {"candidate_id": snapshot["candidate_id"], "entry_evidence_id": snapshot["entry_evidence_id"],
        "horizon_sessions": horizon, "return_pct": None, "excess_return_pct": None,
        "benchmark_kind": None, "state": "missing", "reason": "source_session_missing"}
    if not source:
        return result
    dates = trading_sessions(source, (date.fromisoformat(source) + timedelta(days=horizon*3+20)).isoformat())
    if not dates or dates[0] != source or len(dates) <= horizon:
        return {**result, "reason": "source_is_not_completed_trading_session"}
    target = dates[horizon]
    result["target_session_date"] = target
    if session_date(as_of) < target:
        return {**result, "state": "pending", "reason": "horizon_not_mature"}
    price = positive(snapshot.get("reference_price"))
    facts = snapshot.get("facts") or {}
    basis = facts.get("price_basis") or (facts.get("runup_guard") or {}).get("price_basis")
    anchor = positive((facts.get("runup_guard") or {}).get("anchor_close") or facts.get("source_close") or facts.get("close"))
    if not basis and isinstance(confirmation, Mapping):
        # A fact observed before the session settled carries no anchor; the
        # first evening run links the settled close as a separate event.
        basis, anchor = confirmation.get("price_basis"), positive(confirmation.get("source_close"))
    if frame is None or price is None:
        return {**result, "reason": "price_data_missing"}
    attrs = dict(getattr(frame, "attrs", {}) or {})
    if not basis or basis != attrs.get("price_basis") or anchor is None:
        return {**result, "reason": "price_adjustment_basis_unknown_or_mismatch"}
    records = frame.to_dict("records")
    frame_dates = [session_date(row.get("date")) for row in records]
    if any(not day for day in frame_dates) or len(frame_dates) != len(set(frame_dates)) or frame_dates != sorted(frame_dates):
        return {**result, "reason": "invalid_or_duplicate_daily_sessions"}
    if (not session_date(attrs.get("basis_verified_from"))
            or session_date(attrs.get("basis_verified_from")) > source
            or session_date(attrs.get("basis_verified_through")) < target):
        return {**result, "reason": "adjustment_basis_coverage_missing"}
    by_date = dict(zip(frame_dates, records))
    saved_anchor, future = by_date.get(source, {}), by_date.get(target, {})
    if positive(saved_anchor.get("close")) is None or not math.isclose(float(saved_anchor["close"]), anchor, rel_tol=1e-9, abs_tol=1e-6):
        return {**result, "reason": "historical_price_adjustment_changed"}
    target_price = positive(future.get("close"))
    for row in (saved_anchor, future):
        if row.get("price_basis", basis) != basis:
            return {**result, "reason": "price_adjustment_basis_unknown_or_mismatch"}
    if target_price is None or ("volume" in future and positive(future.get("volume")) is None):
        return {**result, "reason": "target_missing_or_suspended"}
    result.update(state="ready", reason=None, return_pct=(target_price/price-1)*100)
    if isinstance(benchmark, Mapping) and math.isclose(price, anchor, rel_tol=1e-9) and (benchmark.get("source_session_date") == source
            and benchmark.get("target_session_date") == target and benchmark.get("price_basis") == basis
            and benchmark.get("kind") in {"index", "universe_average"} and number(benchmark.get("return_pct")) is not None):
        result.update(excess_return_pct=result["return_pct"]-float(benchmark["return_pct"]),
                      benchmark_kind=benchmark["kind"], benchmark_name=benchmark.get("name"))
    return result


def candidate_groups(samples, outcomes):
    lookup = {row["candidate_id"]: row for row in samples}
    groups = defaultdict(list)
    for outcome in outcomes:
        sample = lookup[outcome["candidate_id"]]
        score = number((sample.get("facts") or {}).get("total_score",
                       (sample.get("facts") or {}).get("longterm_score")))
        band = "not_applicable" if sample.get("score_applicability") == "chart_pattern_only" else "unknown" if score is None else f"{int(score//10)*10}-{int(score//10)*10+9}"
        conditions = canonical({name: value.get("state", "unknown") if isinstance(value, dict) else "unknown"
                                for name, value in (sample.get("conditions") or {}).items()})
        key = (sample["strategy_owner"], sample["entry_type"], band, sample.get("policy_version"), conditions, outcome["horizon_sessions"])
        groups[key].append(outcome)
    rows = []
    for key, values in sorted(groups.items(), key=lambda item: str(item[0])):
        valid = [r["return_pct"] for r in values if r["state"] == "ready"]
        excess = [r["excess_return_pct"] for r in values if r["excess_return_pct"] is not None]
        rows.append({"strategy_owner": key[0], "entry_type": key[1], "score_band": key[2],
            "policy_version": key[3], "conditions": json.loads(key[4]), "horizon_sessions": key[5],
            "candidate_count": len(values), "mature_valid_count": len(valid),
            "pending_count": sum(r["state"]=="pending" for r in values),
            "missing_count": sum(r["state"]=="missing" for r in values),
            "mean_return_pct": mean(valid) if valid else None, "median_return_pct": median(valid) if valid else None,
            "mean_excess_return_pct": mean(excess) if excess else None, "excess_coverage_count": len(excess)})
    return rows


def _confirmable(sample, as_of):
    """Only new facts explicitly marked unsettled, within one session of their source."""
    facts = sample.get("facts") or {}
    source, current = session_date(sample.get("source_session_date")), session_date(as_of)
    return bool(facts.get("price_basis_reason") == NOT_FINAL_SOURCE_BAR and not facts.get("price_basis")
                and source and current and source <= current and len(trading_sessions(source, current)) <= 2)


def update_entry_outcomes(*, project_root=".", as_of: str, orders=None, positions=None, store=None, persist=True):
    """Recompute outcomes. persist=False is a review that writes nothing to the store."""
    import pandas as pd
    root = Path(project_root)
    store = store or EntryEvidenceStore(evidence_path(root))
    emit = store.event if persist else (lambda *args, **kwargs: "")
    # The existing close owner also retains all sealed chart decision signals,
    # including those never reaching the four-minute entry window.
    from domains.recommendation.chart_live_strategy import STRATEGY_ID, watch_candidates
    from domains.execution.entry_evidence import record_candidates
    try:
        signals = json.loads((root / "cache/strategy-inputs" / STRATEGY_ID / "signals.json").read_text(encoding="utf-8")) if persist else {}
        if signals.get("authority") == "decision_only" and signals.get("orders_authorized") is False:
            candidates = watch_candidates(signals)
            source = session_date(signals.get("as_of"))
            # Capture a verified price basis for today's first observation only.
            # Older immutable samples are never repaired with today's state.
            if source == session_date(as_of):
                for candidate in candidates:
                    code = str(candidate.get("code") or "")
                    if len(code) != 6 or not code.isdigit():
                        continue
                    try:
                        close = final_session_close(pd.read_pickle(root / "cache/daily" / f"{code}.pkl"), source)
                        if close is not None:
                            candidate.update(price_basis=ADJUSTED_DAILY_BASIS, source_close=close)
                        else:
                            candidate.setdefault("price_basis_reason", NOT_FINAL_SOURCE_BAR)
                    except (OSError, ValueError, TypeError, KeyError, EOFError):
                        pass
            record_candidates(store, candidates, owner=STRATEGY_ID,
                context={"policy_id": signals.get("policy_id"), "calculation_id": signals.get("source_commit"),
                         "source_session_date": signals.get("as_of")}, observed_at=signals.get("heartbeat_at"))
    except (OSError, ValueError, TypeError):
        pass
    snapshots = store.snapshots()
    samples = {}
    for row in snapshots:
        samples.setdefault(row["candidate_id"], row)
    confirmations = store.events_of_kind(SOURCE_CLOSE_CONFIRMATION)
    outcomes, frames = [], {}
    for sample in samples.values():
        code = sample["code"]
        if code not in frames:
            try:
                frames[code] = pd.read_pickle(root / "cache" / "daily" / f"{code}.pkl")
            except (OSError, ValueError, EOFError, TypeError):
                frames[code] = None
        cid = sample["candidate_id"]
        if cid not in confirmations and frames[code] is not None and _confirmable(sample, as_of):
            close = final_session_close(frames[code], sample.get("source_session_date"))
            if close is not None:
                attrs = frames[code].attrs
                confirmations[cid] = {"price_basis": ADJUSTED_DAILY_BASIS, "source_close": close,
                    "source_session_date": session_date(sample.get("source_session_date")),
                    "basis_fetched_at": attrs.get("basis_fetched_at"),
                    "basis_verified_through": attrs.get("basis_verified_through")}
                emit(sample, SOURCE_CLOSE_CONFIRMATION, confirmations[cid])
        horizons = (1, 5, 10, 21, 63, 126) if sample["strategy_owner"] == "longterm" else (1, 5, 10)
        for horizon in horizons:
            outcome = candidate_outcome(sample, horizon, frames[code], as_of=as_of, confirmation=confirmations.get(cid))
            emit(sample, "candidate_outcome", outcome)
            outcomes.append(outcome)
    def read_rows(name, field):
        try:
            payload = json.loads((root / "cache" / name).read_text(encoding="utf-8"))
            rows = payload.get(field, [])
            return list(rows.values()) if isinstance(rows, dict) else rows
        except (OSError, ValueError, TypeError):
            return []
    orders = orders if orders is not None else read_rows("orders.json", "orders")
    positions = positions if positions is not None else read_rows("positions.json", "positions")
    report = trade_performance(orders, positions, evidence_by_id={r["entry_evidence_id"]: r for r in snapshots})
    evidence_lookup = {s["entry_evidence_id"]: s for s in snapshots}
    for link in report["fill_links"]:
        for evidence_id in link["episode_entry_evidence_ids"]:
            evidence = evidence_lookup.get(evidence_id)
            if evidence:
                emit(evidence, "actual_fill_holding_link", link)
    report.update(as_of=as_of, candidate_sample_count=len(samples), candidate_outcomes=outcomes,
                  candidate_groups=candidate_groups(list(samples.values()), outcomes),
                  candidate_sample_unit="first immutable observation per owner, symbol, source session and signal",
                  candidate_limitations=["overlapping horizons and repeat symbols are dependent samples",
                                         "elapsed weeks alone do not establish statistical sufficiency"])
    emit({"candidate_id": "research_report"}, "performance_report", report)
    return report
