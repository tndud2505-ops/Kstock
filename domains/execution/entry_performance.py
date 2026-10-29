"""Deterministic private candidate outcomes and average-cost holding episodes.

Inputs are immutable entry facts plus the EXISTING order/position ledgers.
This module does not submit orders, infer fills from acceptance, or tune policy.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, median
from typing import Any, Mapping

from domains.execution.entry_evidence import EntryEvidenceStore, canonical, evidence_path, identity
from domains.execution.execution_cost_learning import DEFAULT_ROUND_TRIP_COST_BPS
from domains.execution.strategy_instance_ledger import order_owner
from domains.longterm.entry_risk_policy import ADJUSTED_DAILY_BASIS, positive, session_date, trading_sessions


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


def canonical_fills(orders):
    """One final cumulative observation per exact broker order; no submitted-qty fallback."""
    selected, excluded = {}, []
    for row in orders:
        if not isinstance(row, dict) or str(row.get("action") or "").upper() not in {"BUY", "SELL"}:
            continue
        if row.get("broker_mode") not in {None, "", "real"}:
            continue
        qty, price = number(row.get("filled_qty")), positive(row.get("fill_price"))
        if qty is None or qty <= 0 or not qty.is_integer() or price is None:
            if str(row.get("status") or "").upper() in {"FILLED", "PARTIAL"}:
                excluded.append({"order_ref": order_identity(row), "code": row.get("code"),
                                 "reason": "actual_fill_quantity_or_price_missing"})
            continue
        key = order_identity(row)
        prior = selected.get(key)
        rank = (qty, str(row.get("last_sync_at") or row.get("updated_at") or row.get("filled_at") or row.get("ts") or ""))
        if prior is None or rank > prior[0]:
            selected[key] = (rank, {**row, "filled_qty": int(qty), "fill_price": price, "order_ref": key})
    fills = [row for _, row in selected.values()]
    fills.sort(key=lambda row: (str(row.get("filled_at") or row.get("ts") or ""), row["order_ref"]))
    return fills, excluded


def trade_performance(orders, positions, *, evidence_by_id=None, round_trip_cost_bps=DEFAULT_ROUND_TRIP_COST_BPS):
    evidence_by_id = evidence_by_id or {}
    fills, excluded = canonical_fills(orders)
    active, episodes, missing_buys, links, residuals = {}, [], [], [], []
    ledger_sum = 0.0
    ledger_by_owner, missing_ledger_values = defaultdict(float), []
    ledger_counts = defaultdict(lambda: {"recorded":0,"missing":0})
    for fill in fills:
        owner, code, side = strategy_owner(fill), str(fill["code"]), str(fill["action"]).upper()
        key = (owner, code)
        qty, price = fill["filled_qty"], fill["fill_price"]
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
                    "strategy_owner": owner, "code": code, "opened_at": fill.get("filled_at") or fill.get("ts"),
                    "qty": 0.0, "cost_basis": 0.0, "buy_capital": 0.0, "realized_gross": 0.0,
                    "actual_realized_cost": 0.0, "costs_complete": True, "remaining_actual_buy_cost": 0.0,
                    "buy_costs_complete": True, "types": {}, "order_refs": [], "reconciled": True}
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
            bucket["buy_capital"] += qty * price
            if fill.get("entry_evidence_id") and fill["entry_evidence_id"] not in bucket["entry_evidence_ids"]:
                bucket["entry_evidence_ids"].append(fill["entry_evidence_id"])
            episode["qty"] += qty
            episode["cost_basis"] += qty * price
            episode["buy_capital"] += qty * price
            episode["remaining_actual_buy_cost"] += cost or 0.0
            episode["buy_costs_complete"] = episode["buy_costs_complete"] and cost is not None
        elif episode is None or episode["qty"] <= 0:
            missing_buys.append({"order_ref": fill["order_ref"], "code": code, "strategy_owner": owner,
                "qty": qty, "ledger_realized_pnl": number(fill.get("realized_pnl")), "reason": "buy_history_missing"})
            continue
        else:
            held = episode["qty"]
            matched = min(float(qty), held)
            average = episode["cost_basis"] / held
            gross = matched * (price - average)
            buy_cost = episode["remaining_actual_buy_cost"] * matched / held
            cost_known = cost is not None and episode["buy_costs_complete"]
            allocated_cost = buy_cost + (cost or 0) * matched / qty
            for bucket in episode["types"].values():
                weight = bucket["qty"] / held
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
                "calculated_realized_gross": round(gross, 6),
                "ledger_realized_pnl": number(fill.get("realized_pnl")),
                "difference": round(gross - float(fill["realized_pnl"]), 6) if number(fill.get("realized_pnl")) is not None else None,
                "reason": "unresolved_ledger_cost_or_history_difference"})
            if episode["qty"] < 1e-8:
                episode["qty"] = 0
                episode["closed_at"] = fill.get("filled_at") or fill.get("ts")
                active.pop(key)
        episode["order_refs"].append(fill["order_ref"])
        links.append({"episode_id": episode["episode_id"], "order_ref": fill["order_ref"],
            "entry_evidence_id": fill.get("entry_evidence_id"), "intent_id": intent_key(fill) or None,
            "episode_entry_evidence_ids": sorted({value for bucket in episode["types"].values()
                                                  for value in bucket["entry_evidence_ids"]}),
            "action": side, "actual_cumulative_filled_qty": qty, "actual_fill_price": price})
    holding_map = {(strategy_owner(row), str(row.get("code"))): row for row in positions}
    grouped = {}
    for episode in episodes:
        held, cost_basis = episode["qty"], episode["cost_basis"]
        holding = holding_map.get((episode["strategy_owner"], episode["code"]))
        mark = positive((holding or {}).get("current_price"))
        if held > 0 and (holding is None or not math.isclose(number(holding.get("qty")) or 0, held, abs_tol=1e-8)):
            episode["reconciled"] = False
        episode["closed"] = held == 0
        episode["unrealized_gross"] = (held * mark - cost_basis) if held > 0 and mark is not None and episode["reconciled"] else (0.0 if held == 0 else None)
        episode["total_gross"] = (episode["realized_gross"] + episode["unrealized_gross"]) if episode["unrealized_gross"] is not None else None
        episode["mixed_type_allocation_estimate"] = len(episode["types"]) > 1
        episode["actual_realized_net"] = episode["realized_gross"] - episode["actual_realized_cost"] if episode["costs_complete"] else None
        for type_key, bucket in episode["types"].items():
            group_key = (episode["strategy_owner"], *type_key)
            group = grouped.setdefault(group_key, {"strategy_owner": episode["strategy_owner"],
                "entry_type": bucket["entry_type"], "policy_version": bucket["policy_version"],
                "provenance": bucket["provenance"], "episode_count": 0, "closed_episode_count": 0,
                "open_episode_count": 0, "partial_exit_episode_count": 0, "unreconciled_count": 0,
                "mixed_type_allocation_count": 0, "buy_capital": 0.0, "realized_gross": 0.0,
                "unrealized_gross_known": 0.0, "unrealized_missing_count": 0,
                "estimated_cost": 0.0, "actual_realized_cost": 0.0, "costs_complete": True,
                "closed_gross_results": []})
            group["episode_count"] += 1
            group["closed_episode_count" if episode["closed"] else "open_episode_count"] += 1
            group["partial_exit_episode_count"] += int(not episode["closed"] and bucket["matched_cost_basis"] > 0)
            group["unreconciled_count"] += int(not episode["reconciled"])
            group["mixed_type_allocation_count"] += int(episode["mixed_type_allocation_estimate"])
            group["buy_capital"] += bucket["buy_capital"]
            group["realized_gross"] += bucket["realized_gross"]
            unrl = episode["unrealized_gross"]
            if unrl is None and bucket["qty"] > 0:
                group["unrealized_missing_count"] += 1
            elif held > 0:
                group["unrealized_gross_known"] += unrl * bucket["qty"] / held
            remaining_basis = cost_basis * bucket["qty"] / held if held else 0.0
            group["estimated_cost"] += (bucket["matched_cost_basis"] + remaining_basis) * round_trip_cost_bps / 10000
            group["actual_realized_cost"] += bucket["actual_realized_cost"]
            group["costs_complete"] = group["costs_complete"] and bucket["costs_complete"]
            if episode["closed"] and episode["reconciled"] and bucket["entry_type"] != "unknown" and episode["strategy_owner"] != "unknown_owner":
                group["closed_gross_results"].append(bucket["realized_gross"])
        episode["types"] = list(episode["types"].values())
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
        rows.append(group)
    calculated = sum(row["realized_gross"] for row in episodes)
    owner_calculated = defaultdict(float)
    for episode in episodes:
        owner_calculated[episode["strategy_owner"]] += episode["realized_gross"]
    return {"schema": "EntryPerformanceV1", "sample_unit": "holding episode; flat then reentry starts a new episode",
        "cost_assumption": {"round_trip_bps": round_trip_cost_bps, "source": "execution_cost_learning.DEFAULT_ROUND_TRIP_COST_BPS",
                            "basis": "matched average-cost capital plus remaining capital; open positions include estimated future exit",
                            "actual_costs_never_imputed_as_zero": True},
        "fill_count": len(fills), "excluded_fill_rows": excluded, "groups": rows, "episodes": episodes,
        "fill_links": links, "missing_buy_sells": missing_buys,
        "reconciliation": {"calculated_realized_gross": calculated, "ledger_realized_pnl": ledger_sum,
            "residual": calculated - ledger_sum, "per_sell": residuals,
            "ledger_value_missing_order_refs": missing_ledger_values,
            "per_strategy": [{"strategy_owner": owner, "calculated_realized_gross": owner_calculated[owner],
                "ledger_realized_pnl": ledger_by_owner[owner] if ledger_counts[owner]["recorded"] else None,
                "ledger_field_coverage": ledger_counts[owner],
                "residual": owner_calculated[owner] - ledger_by_owner[owner] if ledger_counts[owner]["recorded"] else None}
                for owner in sorted(set(owner_calculated) | set(ledger_by_owner))],
            "comparison_basis": "recorded realized_pnl fields only; absent fields are missing, never confirmed zero",
            "status": "matched" if abs(calculated-ledger_sum) < 0.01 and not missing_buys and not excluded and not missing_ledger_values else "unresolved"},
        "capital_share_denominator": total_buy_capital,
        "period": {"first_fill": (fills[0].get("filled_at") or fills[0].get("ts")) if fills else None,
                   "last_fill": (fills[-1].get("filled_at") or fills[-1].get("ts")) if fills else None},
        "limitations": ["cumulative order snapshots cannot recover unavailable intraday partial-fill timing",
                       "mixed types use remaining-quantity proportional allocation, not causal attribution",
                       "unknown historical facts are not reconstructed from current candidates",
                       "gross win rate/PF only for reconciled closed episodes with known type; no annualized/account return"]}


def candidate_outcome(snapshot, horizon, frame, *, as_of, benchmark=None):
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


def update_entry_outcomes(*, project_root=".", as_of: str, orders=None, positions=None, store=None):
    import pandas as pd
    root = Path(project_root)
    store = store or EntryEvidenceStore(evidence_path(root))
    # The existing close owner also retains all sealed chart decision signals,
    # including those never reaching the four-minute entry window.
    from domains.recommendation.chart_live_strategy import STRATEGY_ID, watch_candidates
    from domains.execution.entry_evidence import record_candidates
    try:
        signals = json.loads((root / "cache/strategy-inputs" / STRATEGY_ID / "signals.json").read_text(encoding="utf-8"))
        if signals.get("authority") == "decision_only" and signals.get("orders_authorized") is False:
            candidates = watch_candidates(signals)
            from domains.longterm.entry_risk_policy import ADJUSTED_DAILY_BASIS, session_date
            source = session_date(signals.get("as_of"))
            # Capture a verified price basis for today's first observation only.
            # Older immutable samples are never repaired with today's state.
            if source == session_date(as_of):
                for candidate in candidates:
                    code = str(candidate.get("code") or "")
                    if len(code) != 6 or not code.isdigit():
                        continue
                    try:
                        frame = pd.read_pickle(root / "cache/daily" / f"{code}.pkl")
                        attrs = frame.attrs
                        matches = frame[frame["date"].map(session_date) == source]
                        if (attrs.get("price_basis") == ADJUSTED_DAILY_BASIS
                                and session_date(attrs.get("basis_verified_from")) <= source
                                and session_date(attrs.get("basis_verified_through")) >= source
                                and len(matches) == 1):
                            close = number(matches.iloc[0]["close"])
                            if close is not None and close > 0:
                                candidate.update(price_basis=ADJUSTED_DAILY_BASIS, source_close=close)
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
    outcomes, frames = [], {}
    for sample in samples.values():
        code = sample["code"]
        if code not in frames:
            try:
                frames[code] = pd.read_pickle(root / "cache" / "daily" / f"{code}.pkl")
            except (OSError, ValueError, EOFError, TypeError):
                frames[code] = None
        horizons = (1, 5, 10, 21, 63, 126) if sample["strategy_owner"] == "longterm" else (1, 5, 10)
        for horizon in horizons:
            outcome = candidate_outcome(sample, horizon, frames[code], as_of=as_of)
            store.event(sample, "candidate_outcome", outcome)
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
                store.event(evidence, "actual_fill_holding_link", link)
    report.update(as_of=as_of, candidate_sample_count=len(samples), candidate_outcomes=outcomes,
                  candidate_groups=candidate_groups(list(samples.values()), outcomes),
                  candidate_sample_unit="first immutable observation per owner, symbol, source session and signal",
                  candidate_limitations=["overlapping horizons and repeat symbols are dependent samples",
                                         "elapsed weeks alone do not establish statistical sufficiency"])
    store.event({"candidate_id": "research_report"}, "performance_report", report)
    return report
