from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from domains.events.watchlist_event_service_application import CallableSearchProvider, GoogleNewsRssProvider
from domains.longterm.issue_collection_application import LongTermIssueCollector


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
