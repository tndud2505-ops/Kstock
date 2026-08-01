# Automatic Premarket And AWS Verification Review

Date: 2026-08-01 KST

Verdict: `needs_evidence`

## Decision

The common calculation universe is dynamic. The observed count for the latest
snapshot was 946, but no production or test rule may require 946. Scanner, RS,
recommendation, short-sale/lending, long-term, simulation, anomaly public and
private artifacts, and the execution allowlist must use the exact current code
membership and fingerprint.

The automatic parameter framework is implemented, but the present evidence
does not justify a non-default live profile or a maximum-profit claim. Both
lanes must use the complete checked-in fallback until every promotion gate
passes.

## Independent Review Findings

- Strategy edge critic: bounded coordinate plus deterministic interaction
  search and chronological walk-forward exist. The current adapter does not
  replay position sizing, cash, pending orders, concurrent holdings, trailing
  exits, partial exits, or target 2, so it is not an account-PnL optimizer.
- Recommendation quality reviewer: the latest run had 429 short and 396 long
  candidates. Short evidence had six evaluated folds out of seven but only
  0.166667 exact-profile consensus and negative OOS results. Long observations
  remain zero.
- Execution safety reviewer: profile application does not authorize an order.
  Missing/stale premarket results, profile-fingerprint mismatch, anomaly schema
  damage, membership mismatch, account-auth failure, or live-sync failure keep
  new BUY blocked.
- QA evidence reviewer: fixed `900`/`946` runtime expectations were removed
  from the relevant morning/anomaly gates. Arbitrary dynamic membership and
  corrupt public/private v2 artifacts are covered by regression tests.
- Research source reviewer: the official Kiwoom OAuth contract returns a JSON
  token. AWS instead returned HTTP 200 with an empty HTML body during the
  observed failure, so no symbol-level v2 collection evidence was produced.

## Implemented Corrections

1. Long-term internal fallback-weight groups remain normalized to 1.0.
2. Short and long lanes must share one anomaly subprofile and fingerprint.
3. Parameter effectiveness distinguishes PnL, selection, score, and label-only
   changes; a label-only mutation is not promotion evidence.
4. The anomaly collector writes a new running diagnostic before OAuth, retries
   bounded non-JSON OAuth responses, redacts credentials, and replaces stale
   success state when login fails.
5. The private scheduler invokes complete public/private v2 validators and
   exact current membership checks.
6. If 08:20 preparation was missed, the scheduler applies the full same-session
   checked-in fallback before engine start rather than starting with an
   unverified or stale profile.
7. Scheduler, API consumer, active artifact, and deploy verifier require the
   same profile fingerprint.
8. The public site default artifact is regenerated from the executable policy;
   UI exposes only integrated maximum deduction for anomaly risk.
9. Private rollback restores the prior execution/allowlist/scheduler/runtime
   environment as well as tagged images, retains all new-BUY brakes, and leaves
   a durable rollback-required marker for the next source-alignment audit.
10. Incomplete, ambiguous, or numerically overflowing anomaly subprofiles can
    no longer pass atomic promotion or escape the checked-in fallback path.
11. Deployment examples no longer carry a fixed 900-row floor. Production
    release now compares the exact canonical, runtime-scan, anomaly, simulation,
    and frozen execution-allowlist memberships and fingerprints.
12. A same-count but different-membership simulation cache is rejected instead
    of being reused as current evidence.

## Current AWS State

- AWS source is now `a450a158`; the public-api and morning-pipeline were rebuilt
  from that source and are healthy.
- New public-api and morning-pipeline images are healthy on the inspected AWS
  host.
- Private trading-api and trading-scheduler remain on the previous image.
- OAuth blocked anomaly v2 collection before symbol requests. The new collector
  made four bounded attempts. A later no-redirect probe proved the original
  response was HTTP 302 to Kiwoom's 2026-08-01 13:00-22:00 KST maintenance page;
  the earlier HTTP 200 `text/html` with 13,564 bytes was the followed page. The
  collector replaced the stale success diagnostic with `status=failed,
  phase=oauth`.
- Scheduler pause, durable new-BUY pause, and API new-BUY pause remain engaged.
- Current-session submitted orders observed during the inspection: zero.

## Release Gate

Private activation and BUY-pause release require, in order: valid OAuth JSON,
fresh paired anomaly v2 artifacts, exact dynamic membership parity, a
current-session all-lane profile with four-way fingerprint parity, account and
working-order reconciliation, and a clean strict AWS audit. No fixed count,
spending target, score target, or stored profile may bypass these gates.

Final local verification after these corrections: 1,464 Python tests, 109
subtests, and two RS Node tests passed; both web applications passed TypeScript
checking. The real harness still rejected promotion: 429 short profiles over
237,214 observations produced 0.166667 consensus and -19.72955% average OOS net
return, while 396 long profiles had zero long-term observations.
