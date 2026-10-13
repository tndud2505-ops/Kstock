"""Credential-free integration of two strategies with the existing execution engine.

This module cannot construct a REST client or switch to real mode. SQLite is the
paper account authority; the existing JSON stores are recoverable projections.
Immediate full fills at the supplied quote are a wiring model, not fill evidence.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import threading
from types import SimpleNamespace

from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient, OrderResult
from domains.execution.execution_service_application import ExecutionService
from domains.execution.kiwoom_rest_execution_adapter import KiwoomRestOrderIntent
from domains.execution.kiwoom_rest_execution_factory import RestLivePilotOrderJournal, _PendingAuthorization, _ProcessFileLock
from domains.execution.order_store_infra import OrderStore
from domains.execution import strategy_instance_ledger as ledger
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.recommendation import chart_live_strategy as chart
from domains.risk.risk_service_application import RiskService

PAPER_ACCOUNT = "0000000000"
PLANNING_CAPITAL = 50_000_000


def _kst(now):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("paper clock requires timezone")
    return now.astimezone(chart.KST)


class _PaperOrderStore(OrderStore):
    def __init__(self, path, clock):
        super().__init__(path)
        self.clock = clock

    def realized_pnl_today(self):
        today = self.clock().date().isoformat()
        return sum(float(r.get("realized_pnl", 0)) for r in self._load().get("orders", [])
                   if str(r.get("ts", "")).startswith(today))


class _PaperBroker(BrokerClient):
    def __init__(self, account, owner):
        super().__init__(mode="paper")
        self.account, self.owner = account, owner
        self.context = {}

    def set_mode(self, mode):
        if mode != "paper":
            raise ValueError("strategy rehearsal has no real-order transport")
        super().set_mode(mode)

    def _place_order(self, *, side, code, qty, price, idempotency_key=None, **_kwargs):
        if self.mode != "paper" or self.client is not None:
            raise ValueError("paper-only broker boundary")
        key = idempotency_key or self.account.exit_key(self.owner, code, self.context)
        if ledger.strategy_from_key(key) != self.owner:
            raise ValueError("strategy identity mismatch")
        return self.account.fill(self.owner, side, code, qty, price, key, self.context)

    def cancel_order(self, **_kwargs):
        # This paper model has no asynchronous broker orders to cancel.
        return OrderResult(False, "", 0, 0, reason="paper model has no working orders", status="BLOCKED")


class _PaperExecution(ExecutionService):
    def _handle_sell_action(self, **kwargs):
        self.broker.context = {**kwargs["pos"], "exit_reason": kwargs["reason"]}
        return super()._handle_sell_action(**kwargs)

    def _dynamic_stop_price(self, *, pos, now):
        if self.strategy_instance_id != ledger.CHART:
            return super()._dynamic_stop_price(pos=pos, now=now)
        frame = self.broker.account.frames.get(pos["code"], {})
        day = now.astimezone(chart.KST).strftime("%Y%m%d")
        partial = str(pos.get("chart_partial_session") or "")
        return chart.structural_stop(pos, frame, partial_before_session=bool(partial and partial < day))

    def monitor_and_sell(self, **kwargs):
        actions = []
        if self.strategy_instance_id == ledger.CHART:
            now = kwargs["now"]
            for pos in self.position_service.list_positions():
                if pos.get("engine_id") != ledger.CHART:
                    continue
                price = kwargs["current_price_by_code"].get(pos["code"])
                sessions = self.broker.account.completed_holding_sessions(pos, now)
                stop = self._dynamic_stop_price(pos=pos, now=now)
                if price and sessions >= 20 and price > stop:
                    self._handle_sell_action(actions=actions, pos=pos, code=pos["code"],
                                             qty=int(pos["qty"]), current_price=price,
                                             reason="chart_20_session_exit", label="SELL_ALL")
            self.broker.account.recover_positions()
        return actions + super().monitor_and_sell(**kwargs)


class PaperStrategyAccount:
    """One isolated account, two existing ExecutionService consumers, zero HTTP."""
    def __init__(self, root: Path, *, initial_cash: float, now):
        now = _kst(now)
        cash = ledger.number(initial_cash)
        self.root = Path(root).resolve()
        marker = self.root / "paper-only.json"
        if self.root.exists() and any(self.root.iterdir()) and not marker.is_file():
            raise ValueError("refusing to use an existing non-paper directory")
        if marker.exists() and json.loads(marker.read_text()) != {"mode": "paper-only", "version": 1}:
            raise ValueError("paper state identity mismatch")
        self.root.mkdir(parents=True, exist_ok=True)
        self.runtime_lock = _ProcessFileLock(self.root / "executor.lock")
        marker.write_text(json.dumps({"mode": "paper-only", "version": 1}))
        self.now = now
        self.frames = {}
        self.lock = threading.RLock()
        self.journal = RestLivePilotOrderJournal(self.root / "paper-orders.sqlite3")
        self.journal.initialize()
        with closing(self.journal._connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            ledger.initialize(c)
            c.execute("CREATE TABLE IF NOT EXISTS paper_account (id INTEGER PRIMARY KEY CHECK(id=1), cash REAL NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS paper_holdings (code TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS paper_fills (seq INTEGER PRIMARY KEY AUTOINCREMENT, intent_key TEXT UNIQUE, payload TEXT NOT NULL)")
            c.execute("INSERT OR IGNORE INTO paper_account VALUES (1, ?)", (cash,))
            c.commit()
        self.position_store = PositionStore(self.root / "positions.json")
        self.positions = PositionService(self.position_store)
        self.orders = _PaperOrderStore(self.root / "orders.json", lambda: self.now)
        self.recover_positions()
        self.services = {}
        for owner in (ledger.LEGACY, ledger.CHART):
            broker = _PaperBroker(self, owner)
            service = _PaperExecution(position_service=self.positions, risk_service=RiskService(),
                                      broker_client=broker, order_store=self.orders,
                                      state_store=AutoTradeStateStore(self.root / (owner + ".json")),
                                      strategy_instance_id=owner, clock=lambda: self.now)
            service.start("paper")
            self.services[owner] = service

    def close(self):
        self.runtime_lock.release()

    def snapshot(self, c):
        return {"overview": {"orderable_cash": c.execute("SELECT cash FROM paper_account WHERE id=1").fetchone()[0]},
                "holdings": [json.loads(r[0]) for r in c.execute("SELECT payload FROM paper_holdings")],
                "open_orders": []}

    def recover_positions(self):
        with closing(self.journal._connect()) as c:
            positions = {r[0]: json.loads(r[1]) for r in c.execute("SELECT code, payload FROM paper_holdings")}
            fills = [json.loads(r[0]) for r in c.execute("SELECT payload FROM paper_fills ORDER BY seq")]
        self.position_store.save({"positions": positions})
        self.orders._save({"orders": [{**r, "ts": r["at"], "action": r["side"].upper(),
                            "status": "FILLED", "broker_mode": "paper", "fill_pending": False,
                            "strategy_scope": "shortterm"} for r in fills]})

    def exit_key(self, owner, code, context):
        identity = json.dumps([code, context.get("opened_at"), context.get("qty"),
                               context.get("exit_reason"), self.now.isoformat()], separators=(",", ":"))
        return f"strategy/{owner}/sell-" + hashlib.sha256(identity.encode()).hexdigest()[:32]

    def fill(self, owner, side, code, qty, price, key, context):
        # The journal key, account mutation, ownership and fill are one commit.
        if (owner not in ledger.STRATEGIES or ledger.strategy_from_key(key) != owner
                or side not in {"buy", "sell"} or not chart.positive(price)
                or ledger.number(qty) <= 0 or not ledger.number(qty).is_integer()):
            raise ValueError("invalid paper fill identity or amounts")
        intent = KiwoomRestOrderIntent(PAPER_ACCOUNT, code, side, qty, price, "00", "", key)
        payload = {"authorization_id": key, "account_no": PAPER_ACCOUNT, "code": code,
                   "side": side, "qty": qty, "price": price}
        authorization = _PendingAuthorization(key, "paper-only", key, side, code, key, self.now)
        result = {}

        def execute(c):
            state = self.snapshot(c)
            ledger.admit(c, intent=intent, account=PAPER_ACCOUNT, state=state, orders=[],
                         planning_capital=PLANNING_CAPITAL,
                         registry={"enabled": True, "instances": [{"id": s, "new_buys": True} for s in ledger.STRATEGIES]})
            old = next((r for r in state["holdings"] if r["code"] == code), None)
            old_qty = int((old or {}).get("qty", 0))
            prior_cost = old_qty * float((old or {}).get("avg_price", 0))
            cash_delta = qty * price * (-1 if side == "buy" else 1)
            remaining = old_qty + (qty if side == "buy" else -qty)
            pnl = 0 if side == "buy" else qty * (price - float(old["avg_price"]))
            if remaining:
                position = dict(old or context)
                position.update(code=code, qty=remaining, sellable_qty=remaining, engine_id=owner,
                                strategy_scope="shortterm", last_price=price,
                                avg_price=(prior_cost + qty*price)/remaining if side == "buy" else old["avg_price"])
                position.setdefault("opened_at", self.now.isoformat())
                position.setdefault("partial_taken", False)
                position.setdefault("highest_price", price)
                if side == "sell" and context.get("exit_reason") == "target_1":
                    position["partial_taken"] = True
                    position["chart_partial_session"] = self.now.strftime("%Y%m%d")
                c.execute("INSERT OR REPLACE INTO paper_holdings VALUES (?, ?)", (code, json.dumps(position)))
            else:
                c.execute("DELETE FROM paper_holdings WHERE code=?", (code,))
                c.execute("DELETE FROM strategy_symbol_owners WHERE code=?", (code,))
            c.execute("UPDATE paper_account SET cash=cash+? WHERE id=1", (cash_delta,))
            record = {"mode": "paper", "engine_id": owner, "side": side, "code": code, "qty": qty,
                      "price": price, "realized_pnl": pnl, "at": self.now.isoformat(), "idempotency_key": key,
                      "reason": context.get("exit_reason", "rule_engine_buy"),
                      "group_key": context.get("group_key", "unknown"), "trade_setup": context.get("trade_setup", "")}
            seq = c.execute("INSERT INTO paper_fills(intent_key,payload) VALUES (?,?)", (key, json.dumps(record))).lastrowid
            # The reused journal schema describes admission, not fill lifecycle;
            # its allowed terminal admission is SUBMITTED. paper_fills is the
            # authoritative synchronous FILLED record, never a broker submission.
            c.execute("UPDATE rest_pilot_order_intents SET status='SUBMITTED',broker_order_no=? WHERE idempotency_key=?", (str(seq),key))
            c.execute("UPDATE strategy_cash_reservations SET remaining_qty=0,closed=1 WHERE intent_key=?", (key,))
            result.update(order_id=str(seq), record=record)

        try:
            if not self.journal.reserve(key=key, payload=payload, authorization=authorization,
                                        now=self.now, on_reserved=execute):
                return OrderResult(False, "", 0, 0, reason="duplicate strategy event", status="IDEMPOTENCY_KEY_CONFLICT")
        except ValueError as exc:
            return OrderResult(False, "", 0, 0, reason=str(exc), status="BLOCKED")
        return OrderResult(True, result["order_id"], price, qty, status="FILLED",
                           metadata={"mode": "paper", "engine_id": owner, "idempotency_key": key})

    def evaluate(self, owner, candidate, price, *, now, max_order_value=None):
        now = _kst(now)
        with self.lock:
            self.now = now
            self.recover_positions()
            service = self.services[owner]
            service.broker.context = dict(vars(candidate))
            with closing(self.journal._connect()) as c:
                state = self.snapshot(c)
            deployed = sum(r["qty"]*r["avg_price"] for r in state["holdings"])
            result = service.evaluate_and_buy(candidate=candidate, available_cash=state["overview"]["orderable_cash"],
                current_price=price, current_group_count=sum(r.get("group_key")==candidate.group_key for r in state["holdings"]),
                account_equity=PLANNING_CAPITAL, snapshot_age_minutes=0,
                actionable_candidates_count=1, top_candidate_score=getattr(candidate,"total_score",0), now=now,
                strategy_planning_capital=PLANNING_CAPITAL, strategy_deployed_capital=deployed,
                strategy_remaining_capital=max(0,PLANNING_CAPITAL-deployed), strategy_remaining_stop_floor=0,
                max_order_value=max_order_value)
            self.recover_positions()
            return result

    def chart_candidate(self, row, price, *, now):
        now = _kst(now)
        risk = self.services[ledger.CHART].risk_service
        candidate, reason = chart.entry_candidate(row, price, now,
            entry_start_minute=risk.config.buy_start_hour*60+risk.config.buy_start_minute)
        if candidate is None:
            return None, reason
        if candidate["target_1"] is None:
            return None, "chart_family_has_no_shared_engine_target_contract"
        with closing(self.journal._connect()) as c:
            cash = self.snapshot(c)["overview"]["orderable_cash"]
        profile = risk.build_capital_profile(account_equity=PLANNING_CAPITAL, available_cash=cash, current_price=price)
        candidate.update(suggested_position_pct=100*profile.position_pct_cap, group_key=row.get("group_key") or "unknown",
                         snapshot_scanned_at=now.isoformat())
        return SimpleNamespace(**candidate), None

    @staticmethod
    def completed_holding_sessions(position, now):
        from scripts.market_data_lifecycle import parse_closed_dates
        start = _kst(datetime.fromisoformat(position["opened_at"])).date()
        end = datetime.strptime(chart.latest_completed_session_date(now), "%Y%m%d").date()
        closed = parse_closed_dates(years=range(start.year, end.year+1))
        count = 0
        while start <= end:
            count += start.weekday() < 5 and start.strftime("%Y%m%d") not in closed
            start += timedelta(days=1)
        return count

    def _persist_marks(self):
        projected = self.position_store.load()["positions"]
        with closing(self.journal._connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            for code, payload in c.execute("SELECT code,payload FROM paper_holdings").fetchall():
                prior = json.loads(payload)
                changed = projected.get(code)
                if changed is None:
                    continue
                protected = {k: prior[k] for k in ("qty", "sellable_qty", "avg_price", "engine_id")}
                if prior.get("engine_id") == ledger.CHART and prior.get("chart_partial_session") == self.now.strftime("%Y%m%d"):
                    protected["stop_loss"] = prior["stop_loss"]
                prior.update(changed)
                prior.update(protected)
                c.execute("UPDATE paper_holdings SET payload=? WHERE code=?", (json.dumps(prior), code))
            c.commit()

    def monitor(self, prices, *, now, frames=None):
        now = _kst(now)
        with self.lock:
            self.now, self.frames = now, frames or {}
            self.recover_positions()
            if any(not chart.positive(v) for v in prices.values()):
                raise ValueError("invalid paper quote")
            actions = {}
            for owner, service in self.services.items():
                actions[owner] = service.monitor_and_sell(current_price_by_code=prices, now=now)
                self._persist_marks()
            self.recover_positions()
            return actions

    def report(self):
        with closing(self.journal._connect()) as c:
            state = self.snapshot(c)
            fills = [json.loads(r[0]) for r in c.execute("SELECT payload FROM paper_fills ORDER BY seq")]
        return {"mode": "isolated_shared_account_paper", "orders_authorized": False,
                "fill_model": "immediate full quote fill; fees and slippage excluded",
                "planning_capital_by_strategy": {s: PLANNING_CAPITAL for s in (ledger.LEGACY,ledger.CHART)},
                "shared_account_ceiling": PLANNING_CAPITAL, **state, "fills": fills}
