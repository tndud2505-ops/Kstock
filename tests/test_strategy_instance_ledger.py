import concurrent.futures
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from domains.execution.strategy_instance_ledger import CHART, admit, initialize, reconcile, order_key, order_owner, holding_entry_keys

ACCOUNT = "1234567890"
REGISTRY = {"enabled": True, "instances": [{"id": s, "new_buys": True} for s in ("legacy", CHART)]}


class StrategyLedgerTests(unittest.TestCase):
    def test_configured_owner_kind_survives_restart_and_cannot_be_reassigned(self):
        from domains.execution.strategy_instance_ledger import validate_owner_kinds
        registry = {"enabled": True, "instances": [*REGISTRY["instances"],
            {"id": "chart-trial", "kind": "chart_structure", "new_buys": True}]}
        self.reserve(self.intent("chart-trial"), registry=registry)
        with closing(self.connect()) as connection:
            registry["instances"][-1]["new_buys"] = False
            validate_owner_kinds(connection, registry)
            registry["instances"][-1]["kind"] = "existing_shortterm"
            with self.assertRaisesRegex(ValueError, "family changed"):
                validate_owner_kinds(connection, registry)
            with self.assertRaisesRegex(ValueError, "missing"):
                validate_owner_kinds(connection, REGISTRY)

    def test_entry_anchor_survives_fill_restart_and_changes_only_after_flat(self):
        first = self.intent(CHART, qty=10, suffix="first-entry")
        self.reserve(first)
        with closing(self.connect()) as c:
            c.execute("UPDATE rest_pilot_order_intents SET status='SUBMITTED', broker_order_no='100'")
            evidence = {"metadata": {"idempotency_key": first.idempotency_key}, "account_no": ACCOUNT,
                        "code": "005930", "action": "BUY", "order_qty": 10, "filled_qty": 10,
                        "remaining_qty": 0, "order_no": "100", "broker_mode": "real",
                        "sync_source": "kt00007", "status": "FILLED", "terminal_reconciled_at": "2026-10-14"}
            reconcile(c, account=ACCOUNT, holdings=[{"code": "005930", "qty": 10, "avg_price": 100}], orders=[evidence])
        with closing(self.connect()) as c:
            self.assertEqual(holding_entry_keys(c, account=ACCOUNT), {"005930": first.idempotency_key})
            with self.assertRaisesRegex(ValueError, "account mismatch"):
                holding_entry_keys(c, account="9999999999")
            reconcile(c, account=ACCOUNT, holdings=[], orders=[])
            self.assertEqual(holding_entry_keys(c, account=ACCOUNT), {})
        second = self.intent(CHART, suffix="second-entry")
        self.reserve(second)
        with closing(self.connect()) as c:
            self.assertEqual(holding_entry_keys(c, account=ACCOUNT), {"005930": second.idempotency_key})

    def test_order_identity_is_stable_scoped_and_not_a_display_label(self):
        identity = {"code": "000660", "order_no": "123", "order_date": "20261014"}
        key = order_key(CHART, "cancel_sell", identity)
        self.assertEqual(key, order_key(CHART, "cancel_sell", dict(reversed(list(identity.items())))))
        self.assertNotEqual(key, order_key("legacy", "cancel_sell", identity))
        self.assertNotEqual(key, order_key(CHART, "sell", identity))
        self.assertEqual(order_owner({"metadata": {"idempotency_key": key}}), CHART)
        with self.assertRaisesRegex(ValueError, "conflicts"):
            order_owner({"engine_id": "legacy", "metadata": {"idempotency_key": key}})
        with self.assertRaises(ValueError):
            order_owner({"idempotency_key": key, "sync_metadata": {"idempotency_key": "different"}})
        with self.assertRaises(ValueError):
            order_owner({"engine_id": CHART})

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "orders.sqlite3"
        with closing(self.connect()) as c:
            c.execute("CREATE TABLE rest_pilot_order_intents (idempotency_key TEXT PRIMARY KEY, status TEXT, broker_order_no TEXT)")
            initialize(c)

    def tearDown(self):
        self.temp.cleanup()

    def connect(self):
        c = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        c.row_factory = sqlite3.Row
        return c

    def intent(self, owner="legacy", code="005930", side="buy", qty=1, price=100, suffix="a"):
        key = f"strategy/{owner}/{suffix}" if owner != "legacy" else f"legacy-{suffix}"
        return SimpleNamespace(account_no=ACCOUNT, code=code, side=side, qty=qty,
                               price=price, order_no="", idempotency_key=key)

    def reserve(self, intent, cash=1000, holdings=None, orders=None, cap=50000000, open_orders=None, registry=REGISTRY):
        c = self.connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            result = admit(c, intent=intent, account=ACCOUNT,
                           state={"holdings": holdings or [], "overview": {"orderable_cash": cash}, "open_orders": open_orders or []},
                           orders=orders or [], planning_capital=cap, registry=registry)
            c.execute("INSERT INTO rest_pilot_order_intents VALUES (?, 'RESERVED', '')", (intent.idempotency_key,))
            c.commit()
            return result
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def test_concurrent_shared_cash_cannot_be_spent_twice(self):
        intents = [self.intent(suffix="one"), self.intent(CHART, code="000660", suffix="two")]
        def run(i):
            try:
                self.reserve(i, cash=150)
                return True
            except ValueError:
                return False
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(run, intents)), 1)

    def test_same_symbol_reservation_prevents_cross_strategy_buy(self):
        self.reserve(self.intent(CHART))
        with self.assertRaisesRegex(ValueError, "owner_conflict"):
            self.reserve(self.intent(suffix="legacy"))

    def test_existing_positions_remain_legacy_and_cannot_be_sold_by_chart(self):
        holdings = [{"code": "005930", "qty": 2, "avg_price": 100, "sellable_qty": 2}]
        with self.assertRaisesRegex(ValueError, "owner_conflict"):
            self.reserve(self.intent(CHART, side="sell"), holdings=holdings)
        self.reserve(self.intent(side="sell"), holdings=holdings)

    def test_same_50m_cap_is_not_halved_but_actual_cash_still_binds(self):
        self.reserve(self.intent(CHART, qty=300000, price=100), cash=50000000)
        with self.assertRaisesRegex(ValueError, "shared_account"):
            self.reserve(self.intent(code="000660", qty=300000, price=100, suffix="two"), cash=50000000)

    def test_deposit_increases_cash_but_does_not_double_account_ceiling(self):
        self.reserve(self.intent(CHART, qty=300000, price=100), cash=100000000)
        with self.assertRaisesRegex(ValueError, "shared_account"):
            self.reserve(self.intent(code="000660", qty=210000, price=100), cash=100000000)

    def test_planning_capital_is_not_undeclared_cash(self):
        with self.assertRaisesRegex(ValueError, "shared_account"):
            self.reserve(self.intent(CHART, qty=50000, price=100), cash=4000000)
        # A subsequent fresh broker snapshot reflects the actual deposit.
        self.reserve(self.intent(CHART, qty=50000, price=100), cash=6000000)

    def test_pending_sell_reserves_symbol_through_restart_and_flat_snapshot(self):
        holding = [{"code": "005930", "qty": 2, "avg_price": 100, "sellable_qty": 2}]
        self.reserve(self.intent(side="sell", qty=2), holdings=holding)
        with self.assertRaisesRegex(ValueError, "reserved order"):
            self.reserve(self.intent(side="sell", qty=2, suffix="duplicate"), holdings=holding)
        with self.assertRaisesRegex(ValueError, "owner_conflict"):
            self.reserve(self.intent(CHART, suffix="flat"), holdings=[])

    def test_unknown_broker_working_order_blocks_admission(self):
        with self.assertRaisesRegex(ValueError, "unattributed"):
            self.reserve(self.intent(CHART), open_orders=[{"code": "005930", "order_no": "42"}])

    def test_exchange_rejection_requires_exact_terminal_reconciliation(self):
        intent = self.intent(CHART)
        self.reserve(intent)
        order = {"idempotency_key": intent.idempotency_key, "account_no": ACCOUNT,
                 "code": "005930", "action": "BUY", "order_qty": 1, "order_no": "42",
                 "broker_mode": "real", "sync_source": "ka10076", "filled_qty": 0, "remaining_qty": 0, "status": "REJECTED"}
        with closing(self.connect()) as c:
            c.execute("UPDATE rest_pilot_order_intents SET status='SUBMITTED', broker_order_no='42'")
            reconcile(c, account=ACCOUNT, holdings=[], orders=[order])
            self.assertEqual(c.execute("SELECT closed FROM strategy_cash_reservations").fetchone()[0], 0)
            order["terminal_reconciled_at"] = "2026-10-13T15:31:00+09:00"
            reconcile(c, account=ACCOUNT, holdings=[], orders=[order])
            self.assertEqual(c.execute("SELECT closed FROM strategy_cash_reservations").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT count(*) FROM strategy_symbol_owners").fetchone()[0], 0)

    def test_registered_instance_can_disable_new_buys(self):
        registry = {"enabled": True, "instances": [{"id": CHART, "new_buys": False}]}
        with self.assertRaisesRegex(ValueError, "new buys disabled"):
            self.reserve(self.intent(CHART), registry=registry)

    def test_pre_submit_cannot_change_reserved_quantity(self):
        intent = self.intent(CHART)
        self.reserve(intent)
        intent.qty = 2
        with closing(self.connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(ValueError, "mismatched"):
                admit(c, intent=intent, account=ACCOUNT,
                      state={"holdings": [], "overview": {"orderable_cash": 1000}, "open_orders": []},
                      orders=[], planning_capital=50000000, existing_reservation=True, registry=REGISTRY)
            c.rollback()

    def test_restart_and_unknown_submit_keep_cash_reserved(self):
        self.reserve(self.intent(CHART), cash=100)
        with self.assertRaisesRegex(ValueError, "shared_account"):
            self.reserve(self.intent(code="000660", suffix="restart"), cash=100)

    def test_pre_submit_excludes_own_reservation(self):
        intent = self.intent(CHART)
        self.reserve(intent, cash=100)
        with closing(self.connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            result = admit(c, intent=intent, account=ACCOUNT,
                           state={"holdings": [], "overview": {"orderable_cash": 100}, "open_orders": []},
                           orders=[], planning_capital=50000000, existing_reservation=True, registry=REGISTRY)
            self.assertEqual(result["reserved_cash"], 100)
            c.commit()

    def test_partial_fill_requires_exact_broker_binding_and_holding(self):
        intent = self.intent(CHART, qty=4)
        self.reserve(intent)
        order = {"idempotency_key": intent.idempotency_key, "account_no": ACCOUNT,
                 "code": "005930", "action": "BUY", "order_qty": 4, "order_no": "42",
                 "broker_mode": "real", "sync_source": "ka10075", "filled_qty": 1, "remaining_qty": 3, "status": "PARTIAL"}
        with closing(self.connect()) as c:
            c.execute("UPDATE rest_pilot_order_intents SET status='SUBMITTED', broker_order_no='42'")
            reconcile(c, account=ACCOUNT, holdings=[], orders=[order])
            self.assertEqual(c.execute("SELECT remaining_qty FROM strategy_cash_reservations").fetchone()[0], 4)
            holdings = [{"code": "005930", "qty": 1, "avg_price": 100, "sellable_qty": 1}]
            reconcile(c, account=ACCOUNT, holdings=holdings, orders=[order])
            self.assertEqual(c.execute("SELECT remaining_qty FROM strategy_cash_reservations").fetchone()[0], 3)
            self.assertEqual(c.execute("SELECT owner FROM strategy_symbol_owners").fetchone()[0], CHART)
            order["remaining_qty"] = 0
            with self.assertRaisesRegex(ValueError, "nonterminal"):
                reconcile(c, account=ACCOUNT, holdings=holdings, orders=[order])
            order["status"] = "filled"
            with self.assertRaisesRegex(ValueError, "terminal fill"):
                reconcile(c, account=ACCOUNT, holdings=holdings, orders=[order])

    def test_account_mismatch_and_unknown_strategy_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "unknown strategy"):
            self.reserve(self.intent("unregistered"))
        intent = self.intent()
        intent.account_no = "9999999999"
        with self.assertRaisesRegex(ValueError, "account mismatch"):
            self.reserve(intent)

    def test_fill_release_requires_quantity_delta_for_topup_and_sale(self):
        for side, expected_qty in (("buy", 7), ("sell", 3)):
            with self.subTest(side=side):
                code = "005930" if side == "buy" else "000660"
                holdings = [{"code": code, "qty": 5, "avg_price": 100, "sellable_qty": 5}]
                intent = self.intent(code=code, side=side, qty=2, suffix=side)
                self.reserve(intent, holdings=holdings)
                order = {"idempotency_key": intent.idempotency_key, "account_no": ACCOUNT,
                         "code": code, "action": side.upper(), "order_qty": 2, "order_no": "42",
                         "broker_mode": "real", "sync_source": "ka10076", "filled_qty": 2, "remaining_qty": 0,
                         "status": "FILLED", "terminal_reconciled_at": "2026-10-13T15:31:00+09:00"}
                with closing(self.connect()) as c:
                    c.execute("UPDATE rest_pilot_order_intents SET status='SUBMITTED', broker_order_no='42' WHERE idempotency_key=?", (intent.idempotency_key,))
                    reconcile(c, account=ACCOUNT, holdings=holdings, orders=[order])
                    self.assertEqual(c.execute("SELECT closed FROM strategy_cash_reservations WHERE intent_key=?", (intent.idempotency_key,)).fetchone()[0], 0)
                    holdings[0]["qty"] = expected_qty
                    reconcile(c, account=ACCOUNT, holdings=holdings, orders=[order])
                    self.assertEqual(c.execute("SELECT closed FROM strategy_cash_reservations WHERE intent_key=?", (intent.idempotency_key,)).fetchone()[0], 1)

    def test_missing_open_orders_is_not_confirmed_empty(self):
        with closing(self.connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(ValueError, "explicit broker"):
                admit(c, intent=self.intent(), account=ACCOUNT, orders=[], planning_capital=50000000,
                      state={"holdings": [], "overview": {"orderable_cash": 1000}})
            c.rollback()

    def test_chart_requires_explicit_registry(self):
        with self.assertRaisesRegex(ValueError, "registry required"):
            self.reserve(self.intent(CHART), registry=None)

    def test_cancel_binds_owner_side_and_current_remaining_quantity(self):
        self.reserve(self.intent(CHART, qty=4))
        with closing(self.connect()) as c:
            c.execute("UPDATE rest_pilot_order_intents SET status='SUBMITTED',broker_order_no='42'")
        working = [{"order_no": "42", "account_no": ACCOUNT, "code": "005930", "action": "BUY", "order_qty": 4, "remaining_qty": 4}]
        cancel = self.intent(CHART, side="cancel_sell", qty=1, suffix="cancel")
        cancel.order_no = "42"
        with self.assertRaisesRegex(ValueError, "owner mismatch"):
            self.reserve(cancel, open_orders=working)
        cancel.side = "cancel_buy"
        with self.assertRaisesRegex(ValueError, "current working quantity"):
            self.reserve(cancel)
        cancel.qty = 5
        with self.assertRaisesRegex(ValueError, "current working quantity"):
            self.reserve(cancel, open_orders=working)
        cancel.qty = 4
        self.assertEqual(self.reserve(cancel, open_orders=working)["owner"], CHART)

    def test_canonical_insert_failure_rolls_back_reservation(self):
        intent = self.intent(CHART)
        with closing(self.connect()) as c:
            c.execute("INSERT INTO rest_pilot_order_intents VALUES (?, 'REJECTED', '')", (intent.idempotency_key,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.reserve(intent)
        with closing(self.connect()) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM strategy_cash_reservations").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
