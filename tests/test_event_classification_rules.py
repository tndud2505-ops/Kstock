from __future__ import annotations

import unittest

from domains.events.event_classifier_domain import classify_event_text
from domains.events.event_summary_domain import build_event_items, build_stock_event_payload
from domains.events.watchlist_event_service_application import StockEventRequest, build_stock_event_payload_from_provider


class _CachedPayloadStore:
    def __init__(self, payload):
        self._payload = payload

    def get(self, code: str, max_age_minutes: int = 30):
        return self._payload


class EventClassificationRulesTest(unittest.TestCase):
    def test_ccbs_headline_is_not_misclassified_as_convertible(self) -> None:
        result = classify_event_text("CCBS \uc778\ubb3c\ud3ec\ucee4\uc2a4 \uad6c\uc790\uc2e0 \ucfe0\ucfe0\ud640\ub529\uc2a4 \ud68c\uc7a5")
        self.assertNotEqual(result["event_type"], "convertible")

    def test_market_notice_and_ownership_report_are_downgraded_from_generic_noise(self) -> None:
        market_notice = classify_event_text(
            "\uc8fc\uc2dd\uc120\ubb3c\u318d\uc8fc\uc2dd\uc635\uc158 2\ub2e8\uacc4 \uac00\uaca9\uc81c\ud55c\ud3ed \ud655\ub300\uc694\uac74 \ub3c4\ub2ec(\ud558\ub77d)"
        )
        ownership_report = classify_event_text("\uc784\uc6d0\u318d\uc8fc\uc694\uc8fc\uc8fc\ud2b9\uc815\uc99d\uad8c\ub4f1\uc18c\uc720\uc0c1\ud669\ubcf4\uace0\uc11c")

        self.assertEqual(market_notice["event_type"], "market_notice")
        self.assertLessEqual(int(market_notice["severity"]), 5)
        self.assertEqual(ownership_report["event_type"], "ownership_report")
        self.assertLessEqual(int(ownership_report["severity"]), 8)

    def test_real_other_patterns_are_reclassified_into_context_or_noise(self) -> None:
        earnings_watch = classify_event_text(
            "\ub9c8\uc774\ud06c\ub860 \uae09\ub77d\uc5d0 \ubc18\ub3c4\uccb4\u682a \ucd9c\ub801 \ub2e4\uc74c\uc8fc \uc0bc\uc131\uc804\uc790 \uc2e4\uc801\uc5d0 \uc3e0\ub9b0 \ub208"
        )
        analyst_note = classify_event_text(
            "[\uc138\uc544\ubca0\uc2a4\ud2f8\uc9c0\uc8fc] \ucca0\uac15 \ubcf8\uc5c5 \ud68c\ubcf5\uacfc \ud310\uac00 \uc778\uc0c1, \uc138\uc544\ubca0\uc2a4\ud2f8\uc9c0\uc8fc \uc2e4\uc801 \ubc18\ub4f1 \uad6c\uac04 \uc9c4\uc785"
        )
        insider_buying = classify_event_text(
            "[\uae40\uad11\ud604\uc758 \uae30\uc5c5\uc0b4\ub871] \uc2a4\ub9e5 \uacbd\uc601\uad8c \ub193\uace0 \uad00\ub9dd \uc911\uc778 SNT \ubc18\uba74 \ud604\uacbd\uc601\uc9c4\uc740 \uacc4\uc18d \uc9c0\ubd84 \ub9e4\uc785\uc911"
        )
        sustainability = classify_event_text(
            "[ESG \uacf5\uc2dc \ub9b4\ub808\uc774] \uc9c0\uc18d\uac00\ub2a5\uacbd\uc601\ubcf4\uace0\uc11c \uacf5\uac1c \uc787\ub530\ub77c \ud0c4\uc18c\uc911\ub9bd\u318d\ubbf8\ub798\uc0ac\uc5c5 \uc804\ub7b5 \ub2f4\uc544"
        )
        report_brief = classify_event_text(
            "[\ub9ac\ud3ec\ud2b8 \ube0c\ub9ac\ud551] NAVER, '2Q26 Preview: \uc2e4\uc801\uc740 \uc9c0\uadf9\ud788 \ubb34\ub09c, \ud575\uc2ec\uc740 AI Factory' \ubaa9\ud45c\uac00 330,000\uc6d0"
        )
        penalty = classify_event_text("\ubc8c\uae08\ub4f1\uc758\ubd80\uacfc(\uc790\ud68c\uc0ac\uc758 \uc8fc\uc694\uacbd\uc601\uc0ac\ud56d)")

        self.assertEqual(earnings_watch["event_type"], "earnings_watch")
        self.assertEqual(analyst_note["event_type"], "analyst_note")
        self.assertEqual(insider_buying["event_type"], "insider_buying")
        self.assertEqual(sustainability["event_type"], "sustainability_report")
        self.assertEqual(report_brief["event_type"], "analyst_note")
        self.assertEqual(penalty["event_type"], "legal_issue")

    def test_event_items_sort_by_severity_then_recency(self) -> None:
        items = build_event_items(
            code="005930",
            name="\uc0bc\uc131\uc804\uc790",
            disclosure_items=[
                {"report_nm": "\uc784\uc6d0\u318d\uc8fc\uc694\uc8fc\uc8fc\ud2b9\uc815\uc99d\uad8c\ub4f1\uc18c\uc720\uc0c1\ud669\ubcf4\uace0\uc11c", "rcept_dt": "20260701"},
            ],
            news_items=[
                {"title": "\uc0bc\uc131\uc804\uc790 \ubaa9\ud45c\uac00 \ud558\ud5a5", "published_at": "2026-07-02T08:00:00+09:00"},
                {"title": "\uc0bc\uc131\uc804\uc790 \ubaa9\ud45c\uac00 \ud558\ud5a5", "published_at": "2026-06-30T08:00:00+09:00"},
            ],
        )

        self.assertEqual(items[0]["event_type"], "earnings_cut")
        self.assertEqual(items[0]["published_at"], "2026-07-02T08:00:00+09:00")

    def test_payload_exposes_actionable_context_and_noise_signal_levels(self) -> None:
        actionable = build_stock_event_payload(
            code="000660",
            name="SK hynix",
            disclosure_items=[{"report_nm": "\uc720\uc0c1\uc99d\uc790\uacb0\uc815", "rcept_dt": "20260702"}],
        )
        context = build_stock_event_payload(
            code="005930",
            name="Samsung Electronics",
            news_items=[
                {
                    "title": "\ub9c8\uc774\ud06c\ub860 \uae09\ub77d\uc5d0 \ubc18\ub3c4\uccb4\u682a \ucd9c\ub801 \ub2e4\uc74c\uc8fc \uc0bc\uc131\uc804\uc790 \uc2e4\uc801\uc5d0 \uc3e0\ub9b0 \ub208",
                    "published_at": "2026-07-02T09:00:00+09:00",
                }
            ],
        )
        noise = build_stock_event_payload(
            code="005930",
            name="Samsung Electronics",
            disclosure_items=[
                {
                    "report_nm": "\uc8fc\uc2dd\uc120\ubb3c\u318d\uc8fc\uc2dd\uc635\uc158 2\ub2e8\uacc4 \uac00\uaca9\uc81c\ud55c\ud3ed \ud655\ub300\uc694\uac74 \ub3c4\ub2ec(\ud558\ub77d)",
                    "rcept_dt": "20260702",
                }
            ],
        )

        self.assertEqual(actionable["event_signal_level"], "actionable")
        self.assertEqual(actionable["direct_events"][0]["signal_level"], "actionable")
        self.assertEqual(context["event_signal_level"], "context")
        self.assertEqual(context["direct_events"][0]["signal_level"], "context")
        self.assertEqual(noise["event_signal_level"], "noise")
        self.assertEqual(noise["direct_events"][0]["signal_level"], "noise")

    def test_cached_payload_normalization_keeps_highest_signal_across_scopes(self) -> None:
        payload = {
            "code": "005930",
            "name": "Samsung Electronics",
            "direct_events": [
                {
                    "source": "disclosure",
                    "title": "\uc784\uc6d0\u318d\uc8fc\uc694\uc8fc\uc8fc\ud2b9\uc815\uc99d\uad8c\ub4f1\uc18c\uc720\uc0c1\ud669\ubcf4\uace0\uc11c",
                    "summary": "",
                    "published_at": "20260701",
                }
            ],
            "sector_events": [
                {
                    "source": "news",
                    "title": "\ubc18\ub3c4\uccb4 \uc0dd\uc0b0\uc911\ub2e8",
                    "summary": "",
                    "published_at": "2026-07-02T09:00:00+09:00",
                }
            ],
            "macro_events": [],
            "top_risks": [],
            "top_catalysts": [],
            "total_events": 2,
        }

        normalized = build_stock_event_payload_from_provider(
            StockEventRequest(code="005930", name="Samsung Electronics", group_key="semiconductor"),
            provider=object(),
            cache_store=_CachedPayloadStore(payload),
        )

        self.assertEqual(normalized["event_signal_level"], "actionable")
        self.assertEqual(normalized["event_direction"], "negative")


if __name__ == "__main__":
    unittest.main()
