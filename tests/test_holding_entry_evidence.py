import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

from domains.execution.holding_evidence import holding_entry_evidence
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore


ACCOUNT = "0000009999"
CODE = "005930"


def order(number, side, qty, day, *, ref=None, **extra):
    stamp = f"2026-10-{day:02d}T09:30:00+09:00"
    return {"account_no": ACCOUNT, "code": CODE, "action": side,
            "order_no": str(number), "order_date": f"202610{day:02d}",
            "ts": stamp, "filled_at": stamp, "broker_mode": "real",
            "status": "FILLED", "filled_qty": qty, "order_qty": qty,
            "fill_price": 1000, "entry_evidence_id": ref, **extra}


def evidence(rows, qty, **holding):
    return holding_entry_evidence({"code": CODE, "qty": qty, **holding}, rows, account_no=ACCOUNT)


class HoldingEntryEvidenceTests(unittest.TestCase):
    def test_all_same_sync_buys_survive_latest_rejected_or_unfilled_buy(self):
        rows = [order(1, "BUY", 10, 27, ref="first"), order(2, "BUY", 5, 28, ref="add")]
        for status in ("REJECTED", "SUBMITTED", "CANCELLED"):
            with self.subTest(status=status):
                self.assertEqual(evidence(rows + [order(3, "BUY", 0, 29, ref="unfilled", status=status)], 15),
                                 ["add", "first"])

    def test_partial_sale_and_additional_buy_preserve_whole_episode(self):
        rows = [order(1, "BUY", 10, 26, ref="first"), order(2, "SELL", 4, 27),
                order(3, "BUY", 5, 28, ref="add", status="CANCELLED", fill_price=None)]
        self.assertEqual(evidence(rows, 11), ["add", "first"])

    def test_prior_flat_episode_is_excluded_despite_shared_sync_timestamp_and_reversed_rows(self):
        rows = [order(1, "BUY", 10, 26, ref="old"), order(2, "SELL", 10, 27),
                order(3, "BUY", 5, 28, ref="current")]
        rows = [{**row, "filled_at": "2026-10-30T10:00:00+09:00"} for row in rows]
        self.assertEqual(evidence(list(reversed(rows)), 5), ["current"])

    def test_cumulative_observations_use_one_broker_identity(self):
        first = order(1, "BUY", 3, 27, ref="first", status="PARTIAL")
        final = {**first, "order_no": "0001", "filled_qty": 10, "status": "FILLED"}
        self.assertEqual(evidence([first, final, order(2, "BUY", 5, 28, ref="add")], 15),
                         ["add", "first"])
        self.assertEqual(evidence([first, final, {**final, "entry_evidence_id": "conflict"}], 10), [])

    def test_foreign_accounts_paper_and_previous_strategy_are_not_contributors(self):
        old = [order(1, "BUY", 8, 25, ref="old-lt", strategy_scope="longterm"),
               order(2, "SELL", 8, 26, strategy_scope="longterm")]
        rows = old + [order(3, "BUY", 5, 27, ref="current"),
                      order(4, "BUY", 99, 28, ref="foreign", account_no="0000008888"),
                      order(5, "BUY", 99, 28, ref="paper", broker_mode="paper")]
        self.assertEqual(evidence(rows, 5, engine_id="legacy"), ["current"])
        mixed = [order(1, "BUY", 8, 25, ref="lt", strategy_scope="longterm"), rows[2]]
        self.assertEqual(evidence(mixed, 13, engine_id="legacy"), [])

    def test_missing_quantity_or_residual_does_not_manufacture_episode(self):
        rows = [order(1, "BUY", 10, 27, ref="first")]
        self.assertEqual(evidence(rows, 11), [])
        self.assertEqual(evidence(rows + [order(2, "BUY", None, 28, ref="unknown")], 10), [])
        self.assertEqual(evidence(rows, 10, account_no="0000008888"), [])
        # Matching only the newest BUY to current quantity must not imply that
        # an earlier holding was sold when no SELL is recorded.
        self.assertEqual(evidence(rows + [order(2, "BUY", 5, 28, ref="add")], 5), [])

    def test_overlapping_partial_fills_that_could_flatten_remain_unknown(self):
        rows = [order(1, "BUY", 10, 26, ref="old"),
                order(2, "SELL", 10, 27, filled_at="2026-10-27T15:00:00+09:00"),
                order(3, "BUY", 5, 27, ref="maybe-new", ts="2026-10-27T10:00:00+09:00",
                      status="PARTIAL", filled_at="2026-10-27T14:00:00+09:00")]
        self.assertEqual(evidence(rows, 5), [])

    def test_same_day_partial_sale_without_possible_flat_keeps_all_buys(self):
        rows = [order(1, "BUY", 10, 26, ref="first"), order(2, "BUY", 8, 27, ref="add"),
                order(3, "SELL", 3, 27)]
        self.assertEqual(evidence(rows, 15), ["add", "first"])

    def test_first_partial_observation_cannot_prove_all_cumulative_fills_precede_sell(self):
        rows = [order(1, "BUY", 10, 26, ref="first"),
                order(2, "BUY", 10, 27, ref="add", status="PARTIAL",
                      ts="2026-10-27T09:00:00+09:00", filled_at="2026-10-27T09:01:00+09:00",
                      broker_fill_observed_at="2026-10-27T09:01:00+09:00"),
                order(3, "SELL", 10, 27, ts="2026-10-27T09:30:00+09:00",
                      filled_at="2026-10-27T09:45:00+09:00")]
        self.assertEqual(evidence(rows, 10), [])

    def test_exact_scoped_entry_anchor_and_owner_are_required(self):
        owner = "chart-no-symmetric-v1"
        anchor = f"strategy/{owner}/entry"
        rows = [order(1, "BUY", 10, 27, ref="chart", engine_id=owner,
                      metadata={"idempotency_key": anchor})]
        self.assertEqual(evidence(rows, 10, engine_id=owner, position_entry_key=anchor), ["chart"])
        self.assertEqual(evidence(rows, 10, engine_id=owner), [])
        self.assertEqual(evidence(rows, 10, engine_id=owner, position_entry_key=anchor + "-old"), [])
        self.assertEqual(evidence([{**rows[0], "engine_id": "legacy"}], 10), [])

    def test_holdings_quantity_fill_inference_and_unconfirmed_fill_do_not_count(self):
        row = order(1, "BUY", 10, 27, ref="inferred", sync_source="legacy_mark_filled")
        self.assertEqual(evidence([row], 10), [])
        self.assertEqual(evidence([{**row, "broker_confirmed_filled_qty": 0}], 10), [])
        self.assertEqual(evidence([{**row, "broker_confirmed_filled_qty": 10}], 10), ["inferred"])

    def test_bounded_history_retains_only_proven_same_anchor_baseline(self):
        owner = "chart-no-symmetric-v1"
        anchor = f"strategy/{owner}/entry"
        previous = {"code": CODE, "qty": 10, "engine_id": owner, "account_no": ACCOUNT,
                    "position_entry_key": anchor, "entry_evidence_ids": ["first"],
                    "synced_at": "2026-10-27T15:00:00+09:00"}
        holding = {**previous, "qty": 13}
        rows = [order(2, "BUY", 5, 28, ref="add", engine_id=owner,
                      metadata={"idempotency_key": f"strategy/{owner}/add"}),
                order(3, "SELL", 2, 29, engine_id=owner,
                      metadata={"idempotency_key": f"strategy/{owner}/partial"})]
        self.assertEqual(holding_entry_evidence(holding, rows, account_no=ACCOUNT,
                         previous=previous, history_complete=False), ["add", "first"])
        for bad in ({"account_no": "0000008888"}, {"position_entry_key": anchor + "old"},
                    {"synced_at": None}, {"engine_id": "legacy"}):
            with self.subTest(bad=bad):
                self.assertEqual(holding_entry_evidence(holding, rows, account_no=ACCOUNT,
                    previous={**previous, **bad}, history_complete=False), [])


class HoldingEvidenceSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "platform/api/web_shell_service.py"
        spec = spec_from_file_location("holding_evidence_web_shell", path)
        cls.module = module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def sync(self, rows, qty, previous_refs, previous_identity=None, holding_identity=None, bounded=False):
        with tempfile.TemporaryDirectory() as directory:
            service = object.__new__(self.module.WebShellService)
            service.client = object()
            service.order_store = OrderStore(Path(directory) / "orders.json")
            for row in rows:
                service.order_store.add(row)
            if bounded:
                service.order_store.list_all = lambda: (_ for _ in ()).throw(AttributeError("bounded store"))
            service.position_service = PositionService(PositionStore(Path(directory) / "positions.json"))
            service.position_service._store.save({"positions": {CODE: {
                "code": CODE, "qty": 10, "avg_price": 1000, "stop_loss": 900,
                "entry_evidence_ids": previous_refs, **(previous_identity or {})}}})
            service._load_account_credentials = lambda: (ACCOUNT, "", "runtime")
            service._cached_account_payload = lambda: {"resolved_account_no": ACCOUNT}
            service._save_state_patch = lambda **kwargs: None
            service.state_store = type("State", (), {"load": lambda self: {}})()

            class Account:
                account_no = ACCOUNT

                def __init__(self, *args, **kwargs):
                    pass

                def get_holdings(self):
                    return [{"code": CODE, "qty": qty, "avg_price": 1000, "current_price": 1100,
                             **(holding_identity or {})}]

                def get_open_orders(self):
                    return []

                def get_recent_order_history(self, **kwargs):
                    return []

            with patch.object(self.module, "AccountService", Account):
                result = service._sync_positions_from_live_account()
            self.assertTrue(result["ok"], result)
            saved = service.position_service.get_position(CODE)
            self.assertEqual(saved["qty"], qty)
            self.assertEqual(saved["stop_loss"], 900)
            return saved["entry_evidence_ids"]

    def test_sync_recovers_all_buys_and_removes_stale_cached_refs(self):
        rows = [order(1, "BUY", 10, 26, ref="first"), order(2, "SELL", 4, 27),
                order(3, "BUY", 5, 28, ref="add"),
                order(4, "BUY", 0, 29, ref="rejected", status="REJECTED")]
        self.assertEqual(self.sync(rows, 11, ["foreign-cached"]), ["add", "first"])

    def test_sync_does_not_reunion_cached_refs_after_flat_reentry(self):
        rows = [order(1, "BUY", 10, 26, ref="old"), order(2, "SELL", 10, 27),
                order(3, "BUY", 5, 28, ref="current")]
        self.assertEqual(self.sync(rows, 5, ["old"]), ["current"])

    def test_ambiguous_sync_clears_cache_without_changing_position_or_stop(self):
        self.assertEqual(self.sync([order(1, "BUY", 5, 28, ref="only-known-buy")], 10, ["stale"]), [])

    def test_sync_respects_retained_position_owner_when_account_row_has_no_owner(self):
        rows = [order(1, "BUY", 10, 27, ref="other-strategy")]
        self.assertEqual(self.sync(rows, 10, ["stale"], previous_identity={
            "engine_id": "chart-no-symmetric-v1", "account_no": ACCOUNT,
            "position_entry_key": "strategy/chart-no-symmetric-v1/current"}), [])

    def test_sync_honors_authoritative_null_chart_anchor(self):
        owner = "chart-no-symmetric-v1"
        anchor = f"strategy/{owner}/entry"
        rows = [order(1, "BUY", 10, 27, ref="chart", engine_id=owner,
                      metadata={"idempotency_key": anchor})]
        self.assertEqual(self.sync(rows, 10, ["chart"], previous_identity={
            "engine_id": owner, "account_no": ACCOUNT, "position_entry_key": anchor},
            holding_identity={"engine_id": owner, "position_entry_key": None}), [])

    def test_sync_keeps_anchored_evidence_with_only_bounded_order_context(self):
        owner = "chart-no-symmetric-v1"
        anchor = f"strategy/{owner}/entry"
        rows = [order(2, "BUY", 5, 28, ref="add", engine_id=owner,
                      metadata={"idempotency_key": f"strategy/{owner}/add"})]
        self.assertEqual(self.sync(rows, 15, ["first"], bounded=True, previous_identity={
            "engine_id": owner, "account_no": ACCOUNT, "position_entry_key": anchor,
            "synced_at": "2026-10-27T15:00:00+09:00"}), ["add", "first"])

    def test_fresh_longterm_scope_is_read_after_metadata_enrichment(self):
        rows = [order(1, "BUY", 10, 27, ref="first", strategy_scope="longterm"),
                order(2, "BUY", 5, 28, ref="add", strategy_scope="longterm"),
                order(3, "BUY", 0, 29, ref="rejected", status="REJECTED", strategy_scope="longterm")]
        self.assertEqual(self.sync(rows, 15, []), ["add", "first"])


if __name__ == "__main__":
    unittest.main()
