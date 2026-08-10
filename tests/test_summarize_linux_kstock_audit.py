from __future__ import annotations

import unittest

from scripts.summarize_linux_kstock_audit import summarize


class SummarizeLinuxKstockAuditTests(unittest.TestCase):
    def test_compact_summary_keeps_decision_fields_without_private_payloads(self) -> None:
        report = {
            "verdict": "degraded",
            "readiness": {"ready": True, "live_order_ready": True},
            "critical_failures": [],
            "warnings": ["ctx_feed_not_live"],
            "services": {"account_auth_state": {"ok": True}},
            "autotrade": {"engine_state": "PAUSED"},
            "position_monitoring": {
                "known_position_count": 3,
                "known_pending_order_count": 0,
            },
            "longterm": {"engine_state": "RUNNING"},
            "trade_evidence": {"current_kst_session_submitted_intent_count": 0},
            "scheduler": {
                "public_pipeline_scheduler": {
                    "last_partitioned_research": {
                        "ok": True,
                        "status": "complete",
                        "universe_count": 1985,
                        "orders_authorized": False,
                    }
                }
            },
            "account_number": "must-not-appear",
            "positions": [{"code": "000000"}],
        }

        lines = summarize(report)
        rendered = "\n".join(lines)

        self.assertEqual(len(lines), 4)
        self.assertIn("audit=DEGRADED ready=yes live-orders=yes auth=ready", rendered)
        self.assertIn("shortterm=PAUSED longterm=RUNNING positions=3 pending=0 orders-today=0", rendered)
        self.assertIn("warnings=ctx_feed_not_live", rendered)
        self.assertIn(
            "partitioned-research ok=yes status=complete symbols=1985 "
            "orders-authorized=no",
            rendered,
        )
        self.assertNotIn("must-not-appear", rendered)
        self.assertNotIn("000000", rendered)

    def test_failure_summary_lists_critical_reasons(self) -> None:
        lines = summarize(
            {
                "verdict": "failed",
                "readiness": {"ready": False, "live_order_ready": False},
                "critical_failures": ["account_auth_not_ready", "position_monitoring_not_active"],
                "services": {"account_auth_state": {"ok": False}},
            }
        )

        self.assertIn(
            "critical=account_auth_not_ready,position_monitoring_not_active",
            lines,
        )


if __name__ == "__main__":
    unittest.main()
