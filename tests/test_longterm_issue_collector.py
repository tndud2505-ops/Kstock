from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from domains.events.watchlist_event_service_application import CallableSearchProvider, GoogleNewsRssProvider
from domains.longterm.issue_collection_application import LongTermIssueCollector
from scripts.export_public_stock_disclosures import build_public_disclosure_payload, export_public_stock_disclosures


KST = timezone(timedelta(hours=9))


class LongTermIssueCollectorTest(unittest.TestCase):
    def test_collect_builds_theme_news_queue_items(self) -> None:
        provider = CallableSearchProvider(
            search_news_fn=lambda query, code, name, group_key: [
                {
                    "title": "Defense export momentum",
                    "description": f"{query} related article",
                    "published_at": "2026-05-28T09:00:00+09:00",
                    "link": "https://news.example.com/defense",
                    "source": "google_news_rss",
                }
            ]
        )
        collector = LongTermIssueCollector(
            theme_taxonomy={
                "themes": [
                    {
                        "theme_id": "defense_export",
                        "theme_name": "Defense Export",
                        "theme_type": "contract_order_theme",
                        "linked_industries": ["Defense"],
                        "linked_sub_industries": ["Precision System"],
                        "keywords_ko": ["defense", "export"],
                        "keywords_en": ["defense export"],
                    }
                ]
            },
            universe_by_code={},
            provider=provider,
            now_provider=lambda: datetime(2026, 5, 28, 12, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=["defense_export"], include_stock_events=False)

        self.assertEqual(result["collector_mode"], "rule_based")
        self.assertEqual(result["stats"]["theme_news_count"], 1)
        self.assertEqual(result["items"][0]["affected_themes"], ["defense_export"])
        self.assertEqual(result["items"][0]["source_tier"], "major_news")

    def test_collect_builds_stock_news_and_disclosure_queue_items(self) -> None:
        provider = CallableSearchProvider(
            search_news_fn=lambda query, code, name, group_key: [
                {
                    "title": f"{name} order momentum",
                    "description": "direct stock article",
                    "published_at": "2026-05-28T10:00:00+09:00",
                    "link": f"https://news.example.com/{code}",
                    "source": "google_news_rss",
                }
            ],
            search_disclosure_fn=lambda code, name, group_key: [
                {
                    "report_nm": f"{name} supply contract",
                    "summary": "supply contract filing",
                    "rcept_dt": "20260528",
                }
            ],
        )
        collector = LongTermIssueCollector(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                    "industry": "Semiconductor",
                    "sub_industry": "Memory",
                }
            },
            provider=provider,
            now_provider=lambda: datetime(2026, 5, 28, 12, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=[], codes=["005930"], include_theme_news=False, include_stock_events=True)

        self.assertEqual(result["stats"]["stock_event_count"], 2)
        issue_titles = {item["title"] for item in result["items"]}
        self.assertIn("Samsung Electronics order momentum", issue_titles)
        self.assertIn("Samsung Electronics supply contract", issue_titles)
        by_title = {item["title"]: item for item in result["items"]}
        self.assertEqual(by_title["Samsung Electronics supply contract"]["source_tier"], "disclosure")
        self.assertEqual(by_title["Samsung Electronics supply contract"]["source_name"], "disclosure_search")
        self.assertEqual(by_title["Samsung Electronics order momentum"]["affected_codes"], ["005930"])

    def test_collect_preserves_official_disclosure_source_identity(self) -> None:
        provider = CallableSearchProvider(
            search_disclosure_fn=lambda code, name, group_key: [
                {
                    "report_nm": f"{name} business report",
                    "summary": "official filing",
                    "corp_name": name,
                    "rcept_dt": "20260528",
                    "source_name": "OpenDART",
                    "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                    "link": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                }
            ],
        )
        collector = LongTermIssueCollector(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                    "industry": "Semiconductor",
                    "sub_industry": "Memory",
                }
            },
            provider=provider,
            now_provider=lambda: datetime(2026, 5, 28, 12, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=[], codes=["005930"], include_theme_news=False, include_stock_events=True)

        disclosure_item = next(item for item in result["items"] if item["source_tier"] == "disclosure")
        self.assertEqual(disclosure_item["source_name"], "OpenDART")
        self.assertEqual(disclosure_item["source_url"], "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001")
        self.assertEqual(disclosure_item["corp_name"], "Samsung Electronics")
        self.assertEqual(disclosure_item["claim"], f"005930 {disclosure_item['title']}")
        self.assertEqual(disclosure_item["source_class"], "issuer_event")
        self.assertEqual(disclosure_item["news_topic_id"], "issuer_filing_official")
        self.assertEqual(disclosure_item["news_topic_name"], "Issuer filing / disclosure")
        self.assertIn("topic:issuer_filing_official", disclosure_item["bridge_path"])

    def test_collect_marks_domain_style_official_source_name_as_observed_readiness(self) -> None:
        provider = CallableSearchProvider(
            search_disclosure_fn=lambda code, name, group_key: [
                {
                    "report_nm": "Business Report",
                    "summary": "official filing",
                    "corp_name": name,
                    "rcept_dt": "20260528",
                    "source_name": "opendart.fss.or.kr",
                    "source_url": "",
                }
            ],
        )
        collector = LongTermIssueCollector(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                }
            },
            provider=provider,
            now_provider=lambda: datetime(2026, 5, 28, 12, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=[], codes=["005930"], include_theme_news=False, include_stock_events=True)

        readiness = result["source_readiness"]["opendart_official_disclosures"]
        disclosure_item = next(item for item in result["items"] if item["source_tier"] == "disclosure")
        self.assertEqual(disclosure_item["news_topic_id"], "issuer_filing_official")
        self.assertEqual(readiness["status"], "ready")
        self.assertTrue(readiness["enabled"])

    def test_collect_enriches_generic_disclosure_claim_with_code_and_corp_name(self) -> None:
        report_name = "Business Report"
        provider = CallableSearchProvider(
            search_disclosure_fn=lambda code, name, group_key: [
                {
                    "report_nm": report_name,
                    "summary": "official filing",
                    "corp_name": name,
                    "rcept_dt": "20260528",
                    "source_name": "OpenDART",
                    "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                    "link": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                }
            ],
        )
        collector = LongTermIssueCollector(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                    "industry": "Semiconductor",
                    "sub_industry": "Memory",
                }
            },
            provider=provider,
            now_provider=lambda: datetime(2026, 5, 28, 12, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=[], codes=["005930"], include_theme_news=False, include_stock_events=True)

        disclosure_item = next(item for item in result["items"] if item["source_tier"] == "disclosure")
        self.assertEqual(disclosure_item["title"], report_name)
        self.assertEqual(disclosure_item["claim"], f"005930 Samsung Electronics {report_name}")

    def test_google_news_provider_search_disclosures_filters_open_dart_rows_by_stock_code(self) -> None:
        provider = GoogleNewsRssProvider()
        provider.opendart_api_key = "demo-key"
        provider.now_provider = lambda: datetime(2026, 5, 28, 12, 0, tzinfo=timezone.utc)
        provider.disclosure_days_back = 7
        provider.disclosure_page_count = 50
        provider.kind_lookup_fetcher = lambda **kwargs: []
        provider.disclosure_fetcher = lambda **kwargs: [
            {
                "stock_code": "005930",
                "rcept_no": "20260528000001",
                "corp_name": "Samsung Electronics",
                "report_nm": "Business Report",
                "rcept_dt": "20260528",
            },
            {
                "stock_code": "000660",
                "rcept_no": "20260528000002",
                "report_nm": "Quarterly Report",
                "rcept_dt": "20260528",
            },
        ]

        rows = provider.search_disclosures(code="005930", name="Samsung Electronics", group_key="semiconductor")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["report_nm"], "Business Report")
        self.assertEqual(rows[0]["source_name"], "OpenDART")
        self.assertEqual(rows[0]["source_url"], "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001")
        self.assertEqual(rows[0]["rcept_dt"], "20260528")
        self.assertEqual(rows[0]["corp_name"], "Samsung Electronics")

    def test_open_dart_fetcher_reads_every_page(self) -> None:
        calls: list[int] = []

        class FakeResponse:
            def __init__(self, payload: dict) -> None:
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return json.dumps(self.payload).encode("utf-8")

        def fake_urlopen(request, timeout):
            query = parse_qs(urlparse(request.full_url).query)
            page_no = int(query["page_no"][0])
            calls.append(page_no)
            self.assertNotIn("corp_cls", query)
            return FakeResponse(
                {
                    "status": "000",
                    "page_no": page_no,
                    "total_page": 2,
                    "list": [
                        {
                            "stock_code": "005930",
                            "rcept_no": f"2026052800000{page_no}",
                            "report_nm": f"Report {page_no}",
                            "rcept_dt": "20260528",
                        }
                    ],
                }
            )

        with patch("domains.events.watchlist_event_service_application.urlopen", fake_urlopen):
            rows = GoogleNewsRssProvider._default_open_dart_fetcher(
                api_key="demo-key",
                bgn_de="20260501",
                end_de="20260528",
                page_count=100,
                timeout_sec=1,
                max_pages=5,
                raise_on_error=True,
            )

        self.assertEqual(calls, [1, 2])
        self.assertEqual([row["report_nm"] for row in rows], ["Report 1", "Report 2"])

    def test_default_stock_disclosure_search_uses_open_dart_corp_code(self) -> None:
        provider = GoogleNewsRssProvider()
        provider.opendart_api_key = "demo-key"
        provider.corp_code_fetcher = lambda **kwargs: {"005930": "00126380"}
        provider.kind_lookup_fetcher = lambda **kwargs: []
        disclosure_rows = [
            {
                "stock_code": "005930",
                "rcept_no": "20260528000001",
                "corp_name": "Samsung Electronics",
                "report_nm": "Business Report",
                "rcept_dt": "20260528",
            }
        ]

        with patch.object(
            GoogleNewsRssProvider,
            "_default_open_dart_fetcher",
            return_value=disclosure_rows,
        ) as fetch:
            rows = provider.search_disclosures(
                code="005930",
                name="Samsung Electronics",
                group_key="semiconductor",
            )

        self.assertEqual(fetch.call_args.kwargs["corp_code"], "00126380")
        self.assertEqual(rows[0]["receipt_no"], "20260528000001")

    def test_public_disclosure_payload_is_official_and_stock_scoped(self) -> None:
        payload = build_public_disclosure_payload(
            code="005930",
            name="Samsung Electronics",
            updated_at="2026-05-28T12:00:00+00:00",
            rows=[
                {
                    "stock_code": "005930",
                    "rcept_no": "20260528000001",
                    "report_nm": "Business Report",
                    "rcept_dt": "20260528",
                },
                {
                    "stock_code": "000660",
                    "rcept_no": "20260528000002",
                    "report_nm": "Quarterly Report",
                    "rcept_dt": "20260528",
                },
            ],
        )

        self.assertEqual(payload["code"], "005930")
        self.assertEqual(len(payload["disclosures"]), 1)
        self.assertEqual(payload["disclosures"][0]["category"], "정기공시")
        self.assertEqual(payload["disclosures"][0]["source"], "OpenDART")
        self.assertEqual(
            payload["disclosures"][0]["source_url"],
            "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
        )

    def test_market_wide_disclosure_export_blocks_when_any_market_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            scan_path = temp_root / "scan-snapshot.json"
            scan_path.write_text(
                json.dumps({"rows": [{"code": "005930", "name": "Samsung Electronics"}]}),
                encoding="utf-8",
            )
            market_rows = [
                [
                    {
                        "stock_code": "005930",
                        "rcept_no": "20260529000001",
                        "report_nm": "Business Report",
                        "rcept_dt": "20260529",
                    }
                ],
                [],
            ]
            with patch.object(
                GoogleNewsRssProvider,
                "_default_open_dart_fetcher",
                side_effect=market_rows,
            ):
                with self.assertRaisesRegex(RuntimeError, "returned no K rows"):
                    export_public_stock_disclosures(
                        api_key="test-key",
                        scan_path=scan_path,
                        output_root=temp_root / "disclosures",
                        selected_codes=set(),
                        days_back=30,
                        max_items=20,
                        timeout_sec=1,
                        max_pages=5,
                    )

    def test_google_news_provider_search_disclosures_includes_kind_rows_from_company_lookup(self) -> None:
        provider = GoogleNewsRssProvider()
        provider.now_provider = lambda: datetime(2026, 5, 29, 18, 0, tzinfo=timezone.utc)
        provider.kind_lookup_fetcher = lambda **kwargs: [
            {
                "repisusrtcd": "A005930",
                "comabbrv": "Samsung Electronics",
            }
        ]
        provider.kind_disclosure_fetcher = lambda **kwargs: """
        <section class="scrarea type-00">
          <table class="list type-00 tmt30">
            <tbody>
              <tr class="">
                <td class="first txc" scope="row">17</td>
                <td class="txc">2026-05-29 15:57</td>
                <td><a id="companysum" href="#companysum" title='Samsung Electronics'>Samsung Electronics</a></td>
                <td><a href="#viewer" onclick="openDisclsViewer('20260529001417','')" title='Major Shareholder Report'>Major Shareholder Report</a></td>
                <td>Kim</td>
              </tr>
            </tbody>
          </table>
        </section>
        """

        rows = provider.search_disclosures(code="005930", name="Samsung Electronics", group_key="semiconductor")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_name"], "KIND")
        self.assertEqual(rows[0]["report_nm"], "Major Shareholder Report")
        self.assertEqual(rows[0]["source_url"], "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260529001417")
        self.assertEqual(rows[0]["published_at"], "2026-05-29T15:57:00+09:00")

    def test_google_news_provider_search_disclosures_merges_open_dart_and_kind_official_rows(self) -> None:
        provider = GoogleNewsRssProvider()
        provider.opendart_api_key = "demo-key"
        provider.now_provider = lambda: datetime(2026, 5, 29, 18, 0, tzinfo=timezone.utc)
        provider.disclosure_fetcher = lambda **kwargs: [
            {
                "stock_code": "005930",
                "rcept_no": "20260529000001",
                "report_nm": "Business Report",
                "rcept_dt": "20260529",
            }
        ]
        provider.kind_lookup_fetcher = lambda **kwargs: [
            {
                "repisusrtcd": "A005930",
                "comabbrv": "Samsung Electronics",
            }
        ]
        provider.kind_disclosure_fetcher = lambda **kwargs: """
        <tr class="">
          <td class="first txc" scope="row">17</td>
          <td class="txc">2026-05-29 15:57</td>
          <td><a id="companysum" href="#companysum" title='Samsung Electronics'>Samsung Electronics</a></td>
          <td><a href="#viewer" onclick="openDisclsViewer('20260529001417','')" title='Major Shareholder Report'>Major Shareholder Report</a></td>
          <td>Kim</td>
        </tr>
        """

        rows = provider.search_disclosures(code="005930", name="Samsung Electronics", group_key="semiconductor")

        self.assertEqual(len(rows), 2)
        by_source = {row["source_name"]: row for row in rows}
        self.assertIn("OpenDART", by_source)
        self.assertIn("KIND", by_source)

    def test_collect_preserves_kind_disclosure_source_identity(self) -> None:
        provider = CallableSearchProvider(
            search_disclosure_fn=lambda code, name, group_key: [
                {
                    "report_nm": f"{name} exchange notice",
                    "summary": "KIND filing",
                    "published_at": "2026-05-29T15:57:00+09:00",
                    "source_name": "KIND",
                    "source_url": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260529001417",
                    "link": "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260529001417",
                }
            ],
        )
        collector = LongTermIssueCollector(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                    "industry": "Semiconductor",
                    "sub_industry": "Memory",
                }
            },
            provider=provider,
            now_provider=lambda: datetime(2026, 5, 29, 18, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=[], codes=["005930"], include_theme_news=False, include_stock_events=True)

        disclosure_item = next(item for item in result["items"] if item["source_tier"] == "disclosure")
        self.assertEqual(disclosure_item["source_name"], "KIND")
        self.assertEqual(disclosure_item["source_url"], "https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20260529001417")
        self.assertEqual(disclosure_item["source_class"], "issuer_event")
        self.assertEqual(disclosure_item["news_topic_id"], "issuer_notice_official")
        self.assertEqual(disclosure_item["news_topic_name"], "Issuer notice / exchange disclosure")
        self.assertIn("topic:issuer_notice_official", disclosure_item["bridge_path"])

    def test_collect_reports_disclosure_source_readiness_for_stock_events(self) -> None:
        provider = CallableSearchProvider()
        collector = LongTermIssueCollector(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                    "industry": "Semiconductor",
                    "sub_industry": "Memory",
                }
            },
            provider=provider,
            now_provider=lambda: datetime(2026, 6, 1, 12, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=[], codes=["005930"], include_theme_news=False, include_stock_events=True)

        readiness = result["source_readiness"]
        self.assertTrue(readiness["kind_exchange_disclosures"]["enabled"])
        self.assertEqual(readiness["kind_exchange_disclosures"]["topic_key"], "issuer_notice_official")
        self.assertEqual(readiness["opendart_official_disclosures"]["status"], "missing_api_key")
        self.assertFalse(readiness["opendart_official_disclosures"]["enabled"])
        self.assertEqual(readiness["opendart_official_disclosures"]["topic_key"], "issuer_filing_official")

    def test_collect_marks_opendart_readiness_ready_when_filing_rows_are_observed(self) -> None:
        provider = CallableSearchProvider(
            search_disclosure_fn=lambda code, name, group_key: [
                {
                    "report_nm": "Business Report",
                    "summary": "official filing",
                    "corp_name": name,
                    "rcept_dt": "20260528",
                    "source_name": "OpenDART",
                    "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                    "link": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260528000001",
                }
            ]
        )
        collector = LongTermIssueCollector(
            theme_taxonomy={"themes": []},
            universe_by_code={
                "005930": {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                    "industry": "Semiconductor",
                    "sub_industry": "Memory",
                }
            },
            provider=provider,
            now_provider=lambda: datetime(2026, 6, 1, 12, 0, tzinfo=KST),
        )

        result = collector.collect(theme_ids=[], codes=["005930"], include_theme_news=False, include_stock_events=True)

        readiness = result["source_readiness"]["opendart_official_disclosures"]
        self.assertTrue(readiness["enabled"])
        self.assertEqual(readiness["status"], "ready")
        self.assertEqual(readiness["topic_key"], "issuer_filing_official")
        self.assertIn("observed", readiness["message"].lower())


if __name__ == "__main__":
    unittest.main()
