# Validation Result

- Date: 2026-07-03
- Task: News MVP classification evaluation and follow-up direction capture
- Scope:
  - verify the operator-first news/event MVP on real watchlist data
  - confirm the current implementation is request-time watchlist/stock-detail
    enrichment, not a prebuilt market-wide news index
  - preserve the follow-up direction that public/AdSense-style news should be
    revisited as a static/precomputed surface instead of a user-personalized
    dynamic watchlist feed
- Commands run:
  - `.\.venv\Scripts\python.exe -m unittest tests.test_event_classification_rules tests.test_public_api_contract.PublicApiContractTest.test_public_stock_detail_preserves_event_payload_fields tests.test_shared_public_ui_contract.SharedPublicUiContractTest.test_public_scanner_and_chart_contracts_expose_ma120_and_foreign_avg tests.test_shared_public_ui_contract.SharedPublicUiContractTest.test_public_stock_detail_has_mobile_compact_contract`
  - `npm run build` in `KIWOMWEB`
  - `npm run build` in `public-web`
  - `.\.venv\Scripts\python.exe .\scripts\evaluate_news_classification.py --user-id default --max-age-minutes 30 --sample-limit 10`
- Result:
  - tests passed: `9 OK`
  - `KIWOMWEB` build passed
  - `public-web` build passed
  - current live watchlist evaluation sample:
    - `watchlist_total=11`
    - `rows_with_events=10`
    - `actionable=3`
    - `context=7`
    - `noise=0`
    - `non_noise_share_pct=100.0`
  - current top-event mix after rule tuning:
    - `analyst_note=3`
    - `capacity_or_launch=2`
    - `legal_issue=2`
    - `earnings_watch=1`
    - `dilution=1`
    - `insider_buying=1`
  - confirmed architecture fact:
    - current news/event flow is per-stock request-time fetch + per-code cache
    - it is not a full-market pre-collected news database with later reverse
      mapping
- Why this result is worth saving:
  - it preserves the exact point where the news MVP became practically usable
    on live watchlist names instead of only "data attached"
  - it also records the critical product boundary for future sessions:
    operator/watchlist dynamic enrichment succeeded, but public news should be
    revisited through a static/precomputed publishing path
- Remaining risk:
  - the measured sample is still small and may overstate broad-universe quality
  - some titles still depend on heuristic classification rather than richer
    article-body parsing or a market-wide collector
  - public/AdSense suitability is still unresolved for dynamic watchlist-style
    rendering
- Related files:
  - `domains/events/event_rules_domain.py`
  - `domains/events/event_summary_domain.py`
  - `domains/events/watchlist_event_service_application.py`
  - `platform/api/api_server.py`
  - `scripts/evaluate_news_classification.py`
  - `docs/strategy_reviews/2026-07-02-news-classification-evaluation.md`
  - `docs/decision_history/2026-07.md`
