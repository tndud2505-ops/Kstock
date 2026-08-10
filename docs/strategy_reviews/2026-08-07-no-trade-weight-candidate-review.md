# No-trade weight and candidate review - 2026-08-07

review_date: 2026-08-07 KST

verdict: needs_evidence

## Evidence checked

- `cache/active_trading_parameter_profile.json`
- `cache/autotrade_state.json`
- bounded `scripts/search_runtime_events.py` results since 2026-08-05
- `cache/trading_parameter_harness_latest.json`
- `docs/daily_history/2026-08-03.md`
- focused tests: `tests/test_autotrade_recommendation_weights.py` and
  `tests/test_runtime_parameter_profile.py`

## Confirmed from code and artifacts

- The recent-63-session search evaluated 36 short-term outer-weight profiles.
  The documented research selection was RS 55 / pattern 15 / quality 30, but
  its replay was -52.9218% net return with -66.6604% maximum drawdown.
- The current local active profile is not that learned selection. It is
  `status=fallback_applied`, `fallback_used=true`, with short-term weights
  RS 50 / pattern 35 / quality 15. Automatic validation is rejected and
  `live_apply_allowed=false`.
- The runtime state records `candidate_score_source=runtime_profile:checked_in_default`
  and `active_runtime_profile_unavailable:ValueError`. This proves fallback
  consumption, not learned-weight consumption.
- The scoring and profile-routing tests passed: 48 tests.

## Confirmed runtime findings

- The 2026-08-06 candidate snapshot contained 71 scored candidates, so the
  system did not literally have zero candidate rows.
- The same cycles had zero preclose-ready and zero actionable candidates. The
  candidate setup distribution was 50 `none`, 16 `rebound`, 3 `pullback`, and
  2 `breakout`.
- The runtime also blocked new buys because consumers were not ready and the
  live account cash snapshot was missing `orderable_cash`.
- The latest bounded event on 2026-08-07 12:02 KST reported
  `actionable_count=0` and `new_buy_block_reason=The scheduled preclose
  candidate snapshot is not active.` A refresh then failed with
  `gateway_disconnected`; a scan attempt also aborted after repeated
  `gateway_request_queue_full` errors.

## Review conclusion

The weight learner did run, but it did not produce a sufficiently evidenced
profile for live promotion, and the promoted weights are not active now. The
immediate no-trade cause is a combined execution-funnel failure: stale or
failed scan refresh, inactive preclose snapshot, missing account readiness,
and zero actionable trade plans. "No candidates" is therefore an imprecise
summary; the precise state is "scored rows exist, but zero rows are currently
actionable."

Changing the weights alone would not guarantee trades. The live path still
requires a supported pullback, breakout, or rebound setup, minimum score,
minimum risk/reward, fresh live price, account/risk readiness, and execution
authority.

## Required verification before any live change

1. Restore broker connectivity and a complete account cash/position snapshot.
2. Complete a fresh profile-bound scan and activate the current-session
   preclose snapshot.
3. Verify the selected/runtime/consumer weight fingerprints match; otherwise
   keep the fallback.
4. Capture at least three consecutive healthy sessions showing the funnel from
   scan -> supported setup -> actionable -> authorizer accepted -> broker
   submitted.

rollback_condition:

- Keep the fallback, account/readiness gates, scan freshness gates, and BUY
  brakes unchanged if any of the above checks fail.

memory_or_doc_update:

- Recorded the distinction between learned-weight search, live fallback
  consumption, scored candidates, and actionable candidates. No live order,
  broker, risk, or execution behavior was changed.
