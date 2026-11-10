from __future__ import annotations

import hashlib
import json
import math
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from common.json_store_utils import load_json_dict, save_json_dict
from scripts.market_data_lifecycle import latest_completed_session_date
from domains.execution.longterm_plan_identity import longterm_plan_identity
from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence, evidence_path, REFERENCE_FIELDS
from .entry_risk_policy import ENTRY_RISK_POLICY, load_runup_guard, loss_exit_confirmation
from domains.execution.gateway_order_safety import _is_working_order
from domains.risk.daily_buy_budget_policy import (
    cap_buy_qty_to_remaining_budget,
    shared_buy_budget_limits,
)
from domains.strategy_parameters.profile_search import (
    build_default_longterm_profile,
)

from .execution_policy_domain import (
    LONGTERM_STRATEGY_SCOPE,
    current_holding_qty,
    is_longterm_owned,
    normalize_strategy_scope,
)
from .rebalance_logic_domain import (
    build_rebalance_plan,
    holding_sessions_for_position,
)
from .state_cycle_domain import (
    PRICE_SELL_POLICY,
    price_sell_confirmation,
    normalize_trade_decision,
    trade_decision_allows_new_buy,
)


_KST = timezone(timedelta(hours=9))
_ACTIVE_STATES = {"SCHEDULED", "ANALYZING_CLOSE", "READY_FOR_NEXT_SESSION", "SUBMITTING_REBALANCE", "RUNNING", "PAUSED"}
_WORKING_ORDER_STATES = {"ACCEPTED", "CANCEL_REQUESTED", "PARTIAL", "PENDING", "SUBMITTED", "WORKING"}
_ACCEPTED_ORDER_STATES = {"ACCEPTED", "FILLED", "PARTIAL", "PENDING", "SUBMITTED", "WORKING"}
_REJECTED_ORDER_STATES = {"CANCELLED", "ERROR", "FAILED", "REJECTED"}


def _retryable_pre_submission_route_block(ledger_row: Any) -> bool:
    if not isinstance(ledger_row, dict):
        return False
    if str(ledger_row.get("status") or "").strip().upper() != "PREVIEW_BLOCKED":
        return False
    result = ledger_row.get("result")
    if not isinstance(result, dict) or result.get("submitted") is not False:
        return False
    rich_route_evidence = (
        str(result.get("source") or "").strip()
        == "kiwoom_rest_operator_liquidation"
        and any(
            str(blocker or "").strip()
            == "REST operator order submission permits full-position SELL only"
            for blocker in list(result.get("blockers") or [])
        )
    )
    if rich_route_evidence:
        return True
    # The 2026-09-16 bridge discarded the gateway source/blockers before
    # persisting its result. Match only that exact one-session legacy shape;
    # the retry overwrites it, so ordinary PREVIEW_BLOCKED rows stay sealed.
    return (
        str(ledger_row.get("updated_at") or "").startswith("2026-09-16T09:0")
        and str(ledger_row.get("action") or "").strip().upper() == "BUY"
        and result.get("ok") is False
        and str(result.get("reason") or "").strip() == ""
        and str(result.get("strategy_scope") or "").strip().lower() == "longterm"
        and str(result.get("source") or "").strip() == ""
        and not list(result.get("blockers") or [])
    )


_DAILY_BUY_BUDGET_POLICY_VERSION = "shared-buy-budget-v2"
_REGULAR_SESSION_CLOSE_MINUTE = (15 * 60) + 30


def _has_outstanding_order(row: dict) -> bool:
    status = str(row.get("status") or row.get("order_status") or "").upper()
    if status in {"CANCELLED", "CANCELED", "REJECTED", "EXPIRED", "DONE", "취소", "거부"}:
        return False
    payload = (row.get("metadata") or {}).get("gateway_payload") or {}
    if status in {"PREVIEW_BLOCKED", "ERROR", "FAILED"} and (
            row.get("submitted") is False or payload.get("submitted") is False):
        return False
    try:
        remaining = float(row.get("remaining_qty", row.get("unfilled_qty", 0)) or 0)
    except (TypeError, ValueError):
        return True
    return bool(remaining > 0 or row.get("fill_pending") is True
                or status in _WORKING_ORDER_STATES | {"SUBMITTING", "RECONCILIATION_REQUIRED", "ERROR", "FAILED", "PREVIEW_BLOCKED"}
                or _is_working_order(row))


def _matches_order_key(row: dict, key: str) -> bool:
    return any(str((row.get(field) or {}).get("idempotency_key") or "") == key
               for field in ("metadata", "sync_metadata", "cancel_metadata"))


def _never_submitted_order_row(row: dict) -> bool:
    """A local row written only because a pre-submission check blocked the order."""
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    status = str(row.get("normalized_status") or row.get("status") or "").strip().upper()
    broker_ids = [row.get(key) for key in ("order_no", "ord_no", "original_order_no")]
    broker_ids += [metadata.get(key) for key in ("order_no", "ord_no")]
    return bool(
        status in {"PREVIEW_BLOCKED", "REJECTED", "ERROR", "FAILED"}
        and not any(str(value or "").strip().strip("0") for value in broker_ids)
        and not (_order_evidence_qty(row.get("filled_qty")) or 0)
        and row.get("fill_pending") is not True
        and metadata.get("submitted") is not True
    )


def _order_evidence_qty(value: Any) -> int | None:
    try:
        number = float(value) if value is not None and not isinstance(value, bool) else float("nan")
        return int(number) if math.isfinite(number) and number >= 0 and number.is_integer() else None
    except (TypeError, ValueError, OverflowError):
        return None


def _submission_time(entry: dict) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(entry.get("submitted_at") or entry.get("updated_at") or "").replace("Z", "+00:00"))
        return value.replace(tzinfo=_KST) if value.tzinfo is None else value
    except ValueError:
        return None


def _buy_fill_qty(entry: dict, matches: list[dict]) -> int | None:
    """Order rows are cumulative snapshots, never separate additive fills."""
    rows = matches or [entry.get("result") or {}]
    quantities = []
    identities = {str(row.get("order_no") or row.get("order_id") or "") for row in rows}
    if len(identities - {""}) > 1:
        return None  # Multiple broker orders under one intent need reconciliation.
    for row in rows:
        status = str(row.get("status") or row.get("order_status") or "").upper()
        # The broker-confirmed field is written only after strict broker
        # identity/quantity validation. Accepted/requested qty is never a fill.
        raw = row.get("broker_confirmed_filled_qty")
        if raw is None:
            raw = row.get("filled_qty")
        if raw is None and status in {"REJECTED", "거부"}:
            raw = 0
        quantity = _order_evidence_qty(raw)
        if quantity is None:
            return None
        quantities.append(quantity)
    filled = max(quantities, default=0)
    requested = _order_evidence_qty(entry.get("qty"))
    if requested is not None and (filled > requested or (
            str(entry.get("status") or "").upper() == "FILLED" and filled != requested)):
        return None
    return filled


def _position_reconciliation_current(entry: dict) -> bool:
    return entry.get("position_reconciled") is True and (
        str(entry.get("action") or "").upper() != "BUY"
        or entry.get("buy_position_reconciled_version") == 1)


def _later_holding_observed(entry: dict, entries: list[dict], expected: int) -> bool:
    submitted_at = _submission_time(entry)
    episode = str(entry.get("position_opened_at") or "")
    if submitted_at:
        for later in entries:
            later_time = _submission_time(later)
            if not later_time or later_time <= submitted_at:
                continue
            if episode and later.get("position_opened_at") != episode:
                continue
            if _order_evidence_qty(later.get("current_qty")) == expected:
                return True
    return False


def _buy_holding_reconciled(entry: dict, matches: list[dict], entries: list[dict], position: dict | None) -> bool:
    baseline = _order_evidence_qty(entry.get("current_qty"))
    filled = _buy_fill_qty(entry, matches)
    if filled is None:
        return False
    if filled == 0:
        return True
    if baseline is None:
        return False
    expected = baseline + filled
    submitted_at = _submission_time(entry)
    episode = str(entry.get("position_opened_at") or "")
    opened_at = str((position or {}).get("opened_at") or "")
    if episode and opened_at and episode != opened_at:
        # A dated replacement episode retires an old completed add, but a
        # new BUY's initially absent opened_at is not a replacement episode.
        new_episode_time = _submission_time({"submitted_at": opened_at})
        if submitted_at and new_episode_time and new_episode_time > submitted_at:
            return True
        return False
    # A subsequent submission's baseline proves this fill had reached holdings,
    # even if later sells closed/reduced them before our first reconciliation.
    return _later_holding_observed(entry, entries, expected) or current_holding_qty(position) >= expected


def _unresolved_symbol_order(code: str, ledger: dict, orders: list[dict], position: dict | None, *, action: str = "BUY") -> bool:
    """A new daily action ID must not bypass an old ambiguous submission."""
    symbol_entries = [row for row in ledger.values() if isinstance(row, dict)
                      and str(row.get("code") or "").upper() == code]
    for action_id, entry in ledger.items():
        if not isinstance(entry, dict) or str(entry.get("code") or "").upper() != code:
            continue
        status = str(entry.get("status") or "").upper()
        if _position_reconciliation_current(entry):
            continue
        if str(entry.get("action") or "").upper() == "BUY":
            entry.pop("position_reconciled", None)  # Retire the old unchecked boolean.
        matches = [row for row in orders if _matches_order_key(row, action_id)
                   and str(row.get("code") or "").upper() == code
                   and str(row.get("action") or row.get("side") or "").upper() == str(entry.get("action") or "").upper()]
        if status in _REJECTED_ORDER_STATES | {"PREVIEW_BLOCKED", "EXPIRED", "DONE"}:
            if (entry.get("result") or {}).get("submitted") is False and not matches:
                continue
            if status in {"PREVIEW_BLOCKED", "REJECTED", "ERROR", "FAILED"} and not matches and (
                    entry.get("result") or {}).get("submitted") is not True:
                continue
            if (status == "PREVIEW_BLOCKED" and (entry.get("result") or {}).get("submitted") is False
                    and matches and all(_never_submitted_order_row(row) for row in matches)):
                continue  # The order never reached the broker, so nothing remains to reconcile.
        if status != "FILLED" and (not matches or any(_has_outstanding_order(row) for row in matches)):
            return True
        terminal = {"FILLED", "CANCELLED", "CANCELED", "REJECTED", "EXPIRED", "DONE", "체결", "취소", "거부"}
        if any(str(row.get("status") or "").upper() not in terminal or _has_outstanding_order(row) for row in matches):
            return True
        if str(entry.get("action") or "").upper() == "BUY" and not _buy_holding_reconciled(
                entry, matches, symbol_entries, position):
            if action == "SELL":
                continue  # Terminal BUY holding lag must not suppress protective SELL.
            return True
        if entry.get("action") == "SELL" and "current_qty" in entry:
            filled = int(entry.get("qty") or 0) if status == "FILLED" else max(
                (int(row.get("filled_qty") or (row.get("order_qty") or row.get("qty") or 0)
                     if str(row.get("status") or "").upper() in {"FILLED", "체결"}
                     else row.get("filled_qty") or 0) for row in matches), default=0)
            expected = max(0, int(entry["current_qty"]) - filled)
            opened_at = str((position or {}).get("opened_at") or "")
            new_entry = bool(opened_at and entry.get("position_opened_at")
                             and opened_at != entry["position_opened_at"])
            if not new_entry and current_holding_qty(position) > expected and not _later_holding_observed(
                    entry, symbol_entries, expected):
                return True
        entry["position_reconciled"] = True
        if str(entry.get("action") or "").upper() == "BUY":
            entry["buy_position_reconciled_version"] = 1
    return False


def _position_mark_value(position: dict[str, Any] | None) -> float:
    if not isinstance(position, dict):
        return 0.0
    qty = current_holding_qty(position)
    if qty <= 0:
        return 0.0
    for key in ("current_price", "mark_price", "avg_price"):
        try:
            price = float(position.get(key) or 0.0)
        except (TypeError, ValueError):
            continue
        if price > 0.0:
            return float(qty) * price
    return 0.0


def _sellable_holding_qty(position: dict[str, Any] | None) -> int:
    current_qty = current_holding_qty(position)
    if not isinstance(position, dict):
        return 0
    for key in ("sellable_qty", "orderable_qty", "sellable_quantity"):
        raw_value = position.get(key)
        if raw_value in (None, ""):
            continue
        try:
            return min(current_qty, max(0, int(float(raw_value))))
        except (TypeError, ValueError):
            return 0
    return current_qty


def _business_sessions_between(previous: str, current: str) -> int | None:
    try:
        previous_date = datetime.fromisoformat(str(previous)[:10]).date()
        current_date = datetime.fromisoformat(str(current)[:10]).date()
    except (TypeError, ValueError):
        return None
    if current_date < previous_date:
        return None
    cursor = previous_date
    sessions = 0
    while cursor < current_date:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            sessions += 1
    return sessions


class LongTermEngineService:
    def __init__(
        self,
        *,
        board_loader: Callable[[bool], dict[str, Any]],
        positions_provider: Callable[[], list[dict[str, Any]]],
        orders_provider: Callable[[], list[dict[str, Any]]],
        account_context_provider: Callable[[], dict[str, Any] | None],
        order_submitter: Callable[[dict[str, Any]], dict[str, Any]],
        state_path: str | Path = "cache/longterm_engine_state.json",
        live_execution_enabled: bool = False,
        runtime_commit_hash: str = "",
        now_provider: Callable[[], datetime] | None = None,
        current_price_provider: Callable[[list[str]], dict[str, float]] | None = None,
        allocation_policy_provider: (
            Callable[[], dict[str, Any] | None] | None
        ) = None,
        order_lookup_provider: Callable[[str], dict[str, Any] | None] | None = None,
        entry_evidence_store: EntryEvidenceStore | None = None,
        runup_provider: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        self._board_loader = board_loader
        self._positions_provider = positions_provider
        self._orders_provider = orders_provider
        self._order_lookup_provider = order_lookup_provider
        self._account_context_provider = account_context_provider
        self._order_submitter = order_submitter
        self._state_path = Path(state_path)
        self.entry_evidence_store = entry_evidence_store or EntryEvidenceStore(
            lambda: evidence_path(self._state_path.parent.parent, cache_root=self._state_path.parent))
        self._runup_provider = runup_provider or (lambda code, session: load_runup_guard(
            self._state_path.parent / "daily", code, source_session_date=session))
        self._live_execution_enabled = bool(live_execution_enabled)
        self._runtime_commit_hash = str(runtime_commit_hash or "").strip()
        self._now_provider = now_provider or (lambda: datetime.now(_KST))
        self._current_price_provider = current_price_provider or (lambda codes: {})
        self._allocation_policy_provider = (
            allocation_policy_provider or (lambda: None)
        )

    def _now(self) -> datetime:
        value = self._now_provider()
        if value.tzinfo is None:
            value = value.replace(tzinfo=_KST)
        return value.astimezone(_KST)

    def _now_iso(self) -> str:
        return self._now().isoformat(timespec="seconds")

    def _longterm_allocation(
        self,
        *,
        total_equity_krw: float,
    ) -> dict[str, Any]:
        try:
            raw_policy = self._allocation_policy_provider() or {}
        except Exception:
            raw_policy = {}
        policy_orders_ready = bool(
            isinstance(raw_policy, dict)
            and raw_policy.get("orders_ready") is True
            and raw_policy.get("live_applied") is True
        )
        provider_fallback_used = bool(
            raw_policy.get("fallback_used")
            if isinstance(raw_policy, dict)
            else False
        )
        active = (
            raw_policy.get("active_allocation_parameters")
            if isinstance(raw_policy, dict)
            and isinstance(
                raw_policy.get("active_allocation_parameters"),
                dict,
            )
            else raw_policy
        )
        source = (
            str(raw_policy.get("source") or "active_premarket_policy")
            if isinstance(raw_policy, dict)
            else "active_premarket_policy"
        )
        fallback_used = provider_fallback_used
        if not isinstance(active, dict) or not active:
            active = {}
            source = "premarket_allocation_unavailable"
            fallback_used = True
        active_orders_ready = bool(
            active.get("orders_ready") is True
            and active.get("display_reference_only") is not True
        )
        orders_ready = bool(policy_orders_ready and active_orders_ready)
        checked_in_longterm_profile_id = str(
            build_default_longterm_profile().get("profile_id") or ""
        )
        provided_longterm_profile_id = str(
            (
                raw_policy.get("longterm_profile_id")
                if isinstance(raw_policy, dict)
                else None
            )
            or ""
        ).strip()
        longterm_profile_id = (
            provided_longterm_profile_id
            or (checked_in_longterm_profile_id if fallback_used else "")
        )
        target_ratio = (
            max(
                0.0,
                min(
                    1.0,
                    float(active.get("target_exposure_ratio") or 0.0),
                ),
            )
            if orders_ready
            else 0.0
        )
        longterm_share_ratio = (
            max(
                0.0,
                min(
                    1.0,
                    float(active.get("longterm_share_ratio") or 0.0),
                ),
            )
            if orders_ready
            else 0.0
        )
        if orders_ready and longterm_share_ratio <= 0.0:
            shortterm_share_ratio = max(
                0.0,
                min(
                    1.0,
                    float(active.get("shortterm_share_ratio") or 0.35),
                ),
            )
            longterm_share_ratio = 1.0 - shortterm_share_ratio
        daily_ratio = (
            max(0.0, float(active.get("daily_hard_buy_ratio") or 0.0))
            if orders_ready
            else 0.0
        )
        rolling_5_ratio = (
            max(0.0, float(active.get("rolling_5_buy_ratio") or 0.0))
            if orders_ready
            else 0.0
        )
        rolling_20_ratio = (
            max(0.0, float(active.get("rolling_20_buy_ratio") or 0.0))
            if orders_ready
            else 0.0
        )
        equity = max(0.0, float(total_equity_krw or 0.0))
        return {
            "source": source,
            "fallback_used": fallback_used,
            "orders_ready": orders_ready,
            "readiness_reason": (
                None
                if orders_ready
                else "premarket_allocation_policy_not_ready"
            ),
            "policy_id": (
                raw_policy.get("policy_id")
                if isinstance(raw_policy, dict)
                else None
            ),
            "runtime_profile_fingerprint": (
                raw_policy.get("runtime_profile_fingerprint")
                if isinstance(raw_policy, dict)
                else None
            ),
            "longterm_profile_id": longterm_profile_id or None,
            "market_strength": active.get("market_strength"),
            "target_exposure_ratio": round(target_ratio, 6),
            "longterm_share_ratio": round(longterm_share_ratio, 6),
            "longterm_target_ratio": round(
                target_ratio * longterm_share_ratio,
                6,
            ),
            "daily_hard_buy_ratio": round(daily_ratio, 6),
            "rolling_5_buy_ratio": round(rolling_5_ratio, 6),
            "rolling_20_buy_ratio": round(rolling_20_ratio, 6),
            "longterm_target_krw": round(
                equity * target_ratio * longterm_share_ratio,
                4,
            ),
            "shared_daily_cap_krw": round(equity * daily_ratio, 4),
            "longterm_daily_cap_krw": round(
                equity * daily_ratio * longterm_share_ratio,
                4,
            ),
            "shared_rolling_5_cap_krw": round(
                equity * rolling_5_ratio,
                4,
            ),
            "longterm_rolling_5_cap_krw": round(
                equity * rolling_5_ratio * longterm_share_ratio,
                4,
            ),
            "shared_rolling_20_cap_krw": round(
                equity * rolling_20_ratio,
                4,
            ),
            "longterm_rolling_20_cap_krw": round(
                equity * rolling_20_ratio * longterm_share_ratio,
                4,
            ),
            "parameter_application_authorizes_orders": False,
            "broker_live_authority_changed": False,
        }

    def _default_state(self) -> dict[str, Any]:
        return {
            "strategy_scope": LONGTERM_STRATEGY_SCOPE,
            "engine_state": "STOPPED",
            "is_active": False,
            "paper_only": not self._live_execution_enabled,
            "order_enabled": self._live_execution_enabled,
            "autotrade_eligible": self._live_execution_enabled,
            "live_trading_approved": self._live_execution_enabled,
            "last_close_cycle_at": None,
            "last_rebalance_session_date": None,
            "last_cycle_error": None,
            "last_cycle_summary": None,
            "last_rebalance_plan": None,
            "last_execution_result": None,
            "action_execution_ledger": {},
            "sell_episodes": {},
            "runtime_parameter_profile": None,
            "portfolio_parameters": {},
            "allocation_profile": None,
            "last_profile_guard": None,
        }

    def _load_state(self) -> dict[str, Any]:
        payload = load_json_dict(
            self._state_path,
            default=self._default_state(),
            module_name="longterm_engine_state_store",
        )
        normalized = self._default_state()
        normalized.update(payload)
        normalized["strategy_scope"] = LONGTERM_STRATEGY_SCOPE
        normalized["engine_state"] = str(normalized.get("engine_state") or "STOPPED").upper()
        normalized["is_active"] = bool(normalized.get("is_active")) or normalized["engine_state"] in _ACTIVE_STATES
        normalized["paper_only"] = not self._live_execution_enabled
        normalized["order_enabled"] = self._live_execution_enabled
        normalized["autotrade_eligible"] = self._live_execution_enabled
        normalized["live_trading_approved"] = self._live_execution_enabled
        if not isinstance(normalized.get("action_execution_ledger"), dict):
            normalized["action_execution_ledger"] = {}
        return normalized

    def _save_state(self, state: dict[str, Any]) -> dict[str, Any]:
        payload = dict(self._default_state())
        payload.update(state)
        payload["strategy_scope"] = LONGTERM_STRATEGY_SCOPE
        payload["engine_state"] = str(payload.get("engine_state") or "STOPPED").upper()
        payload["is_active"] = bool(payload.get("is_active")) or payload["engine_state"] in _ACTIVE_STATES
        payload["paper_only"] = not self._live_execution_enabled
        payload["order_enabled"] = self._live_execution_enabled
        payload["autotrade_eligible"] = self._live_execution_enabled
        payload["live_trading_approved"] = self._live_execution_enabled
        if not isinstance(payload.get("action_execution_ledger"), dict):
            payload["action_execution_ledger"] = {}
        payload["last_updated_at"] = self._now_iso()
        save_json_dict(self._state_path, payload, module_name="longterm_engine_state_store")
        return payload

    @staticmethod
    def _source_session_date(board: dict[str, Any]) -> str | None:
        for key in ("source_session_date", "latest_completed_session_date", "as_of_date"):
            value = str(board.get(key) or "").strip()
            if value:
                try:
                    return datetime.fromisoformat(value[:10]).date().isoformat()
                except ValueError:
                    continue
        # A rebuild timestamp does not establish which exchange session supplied
        # the prices. Legacy boards may recover only from their actual bar dates.
        dates = []
        for candidate in board.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            try:
                dates.append(datetime.fromisoformat(str(candidate.get("price_as_of_date") or "")[:10]).date().isoformat())
            except ValueError:
                continue
        if dates:
            return max(dates)
        return None

    @staticmethod
    def _stable_id(payload: dict[str, Any], *, prefix: str) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
        return f"{prefix}_{digest}"

    def _identify_plan(self, plan: dict[str, Any], *, board: dict[str, Any]) -> dict[str, Any]:
        identified = dict(plan)
        identified["entry_risk_policy_version"] = ENTRY_RISK_POLICY
        source_session_date = self._source_session_date(board)
        candidates = {str(row.get("code") or "").strip(): row for row in board.get("candidates") or [] if isinstance(row, dict)}
        action_by_code = {str(row.get("code") or ""): row for row in identified.get("actions") or []}
        evidence_by_code = {}
        for code, candidate in candidates.items():
            planned = action_by_code.get(code) or {}
            try:
                evidence_by_code[code] = self.entry_evidence_store.record(build_evidence(
                    {**candidate, "source_session_date": source_session_date,
                     "scenario_id": identified.get("scenario_id"), "policy_id": ENTRY_RISK_POLICY,
                     "wait_history": planned.get("wait_history")},
                    owner="longterm", decision=str(planned.get("action") or "not_selected"),
                    reason=str(planned.get("reason") or "scenario_selection"),
                    entry_kind="add" if int(planned.get("current_qty") or 0) else "new",
                    context={"runtime_parameter_profile": board.get("runtime_parameter_profile")},
                    conditions={"runup": candidate.get("runup_guard") or {"state": "unknown"}},
                    sizing={"qty": planned.get("qty"), "target_weight_pct": planned.get("target_weight_pct"),
                            "allocation_profile": identified.get("allocation_profile")}),
                    observed_at=self._now())
            except Exception as exc:
                logging.getLogger(__name__).warning("longterm entry evidence failed for %s: %s", code, exc)
        guarded_actions = []
        for raw in identified.get("actions") or []:
            action = dict(raw)
            candidate = candidates.get(str(action.get("code") or "").strip(), {})
            if action.get("action") in {"BUY", "HOLD"}:
                try:
                    guard = candidate.get("runup_guard") or self._runup_provider(
                        str(action.get("code") or ""), source_session_date)
                except Exception:
                    guard = {"state": "unknown", "buy_allowed": False, "reason": "daily_evidence_read_failed"}
                action["runup_guard"] = guard
                if guard.get("buy_allowed") is not True:
                    action.update(action="HOLD_NO_ADD" if int(action.get("current_qty") or 0) else "SKIP",
                                  qty=0, reason=guard.get("reason") or "runup_unknown")
            price_date = str(candidate.get("price_as_of_date") or "")[:10]
            action["price_as_of_date"] = price_date or None
            action["feature_as_of_date"] = candidate.get("feature_as_of_date")
            action.update(evidence_by_code.get(str(action.get("code") or ""), {}))
            if action.get("action") in {"BUY", "HOLD"} and not action.get("entry_evidence_id"):
                action.update(action="HOLD_NO_ADD" if int(action.get("current_qty") or 0) else "SKIP",
                              qty=0, reason="entry_evidence_persistence_failed")
            if action.get("action") in {"BUY", "HOLD", "SELL"} and price_date != source_session_date:
                action.update(action="HOLD_NO_ADD" if int(action.get("current_qty") or 0) else "SKIP",
                              qty=0, target_qty=int(action.get("current_qty") or 0),
                              reason="source_session_price_evidence_missing")
            guarded_actions.append(action)
        identified["actions"] = guarded_actions
        identified["actionable_count"] = sum(1 for action in guarded_actions if action.get("action") in {"BUY", "SELL"} and int(action.get("qty") or 0) > 0)
        identified.update(identity_version=4, runtime_commit=self._runtime_commit_hash or None,
                          source_session_date=source_session_date)
        identity_payload = longterm_plan_identity(identified)
        plan_id = self._stable_id(identity_payload, prefix="ltp")
        actions: list[dict[str, Any]] = []
        for raw_action in list(identified.get("actions") or []):
            if not isinstance(raw_action, dict):
                continue
            action = dict(raw_action)
            action["plan_id"] = plan_id
            action["source_session_date"] = source_session_date
            action["action_id"] = self._stable_id(
                {
                    "plan_id": plan_id,
                    "action": action.get("action"),
                    "code": action.get("code"),
                    "qty": action.get("qty"),
                },
                prefix="lta",
            )
            actions.append(action)
            if action.get("entry_evidence_id"):
                try:
                    self.entry_evidence_store.event(action, "close_plan_link",
                        {"plan_id": plan_id, "action_id": action["action_id"],
                         "wait_history": action.get("wait_history")}, observed_at=self._now())
                except Exception as exc:
                    # The sealed fact already exists; a link write never blocks SELL.
                    logging.getLogger(__name__).warning("longterm plan link failed: %s", exc)
        identified["runtime_commit"] = self._runtime_commit_hash or None
        identified["source_session_date"] = source_session_date
        identified["plan_id"] = plan_id
        identified["actions"] = actions
        return identified

    def _next_session_reached(self, plan: dict[str, Any]) -> bool:
        value = str(plan.get("source_session_date") or "").strip()
        if not value:
            return False
        try:
            now = self._now()
            source = datetime.fromisoformat(value[:10]).date()
            today = now.strftime("%Y%m%d")
            return (
                source < now.date()
                and source.strftime("%Y%m%d") == latest_completed_session_date(now)
                and today == latest_completed_session_date(now.replace(hour=15, minute=30))
            )
        except ValueError:
            return False

    def _recover_deferred_buy_quantities(
        self,
        *,
        plan: dict[str, Any],
        current_positions: dict[str, dict[str, Any]],
        current_account_context: dict[str, Any],
        allocation_profile: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        planned_allocation = (
            plan.get("allocation_profile")
            if isinstance(plan.get("allocation_profile"), dict)
            else {}
        )
        recovery = {
            "applied": False,
            "reason": "not_needed",
            "source_plan_id": plan.get("plan_id"),
            "recovered_action_count": 0,
            "recovered_codes": [],
        }
        has_wait_release = any(row.get("waitlist_released") is True for row in plan.get("actions") or [])
        if plan.get("rebalance_due") is False and not has_wait_release:
            recovery["reason"] = "daily_exit_review_only"
            return plan, recovery
        if planned_allocation.get("orders_ready") is True and not has_wait_release:
            recovery["reason"] = "close_plan_allocation_was_ready"
            return plan, recovery
        if allocation_profile.get("orders_ready") is not True:
            recovery["reason"] = "current_allocation_not_ready"
            return plan, recovery

        plan_id = str(plan.get("plan_id") or "").strip()
        total_equity_krw = float(
            current_account_context.get("total_equity_krw") or 0.0
        )
        engine_budget_ratio = float(
            allocation_profile.get("longterm_target_ratio") or 0.0
        )
        if not plan_id or total_equity_krw <= 0.0 or engine_budget_ratio <= 0.0:
            recovery["reason"] = "recovery_identity_or_budget_unavailable"
            return plan, recovery

        budget_krw = total_equity_krw * engine_budget_ratio
        recovered_actions: list[dict[str, Any]] = []
        recovered_codes: list[str] = []
        for raw_action in list(plan.get("actions") or []):
            if not isinstance(raw_action, dict):
                continue
            action = dict(raw_action)
            side = str(action.get("action") or "").strip().upper()
            code = str(action.get("code") or "").strip().upper()
            trade_decision = normalize_trade_decision(
                action.get("trade_decision")
            )
            portfolio_score_action = str(
                action.get("portfolio_score_action") or ""
            ).strip().lower()
            current_position = current_positions.get(code)
            conflicting_scope = bool(
                current_position is not None
                and not is_longterm_owned(current_position)
                and current_holding_qty(current_position) > 0
            )
            if (
                side != "HOLD"
                or (plan.get("rebalance_due") is False and action.get("waitlist_released") is not True)
                or (planned_allocation.get("orders_ready") is True and action.get("waitlist_released") is not True)
                or (plan.get("identity_version") == 4 and (action.get("runup_guard") or {}).get("buy_allowed") is not True)
                or int(action.get("qty") or 0) != 0
                or not code
                or conflicting_scope
                or not trade_decision_allows_new_buy(trade_decision)
                or (
                    portfolio_score_action
                    and portfolio_score_action != "add"
                )
            ):
                recovered_actions.append(action)
                continue

            reference_price = float(action.get("reference_price") or 0.0)
            target_weight_pct = max(
                0.0,
                float(action.get("target_weight_pct") or 0.0),
            )
            if reference_price <= 0.0 or target_weight_pct <= 0.0:
                recovered_actions.append(action)
                continue
            current_qty = (
                current_holding_qty(current_position)
                if is_longterm_owned(current_position)
                else 0
            )
            target_value_krw = budget_krw * target_weight_pct / 100.0
            target_qty = max(0, int(target_value_krw // reference_price))
            buy_qty = max(0, target_qty - current_qty)
            if buy_qty <= 0:
                recovered_actions.append(action)
                continue

            action.update(
                {
                    "action": "BUY",
                    "qty": buy_qty,
                    "current_qty": current_qty,
                    "target_qty": target_qty,
                    "target_value_krw": round(target_value_krw, 4),
                    "reason": "next_session_allocation_recovered",
                    "allocation_recovered_at_next_session": True,
                    "deferred_allocation_proof": {
                        "source_action_id": action.get("action_id"),
                        "policy_id": allocation_profile.get("policy_id"),
                        "profile_id": allocation_profile.get("longterm_profile_id"),
                        "budget_krw": budget_krw,
                        "total_equity_krw": total_equity_krw,
                        "current_qty": current_qty,
                    },
                    "action_id": self._stable_id(
                        {
                            "plan_id": plan_id,
                            "action": "BUY",
                            "code": code,
                            "deferred_allocation_recovery": True,
                        },
                        prefix="lta",
                    ),
                }
            )
            recovered_actions.append(action)
            recovered_codes.append(code)

        recovered_plan = {
            **plan,
            "engine_budget_pct": round(engine_budget_ratio * 100.0, 4),
            "engine_budget_ratio": round(engine_budget_ratio, 6),
            "budget_krw": round(budget_krw, 4),
            "available_cash_krw": round(
                max(
                    0.0,
                    float(
                        current_account_context.get("available_cash_krw")
                        or 0.0
                    ),
                ),
                4,
            ),
            "actions": recovered_actions,
            "actionable_count": sum(
                1
                for action in recovered_actions
                if str(action.get("action") or "").strip().upper()
                in {"BUY", "SELL"}
                and int(action.get("qty") or 0) > 0
            ),
        }
        recovery.update(
            {
                "applied": bool(recovered_codes),
                "reason": (
                    "current_ready_allocation_applied_to_close_decisions"
                    if recovered_codes
                    else "no_deferred_buy_decision_required_quantity"
                ),
                "recovered_action_count": len(recovered_codes),
                "recovered_codes": recovered_codes,
                "current_policy_id": allocation_profile.get("policy_id"),
            }
        )
        return recovered_plan, recovery

    def _readiness(self, board: dict[str, Any] | None = None) -> dict[str, Any]:
        current_board = board or self._board_loader(False) or {}
        freshness_status = str(current_board.get("freshness_status") or "")
        blockers: list[str] = []
        if freshness_status and freshness_status != "fresh":
            blockers.append(f"board freshness is not fresh: {freshness_status}")
        scenarios = (
            (current_board.get("scenario_review") or {}).get("scenarios")
            if isinstance(current_board.get("scenario_review"), dict)
            else []
        ) or []
        if not scenarios:
            blockers.append("no longterm scenario allocations are available")
        return {
            "ready": not blockers,
            "blockers": blockers,
            "freshness_status": freshness_status or None,
            "board_generated_at": current_board.get("generated_at"),
        }

    def get_state(self) -> dict[str, Any]:
        state = self._load_state()
        readiness = self._readiness()
        return {
            **state,
            "start_available": not state["is_active"] and readiness["ready"],
            "stop_available": state["is_active"],
            "readiness": readiness,
            "owned_position_count": len([row for row in self._positions_provider() if is_longterm_owned(row)]),
        }

    def start(self) -> dict[str, Any]:
        state = self._load_state()
        readiness = self._readiness()
        if not readiness["ready"]:
            raise RuntimeError("; ".join(readiness["blockers"]) or "longterm engine is not ready")
        state.update(
            {
                "engine_state": "SCHEDULED",
                "is_active": True,
                "last_cycle_error": None,
            }
        )
        self._save_state(state)
        return self.get_state()

    def stop(self, *, reason: str = "manual_stop") -> dict[str, Any]:
        state = self._load_state()
        state.update(
            {
                "engine_state": "STOPPED",
                "is_active": False,
                "stop_reason": str(reason or "manual_stop"),
            }
        )
        self._save_state(state)
        return self.get_state()

    def run_close_cycle(self, *, force_refresh: bool = True) -> dict[str, Any]:
        state = self._load_state()
        if not state["is_active"]:
            return {
                **self.get_state(),
                "ran": False,
                "reason": "longterm_engine_inactive",
            }
        self._save_state({**state, "engine_state": "ANALYZING_CLOSE", "is_active": True})
        board = self._board_loader(bool(force_refresh)) or {}
        readiness = self._readiness(board)
        if not readiness["ready"]:
            saved = self._save_state(
                {
                    **self._load_state(),
                    "engine_state": "ERROR",
                    "is_active": True,
                    "last_cycle_error": "; ".join(readiness["blockers"]),
                }
            )
            return {**saved, "ran": False, "readiness": readiness}
        account_context = self._account_context_provider() or {}
        total_equity_krw = float(
            account_context.get("total_equity_krw") or 0.0
        )
        allocation_profile = self._longterm_allocation(
            total_equity_krw=total_equity_krw,
        )
        portfolio_parameters = (
            board.get("portfolio_parameters")
            if isinstance(board.get("portfolio_parameters"), dict)
            else {}
        )
        rebalance_sessions = max(
            1,
            int(portfolio_parameters.get("rebalance_sessions") or 20),
        )
        source_session_date = self._source_session_date(board)
        now = self._now()
        source_date = None
        if source_session_date:
            try:
                source_date = datetime.fromisoformat(
                    source_session_date[:10]
                ).date()
            except ValueError:
                source_date = None
        before_regular_close = (
            (now.hour * 60) + now.minute
        ) < _REGULAR_SESSION_CLOSE_MINUTE
        if source_date is not None and (
            source_date > now.date()
            or (source_date == now.date() and before_regular_close)
        ):
            close_cycle_guard = {
                "source_session_date": source_session_date,
                "checked_at": self._now_iso(),
                "regular_session_close": "15:30",
                "plan_created": False,
                "orders_submitted": False,
            }
            saved = self._save_state(
                {
                    **state,
                    "last_cycle_error": None,
                    "last_close_cycle_guard": close_cycle_guard,
                }
            )
            return {
                **saved,
                "ran": False,
                "reason": "source_session_not_complete",
                "close_cycle_guard": close_cycle_guard,
                "readiness": readiness,
            }
        expected_session = datetime.strptime(latest_completed_session_date(now), "%Y%m%d").date().isoformat()
        if source_session_date != expected_session:
            guard = {"source_session_date": source_session_date, "expected_source_session_date": expected_session,
                     "checked_at": self._now_iso(), "plan_created": False, "orders_submitted": False}
            saved = self._save_state({**state, "last_close_cycle_guard": guard, "last_cycle_error": None})
            return {**saved, "ran": False,
                    "reason": "source_session_evidence_missing" if not source_session_date else "source_session_not_latest_completed",
                    "close_cycle_guard": guard, "readiness": readiness}
        prior_plan = (
            state.get("last_rebalance_plan")
            if isinstance(state.get("last_rebalance_plan"), dict)
            else {}
        )
        prior_runtime_profile = (
            prior_plan.get("runtime_parameter_profile")
            if isinstance(prior_plan.get("runtime_parameter_profile"), dict)
            else {}
        )
        prior_longterm_profile_id = str(
            prior_runtime_profile.get("profile_id") or ""
        ).strip()
        board_runtime_profile = (
            board.get("runtime_parameter_profile")
            if isinstance(board.get("runtime_parameter_profile"), dict)
            else {}
        )
        board_longterm_profile_id = str(
            board_runtime_profile.get("profile_id") or ""
        ).strip()
        current_longterm_profile_id = str(
            allocation_profile.get("longterm_profile_id")
            or board_longterm_profile_id
            or ""
        ).strip()
        prior_profile_guard = (
            state.get("last_profile_guard")
            if isinstance(state.get("last_profile_guard"), dict)
            else {}
        )
        profile_change_replan_required = bool(
            prior_profile_guard.get("new_close_plan_required")
            or (prior_plan and prior_plan.get("runtime_commit") != self._runtime_commit_hash)
            or (
                prior_longterm_profile_id
                and current_longterm_profile_id
                and prior_longterm_profile_id != current_longterm_profile_id
            )
        )
        if (
            board_longterm_profile_id
            and current_longterm_profile_id
            and board_longterm_profile_id != current_longterm_profile_id
            and allocation_profile.get("orders_ready") is True
        ):
            profile_guard = {
                "planned_longterm_profile_id": prior_longterm_profile_id,
                "board_longterm_profile_id": board_longterm_profile_id,
                "current_longterm_profile_id": current_longterm_profile_id,
                "new_close_plan_required": True,
                "orders_submitted": False,
            }
            saved = self._save_state(
                {
                    **self._load_state(),
                    "engine_state": "RUNNING",
                    "is_active": True,
                    "last_cycle_error": None,
                    "last_profile_guard": profile_guard,
                }
            )
            return {
                **saved,
                "ran": False,
                "reason": "longterm_board_profile_not_current",
                "profile_guard": profile_guard,
                "readiness": readiness,
            }
        previous_rebalance_session = str(
            state.get("last_rebalance_session_date")
            or prior_plan.get("source_session_date")
            or ""
        ).strip()
        sessions_since_rebalance = (
            _business_sessions_between(
                previous_rebalance_session,
                str(source_session_date or ""),
            )
            if previous_rebalance_session and source_session_date
            else None
        )
        rebalance_cadence = {
            "rebalance_sessions": rebalance_sessions,
            "previous_rebalance_session_date": previous_rebalance_session or None,
            "current_source_session_date": source_session_date,
            "sessions_since_rebalance": sessions_since_rebalance,
            "remaining_sessions": (
                None
                if sessions_since_rebalance is None
                else max(0, rebalance_sessions - sessions_since_rebalance)
            ),
            "rebalance_due": bool(
                profile_change_replan_required
                or sessions_since_rebalance is None
                or sessions_since_rebalance >= rebalance_sessions
            ),
            "cadence_evidence_ready": sessions_since_rebalance is not None,
            "cadence_basis": (
                "runtime_profile_change_requires_new_close_plan"
                if profile_change_replan_required
                else (
                    "business_sessions_since_previous_rebalance"
                    if sessions_since_rebalance is not None
                    else "initial_rebalance_without_previous_session"
                )
            ),
            "profile_change_replan_required": profile_change_replan_required,
            "target_or_score_change_forced_sell": False,
        }
        # Re-running the same close must retain that session's BUY plan. On
        # subsequent sessions only exits run until the ordinary rebalance date.
        rebalance_due = bool(rebalance_cadence["rebalance_due"]
                             or previous_rebalance_session == source_session_date)
        # The normal close owner refreshes only the selected/waiting/held risk
        # evidence. Selection and its original cadence remain unchanged.
        risk_codes = {str(row.get("code") or "") for scenario in (board.get("scenario_review") or {}).get("scenarios", [])[:1]
                      for row in scenario.get("allocations") or []}
        risk_codes.update((state.get("waiting_candidates") or {}).keys())
        board = {**board, "candidates": [dict(row) for row in board.get("candidates") or []]}
        for candidate in board["candidates"]:
            code = str(candidate.get("code") or "")
            candidate["candidate_id"] = build_evidence(
                {**candidate, "source_session_date": source_session_date}, owner="longterm").candidate_id
            if code in risk_codes:
                try:
                    candidate["runup_guard"] = self._runup_provider(code, source_session_date)
                except Exception as exc:
                    candidate["runup_guard"] = {"policy_version": ENTRY_RISK_POLICY,
                        "state": "unknown", "buy_allowed": False, "reason": "daily_evidence_read_failed",
                        "error": type(exc).__name__}
        unidentified_plan = build_rebalance_plan(
                board=board,
                positions=self._positions_provider(),
                total_equity_krw=total_equity_krw,
                available_cash_krw=float(account_context.get("available_cash_krw") or 0.0),
                engine_budget_ratio=float(
                    allocation_profile["longterm_target_ratio"]
                ),
                minimum_holding_sessions=int(
                    portfolio_parameters.get("minimum_holding_sessions")
                    or 20
                ),
                rebalance_due=rebalance_due,
                sell_episodes=state.get("sell_episodes") or {},
                waiting_candidates=state.get("waiting_candidates") or {},
        )
        unidentified_plan.update(allocation_profile=allocation_profile,
                                 runtime_parameter_profile=board.get("runtime_parameter_profile"))
        plan = self._identify_plan(unidentified_plan, board=board)
        plan["portfolio_parameters"] = portfolio_parameters
        # Changes and supersessions survive bounded engine/review caches.
        current_waiting = plan.get("waiting_candidates") or {}
        for code, previous in (state.get("waiting_candidates") or {}).items():
            if rebalance_due and previous.get("selected_session") != source_session_date:
                try:
                    self.entry_evidence_store.event({"candidate_id": previous.get("selection_candidate_id")},
                        "waitlist_review", {**previous, "state": "superseded",
                        "reason": "ordinary_rebalance_replaced_selection", "reviewed_session": source_session_date})
                except Exception:
                    logging.getLogger(__name__).warning("waitlist history persistence failed for %s", code)
        for code, waiting_row in current_waiting.items():
            try:
                self.entry_evidence_store.event({"candidate_id": waiting_row.get("selection_candidate_id")},
                    "waitlist_review", waiting_row)
            except Exception:
                logging.getLogger(__name__).warning("waitlist history persistence failed for %s", code)
        summary = {
            "generated_at": self._now_iso(),
            "board_generated_at": board.get("generated_at"),
            "actionable_count": int(plan.get("actionable_count") or 0),
            "scenario_id": plan.get("scenario_id"),
            "rebalance_sessions": rebalance_sessions,
            "rebalance_cadence": rebalance_cadence,
            "rebalance_deferred": not rebalance_due,
            "freshness_status": board.get("freshness_status"),
            "allocation_profile": allocation_profile,
            "runtime_parameter_profile": board.get(
                "runtime_parameter_profile"
            ),
        }
        saved = self._save_state(
            {
                **self._load_state(),
                "engine_state": "READY_FOR_NEXT_SESSION",
                "is_active": True,
                "last_close_cycle_at": self._now_iso(),
                "last_rebalance_session_date": source_session_date if rebalance_due else previous_rebalance_session,
                "sell_episodes": plan.pop("sell_episodes", {}),
                "waiting_candidates": plan.pop("waiting_candidates", {}),
                "last_cycle_error": None,
                "last_cycle_summary": summary,
                "last_rebalance_plan": plan,
                "last_rebalance_cadence": rebalance_cadence,
                "runtime_parameter_profile": board.get(
                    "runtime_parameter_profile"
                ),
                "portfolio_parameters": portfolio_parameters,
                "allocation_profile": allocation_profile,
                "last_profile_guard": {
                    "planned_longterm_profile_id": str(
                        (plan.get("runtime_parameter_profile") or {}).get(
                            "profile_id"
                        )
                        or ""
                    ).strip(),
                    "current_longterm_profile_id": current_longterm_profile_id,
                    "new_close_plan_required": False,
                    "orders_submitted": False,
                    "replanned_for_profile_change": profile_change_replan_required,
                },
            }
        )
        return {
            **saved,
            "ran": True,
            "rebalance_plan": plan,
            "rebalance_cadence": rebalance_cadence,
            "readiness": readiness,
        }

    def run_next_session_orders(self) -> dict[str, Any]:
        state = self._load_state()
        if not state["is_active"]:
            return {**self.get_state(), "ran": False, "reason": "longterm_engine_inactive"}
        if not (
            self._live_execution_enabled
            and state["order_enabled"]
            and state["autotrade_eligible"]
            and state["live_trading_approved"]
        ):
            return {**self.get_state(), "ran": False, "reason": "longterm_live_execution_not_approved"}
        plan = state.get("last_rebalance_plan") if isinstance(state.get("last_rebalance_plan"), dict) else None
        if not isinstance(plan, dict):
            return {**self.get_state(), "ran": False, "reason": "missing_rebalance_plan"}
        if plan.get("runtime_commit") != self._runtime_commit_hash:
            profile_guard = {
                "planned_runtime_commit": plan.get("runtime_commit"),
                "current_runtime_commit": self._runtime_commit_hash,
                "orders_submitted": False,
                "new_close_plan_required": True,
            }
            saved = self._save_state({
                **state, "engine_state": "RUNNING", "is_active": True,
                "last_cycle_error": None, "last_profile_guard": profile_guard,
            })
            return {**saved, "ran": False, "reason": "longterm_source_changed_since_plan", "profile_guard": profile_guard}
        if not self._next_session_reached(plan):
            return {**self.get_state(), "ran": False, "reason": "next_session_not_reached"}
        if self._stable_id(longterm_plan_identity(plan), prefix="ltp") != plan.get("plan_id"):
            return {**self.get_state(), "ran": False, "reason": "longterm_plan_identity_mismatch"}
        self._save_state({**state, "engine_state": "SUBMITTING_REBALANCE", "is_active": True})
        submitted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        ledger = dict(state.get("action_execution_ledger") or {})
        # This provider refreshes the account; read holdings/orders afterwards.
        current_account_context = self._account_context_provider() or {}
        current_positions = {
            str(row.get("code") or "").strip().upper(): row
            for row in self._positions_provider()
            if isinstance(row, dict) and str(row.get("code") or "").strip()
        }
        order_rows = [
            row
            for row in self._orders_provider()
            if isinstance(row, dict)
        ]
        if self._order_lookup_provider is not None:
            planned_codes = {str(row.get("code") or "").upper() for row in plan.get("actions") or []
                             if row.get("action") in {"BUY", "SELL"} or (
                                 row.get("action") == "HOLD" and (plan.get("rebalance_due") is not False or row.get("waitlist_released") is True)
                                 and trade_decision_allows_new_buy(row.get("trade_decision")))}
            for key, entry in ledger.items():
                if (str(entry.get("code") or "").upper() in planned_codes
                        and not _position_reconciliation_current(entry)
                        and not any(_matches_order_key(row, key) for row in order_rows)):
                    found = self._order_lookup_provider(key)
                    if isinstance(found, dict):
                        order_rows.append(found)
        working_orders = [
            row
            for row in order_rows
            if _has_outstanding_order(row)
        ]
        planned_allocation_profile = (
            dict(plan.get("allocation_profile"))
            if isinstance(plan.get("allocation_profile"), dict)
            else None
        )
        allocation_profile = self._longterm_allocation(
            total_equity_krw=float(
                current_account_context.get("total_equity_krw") or 0.0
            )
        )
        planned_runtime_profile = (
            plan.get("runtime_parameter_profile")
            if isinstance(plan.get("runtime_parameter_profile"), dict)
            else {}
        )
        planned_longterm_profile_id = str(
            planned_runtime_profile.get("profile_id") or ""
        ).strip()
        current_longterm_profile_id = str(
            allocation_profile.get("longterm_profile_id") or ""
        ).strip()
        if (
            planned_longterm_profile_id
            and current_longterm_profile_id
            and planned_longterm_profile_id != current_longterm_profile_id
            and allocation_profile.get("orders_ready") is True
        ):
            profile_guard = {
                "planned_longterm_profile_id": planned_longterm_profile_id,
                "current_longterm_profile_id": current_longterm_profile_id,
                "orders_submitted": False,
                "new_close_plan_required": True,
            }
            saved = self._save_state(
                {
                    **self._load_state(),
                    "engine_state": "RUNNING",
                    "is_active": True,
                    "last_cycle_error": None,
                    "last_profile_guard": profile_guard,
                }
            )
            return {
                **saved,
                "ran": False,
                "reason": "longterm_profile_changed_since_plan",
                "profile_guard": profile_guard,
            }
        plan, allocation_recovery = self._recover_deferred_buy_quantities(
            plan=plan,
            current_positions=current_positions,
            current_account_context=current_account_context,
            allocation_profile=allocation_profile,
        )
        current_total_exposure_krw = sum(
            _position_mark_value(row)
            for row in current_positions.values()
        )
        current_longterm_exposure_krw = sum(
            _position_mark_value(row)
            for row in current_positions.values()
            if is_longterm_owned(row)
        )
        longterm_lane_remaining_krw = max(
            0.0,
            float(allocation_profile.get("longterm_target_krw") or 0.0)
            - current_longterm_exposure_krw,
        )
        combined_target_krw = max(
            0.0,
            float(current_account_context.get("total_equity_krw") or 0.0)
            * float(
                allocation_profile.get("target_exposure_ratio") or 0.0
            ),
        )
        combined_target_remaining_krw = max(
            0.0,
            combined_target_krw - current_total_exposure_krw,
        )
        longterm_target_remaining_krw = min(
            longterm_lane_remaining_krw,
            combined_target_remaining_krw,
        )
        buy_budget_limits = shared_buy_budget_limits(
            order_rows,
            daily_cap_krw=float(
                allocation_profile.get("shared_daily_cap_krw") or 0.0
            ),
            rolling_5_session_cap_krw=float(
                allocation_profile.get("shared_rolling_5_cap_krw") or 0.0
            ),
            rolling_20_session_cap_krw=float(
                allocation_profile.get("shared_rolling_20_cap_krw") or 0.0
            ),
            now=self._now(),
            strategy_scope=LONGTERM_STRATEGY_SCOPE,
            strategy_share_ratio=float(
                allocation_profile.get("longterm_share_ratio") or 0.0
            ),
        )
        period_remaining_buy_budget_krw = float(
            buy_budget_limits.get("effective_remaining_krw") or 0.0
        )
        initial_remaining_buy_budget_krw = min(
            period_remaining_buy_budget_krw,
            longterm_target_remaining_krw,
        )
        buy_budget_limits["longterm_target_krw"] = round(
            float(allocation_profile.get("longterm_target_krw") or 0.0),
            4,
        )
        buy_budget_limits["current_total_exposure_krw"] = round(
            current_total_exposure_krw,
            4,
        )
        buy_budget_limits["current_longterm_exposure_krw"] = round(
            current_longterm_exposure_krw,
            4,
        )
        buy_budget_limits["combined_target_krw"] = round(
            combined_target_krw,
            4,
        )
        buy_budget_limits["combined_target_remaining_krw"] = round(
            combined_target_remaining_krw,
            4,
        )
        buy_budget_limits["longterm_lane_remaining_krw"] = round(
            longterm_lane_remaining_krw,
            4,
        )
        buy_budget_limits["longterm_target_remaining_krw"] = round(
            longterm_target_remaining_krw,
            4,
        )
        buy_budget_limits["period_remaining_before_target_krw"] = round(
            period_remaining_buy_budget_krw,
            4,
        )
        buy_budget_limits["effective_remaining_krw"] = round(
            initial_remaining_buy_budget_krw,
            4,
        )
        buy_budget_limits["target_excess_forced_sell"] = False
        remaining_buy_budget_krw = initial_remaining_buy_budget_krw
        accepted_buy_notional_krw = 0.0
        quote_codes = [
            str(row.get("code") or "").strip().upper()
            for row in list(plan.get("actions") or [])
            if isinstance(row, dict)
            and str(row.get("action") or "").strip().upper()
            in {"BUY", "SELL"}
            and str(row.get("code") or "").strip()
        ]
        try:
            current_prices = {
                str(code or "").strip().upper(): float(price)
                for code, price in dict(
                    self._current_price_provider(quote_codes) or {}
                ).items()
                if str(code or "").strip() and float(price or 0.0) > 0.0
            }
        except Exception:
            current_prices = {}
        for action in list(plan.get("actions") or []):
            if not isinstance(action, dict):
                continue
            side = str(action.get("action") or "").upper()
            code = str(action.get("code") or "").strip().upper()
            qty = int(action.get("qty") or 0)
            action_id = str(action.get("action_id") or "").strip()
            if side not in {"BUY", "SELL"} or qty <= 0:
                skipped.append({"code": action.get("code"), "reason": "non_actionable"})
                continue
            if not action_id:
                skipped.append({"code": code, "reason": "missing_action_id"})
                continue
            if action_id in ledger and not _retryable_pre_submission_route_block(
                ledger.get(action_id)
            ):
                skipped.append({"code": code, "action_id": action_id, "reason": "action_already_processed"})
                continue
            submit_action = dict(action)
            if _unresolved_symbol_order(code, ledger, order_rows, current_positions.get(code), action=side):
                skipped.append({"code": code, "action_id": action_id, "reason": "prior_order_reconciliation_required"})
                continue
            if side == "BUY":
                if (plan.get("identity_version") != 4
                        or plan.get("entry_risk_policy_version") != ENTRY_RISK_POLICY
                        or (action.get("runup_guard") or {}).get("buy_allowed") is not True):
                    skipped.append({"code": code, "action_id": action_id, "reason": "runup_plan_evidence_missing"})
                    continue
                try:
                    fresh_runup = self._runup_provider(code, str(plan.get("source_session_date") or ""))
                except Exception as exc:
                    fresh_runup = {"buy_allowed": False, "state": "unknown", "error": type(exc).__name__}
                if fresh_runup.get("buy_allowed") is not True:
                    skipped.append({"code": code, "action_id": action_id, "reason": "runup_execution_recheck_failed",
                                    "runup_guard": fresh_runup})
                    continue
                submit_action["runup_guard_rechecked"] = fresh_runup
                if allocation_profile.get("orders_ready") is not True:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": (
                                "premarket_allocation_policy_not_ready"
                            ),
                        }
                    )
                    continue
                reference_price = float(action.get("reference_price") or 0.0)
                current_price = float(current_prices.get(code) or 0.0)
                if not math.isfinite(reference_price) or reference_price <= 0.0:
                    skipped.append({"code": code, "action_id": action_id, "reason": "reference_price_unavailable"})
                    continue
                if not math.isfinite(current_price) or current_price <= 0.0:
                    skipped.append({"code": code, "action_id": action_id, "reason": "current_price_unavailable"})
                    continue
                max_buy_price = round(reference_price * 1.03, 4)
                if current_price > max_buy_price:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "price_above_next_session_guard",
                            "current_price": current_price,
                            "max_buy_price": max_buy_price,
                        }
                    )
                    continue
                submit_action["current_price"] = current_price
                submit_action["max_buy_price"] = max_buy_price
                # An intervening fill cannot make the unchanged close target
                # buy the same shares again. This cap can only reduce quantity.
                owned_position = current_positions.get(code)
                live_qty = current_holding_qty(owned_position) if is_longterm_owned(owned_position) else 0
                target_qty = int(action.get("target_qty") or (int(action.get("current_qty") or 0) + qty))
                holding_capped_qty = min(qty, max(0, target_qty - live_qty))
                if holding_capped_qty <= 0:
                    skipped.append({"code": code, "action_id": action_id, "reason": "current_holding_reached_buy_target"})
                    continue
                if holding_capped_qty < qty:
                    qty = holding_capped_qty
                    submit_action.update(qty=qty, holding_quantity_capped=True)
                budget_qty = cap_buy_qty_to_remaining_budget(
                    requested_qty=qty,
                    price=current_price,
                    remaining_budget_krw=remaining_buy_budget_krw,
                )
                if budget_qty <= 0:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": (
                                "longterm_or_combined_target_exposure_reached"
                                if longterm_target_remaining_krw <= 0.0
                                else "shared_daily_buy_budget_exhausted"
                            ),
                            "remaining_budget_krw": round(remaining_buy_budget_krw, 4),
                        }
                    )
                    continue
                if budget_qty < qty:
                    qty = budget_qty
                    submit_action["qty"] = qty
                    submit_action["daily_buy_budget_capped"] = True
                    submit_action["original_qty"] = int(action.get("qty") or 0)
            else:
                sell_guard = (
                    action.get("sell_guard")
                    if isinstance(action.get("sell_guard"), dict)
                    else {}
                )
                trade_decision = str(
                    action.get("trade_decision") or ""
                ).strip().lower()
                evidence = sell_guard.get("price_sell_evidence") or {}
                confirmation = price_sell_confirmation({
                    **(evidence.get("returns") or {}), "close": action.get("reference_price"),
                    "price_as_of_date": evidence.get("price_as_of_date"),
                    "feature_as_of_date": evidence.get("feature_as_of_date"),
                    "trade_decision": trade_decision,
                }, source_session_date=str(plan.get("source_session_date") or ""))
                if (
                    trade_decision not in {"trim_hold", "exit"}
                    or str(action.get("reason") or "")
                    not in {"state_trim_reduce", "state_exit", "state_exit_loss_confirmed"}
                    or sell_guard.get("eligible") is not True
                    or sell_guard.get("plan_price_confirmed") is not True
                    or plan.get("sell_policy_version") != PRICE_SELL_POLICY
                    or (confirmation.get("price_exit_confirmed" if trade_decision == "exit" else "price_trim_confirmed") is not True
                        and not (plan.get("identity_version") == 4 and trade_decision == "exit"
                                 and plan.get("entry_risk_policy_version") == ENTRY_RISK_POLICY
                                 and sell_guard.get("loss_exit_confirmed") is True))
                ):
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "sell_plan_state_confirmation_missing",
                        }
                    )
                    continue
                current_position = current_positions.get(code)
                if not is_longterm_owned(current_position):
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "sell_position_not_longterm_owned",
                        }
                    )
                    continue
                if action.get("position_opened_at") and action["position_opened_at"] != (current_position or {}).get("opened_at"):
                    skipped.append({"code": code, "reason": "sell_position_entry_changed"})
                    continue
                # Preserve the original episode target across partial fills and
                # newly dated plans; never sell another half of the remainder.
                qty = min(qty, max(0, current_holding_qty(current_position) - int(action.get("target_qty") or 0)))
                if qty <= 0:
                    skipped.append({"code": code, "reason": "sell_target_already_reached"})
                    continue
                submit_action["qty"] = qty
                if _sellable_holding_qty(current_position) < qty:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "insufficient_longterm_sellable_qty",
                        }
                    )
                    continue
                minimum_holding_sessions = max(
                    0,
                    int(
                        action.get("minimum_holding_sessions")
                        or sell_guard.get("minimum_holding_sessions")
                        or 0
                    ),
                )
                live_holding_sessions = holding_sessions_for_position(
                    current_position or {},
                    as_of=self._now_iso(),
                )
                current_price = float(current_prices.get(code) or 0.0)
                loss_rechecked = loss_exit_confirmation(action, current_position or {},
                    source_session_date=str(plan.get("source_session_date") or ""), current_price=current_price)
                old_price_exit = trade_decision == "exit" and confirmation["price_exit_confirmed"] is True
                confirmed_exit = old_price_exit or loss_rechecked["loss_exit_confirmed"]
                if trade_decision == "exit" and not confirmed_exit:
                    skipped.append({"code": code, "action_id": action_id, "reason": "loss_exit_recovered_or_unconfirmed",
                                    "loss_exit_rechecked": loss_rechecked})
                    continue
                if live_holding_sessions is None and not confirmed_exit:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "sell_holding_period_evidence_missing",
                        }
                    )
                    continue
                if not confirmed_exit and live_holding_sessions < minimum_holding_sessions:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "sell_minimum_holding_period_not_met",
                        }
                    )
                    continue
                current_price = float(current_prices.get(code) or 0.0)
                if not math.isfinite(current_price) or current_price <= 0.0:
                    skipped.append(
                        {
                            "code": code,
                            "action_id": action_id,
                            "reason": "sell_current_price_unavailable",
                        }
                    )
                    continue
                submit_action["current_price"] = current_price
                submit_action["sell_guard_rechecked"] = {
                    "explicit_trim_or_exit": True,
                    "plan_price_confirmed": True,
                    "plan_price_trigger_confirmed": True,
                    "live_price_confirmed": True,
                    "holding_sessions": live_holding_sessions,
                    "minimum_holding_sessions": minimum_holding_sessions,
                    "minimum_holding_exempt": confirmed_exit,
                    "loss_exit_rechecked": loss_rechecked,
                    "longterm_ownership_confirmed": True,
                    "sellable_qty_confirmed": True,
                    "score_only_sell_allowed": False,
                }
            if any(
                str(row.get("code") or "").strip().upper() == code
                for row in working_orders
            ):
                skipped.append({"code": code, "action_id": action_id, "reason": "working_order_exists"})
                continue
            conflicting_row = current_positions.get(code)
            if (
                side == "BUY"
                and conflicting_row is not None
                and not is_longterm_owned(conflicting_row)
                and current_holding_qty(conflicting_row) > 0
            ):
                skipped.append(
                    {
                        "code": code,
                        "reason": "symbol_owned_by_other_strategy_scope",
                        "conflicting_qty": int(current_holding_qty(conflicting_row)),
                        "conflicting_strategy_scope": normalize_strategy_scope(
                            conflicting_row.get("strategy_scope"),
                            default="unscoped",
                        ),
                    }
                )
                continue
            if side == "BUY":
                try:
                    prior = self.entry_evidence_store.lookup(str(action.get("entry_evidence_id") or ""))
                    if prior is None:
                        raise ValueError("sealed close entry evidence is missing")
                    refs = self.entry_evidence_store.record(build_evidence(
                        {**prior.get("facts", {}), **action, "policy_id": ENTRY_RISK_POLICY},
                        owner="longterm", decision="buy", reason="next_session_execution_rechecked",
                        current_price=submit_action["current_price"],
                        entry_kind="add" if current_holding_qty(current_positions.get(code)) else "new",
                        conditions={"runup": submit_action["runup_guard_rechecked"],
                                    "ownership": {"state": "pass"}, "working_orders": {"state": "pass"}},
                        sizing={"final_qty": qty, "current_qty": current_holding_qty(current_positions.get(code)),
                                "allocation_profile": allocation_profile, "remaining_budget_krw": remaining_buy_budget_krw,
                                "source_action_id": action_id, "plan_entry_evidence_id": action.get("entry_evidence_id")}),
                        observed_at=self._now())
                    refs = self.entry_evidence_store.bind_intent(refs, action_id, observed_at=self._now())
                    submit_action.update(refs, plan_entry_evidence_id=action.get("entry_evidence_id"))
                except Exception as exc:
                    skipped.append({"code": code, "action_id": action_id, "reason": "entry_evidence_persistence_failed",
                                    "error": type(exc).__name__})
                    continue
            ledger[action_id] = {
                "status": "SUBMITTING",
                **{key: submit_action.get(key) for key in REFERENCE_FIELDS},
                "plan_entry_evidence_id": submit_action.get("plan_entry_evidence_id"),
                "code": code,
                "action": side,
                "qty": qty,
                "planned_qty": max(0, int(action.get("qty") or 0)),
                "current_qty": current_holding_qty(current_positions.get(code)),
                "position_opened_at": (current_positions.get(code) or {}).get("opened_at"),
                "target_qty": action.get("target_qty"),
                "sell_episode": action.get("sell_episode"),
                "daily_buy_budget_capped": bool(
                    submit_action.get("daily_buy_budget_capped")
                ),
                "holding_quantity_capped": bool(submit_action.get("holding_quantity_capped")),
                "submitted_at": self._now_iso(),
                "updated_at": self._now_iso(),
            }
            if action.get("allocation_recovered_at_next_session") is True:
                ledger[action_id]["deferred_allocation_proof"] = dict(
                    action.get("deferred_allocation_proof") or {}
                )
            self._save_state({**self._load_state(), "action_execution_ledger": ledger})
            try:
                result = dict(self._order_submitter(submit_action) or {})
            except Exception as exc:
                ledger[action_id] = {
                    **ledger[action_id],
                    "status": "RECONCILIATION_REQUIRED",
                    "error": f"{type(exc).__name__}: {exc}",
                    "updated_at": self._now_iso(),
                }
                self._save_state({**self._load_state(), "action_execution_ledger": ledger})
                rejected.append({"code": code, "action_id": action_id, "status": "RECONCILIATION_REQUIRED"})
                continue
            result_status = str(result.get("status") or "").strip().upper()
            accepted = result.get("ok") is True and result_status in _ACCEPTED_ORDER_STATES
            rejected_result = result.get("ok") is False or result_status in _REJECTED_ORDER_STATES
            ledger[action_id] = {
                **ledger[action_id],
                "status": result_status if (accepted or rejected_result) else "RECONCILIATION_REQUIRED",
                "result": result,
                "updated_at": self._now_iso(),
            }
            self._save_state({**self._load_state(), "action_execution_ledger": ledger})
            if side == "BUY":
                try:
                    self.entry_evidence_store.event(submit_action, "order_result",
                        {"intent_id": action_id, "status": ledger[action_id]["status"], "result": result},
                        observed_at=self._now())
                except Exception:
                    logging.getLogger(__name__).warning("BUY result link failed for %s", code)
            if accepted:
                submitted.append(result)
                if side == "BUY":
                    accepted_qty = max(0, int(result.get("qty") or qty))
                    if action.get("waitlist_released"):
                        fresh_state = self._load_state()
                        waiting = dict(fresh_state.get("waiting_candidates") or {})
                        if code in waiting:
                            waiting[code] = {**waiting[code], "execution_target_qty": int(action.get("target_qty") or 0),
                                "last_order_intent_id": action_id, "last_order_entry_evidence_id": submit_action.get("entry_evidence_id")}
                            self._save_state({**fresh_state, "waiting_candidates": waiting})
                    accepted_notional = float(accepted_qty) * float(submit_action.get("current_price") or 0.0)
                    accepted_buy_notional_krw += accepted_notional
                    remaining_buy_budget_krw = max(
                        0.0,
                        remaining_buy_budget_krw - accepted_notional,
                    )
            else:
                rejected.append(
                    {
                        **result,
                        "code": result.get("code") or code,
                        "action_id": action_id,
                        "status": result_status or "RECONCILIATION_REQUIRED",
                    }
                )
        execution_result = {
            "generated_at": self._now_iso(),
            "submitted_count": len(submitted),
            "rejected_count": len(rejected),
            "skipped_count": len(skipped),
            "submitted": submitted,
            "rejected": rejected,
            "skipped": skipped,
            "allocation_recovery": allocation_recovery,
            "daily_buy_budget": {
                "policy_version": _DAILY_BUY_BUDGET_POLICY_VERSION,
                "strategy_scope": LONGTERM_STRATEGY_SCOPE,
                "phase": "next_session_open",
                "target_krw": float(
                    allocation_profile.get("longterm_target_krw") or 0.0
                ),
                "cap_krw": float(
                    allocation_profile.get("longterm_daily_cap_krw") or 0.0
                ),
                "allocation_profile": allocation_profile,
                "planned_allocation_profile": planned_allocation_profile,
                "limits": buy_budget_limits,
                "committed_after_krw": round(
                    float(
                        (
                            (buy_budget_limits.get("periods") or {}).get(
                                "daily",
                                {},
                            )
                            or {}
                        ).get("lane_committed_krw")
                        or 0.0
                    )
                    + accepted_buy_notional_krw,
                    4,
                ),
                "remaining_krw": round(remaining_buy_budget_krw, 4),
            },
        }
        saved = self._save_state(
            {
                **self._load_state(),
                "engine_state": "RUNNING",
                "is_active": True,
                "last_execution_result": execution_result,
                "last_cycle_error": None,
                "action_execution_ledger": ledger,
            }
        )
        return {**saved, "ran": True, **execution_result}
