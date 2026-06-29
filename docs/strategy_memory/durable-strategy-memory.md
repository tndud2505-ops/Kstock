# Durable Strategy Memory

## Strategy Memory

### Active Market Regime Notes

- None recorded yet.

### Durable Strategy Lessons

- Rule or lesson: A bullish scan candidate is not a buy setup unless the trade
  plan has a complete supported setup with entry, stop, target, and execution
  status.
- Evidence: On 2026-05-21, strategy review found current autotrade candidates
  where `trade_setup=none` still showed `execution_status=now`; order/risk
  gates blocked them later, but the strategy label itself was misleading.
- Confidence: High for avoiding false "now" signals; unrelated to alpha edge.
- Suggested response: Keep unsupported bullish candidates watch-only, and test
  that setup-less plans remain `avoid/wait`.
- First seen: 2026-05-21
- Last confirmed: 2026-05-21

- Rule or lesson: Rebound is the riskiest current long setup and should not be
  executed fresh when ATR or MA20 extension is high.
- Evidence: On 2026-05-21, fixed-fixture replay after tightening still showed
  rebound carrying many losses: `024720` rebound average R was -0.2498, while
  breakout samples were fewer but stronger in `033780` and `015360`.
- Confidence: Medium; fixture coverage is small, but the failure mode is
  consistent with rebound setups failing quickly.
- Suggested response: Treat high-volatility or extended rebound as watch-only,
  and prefer pullback/breakout candidates when other readiness checks are equal.
- First seen: 2026-05-21
- Last confirmed: 2026-05-21

- Rule or lesson: The current preclose logic is a constrained pullback-entry
  exception, not a broad "buy tomorrow risers at the close" strategy.
- Evidence: On 2026-05-21, code review confirmed that preclose entry requires
  `preclose_entry_ready`, `trade_setup=pullback`, the 14:40-15:20 KST window,
  price near the entry pocket, distance from stop, CTX below 50, and market
  risk-off below the threshold.
- Confidence: High for current code behavior; low for next-day alpha until
  gap/follow-through outcomes are reviewed.
- Suggested response: Before using the preclose idea live, refresh the scan near
  the preclose window and treat only gated pullback entries as eligible. The
  runtime now attempts a stale-scan refresh after sell monitoring and before
  real buy evaluation when the buy window is open, and also treats preclose
  candidate snapshots older than the preclose freshness limit as refreshable.
- First seen: 2026-05-21
- Last confirmed: 2026-05-21

- Rule or lesson: The current "opening" behavior is an intraday timing/risk
  rule, not a separate open-drive buy strategy.
- Evidence: On 2026-05-21, code review found the 09:15-15:20 KST new-buy
  window and a trailing-stop opening phase until 10:00 KST, but no standalone
  opening buy-alpha branch in the inspected recommendation/execution paths.
- Confidence: High for current code behavior.
- Suggested response: Do not describe opening buys as a separate proven
  strategy unless a new tested opening-follow-through module is added.
- First seen: 2026-05-21
- Last confirmed: 2026-05-21

### Repeated Execution Blockers

- Rule or lesson: Autonomous review evidence is not trustworthy unless cache
  artifacts parse cleanly and account/position percentage fields agree on
  scale.
- Evidence: On 2026-05-21 the review already flagged malformed/mojibake cache
  evidence and contradictory synthetic fills. On 2026-05-27 `positions.json`
  still emitted impossible `unrealized_pct` values. On 2026-05-28 PowerShell
  `ConvertFrom-Json` failed on `orders.json`, `positions.json`, and
  `autotrade_state.json`, while `autotrade_state.account_snapshot.holdings`
  showed scaled percent values like `486.0` and `483.0` where `positions.json`
  still showed decimal-like values near `5.08`.
- Confidence: High for review integrity and contract safety; unrelated to alpha
  edge.
- Suggested response: Add parse-safe cache validation and treat malformed cache
  artifacts or mismatched percent fields as untrusted review evidence until the
  serializer/contract path is fixed.
- First seen: 2026-05-21
- Last confirmed: 2026-05-28

- Rule or lesson: Actionable candidates still are not executable unless the
  external Gateway snapshot is fresh enough for broker preview.
- Evidence: On 2026-05-27 at 09:21 KST, `autotrade_decision.jsonl` recorded
  `actionable_count=9` with several `preflight_ready=true` candidates, but
  `orders.json` logged eight same-minute `BUY` records as `PREVIEW_BLOCKED`
  with blocker `gateway snapshot is stale`, and no same-minute buy fills
  followed.
- Confidence: High for execution-safety interpretation; unrelated to alpha
  edge.
- Suggested response: In UI and post-market review, show Gateway snapshot
  freshness beside actionable counts and do not treat actionable candidates as
  executable while the external Gateway freshness gate is stale.
- First seen: 2026-05-27
- Last confirmed: 2026-05-27

- Rule or lesson: Raw `execution_status=now` counts are not enough to claim
  real buy opportunity; runtime preflight can still collapse the actionable
  set to zero.
- Evidence: On 2026-05-21, reviewed live decision traces during `RUNNING`
  cycles from 09:17-09:25 KST still showed `actionable_count=0`,
  `buy_actions=0`, and `sell_actions=0`, while top names such as `037760`,
  `002900`, and `008060` still appeared with `execution_status=now` but
  `preflight_ready=false`.
- Confidence: High for operator interpretation; unrelated to alpha edge.
- Suggested response: In UI and post-market review, prioritize actionable
  counts, preflight blockers, and watch reasons over raw `now` candidate
  counts before concluding the engine missed trades.
- First seen: 2026-05-21
- Last confirmed: 2026-05-21

- Rule or lesson: Autotrade candidate snapshots must preserve defensive context
  fields (`context_weakening_score`, leader/breadth/market scores, and
  `preclose_entry_score`) through the WebShell runtime path.
- Evidence: On 2026-05-19, backend tests showed the AnalysisGateway path carried
  CTX fields, but `platform/api/web_shell_service.py` initially dropped them and
  could promote a context-weakening `wait` candidate to runtime `now` based only
  on price.
- Confidence: High for contract safety; strategy edge remains unproven.
- Suggested response: Add/keep contract tests before changing autotrade
  candidate serialization, watch levels, or runtime execution-status promotion.
- First seen: 2026-05-19
- Last confirmed: 2026-05-19

- Rule or lesson: Do not treat a paused engine with disconnected account
  readiness and stale scan data as ready for next-session real trading, even if
  strategy unit tests pass.
- Evidence: On 2026-05-19, `cache/autotrade_state.json` reported
  `engine_state=PAUSED`, `account_snapshot.connected=false`,
  `financial_snapshot_ready=false`, source scan from 2026-05-18 07:25:58 KST,
  and `last_snapshot_refresh_due=true`.
- Confidence: High for operational readiness; unrelated to market edge.
- Suggested response: Require same-day scan freshness, ready account overview,
  and fresh live holdings/open-order sync before starting real autotrade.
- First seen: 2026-05-19
- Last confirmed: 2026-05-19

- Rule or lesson: Runtime group context should be a bounded live brake, not a
  full-market always-on score.
- Evidence: On 2026-05-19, the user correctly rejected stale snapshot CTX as a
  practical intraday decision input. The safer implementation used only
  dynamic relevant groups (positions, pending buys, live candidates, group
  samples, market proxies), kept positive alignment weak, and made negative
  alignment the stronger runtime action.
- Confidence: Medium-high for execution safety; profitability still needs
  outcome review.
- Suggested response: Keep live group overlay buy-side only, neutralize it when
  live quotes are absent, and review skipped-buy / false-negative cases before
  widening scope.
- First seen: 2026-05-19
- Last confirmed: 2026-05-19

- Rule or lesson: Scaling the account size needs explicit risk-profile review,
  not only bigger cash input.
- Evidence: On 2026-05-19, code review found that capital above 40m KRW uses
  the generic `default` profile, daily/new-buy gates rely heavily on realized
  PnL, stop/target handling is loop-based, and current group exposure counts
  positions without projecting same-cycle pending buys.
- Confidence: Medium-high for code behavior; final sizing policy still needs a
  user-approved decision.
- Suggested response: Keep the new `seed_50m`, unrealized drawdown blocker,
  pending-order-aware group exposure, and missing-current-price sell visibility
  in place while collecting evidence. Do not treat this as broker-native
  protection or proven 50m profitability.
- First seen: 2026-05-19
- Last confirmed: 2026-05-19

### Sector Leadership Notes

- None recorded yet.

### Open Hypotheses

- Context weakening may be useful as a defensive filter for late chase entries,
  but it should remain a wait/reduce-size signal until live VWAP, leader, group
  breadth, and market breadth evidence proves stronger execution value.
- Runtime live group breakdown may improve buy safety more through avoided bad
  entries than through positive signal chasing, but this needs skipped-buy and
  follow-through review to confirm.
- Preclose entry scoring may benefit from sector/leader weakness dampening, but
  it needs next-session gap and follow-through review before being treated as a
  durable edge.

### Human Review Candidates

- Review why cache evidence files can become malformed/unparseable and why
  duplicate synthetic fills can contradict `positions.json`; this blocks
  automated review and weakens contract trust.
- Decide whether future context-weakening escalation should remain warning/wait
  only or become an autotrade block after evidence review.
- Decide whether a 50,000,000 KRW seed needs a named capital profile and tests
  instead of relying on the generic default profile above 40m.
- Review whether the AI governance docs and global `kiwom-project-operator`
  skill are practical after several real feature/review tasks.
- Review whether `docs/strategy_memory/strategy-catalog.md` stays accurate
  after future strategy and autotrade changes.

### Review Update Contract

When this file is updated, prefer entries in this structure:

- Rule or lesson:
- Evidence:
- Confidence:
- Suggested response:
- First seen:
- Last confirmed:
