"""Decision prototype tests: saved inputs and synthetic accounts only."""
import copy
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from domains.recommendation import chart_live_strategy as strategy


class ChartDecisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = datetime(2026, 10, 13, 9, 2, tzinfo=strategy.KST)
        self.signal = {"family": "breakout", "event_id": "event-1", "kind": "descending_triangle",
                       "signal_date": "20261012", "known_at": "20261012", "stop": 950,
                       "boundary": 980, "reference_close": 1000, "targets": [1120, 1200],
                       "projected_target": 1250, "rank": 60, "turnover": 100000000}
        self.row = {"code": "005930", "name": "fixture", "chart_signal": self.signal}
        for p in strategy.POLICY_PATHS:
            target = self.root / p
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(p, encoding="utf-8")
        self.source = self.root / "source-commit"
        self.source.write_text("a" * 40)
        manifest = self.root / "public-web/public/data/manifest.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("{}")
        self.path = self.root / "cache/strategy-inputs" / strategy.STRATEGY_ID / "signals.json"
        self.path.parent.mkdir(parents=True)
        self.payload = {"version": 1, "strategy_id": strategy.STRATEGY_ID, "source_commit": "a"*40,
                        "policy_id": strategy.policy_digest(self.root), "heartbeat_at": self.now.isoformat(),
                        "market_manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                        "authority": "decision_only", "orders_authorized": False,
                        "as_of": "20261012", "names": {"005930": "fixture"},
                        "frames": {"005930": {"date": "20261012", "close": 1000, "signals": [self.signal]}}}

    def load(self):
        self.path.write_text(json.dumps(self.payload), encoding="utf-8")
        return strategy.load_signals(self.now, root=self.root, require_enabled=False, source_path=self.source)

    def test_valid_envelope_and_krx_completed_session(self):
        payload, error = self.load()
        self.assertIsNone(error)
        self.assertEqual(len(strategy.watch_candidates(payload)), 1)

    def test_worker_owner_reuses_live_child_and_excludes_broker_and_preload_environment(self):
        worker = strategy.ChartDecisionWorker(self.root)
        first = mock.Mock(pid=101)
        first.poll.return_value = None
        second = mock.Mock(pid=102)
        second.poll.return_value = None
        with mock.patch.object(strategy.shutil, "which", return_value="/usr/bin/node"), \
             mock.patch.object(strategy.subprocess, "Popen", side_effect=[first, second]) as launch, \
             mock.patch.dict(strategy.os.environ, {
                 "PATH": "/usr/bin", "TZ": "Asia/Seoul",
                 "KIWOOM_REST_TRADING_APP_SECRET": "fixture-only",
                 "NODE_OPTIONS": "--require untrusted-preload.js",
             }, clear=True):
            self.assertEqual(worker.ensure_running(), {"status": "running", "pid": 101})
            self.assertEqual(worker.ensure_running()["pid"], 101)
            self.assertEqual(launch.call_count, 1)
            kwargs = launch.call_args.kwargs
            self.assertEqual(kwargs["env"], {"PATH": "/usr/bin", "TZ": "Asia/Seoul"})
            command = launch.call_args.args[0]
            self.assertIn(str(self.root / "public-web/public/data"), command)
            self.assertIn(str(self.root / "cache/strategy-inputs" / strategy.STRATEGY_ID), command)
            self.assertNotIn("--source-file", command)  # Worker reads immutable image source.
            first.poll.return_value = 7
            self.assertEqual(worker.ensure_running()["pid"], 102)
            self.assertEqual(launch.call_count, 2)
            first.terminate.assert_not_called()
            second.wait.side_effect = [subprocess.TimeoutExpired("node", 5), 0]
            worker.close()
            second.terminate.assert_called_once()
            second.kill.assert_called_once()
            self.assertEqual(worker.ensure_running(), {"status": "closed"})
            self.assertEqual(launch.call_count, 2)

    def test_worker_launch_failure_does_not_raise_into_protective_engine_cycle(self):
        worker = strategy.ChartDecisionWorker(self.root)
        with mock.patch.object(strategy.shutil, "which", return_value=None), \
             mock.patch.object(strategy.subprocess, "Popen") as launch:
            self.assertEqual(worker.ensure_running()["reason"], "node_not_found")
            launch.assert_not_called()
        with mock.patch.object(strategy.shutil, "which", return_value="/usr/bin/node"), \
             mock.patch.object(strategy.subprocess, "Popen", side_effect=OSError("fixture launch failure")):
            self.assertEqual(worker.ensure_running()["status"], "unavailable")
        worker.close()

    def test_unknown_entry_time_does_not_invent_holding_age(self):
        for opened in (None, "invalid", "2026-09-01T09:15:00"):
            with self.subTest(opened=opened):
                self.assertIsNone(strategy.completed_holding_sessions({"opened_at": opened}, self.now))
        self.assertIsNone(strategy.completed_holding_sessions({}, self.now))
        self.assertEqual(strategy.completed_holding_sessions(
            {"opened_at": "2026-10-13T09:01:00+09:00"}, self.now), 0)

    def test_stale_and_mismatched_authority_cannot_produce_candidates(self):
        for key, bad in (("heartbeat_at", "2026-10-13T08:58:59+09:00"), ("source_commit", "b"*40),
                         ("policy_id", "b"*64), ("market_manifest_sha256", "b"*64),
                         ("as_of", "20261013"), ("orders_authorized", True)):
            with self.subTest(key=key):
                original = self.payload[key]
                self.payload[key] = bad
                result, error = self.load()
                self.assertTrue(error)
                self.assertEqual(result["frames"], {})
                self.payload[key] = original

    def test_nested_malformed_signal_is_rejected_without_crashing(self):
        for bad in (None, {"signals": None}, {"date": "20261012", "close": 1000, "signals": [None]}):
            self.payload["frames"]["005930"] = bad
            self.assertTrue(self.load()[1])
        for key, bad in (("targets", None), ("event_id", None), ("rank", float("nan")),
                         ("targets", [1200, 1120]), ("known_at", "20261014")):
            row = copy.deepcopy(self.row)
            row["chart_signal"][key] = bad
            result, reason = strategy.entry_candidate(row, 1000, self.now)
            self.assertIsNone(result)
            self.assertTrue(reason)

    def test_malformed_registry_fails_closed(self):
        config = self.root / "config/strategy_instances.json"
        config.parent.mkdir()
        config.write_text("{")
        result, error = strategy.load_signals(self.now, root=self.root)
        self.assertEqual(result["frames"], {})
        self.assertTrue(error)

    def test_opening_quote_window_and_gap(self):
        for minute, allowed in ((0, False), (1, True), (4, True), (5, False)):
            result, _ = strategy.entry_candidate(self.row, 1000, self.now.replace(minute=minute))
            self.assertEqual(result is not None, allowed)
        result, reason = strategy.entry_candidate(self.row, 1031, self.now)
        self.assertIsNone(result)
        self.assertEqual(reason, "gap_chase")

    def test_targets_and_event_idempotency_are_strategy_specific(self):
        result, _ = strategy.entry_candidate(self.row, 1000, self.now)
        self.assertEqual((result["target_1"], result["target_2"]), (1120, 1250))
        candidate = SimpleNamespace(**result)
        first = strategy.event_order_key(candidate)
        self.assertEqual(first, strategy.event_order_key(candidate))
        candidate.chart_signal = {**candidate.chart_signal, "signal_date": "20261013"}
        self.assertNotEqual(first, strategy.event_order_key(candidate))
        self.signal["family"] = "reversal"
        result, _ = strategy.entry_candidate(self.row, 1000, self.now)
        self.assertEqual(result["target_2"], 1200)
        self.signal["targets"] = [1120]
        result, _ = strategy.entry_candidate(self.row, 1000, self.now)
        self.assertEqual(result["target_2"], result["target_1"])
        self.signal["family"] = "trend_pullback"
        result, _ = strategy.entry_candidate(self.row, 1000, self.now)
        self.assertIsNone(result["target_1"])
        self.assertIsNone(result["target_2"])

    def test_pivot_must_be_known_below_close_and_next_session_only(self):
        pos = {"stop_loss": 950, "avg_price": 1000, "trade_setup": "chart_breakout"}
        frame = {"date": "20261012", "close": 1100,
                 "confirmedLow": {"knownAt": "20261012", "price": 1050}}
        self.assertEqual(strategy.structural_stop(pos, frame, partial_before_session=False), 950)
        self.assertEqual(strategy.structural_stop(pos, frame, partial_before_session=True), 1050)
        for price in (1100, 1200):
            frame["confirmedLow"]["price"] = price
            self.assertEqual(strategy.structural_stop(pos, frame, partial_before_session=True), 1000)
        frame["confirmedLow"] = {"knownAt": "20261013", "price": 1050}
        self.assertEqual(strategy.structural_stop(pos, frame, partial_before_session=True), 1000)

    def test_exit_stop_rejects_stale_future_or_malformed_structure(self):
        pos = {"stop_loss": 950, "avg_price": 1000, "trade_setup": "chart_breakout",
               "partial_taken": True, "chart_partial_session": "20261012"}
        frame = {"date": "20261012", "close": 1100,
                 "confirmedLow": {"knownAt": "20261012", "price": 1050}}
        self.assertEqual(strategy.structural_exit_stop(pos, frame, self.now), 1050)
        for bad in (None, [], {**frame, "date": "20261008"}, {**frame, "date": "20261013"},
                    {**frame, "confirmedLow": {"knownAt": 20261012, "price": 1050}},
                    {**frame, "confirmedLow": {"knownAt": "20261013", "price": 1050}},
                    {**frame, "confirmedLow": {"knownAt": "20260230", "price": 1050}},
                    {**frame, "confirmedLow": {"knownAt": "20261012", "price": float("nan")}}):
            with self.subTest(frame=bad):
                self.assertEqual(strategy.structural_exit_stop(pos, bad, self.now), 1000)
        for partial in (None, "20261013", "20261014", "20260230"):
            self.assertEqual(strategy.structural_exit_stop(
                {**pos, "chart_partial_session": partial}, frame, self.now), 950)
        self.assertEqual(strategy.structural_exit_stop(
            {**pos, "partial_taken": False}, frame, self.now), 950)
        self.assertEqual(strategy.structural_exit_stop(
            {**pos, "trade_setup": "chart_trend_pullback", "partial_taken": False}, frame, self.now), 1050)
        self.assertEqual(strategy.structural_exit_stop(
            {**pos, "stop_loss": 1075}, frame, self.now), 1075)
        self.assertIsNone(strategy.structural_exit_stop({**pos, "stop_loss": None}, frame, self.now))

    @unittest.skipUnless(shutil.which("node"), "Node required for worker integration")
    def test_actual_worker_uses_sealed_chart_and_invalidates_output_on_tamper(self):
        market = self.root / "worker-market"
        (market / "stocks").mkdir(parents=True)
        chart = market / "stocks/005930-chart.json"
        start = datetime(2026, 6, 15)
        bars = [{"date": (start + timedelta(days=i)).strftime("%Y%m%d"),
                 "open": 1000+i, "high": 1020+i, "low": 980+i,
                 "close": 1000+i, "volume": 200000} for i in range(120)]
        chart.write_text(json.dumps({"code": "005930", "name": "fixture", "candles": bars}))
        manifest = {"stock_exports": [{"code": "005930", "chart": "data/stocks/005930-chart.json",
                                       "chart_sha256": hashlib.sha256(chart.read_bytes()).hexdigest()}]}
        (market / "manifest.json").write_text(json.dumps(manifest))
        output = self.root / "worker-output"
        command = [shutil.which("node"), str(strategy.ROOT / "scripts/run_chart_strategy_worker.mjs"),
                   "--market", str(market), "--output", str(output), "--source-file", str(self.source), "--once", "true"]
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads((output / "signals.json").read_text())
        self.assertEqual(payload["as_of"], bars[-1]["date"])
        self.assertEqual(payload["frames"]["005930"]["close"], bars[-1]["close"])
        self.assertEqual(payload["policy_id"], strategy.policy_digest())
        self.assertIs(payload["orders_authorized"], False)
        chart.write_text("{}")  # keep the manifest unchanged
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        payload = json.loads((output / "signals.json").read_text())
        self.assertIs(payload["blocked"], True)
        self.assertEqual(payload["frames"], {})

    @unittest.skipUnless(shutil.which("node"), "Node required for worker integration")
    def test_actual_worker_ignores_trailing_zero_volume_placeholder_bars(self):
        # November2: two delisting symbols carried a pre-open zero-volume bar
        # dated the new session, which set as_of and left zero usable frames.
        market = self.root / "worker-placeholder-market"
        (market / "stocks").mkdir(parents=True)
        start = datetime(2026, 6, 15)
        bars = [{"date": (start + timedelta(days=i)).strftime("%Y%m%d"),
                 "open": 1000+i, "high": 1020+i, "low": 980+i,
                 "close": 1000+i, "volume": 200000} for i in range(120)]
        placeholder = {"date": (start + timedelta(days=121)).strftime("%Y%m%d"),
                       "open": 25, "high": 25, "low": 25, "close": 25, "volume": 0}
        listed = [{**bar, "open": 26, "high": 26, "low": 25, "close": 25} for bar in bars[-30:]]
        rows = []
        for code, candles in (("005930", bars), ("008290", [*listed, placeholder])):
            chart = market / f"stocks/{code}-chart.json"
            chart.write_text(json.dumps({"code": code, "name": code, "candles": candles}))
            rows.append({"code": code, "chart": f"data/stocks/{code}-chart.json",
                         "chart_sha256": hashlib.sha256(chart.read_bytes()).hexdigest()})
        (market / "manifest.json").write_text(json.dumps({"stock_exports": rows}))
        output = self.root / "worker-placeholder-output"
        command = [shutil.which("node"), str(strategy.ROOT / "scripts/run_chart_strategy_worker.mjs"),
                   "--market", str(market), "--output", str(output), "--source-file", str(self.source), "--once", "true"]
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads((output / "signals.json").read_text())
        self.assertEqual(payload["as_of"], bars[-1]["date"])
        self.assertIn("005930", payload["frames"])
        self.assertNotIn("008290", payload["frames"])


if __name__ == "__main__":
    unittest.main()
