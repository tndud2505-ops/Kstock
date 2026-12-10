# Four-factor public surface and engine review

Review evidence: 2026-09-09 KST, approximately07:22–07:32.
Source: `6ae39db5e5fd65fae94ad717402215c182cdd61d`.

## Verdict

The deployment exists and the server consumes the sealed four-factor profile,
but **the public UI is not consistently migrated**. Earlier complete-UI claims
were too broad: the checks covered the relationship/anomaly pages, settings and
simulation removal, but missed the active full-chart detail and custom-score
parity. Do not use a passing `/rs` table or simulation404 as proof of all surfaces.

The user requested a review of every relevant page and delegated the bounded
weight decision/normal engine operation without further preference questions.
This turn reviewed UI only; no frontend implementation or redeployment occurred.

## Confirmed priority defects

1. **Public ATR identity is lost, changing quality on entry to custom mode.**
   Production013580 has ATR4.9788, `atr_definition=null`, volume1.209 and server
   quality44.66. `public-web/src/api/staticFallback.ts:306` rejects unversioned
   ATR by setting it to null. `ui-shared/utils/userScore.ts:133` then renormalizes
   over observed quality inputs, leaving volume alone. In an isolated browser,
   changing only lead/lag weight50→100 changes displayed quality44.7→99.3 while
   the quality weights remain55/45. This is not an ATR percentage-unit error:
   the input was dropped by its identity guard. Repair the producer/transport
   contract; do not remove the guard or label unverified historical ATR as valid.

2. **Active detail uses the wrong chart score and omits trend.**
   `public-web/src/pages/public/PublicStockFullChartView.tsx:410` labels
   `detail.pattern_score` as chart type. Production013580 shows64.2 there while
   the scanner's real chart-type score is85.0. The active detail has no separate
   trend91.25 row, and calls quality “stability” with old moving-average help.
   `ui-shared/adapters/publicReadModels.ts:425` also drops the new factor fields
   during detail normalization. The unused `PublicStockDetailWorkspace` is not
   proof of what the active full-chart route renders.

3. **Desktop scanner omits the trend column and sort header.**
   Its total tooltip and mobile component summary contain trend, but the desktop
   columns do not (`ScannerPage.tsx:1684`). The user's screenshot is accurate.

4. **Custom settings do not share one effective score across surfaces.**
   In the same isolated browser,013580 changes scanner total78.0→80.0 with
   lead/lag100%, while the detail still shows78.0. Detail total uses stored data,
   whereas its anomaly deduction can use current browser settings. Consequently
   the displayed total and components can be based on different settings.

5. **Displayed custom values differ from filter/sort inputs.**
   Scanner quality cells use `computeUserQualityScore`, but quality sorting and
   numeric rules use raw `row.quality_score`. Total numeric rules use the
   baseline display-total map, not the visible custom-score map
   (`ScannerPage.tsx:973`). This affects browser ranking/filtering, not server
   execution. Define and use one explicit effective browser score basis.

6. **Legacy quality preferences retain hidden keys.**
   `isWeightMap` checks required keys but not extra keys; `userScore.ts:216`
   retains the entire old quality object. Hidden gap20/gap60 weights can survive
   while settings render only ATR/volume and rebalance all object keys. This is
   conditional on old saved preferences; it was confirmed in source, not seeded
   into the user's browser.

7. **Methodology/help mixes old and new meanings.**
   Live “chart-type score” help describes confidence within a type, although the
   new score is a type lookup. “Rising-flow score” help calls legacy compound
   pattern scoring the new chart-type score. The total/four-weight explanation
   is new, but individual trend/sort help and old preset/storage instructions are
   not consistently updated (`MethodologyPage.tsx:301`,`:445`,`:692`).

## Surface coverage and additional findings

| Surface | Confirmed current behavior | Gap / scope distinction |
| --- | --- | --- |
| Scanner desktop | Four-factor total, chart type, lead/lag, quality and separate anomaly deduction | Trend column absent; custom quality/filter/sort parity problems above |
| Scanner mobile | Four component values and score detail exist | Shares custom-value problems; cannot infer desktop completeness from this view |
| Full-chart stock detail | Chart/candles, totals, objective values and eight short/loan metrics render | Old pattern under new label; trend missing; custom total not shared |
| `/rs` | Leader, actual lag, phase and relation score with desktop/mobile sorting | Scanner/detail show only score and a generic1–5-session description; relationship context is not connected across views |
| `/anomaly` | Eight requested metrics are separated; numeric sorting and mobile rows exist | Coverage/confidence returned by calculation is not surfaced beside risk; “not collected” rows promised by help are absent from active views |
| `/longterm` and industry detail | Intentionally retains separate long-term60/25/15 model | Source review finds mobile judgment/risk explanations omitted, and a six-industry browsing restriction; these are additional UX findings, not reasons to add short-term factors to long-term scoring |
| Shared settings | Four main weights and ATR/volume subweights; local-only safety boundary | Legacy preference migration and cross-page/custom-mode parity above |
| Methodology | Four-factor total and new relation/anomaly sections | Individual meaning and controls remain partly old |

Additional source-only compatibility finding: old `pattern_score` search rules
and sorts can be dropped/reset without a visible notice. Do not silently rename
legacy compound semantics into the new type score. Uncollected short-balance or
overheat inputs remain outside the approved eight metrics; fix inaccurate help
rather than inventing collected data. Missing risk-confidence display is an
interpretation gap, not a reason to enable a live penalty or add a new BUY veto.

## Engine decision and verified state

- Decision: retain the valid deployed **50 lead/lag /10 chart type /25 trend /
  15 quality** selection. The current source-bound selection is already applied;
  there is no new source release or evidence-based reason to change it during a
  data-only morning publication. No new GPT proposal or profitability result is
  claimed. Future bounded source-deployment selection does not need another
  user preference questionnaire.
- Live short/loan maximum penalty remains0. Browser settings never become the
  trading profile. Order authority, sizing, exposure/position limits, stops,
  targets and SELL rules were not changed.
-07:22 API: real mode, STOPPED before the scheduled start, no engine error,
  start available, no new-BUY pause, pending/local/live open orders0. Runtime
  consumers current and parameter policy ready. Profile fingerprint matches
  the existing seal; the old last-premarket scheduler event is yesterday's
  receipt, not evidence of a completed08:20 run today.
- Actual private013580 candidate: lead80, type85, trend91.25, quality44.66,
  total78.01, ATR4.98. This proves the observed browser99.3 result is not the
  server candidate's quality value. It does not establish strategy profitability.
- Trading scheduler is healthy, `KIWOM_LINUX_AUTOTRADE_ENABLED=1`, confirmation1,
  premarket08:20, start08:40. Private REST live execution remains enabled under
  its existing guarded authority. No test order, cancel, manual start, profile
  write or deployment was run during this review.
- The actual morning pipeline process was observed running, then its terminal
  receipt confirmed success at07:26:30 KST. Collection/publication was not
  restarted just because a status read took time.
- Normal new BUY window begins09:15. Before08:40, STOPPED is expected. Actual
  scheduled start is **not yet verified** by these premarket observations.
- One read-only08:50 KST follow-up was created in this Codex task:
  automation `kstock`, name `KSTOCK 장전 자동기동 확인`. It checks real08:20/08:40
  results and pauses itself after reporting; it cannot change weights, restart,
  redeploy or place/cancel orders. The server's automatic operation does not
  depend on this desktop follow-up. After08:40, do not use the earlier
  STOPPED-only release-probe assertion as an engine-failure verdict.

## Scheduled-start follow-up completed

Read-only observation on September9 KST, ending08:56, supersedes the earlier
pre-start uncertainty above. No runtime setting, service, order or source was changed.

- Scheduler receipt `tmp/linux_trading_orchestrator.last.json`:08:20:24 profile
  event ready, `runtime_profile_applied`, session2026-09-09, weights50/10/25/15,
  `automatic_simulation_status=disabled`. No weekly result replaced the seal.
- Persisted `start_requested_at=2026-09-09T08:40:16+09:00`; current scheduler says
  `already_active`. At08:55:25 the API reports real mode, engine active and
  PAUSED solely because new BUY starts09:15. Latest cycle08:54:53 was OK; live
  sync08:54:48 and account sync08:40:12 have no errors. This proves automatic
  start and continuing cycles, not a later09:15 fill or profitable strategy.
- Four primary services healthy. Scheduler morning readiness true, parameter
  gate ready, monitoring/SELL allowed, no profile-induced fail-closed BUY gate,
  no new-BUY pause and local/live pending counts0.
- Existing validator passed with required decision context and exact deployed
  source6ae39db5e5fd65fae94ad717402215c182cdd61d. The candidate matches the seal's
  source, model, decision-data fingerprint and profile fingerprint; runtime,
  candidate and applied-consumer fingerprints all match
  `b7444ee3422e41f89e8d480e783b3acd6deab07d913509fe1b8e8e117254ab0b`.
  Four weights remain50/10/25/15 and effective live anomaly maximum remains0.
- The completed one-shot `kstock` desktop automation was deleted through the
  app. This removes only the follow-up reminder, not the server's schedules.
  Known public UI defects remain open; no UI repair/redeployment is claimed.

## Evidence and next implementation order

Browser inspection used the existing Playwright launcher because the dedicated
Browser skill is not available in this session. Desktop1440×1000 and mobile390×844
covered scanner,013580 detail, `/rs`, `/anomaly`, methodology, long-term and
expanded settings. No page-level JavaScript exception was observed. The test
browser preferences were isolated and discarded, not written to the user's
browser. A first custom-score probe timed out because reranking moved013580 out
of the first page; the retry searched the exact code before changing weights.

Evidence is under
`C:/DeVelop/KIWOM_Data/validation/four-factor-release-20260909/`:
`surface-review.json`, `surface-*-desktop.png`, `surface-*-mobile.png` and
`surface-settings-desktop.png`. All network/runtime actions were read-only except
creating the explicitly described one-shot follow-up. No full test-suite pass is
claimed for this review.

Recommended repair order: ATR provenance transport and effective browser scoring;
active detail normalization/rendering; scanner trend column/filter/sort parity;
legacy settings cleanup; then connected relation context and accurate help.
These UI repairs remain **unimplemented** in this review turn. Backend rollout
success and readiness must not be reported as completion of those repairs.

## Follow-up implementation and deployment completed

The historical review above is superseded by the subsequent approved repair.
Source167f8f04 fixed score transport/ATR identity, common browser totals, filtering,
sorting, four-factor detail/desktop display, preference migration and public cap0.
Its real startup publication finished09:54:16 KST. A separate mobile rendering
check found that a zero-height information body let the ad cover factor rows.
CSS-only source2f0a62018 fixes that layout; the browser regression now checks
actual topmost visibility, not only DOM text. Cached publication completed10:07:56
after a canonical re-export against the new seal, without repeating REST collection.

Unmocked production validation checked the exact released assets,1983 four-term
totals, scanner/detail custom parity, stable quality under outer-weight changes,
separate type/trend, default50/10/25/15 after asynchronous defaults loaded,
desktop/mobile interaction,12 relationship and18 anomaly sort directions, URL
restoration and simulation404. Browser private-runtime writes were zero.
Disclosure404s remain optional-data warnings, not fabricated public evidence.

At10:02 the user's no-trade report correctly corresponded to a STOPPED engine
behind this deployment's brakes. Final guarded activation subsequently passed.
At10:10:51 the real engine was RUNNING, cycle OK, live context48, pending0 and
deployment brakes released, with all source/seal/candidate/consumer identities
current. Resumed cycles still made0 BUY actions because all3 actionable candidates
were blocked by the existing shared BUY monetary caps. This is not a claim of
zero account cash, nor permission to increase limits. Weight, amount, risk and
SELL authority remain separate; no test order or cap waiver was performed.

Current evidence: `ui-parity-production-browser.json`,
`production-four-factor-ui.json`, `ui-parity-runtime-consumers.json`,
`ui-parity-resumed-cycle.json`, `ui-parity-resumed-buy-budget.json` and
`production-four-factor-*.png` in the external evidence directory above.
