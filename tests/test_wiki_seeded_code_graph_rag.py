from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from common.code_graph_index import build_code_graph_index, save_code_graph_index
from common.wiki_code_rag import WikiSeededCodeGraphRAG


ROOT = Path(__file__).resolve().parents[1]
CLI_SCRIPT = ROOT / "scripts" / "run_wiki_code_rag.py"


class WikiSeededCodeGraphRAGTest(unittest.TestCase):
    def setUp(self) -> None:
        self.retriever = WikiSeededCodeGraphRAG(
            ROOT,
            graph_index_path=ROOT / "cache" / "__missing_test_graph_index__.json",
        )

    def test_strategy_query_routes_to_trade_plan_docs_code_and_tests(self) -> None:
        result = self.retriever.retrieve("pullback trade plan strategy update", top_k=8)

        self.assertEqual(result.route_key, "recommendation-trade-plan-preclose-entry")
        self.assertIn("docs/strategy_memory/shortterm-autotrade-runtime-guide.md", result.docs_to_read)
        self.assertIn("docs/process/modules/decisioning-trading/ROLE.md", result.docs_to_read)
        self.assertIn(
            "domains/recommendation/trade_plan_logic_domain.py",
            result.primary_code_files,
        )
        self.assertIn("shared/models/recommendation.py", result.primary_code_files)
        self.assertIn("tests/test_trade_plan_logic.py", result.related_tests)

    def test_strategy_contract_test_stays_seeded_for_preclose_and_breakout_queries(self) -> None:
        for query in ("preclose entry rule adjustment", "breakout recommendation score adjustment"):
            with self.subTest(query=query):
                result = self.retriever.retrieve(query, top_k=8)

                self.assertEqual(result.route_key, "recommendation-trade-plan-preclose-entry")
                self.assertIn("tests/test_trade_plan_logic.py", result.related_tests)

    def test_intraday_aws_deployment_query_routes_to_autotrade_operations(self) -> None:
        result = self.retriever.retrieve(
            "AWS 장중 최신 main 배포 엔진 미체결 사이트 데이터",
            top_k=8,
        )

        self.assertEqual(result.route_key, "autotrade-execution-broker-risk")
        self.assertIn("docs/strategy_memory/shortterm-autotrade-runtime-guide.md", result.docs_to_read)

    def test_public_longterm_ui_query_routes_to_shared_public_code(self) -> None:
        result = self.retriever.retrieve("public longterm industry explorer ui update", top_k=10)

        self.assertEqual(result.route_key, "web-ui")
        self.assertIn("AGENTS.md", result.docs_to_read)
        self.assertNotIn("AI_CONTEXT.md", result.docs_to_read)
        self.assertNotIn("docs/process/operating-system.md", result.docs_to_read)
        self.assertIn("docs/process/modules/web-frontend/ROLE.md", result.docs_to_read)
        self.assertIn(
            "docs/process/modules/public-web-service/ROLE.md",
            result.docs_to_read,
        )
        self.assertNotIn("ui-shared/components/", result.docs_to_read)
        self.assertNotIn("public-web/src/pages/public/", result.docs_to_read)
        self.assertIn(
            "ui-shared/components/LongTermIndustryExplorer.tsx",
            result.primary_code_files,
        )
        self.assertIn(
            "ui-shared/components/LongTermStockWorkspace.tsx",
            result.primary_code_files,
        )
        self.assertIn("tests/test_shared_public_ui_contract.py", result.related_tests)

    def test_news_feature_query_routes_to_research_docs_and_event_code(self) -> None:
        result = self.retriever.retrieve("news disclosure event summary feature", top_k=10)

        self.assertEqual(result.route_key, "research-news-disclosures")
        self.assertIn("docs/research/source-registry.md", result.docs_to_read)
        self.assertIn(
            "domains/events/event_summary_domain.py",
            result.primary_code_files,
        )
        self.assertIn("tests/test_research_shared_contract.py", result.related_tests)

    def test_simulation_query_routes_to_simulation_docs_code_and_tests(self) -> None:
        result = self.retriever.retrieve("shortterm simulation summary api route", top_k=10)

        self.assertEqual(result.route_key, "short-term-simulation-replay-public-summary")
        self.assertIn("docs/strategy_memory/shortterm-autotrade-runtime-guide.md", result.docs_to_read)
        self.assertIn(
            "docs/process/modules/public-web-service/IMPLEMENTATION.md",
            result.docs_to_read,
        )
        self.assertIn(
            "domains/recommendation/simulation_service.py",
            result.primary_code_files,
        )
        self.assertIn(
            "public-web/src/pages/public/SimulationPage.tsx",
            result.primary_code_files,
        )
        self.assertIn("tests/test_shortterm_simulation_service.py", result.related_tests)

    def test_longterm_engine_and_readiness_query_routes_to_new_automation_lane(self) -> None:
        result = self.retriever.retrieve("pre live full verification longterm engine rebalance", top_k=10)

        self.assertEqual(result.route_key, "automation-readiness-long-term-engine")
        self.assertIn("docs/strategy_memory/strategy-catalog.md", result.docs_to_read)
        self.assertIn(
            "docs/process/autotrade-premarket-readiness-and-autostart.md",
            result.docs_to_read,
        )
        self.assertIn(
            "domains/longterm/engine_service_application.py",
            result.primary_code_files,
        )
        self.assertIn(
            "scripts/run_pre_live_full_verification.py",
            result.related_scripts,
        )
        self.assertIn("tests/test_longterm_engine_contract.py", result.related_tests)

    def test_retriever_uses_saved_graph_index_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            graph_path = Path(tmp_dir) / "graph.json"
            save_code_graph_index(build_code_graph_index(ROOT), graph_path)
            retriever = WikiSeededCodeGraphRAG(ROOT, graph_index_path=graph_path)

            result = retriever.retrieve("gateway session restart safety", top_k=8)

            self.assertIn("platform/api/kiwoom_session_gateway.py", result.primary_code_files)
            self.assertTrue(
                any(item.startswith("graph_index=loaded") for item in result.why_matched),
                result.why_matched,
            )

    def test_cli_outputs_json_result(self) -> None:
        result = subprocess.run(
            [
                "python",
                str(CLI_SCRIPT),
                "--query",
                "public longterm industry explorer ui update",
                "--top-k",
                "6",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["route_key"], "web-ui")
        self.assertIn(
            "ui-shared/components/LongTermIndustryExplorer.tsx",
            payload["primary_code_files"],
        )


if __name__ == "__main__":
    unittest.main()
