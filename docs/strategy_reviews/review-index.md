# Strategy Review Index

Generated at: 2026-08-31T03:02:55+09:00

This is the fast entrypoint for post-market review. Keep raw daily detail in each review file.

| date | real trade | engine started | deployed ratio | PnL | core cause | confirmed bug | unverified hypothesis | next-live gate | evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-08-31 | no | no | 0% | research replay: baseline -15.3547% / overlay -15.2286% | RS lead-lag role overlay review | 2-of-3 fold improvement gate failed | daily PIT relation persistence | exact PIT membership plus new sealed folds | docs/strategy_reviews/2026-08-31-rs-lead-lag-review.md |
| 2026-08-04 | no | no | 0% new BUY | realized 0 / recorded unrealized -64,189 KRW | failed private deploy left an incomplete rollback and durable pause | rollback account prepare incomplete; token invalid; scan and sync stale; position monitoring inactive | standard ATR effect after deployment | complete rollback/account reconciliation, fresh scan/live sync, passive audit, active position monitoring | docs/strategy_reviews/2026-08-04-no-trade-runtime-blocker.md |
| 2026-08-03 | no autonomous fill | partial/guarded | 0% | realized 0 / unrealized unknown | three-week execution-funnel mismatch | caps were not activity floors; learned profile fell back; July 27 authority rejected actionable candidates | unsupported-setup conversion quality | three consecutive full-session funnels with broker-journal proof | docs/strategy_reviews/2026-08-03-three-week-no-trade-root-cause.md |
| 2026-08-02 | no | no | 0% | realized 0 / unrealized unknown | parameter evidence and release/AWS verification | cache-release rescan and fixed-membership coupling | next 08:20 consumer application | valid current-session profile plus brakes/orders proof | docs/strategy_reviews/2026-08-02-parameter-evidence-and-aws-status.md |
| 2026-08-01 | no | no | 0% | realized 0 / unrealized unknown | automatic premarket AWS verification | old health/provenance/stage-only defects | non-fallback edge | exact service/commit and next-session proof | docs/strategy_reviews/2026-08-01-automatic-premarket-aws-verification.md |
| 2026-07-31 | unknown | unknown | - | realized - / unrealized - | automatic profile and regime calibration | manual-authority drift | long-term outcomes | sealed all-lane evidence | docs/strategy_reviews/2026-07-31-automatic-premarket-parameter-application-review.md |
| 2026-07-30 | no | no | 0% | realized 0 / unrealized unknown | AWS scheduled-event review | runtime scheduling defects | next live fill quality | healthy exact staged runtime | docs/strategy_reviews/2026-07-30-aws-scheduled-event-review.md |
| 2026-05-21 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-05-21-postmarket-review.md |
| 2026-05-27 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-05-27-postmarket-review.md |
| 2026-05-28 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-05-28-postmarket-review.md |
| 2026-06-05 | unknown | unknown | - | realized - / unrealized - | - | - | - | - | docs/strategy_reviews/2026-06-05-postmarket-review.md |
