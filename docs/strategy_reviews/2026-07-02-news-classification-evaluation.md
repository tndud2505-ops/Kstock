# 2026-07-02 News Classification Evaluation

## Goal

- Check whether real recent news/disclosure items are being classified in a
  way that helps actual operator judgment.
- Focus on live recent payloads, not mock examples.

## Evidence Source

- Existing live operator route:
  - `http://127.0.0.1:8000/api/watchlist/default/issues?max_age_minutes=30`
- Current local rule engine:
  - `domains/events/event_rules_domain.py`
  - `domains/events/event_classifier_domain.py`
  - `domains/events/event_summary_domain.py`
  - `domains/events/watchlist_event_service_application.py`

## Main Findings

### 1. Real bug found and fixed: `CCBS` was misclassified as `CB`

- Before:
  - `CCBS 인물포커스 구자신 쿠쿠홀딩스 회장`
  - classified as `convertible`
  - summary became `잠재 희석 이벤트 확인. 오버행 가능성 점검 필요.`
- Cause:
  - rule used raw `CB` substring matching
- Fix:
  - changed to word-boundary matching: `\bCB\b`, `\bBW\b`
- Result:
  - the same real headline no longer becomes a false dilution signal

### 2. Low-value exchange notices were dominating top-event summaries

- Example:
  - Samsung payload surfaced
    `주식선물ㆍ주식옵션 2단계 가격제한폭 확대요건 도달(하락)`
- Problem:
  - it was treated as generic `other`
  - it could dominate the stock detail summary without being truly useful for
    stock judgment
- Fix:
  - added `market_notice` low-severity classification
- Result:
  - summary is now explicitly downgraded to:
    `시장 안내 성격 공시 확인. 직접 매매 판단 신호로는 약함.`

### 3. Routine ownership reports needed to stop acting like meaningful events

- Example:
  - `임원ㆍ주요주주특정증권등소유상황보고서`
- Problem:
  - previously fell into generic `other`, which left noise mixed with useful
    events
- Fix:
  - added `ownership_report` low-severity classification
- Result:
  - routine disclosure noise is now separated from stronger signals

### 4. High-signal negative events still survive correctly

- Example:
  - `SK하이닉스 / 유상증자결정`
- Before:
  - `dilution`
- After:
  - still `dilution`
- Verdict:
  - the tuning removed noise without weakening an actually important negative
    signal

## Sample Before / After

### `000660` `SK하이닉스`

- Before top type: `dilution`
- After top type: `dilution`
- After summary:
  - `희석 가능성 이벤트 확인. 단기 수급 부담 가능성.`
- Verdict:
  - good, still practically useful

### `192400` `쿠쿠홀딩스`

- Before top type: `convertible`
- After top type: `other`
- After summary:
  - `관련 이벤트 확인. 추가 확인 필요.`
- Verdict:
  - false positive removed

### `005930` `삼성전자`

- Cached/live stock detail after reclassification:
  - top type: `market_notice`
  - summary:
    `시장 안내 성격 공시 확인. 직접 매매 판단 신호로는 약함.`
  - severity: `15`
- Verdict:
  - still not a strong actionable signal, but now it is clearly labeled as
    weak/noisy instead of pretending to be important

## Practical Verdict

- Current state is materially better than the initial MVP.
- We now have:
  - one real false-positive class removed
  - one major noise disclosure family downgraded
  - one routine ownership disclosure family downgraded
  - live severe negative signals still preserved
- This means the news layer is no longer just “data attached”; it is starting
  to become operator-usable.

## Repeatable Evaluation Command

- Added:
  - `scripts/evaluate_news_classification.py`
- Example:
  - `.\.venv\Scripts\python.exe .\scripts\evaluate_news_classification.py --user-id default --max-age-minutes 30 --sample-limit 3`

## Latest Measured Snapshot

- Current watchlist sample:
  - `watchlist_total=11`
  - `rows_with_events=10`
  - `non_noise_share_pct=40.0`
- Signal-level mix:
  - `actionable=2`
  - `context=2`
  - `noise=6`
- Dominant top-event types:
  - `other=6`
  - `capacity_or_launch=2`
  - `dilution=1`
  - `legal_issue=1`
- Meaning:
  - strong or usable context exists for a minority of names
  - the main next bottleneck is still `other` overuse, not data attachment

## Second Tuning Pass Result

- Added another live-data pass for the biggest `other` leftovers:
  - `earnings_watch`
  - `analyst_note`
  - `insider_buying`
  - `sustainability_report`
  - `legal_issue` expansion for `벌금등의부과`
- Re-ran:
  - `.\.venv\Scripts\python.exe .\scripts\evaluate_news_classification.py --user-id default --max-age-minutes 30 --sample-limit 10`
- New measured snapshot:
  - `watchlist_total=11`
  - `rows_with_events=10`
  - `non_noise_share_pct=100.0`
  - `actionable=3`
  - `context=7`
  - `noise=0`
- Top-event mix after the second pass:
  - `analyst_note=3`
  - `capacity_or_launch=2`
  - `legal_issue=2`
  - `earnings_watch=1`
  - `dilution=1`
  - `insider_buying=1`
- Practical meaning:
  - the current small watchlist sample no longer collapses into generic `other`
  - stock-detail/watchlist now surface a concrete reason lane for every
    event-carrying name in the sample
- Important caution:
  - this does **not** prove the classifier is solved
  - the improvement comes from a small real sample and partially from
    prioritizing stronger older report/disclosure context over weaker newer
    generic headlines
  - that behavior is useful for operator review, but it may overstate
    classification confidence on broader universes

## Remaining Gaps

- The default watchlist sample no longer falls into `other`, but broader
  coverage is still shallow outside the tuned headline families.
- Some positive/negative investment-relevant categories are not separated yet:
  - analyst note direction split (`positive` vs `negative`) is still shallow
  - guidance raise vs guidance cut
  - ADR / overseas listing / DR issuance
  - major capex / plant / investment plan vs generic company PR
- Old cached payloads can still contain degraded title text from earlier runs,
  even though summaries are now normalized.

## Recommended Next Step

1. Add a second tuning pass for the biggest `other` buckets seen in live data.
2. Separate “strong actionable” vs “weak context” in UI, not just positive vs
   negative.
3. Optionally add a small evaluation script that scores:
   - `% strong-signal`
   - `% weak-context`
   - `% generic-other`
   - false-positive examples flagged for review
