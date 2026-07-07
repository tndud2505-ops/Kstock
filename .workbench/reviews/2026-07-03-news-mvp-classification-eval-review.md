# Review

## Change Summary

The current news MVP proved useful in the operator flow after real-data tuning.
The important boundary is now explicit: this is a stock-request/watchlist-driven
dynamic enrichment layer, not a public-ready news publishing system.

## Risk

If a future session treats the current watchlist/event flow as already suitable
for AdSense/public news pages, it could build the wrong surface on top of a
user-personalized runtime path. That would mix operator usefulness with public
publishing needs and likely create a weak or unstable public product.

## Validation

- `.\.venv\Scripts\python.exe -m unittest tests.test_event_classification_rules tests.test_public_api_contract.PublicApiContractTest.test_public_stock_detail_preserves_event_payload_fields tests.test_shared_public_ui_contract.SharedPublicUiContractTest.test_public_scanner_and_chart_contracts_expose_ma120_and_foreign_avg tests.test_shared_public_ui_contract.SharedPublicUiContractTest.test_public_stock_detail_has_mobile_compact_contract`
- `npm run build` in `KIWOMWEB`
- `npm run build` in `public-web`
- `.\.venv\Scripts\python.exe .\scripts\evaluate_news_classification.py --user-id default --max-age-minutes 30 --sample-limit 10`

## Missing Tests

- no broad-universe benchmark yet beyond the current watchlist sample
- no static-public snapshot/export harness yet for stock news summaries
- no browser capture yet proving how a public static stock-news page should be
  rendered for AdSense-safe consumption

## Rollback Point

If later evidence shows the added rule families overfit the small watchlist
sample, revert the narrow classifier additions in:

- `domains/events/event_rules_domain.py`
- `domains/events/event_summary_domain.py`

The operator UI surface can remain while the classification policy is retuned.

## Follow-Up Candidate

- next news/public phase should start from a static or precomputed stock-summary
  publication path, not from the current personalized watchlist request flow
