# Strategy Review Index

- `2026-08-01-automatic-premarket-aws-verification.md` — dynamic-universe,
  parameter-governance, anomaly-v2, and guarded AWS activation review;
  verdict `needs_evidence`.

Last updated: 2026-07-31

This is the compact router for trading evidence. It is not strategy policy or
live authority. Read the linked review before using a row as evidence.

## Current Decision-Relevant Reviews

| Date | Scope | Verdict | Confirmed | Remaining gate | Evidence |
|---|---|---|---|---|---|
| 2026-07-31 | Automatic premarket parameters | `needs_evidence` | Manual parameter switch retired; exact-consensus, semantic, and zero-BUY fail-closed gates implemented | Point-in-time 946-symbol and account-ledger replay; long outcomes; price-trigger producer | [review](2026-07-31-automatic-premarket-parameter-application-review.md) |
| 2026-07-31 | Weekly parameter harness/current contract | `needs_evidence` | Continuous allocation, anomaly v2, atomic fallback, and HOLD_NO_ADD were implemented shadow-first | Three short folds, long-term outcomes, point-in-time anomaly and account-ledger replay | [daily evidence](../daily_history/2026-07-31.md) |
| 2026-07-31 | Regime/deployment calibration | `needs_evidence` | Score floor was only a secondary no-trade cause; combined exposure calibration stayed shadow-only | Walk-forward and account-ledger evidence | [review](2026-07-31-regime-deployment-calibration-review.md) |
| 2026-07-30 | AWS scheduled runtime | `useful_now` after recovery | Exact 946 core, recurring 65/15/20 weights, three monitored holdings, zero manufactured orders | Natural non-empty signal and outcome evidence | [review](2026-07-30-aws-scheduled-event-review.md) |
| 2026-07-27 | AWS/local runtime ownership | `risky` then bounded recovery | Common-core/scheduler/preclose paths ran with zero unexplained orders | Next-session live evidence and reconciliation continuity | [review](2026-07-27-aws-autotrade-runtime-review.md) |
| 2026-07-24 | AWS scheduled events | `needs_evidence` | Zero-action long-term consumption and 25/25 preclose repricing; no order | Same-session weights, cash readiness, durable morning CTX | [review](2026-07-24-aws-scheduled-event-review.md) |
| 2026-07-23 | AWS autotrade recovery | `risky` then authority-ready | Account reconciliation, three holdings, zero open orders, zero journal intents | First non-empty long-term plan still unproven | [review](2026-07-23-aws-autotrade-runtime-review.md) |
| 2026-07-17 | System integration | `block_live_expansion` | Identified long-term, journal, simulation, and execution safety gaps | Approval-scoped remediation and runtime proof | [review](2026-07-17-system-integration-readiness-review.md) |

## Historical Loss And Runtime Reviews

| Date | Scope | Confirmed result | Durable use | Evidence |
|---|---|---|---|---|
| 2026-06-05 | Loss autopsy | Realized -33,104 KRW; current unrealized -11,485 KRW; account delta evidence incomplete | Separate realized, unrealized, account delta, sizing, and execution-state causes | [review](2026-06-05-loss-autopsy.md) |
| 2026-06-05 | Post-market runtime | `risky`: stop-loss damage, risk-off re-entry, and a partial-fill cleanup defect were separated | Require runtime proof of the Bluecom guard and risk-off reset behavior | [review](2026-06-05-postmarket-review.md) |
| 2026-06-04 | Short-term runtime | Strategy-consistent SELLs plus new-BUY/cancel/state safety defects | Pre-submit stop checks, sell-only controls, cancel normalization | [review](2026-06-04-shortterm-autotrade-strategy-runtime-review.md) |
| 2026-05-28 | Post-market | Real BUY/SELL activity through external Gateway; cache evidence remained unreliable | Treat malformed cache and percent-scale mismatch as untrusted | [review](2026-05-28-postmarket-review.md) |
| 2026-05-27 | Post-market | Actionable candidates were blocked by stale Gateway snapshot | Actionable count is not executable count | [review](2026-05-27-postmarket-review.md) |
| 2026-05-21 | Post-market | No confirmed same-day stale-scan damage; review-state gaps remained | Require fresh, parse-safe evidence before conclusions | [review](2026-05-21-postmarket-review.md) |

## Research And Applicability Reviews

| Date | Scope | Durable use | Evidence |
|---|---|---|---|
| 2026-07-02 | News classification | Corrected false CB matching and downgraded low-value notices | [review](2026-07-02-news-classification-evaluation.md) |
| 2026-07-02 | News integration projects | Evaluate source/UI pieces without granting live-order authority | [review](2026-07-02-news-integration-github-applicability-review.md) |
| 2026-05-28 | External project applicability | Prefer read-only context evidence and offline validation before new live scoring | [review](2026-05-28-github-project-applicability-review.md) |

`postmarket-review-template.md` is a template and is intentionally not an evidence row.

## Maintenance Rule

- Add one row for each decision-relevant trading review.
- Keep detailed timelines, logs, and hypotheses in the dated review.
- Move only repeated, verified lessons to
  `docs/strategy_memory/durable-strategy-memory.md`.
