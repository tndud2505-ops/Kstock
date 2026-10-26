"""Strategy ownership and reservations used by the isolated paper coordinator.

The caller owns BEGIN IMMEDIATE on the existing REST journal connection. A
decision worker never opens this database and cannot select an account.
"""
from __future__ import annotations

import math
import hashlib
import json
import re
import sqlite3
from typing import Any, Mapping
from domains.execution.strategy_registry import valid_id, resolve_instance, resolve_instances, BUILTIN_KINDS

LEGACY = "legacy"
CHART = "chart-no-symmetric-v1"
STRATEGIES = frozenset({LEGACY, CHART})
PREFIX = "strategy/"
TERMINAL = frozenset({"FILLED", "CANCELLED", "CANCELED", "EXPIRED", "REJECTED"})


def strategy_from_key(key: str) -> str:
    if not key.startswith(PREFIX):
        return LEGACY
    parts = key.split("/", 2)
    if len(parts) != 3 or not valid_id(parts[1]) or not parts[2]:
        raise ValueError("unknown strategy instance")
    return parts[1]


def number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("boolean is not money")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("invalid account amount")
    return result


def initialize(connection: sqlite3.Connection) -> None:
    connection.execute("""CREATE TABLE IF NOT EXISTS strategy_account (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), account TEXT NOT NULL)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS strategy_symbol_owners (
        code TEXT PRIMARY KEY, owner TEXT NOT NULL)""")
    if "entry_key" not in {row[1] for row in connection.execute("PRAGMA table_info(strategy_symbol_owners)")}:
        connection.execute("ALTER TABLE strategy_symbol_owners ADD COLUMN entry_key TEXT")
    if "kind" not in {row[1] for row in connection.execute("PRAGMA table_info(strategy_symbol_owners)")}:
        connection.execute("ALTER TABLE strategy_symbol_owners ADD COLUMN kind TEXT")
    connection.execute("""CREATE TABLE IF NOT EXISTS strategy_cash_reservations (
        intent_key TEXT PRIMARY KEY, account TEXT NOT NULL, code TEXT NOT NULL,
        owner TEXT NOT NULL, qty INTEGER NOT NULL, price REAL NOT NULL,
        remaining_qty INTEGER NOT NULL, closed INTEGER NOT NULL DEFAULT 0,
        side TEXT NOT NULL CHECK(side IN ('buy', 'sell')),
        baseline_qty INTEGER NOT NULL)""")


def _identity(row: Mapping[str, Any]) -> str:
    identities = {str(source["idempotency_key"]) for source in
                  (row, row.get("metadata") or {}, row.get("sync_metadata") or {})
                  if source.get("idempotency_key")}
    if len(identities) > 1:
        raise ValueError("conflicting canonical order identities")
    return next(iter(identities), "")


def order_owner(row: Mapping[str, Any]) -> str:
    """Read the canonical order key; a display label cannot change ownership."""
    owner = strategy_from_key(_identity(row))
    if row.get("engine_id") and row["engine_id"] != owner:
        raise ValueError("order strategy label conflicts with canonical identity")
    return owner


def order_key(owner: str, action: str, identity: Mapping[str, Any]) -> str:
    if not valid_id(owner) or action not in {"sell", "cancel_buy", "cancel_sell"}:
        raise ValueError("unknown strategy order identity")
    encoded = json.dumps(dict(identity), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return f"strategy/{owner}/{action}-" + hashlib.sha256(encoded.encode()).hexdigest()[:32]


def holding_owners(connection: sqlite3.Connection, *, account: str) -> dict[str, str]:
    """Read durable claims without inferring ownership from recent orders."""
    tables = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
        "('strategy_account', 'strategy_symbol_owners', 'strategy_cash_reservations')"
    )}
    if not tables:
        return {}  # Existing holdings precede the first strategy admission.
    if len(tables) != 3:
        raise ValueError("incomplete strategy ownership ledger")
    bound = connection.execute("SELECT account FROM strategy_account WHERE singleton=1").fetchone()
    owners = dict(connection.execute("SELECT code, owner FROM strategy_symbol_owners"))
    if bound is None:
        if owners or connection.execute("SELECT 1 FROM strategy_cash_reservations LIMIT 1").fetchone():
            raise ValueError("strategy ownership has no account binding")
    elif bound[0] != account:
        raise ValueError("strategy ownership account mismatch")
    if any(not re.fullmatch(r"\d{6}", code) or not valid_id(owner) for code, owner in owners.items()):
        raise ValueError("invalid strategy ownership claim")
    return owners


def validate_owner_kinds(connection: sqlite3.Connection, registry) -> None:
    """A held/reserved owner cannot silently switch its exit behavior on restart."""
    exists = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_symbol_owners'").fetchone()
    if not exists:
        return
    kinds = {item.id: item.kind for item in resolve_instances(registry)} if registry else BUILTIN_KINDS
    has_kind = "kind" in {row[1] for row in connection.execute("PRAGMA table_info(strategy_symbol_owners)")}
    for owner, stored in connection.execute("SELECT owner, " + ("kind" if has_kind else "NULL") + " FROM strategy_symbol_owners"):
        prior = stored or BUILTIN_KINDS.get(owner)
        if prior is None or kinds.get(owner) != prior:
            raise ValueError("held strategy owner missing or family changed; retain its sell monitor")


def holding_entry_keys(connection: sqlite3.Connection, *, account: str) -> dict[str, str]:
    """Current position cycle, retained with ownership until reconciled flat.

    Older claims without a cycle anchor stay unknown; recent same-symbol orders
    cannot establish which round trip the current holding belongs to.
    """
    owners = holding_owners(connection, account=account)
    if not owners or "entry_key" not in {row[1] for row in connection.execute("PRAGMA table_info(strategy_symbol_owners)")}:
        return {}
    result = {}
    for code, key in connection.execute("SELECT code, entry_key FROM strategy_symbol_owners WHERE entry_key IS NOT NULL"):
        row = connection.execute("""SELECT r.account, r.code, r.owner, r.side, r.baseline_qty,
            j.status FROM strategy_cash_reservations r JOIN rest_pilot_order_intents j
            ON j.idempotency_key=r.intent_key WHERE r.intent_key=?""", (key,)).fetchone()
        if (not row or tuple(row[:5]) != (account, code, owners.get(code), "buy", 0)
                or owners.get(code) == LEGACY or strategy_from_key(key) != owners.get(code)):
            raise ValueError("position entry identity conflicts with canonical journal")
        if row[5] not in {"REJECTED", "NOT_SENT"}:
            result[code] = key
    return result


def reconcile(
    connection: sqlite3.Connection, *, account: str,
    holdings: list[dict], orders: list[dict],
) -> dict[str, dict]:
    """Reduce reservations only using exactly bound, broker-synchronized rows.

    Existing holdings are the user's explicitly retained legacy portfolio.
    Claimed chart holdings can never be reassigned to legacy during restart.
    """
    if not re.fullmatch(r"\d{8,12}", account):
        raise ValueError("exact account required")
    connection.execute("INSERT OR IGNORE INTO strategy_account VALUES (1, ?)", (account,))
    if connection.execute("SELECT account FROM strategy_account WHERE singleton=1").fetchone()[0] != account:
        raise ValueError("strategy ledger account mismatch")
    live = {}
    for row in holdings:
        code = str(row.get("code") or "")
        qty = number(row.get("qty", 0))
        if not re.fullmatch(r"\d{6}", code) or not qty.is_integer() or code in live:
            raise ValueError("invalid or duplicate live holding")
        if qty:
            number(row.get("avg_price"))
            live[code] = row
            connection.execute("INSERT OR IGNORE INTO strategy_symbol_owners (code, owner) VALUES (?, ?)", (code, LEGACY))
    by_key = {}
    for row in orders:
        key = _identity(row)
        if key:
            if key in by_key:
                raise ValueError("duplicate canonical order identity")
            by_key[key] = row
    reservations = connection.execute("SELECT * FROM strategy_cash_reservations WHERE closed=0").fetchall()
    for reservation in reservations:
        key = reservation["intent_key"]
        journal = connection.execute("SELECT status, broker_order_no FROM rest_pilot_order_intents WHERE idempotency_key=?", (key,)).fetchone()
        if journal is None:
            raise ValueError("reservation has no canonical journal intent")
        if journal["status"] in {"REJECTED", "NOT_SENT"}:
            connection.execute("UPDATE strategy_cash_reservations SET remaining_qty=0, closed=1 WHERE intent_key=?", (key,))
            continue
        row = by_key.get(key)
        if row is None:
            continue  # interrupted/ambiguous submit remains reserved
        broker_no = str(row.get("order_no") or "")
        if (str(row.get("account_no") or "") != account
            or row.get("code") != reservation["code"]
            or str(row.get("action") or "").lower() != reservation["side"]
            or number(row.get("order_qty")) != reservation["qty"]
            or not broker_no.isdigit() or int(broker_no) <= 0
            or not str(journal["broker_order_no"]).isdigit()
            or int(broker_no) != int(journal["broker_order_no"])
            or row.get("broker_mode") != "real"
            or row.get("sync_source") not in {"ka10075", "ka10076", "kt00007"}):
            continue
        filled = number(row.get("filled_qty", 0))
        remaining = number(row.get("remaining_qty"))
        if (not filled.is_integer() or not remaining.is_integer()
            or filled + remaining > reservation["qty"]):
            raise ValueError("broker quantities do not reconcile")
        # A top-up cannot use pre-existing shares as proof of its new fill.
        # Likewise a sale must appear in holdings before releasing its lock.
        expected_qty = reservation["baseline_qty"] + (filled if reservation["side"] == "buy" else -filled)
        if filled and number(live.get(reservation["code"], {}).get("qty", 0)) != expected_qty:
            continue
        status = str(row.get("status") or "").upper()
        terminal = status in TERMINAL
        if not terminal and filled + remaining != reservation["qty"]:
            raise ValueError("nonterminal broker quantities do not reconcile")
        if status == "FILLED" and (filled != reservation["qty"] or remaining != 0):
            raise ValueError("inconsistent terminal fill quantities")
        if terminal and not row.get("terminal_reconciled_at"):
            continue
        connection.execute("UPDATE strategy_cash_reservations SET remaining_qty=?, closed=? WHERE intent_key=?",
                           (0 if terminal else int(remaining), int(terminal), key))
    # Ownership survives until there are neither shares nor unresolved orders.
    for row in connection.execute("SELECT code FROM strategy_symbol_owners").fetchall():
        code = row["code"]
        if code not in live and connection.execute(
            "SELECT 1 FROM strategy_cash_reservations WHERE code=? AND closed=0", (code,)
        ).fetchone() is None:
            connection.execute("DELETE FROM strategy_symbol_owners WHERE code=?", (code,))
    return live


def admit(
    connection: sqlite3.Connection, *, intent: Any, account: str,
    state: Mapping[str, Any], orders: list[dict], planning_capital: float,
    existing_reservation: bool = False,
    registry: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomic arbitration; both strategies retain the same planning capital.

    Cash reservations are subtracted conservatively even if a broker has already
    deducted them. This can defer a BUY but cannot double-spend shared cash.
    """
    if not connection.in_transaction:
        raise ValueError("caller must acquire BEGIN IMMEDIATE")
    initialize(connection)
    if intent.account_no != account:
        raise ValueError("intent account mismatch")
    owner = strategy_from_key(intent.idempotency_key)
    if owner != LEGACY and registry is None:
        raise ValueError("strategy registry required")
    if registry is not None:
        instances = [r for r in registry.get("instances", []) if r.get("id") == owner]
        if registry.get("enabled") is not True or len(instances) != 1:
            raise ValueError("strategy registry disabled or unknown strategy instance")
        resolve_instance(owner, registry)
        if intent.side.lower() == "buy" and instances[0].get("new_buys") is not True:
            raise ValueError("strategy new buys disabled")
    validate_owner_kinds(connection, registry)
    live = reconcile(connection, account=account, holdings=list(state["holdings"]), orders=orders)
    claims = dict(connection.execute("SELECT code, owner FROM strategy_symbol_owners").fetchall())
    code, side = intent.code, intent.side.lower()
    if not re.fullmatch(r"\d{6}", code) or number(intent.qty) <= 0 or not number(intent.qty).is_integer():
        raise ValueError("invalid intent symbol or quantity")
    # Activation must first reconcile all pre-existing broker orders. Never
    # silently treat unclaimed working orders as zero cash/share exposure.
    if not isinstance(state.get("open_orders"), list):
        raise ValueError("explicit broker open order snapshot required")
    for row in state["open_orders"]:
        order_no = str(row.get("order_no") or "")
        if not order_no.isdigit() or int(order_no) <= 0:
            raise ValueError("unattributed broker open order")
        matched = connection.execute("""SELECT r.* FROM strategy_cash_reservations r
            JOIN rest_pilot_order_intents j ON j.idempotency_key=r.intent_key
            WHERE r.closed=0 AND r.account=? AND r.code=?
            AND CAST(j.broker_order_no AS INTEGER)=?""", (account, row.get("code"), int(order_no))).fetchall()
        if len(matched) != 1:
            raise ValueError("unattributed broker open order")
        if (str(row.get("account_no") or "") != account
            or str(row.get("action") or "").lower() != matched[0]["side"]
            or number(row.get("order_qty")) != matched[0]["qty"]):
            raise ValueError("broker open order identity mismatch")
    if code in claims and claims[code] != owner:
        raise ValueError("strategy_owner_conflict")
    if side in {"cancel_buy", "cancel_sell"}:
        # Cancellation ownership is bound to the original canonical intent.
        if not str(intent.order_no).isdigit() or int(intent.order_no) <= 0:
            raise ValueError("invalid cancellation identity")
        rows = connection.execute("""SELECT j.idempotency_key, r.side FROM rest_pilot_order_intents j
            JOIN strategy_cash_reservations r ON r.intent_key=j.idempotency_key
            WHERE CAST(j.broker_order_no AS INTEGER)=? AND r.code=? AND r.closed=0""",
            (int(intent.order_no), code)).fetchall()
        if len(rows) != 1 or strategy_from_key(rows[0][0]) != owner or rows[0][1] != side.removeprefix("cancel_"):
            raise ValueError("cancellation owner mismatch")
        working = [r for r in state["open_orders"] if int(r["order_no"]) == int(intent.order_no)]
        if len(working) != 1 or number(working[0].get("remaining_qty")) < intent.qty:
            raise ValueError("cancellation requires current working quantity")
        return {"owner": owner}
    if side not in {"buy", "sell"}:
        raise ValueError("invalid strategy side")
    cap = number(planning_capital)
    if cap <= 0:
        raise ValueError("planning capital is missing")
    reserved = connection.execute("SELECT * FROM strategy_cash_reservations WHERE closed=0").fetchall()
    others = [r for r in reserved if not (existing_reservation and r["intent_key"] == intent.idempotency_key)]
    if any(r["code"] == code for r in others):
        raise ValueError("symbol already has a reserved order")
    if existing_reservation:
        own = next((r for r in reserved if r["intent_key"] == intent.idempotency_key), None)
        if own is None or (own["owner"], own["code"], own["side"], own["qty"], own["price"]) != (owner, code, side, intent.qty, intent.price):
            raise ValueError("own strategy reservation missing or mismatched")
    if side == "sell":
        if claims.get(code) != owner or min(number(live.get(code, {}).get("sellable_qty", 0)), number(live.get(code, {}).get("qty", 0))) < intent.qty:
            raise ValueError("strategy_sell_quantity_or_owner")
        if not existing_reservation:
            connection.execute("INSERT INTO strategy_cash_reservations VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'sell', ?)",
                               (intent.idempotency_key, account, code, owner, intent.qty, intent.price, intent.qty, int(number(live[code]["qty"]))))
        return {"owner": owner, "reserved_shares": intent.qty}
    pending = sum(r["remaining_qty"] * r["price"] for r in others if r["side"] == "buy")
    deployed = sum(number(r["qty"]) * number(r["avg_price"]) for r in live.values())
    cash = number(state["overview"].get("orderable_cash"))
    notional = number(intent.qty) * number(intent.price)
    if notional <= 0 or notional > min(cap - deployed - pending, cash - pending):
        raise ValueError("shared_account_cash_or_capital_limit")
    if owner != LEGACY and code in live:
        raise ValueError("chart position already exists")
    connection.execute("INSERT OR IGNORE INTO strategy_symbol_owners (code, owner, entry_key, kind) VALUES (?, ?, ?, ?)",
                       (code, owner, intent.idempotency_key if owner != LEGACY else None, resolve_instance(owner, registry).kind))
    if not existing_reservation:
        connection.execute("INSERT INTO strategy_cash_reservations VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'buy', ?)",
                           (intent.idempotency_key, account, code, owner, intent.qty, intent.price, intent.qty, int(number(live.get(code, {}).get("qty", 0)))))
    return {"owner": owner, "planning_capital": cap, "held_cost": deployed,
            "reserved_cash": pending + notional, "broker_orderable_cash": cash}
