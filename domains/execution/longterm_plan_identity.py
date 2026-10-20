from typing import Any, Mapping


def longterm_plan_identity(plan: Mapping[str, Any]) -> dict[str, Any]:
    fields = ["action", "code", "qty", "reference_price", "target_weight_pct"]
    version = plan.get("identity_version")
    if version in {2, 3}:
        fields += ["trade_decision", "portfolio_score_action", "strategy_scope"]
    if version == 3:
        fields += ["current_qty", "target_qty", "price_as_of_date", "reason", "sell_guard", "sell_episode", "position_opened_at"]
    identity = {
        "runtime_commit": plan.get("runtime_commit") or None,
        "source_session_date": plan.get("source_session_date"),
        "scenario_id": plan.get("scenario_id"),
        "actions": [{k: row.get(k) for k in fields} for row in plan.get("actions") or [] if isinstance(row, dict)],
    }
    if version in {2, 3}:
        identity.update(
            identity_version=version,
            close_allocation_ready=(plan.get("allocation_profile") or {}).get("orders_ready"),
            longterm_profile_id=(plan.get("runtime_parameter_profile") or {}).get("profile_id"),
        )
    if version == 3:
        identity.update(sell_policy_version=plan.get("sell_policy_version"), rebalance_due=plan.get("rebalance_due"))
    return identity
