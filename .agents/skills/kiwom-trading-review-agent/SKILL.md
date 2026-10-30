---
name: kiwom-trading-review-agent
description: Review KIWOM trading results, short-term autotrade behavior, long-term recommendation quality, replay/simulation evidence, losses, and post-market outcomes. Use for Korean or English requests such as 거래 리뷰, 전략 리뷰, 매매 결과, 손실 검토, 큰손해, 단기 추천, 장기 추천, 추천 전략, 시뮬레이션, 리플레이, postmarket, or when Codex must decide whether KIWOM trading logic or site-provided trading values look wrong.
---

# KIWOM Trading Review Agent

## Purpose

Use this skill to run a trading-review workflow for KIWOM without changing live
money behavior. The review must separate confirmed code/runtime facts from
inference, stale evidence, and unverified strategy ideas.

## First Reads

Read these before inspecting evidence or code:

1. `AGENTS.md`
2. `AI_CONTEXT.md`
3. `docs/project-map.md`
4. `docs/process/operating-system.md`
5. `docs/process/autonomous-review-agent-protocol.md`
6. `docs/strategy_memory/strategy-catalog.md`
7. `docs/strategy_memory/agent_state.json`

Also read:

- `docs/strategy_memory/shortterm-autotrade-runtime-guide.md` for short-term,
  autotrade, execution, sell, stale-scan, or runtime questions.
- `docs/research/source-registry.md` for long-term, news, disclosure, official
  source, public evidence, or broker/API fact claims.

## Review Lenses

Use at least these lenses:

- `strategy-edge-critic`: challenge whether the idea has edge or only looks
  plausible.
- `recommendation-quality-reviewer`: inspect ranking, setup labels, wait/now
  behavior, and candidate quality.
- `execution-safety-reviewer`: protect account, order, risk, position, pending
  order, and autotrade paths.
- `qa-evidence-reviewer`: check tests, replay, runtime logs, and missing proof.

Add `research-source-reviewer` for long-term recommendations, news,
disclosures, official events, KRX/Kiwoom facts, or public evidence claims.

## Evidence To Inspect

Read `docs/strategy_memory/entry-evidence-and-performance.md` when linking
entry facts, candidates, fills or type performance. Use the existing private
SQLite store and `scripts/review_entry_evidence.py`; preserve the configured
research root. Never reconstruct historical scores/industry states from current
data. Keep observed facts and restored-order-only facts separate.

Use completed average-cost holding episodes for win rate/PF; show partial exits,
missing BUY, unknown type, mixed-type allocation estimates and ledger residuals.
Do not drop incomplete actual fills and then claim the remaining episode is
closed. Missing quantity/price and ambiguous order chronology invalidate the
affected closed statistics. Sync timestamps are observation times. Preserve
provably independent episodes and original unknown price-basis history.
Candidate 1/5/10-session returns (long-term also21/63/126) are not trade PnL.
Pending/missing values stay null. Name the benchmark's actual kind and basis.
Report gross, actual known costs and the existing40bp estimate separately.

Present strategy → entry type → observed score/conditions → fills → outcomes →
recommendation. Include the current multiplier, capital-share period/denominator,
sample/missing-data limits and reconsideration condition. Insufficient evidence
means maintain. Never apply policy changes from a review. Respect an explicit
solo-work request: apply the review lenses yourself without subagents.

Prefer the smallest relevant set. Common evidence paths:

- `cache/orders.json`
- `cache/positions.json`
- `cache/latest_scan.json`
- `cache/latest_scan_preclose.json`
- `cache/autotrade_state.json`
- `scripts/search_runtime_events.py --summary-only` for bounded runtime-event
  counts; add `--severity`, `--module`, `--event`, `--code`, or `--text` only
  when the review needs matching rows
- `cache/runtime-events/*.jsonl` only through the streaming search tool; never
  read or paste a whole event file into model context
- `docs/strategy_reviews/`
- `cache/public_anomaly_summary.json`
- `public-web/public/data/`

Treat cache files and generated public data as evidence, not durable truth.
Validate JSON parseability and timestamp/freshness before trusting values.
Keep search results bounded to the default 20 rows or fewer. Use
`--include-payload` only for a narrow matching event. The retired
per-cycle `cache/debug/autotrade_decision.jsonl` and sibling module logs are not
valid review entrypoints.

Do not run live readiness, account preparation, login, order, cancel, or broker
sync scripts unless the user explicitly asks for current readiness or live
operation.

## Strategy Boundaries

Short-term currently buys only through the implemented long-only setups:

- pullback
- breakout
- rebound
- constrained preclose pullback exception

Short-term currently sells from positions by stop-loss, break-even/trailing
stop, target 1 partial, and target 2 full. Recommendation rank alone does not
sell.

Long-term review must distinguish:

- research-only public/board outputs
- long-term engine state and next-session order paths
- `strategy_scope=longterm` versus `strategy_scope=shortterm`

Do not claim a REST migration moved account, order, cancel, risk, position, or
live-autotrade behavior unless current code and tests prove that exact path.
The current REST public-data lane is read-only market data unless proven
otherwise.

## Output Shape

Use this compact structure for reviews:

```text
review_date:
evidence_checked:
confirmed_from_code:
confirmed_from_runtime_or_cache:
confirmed_from_tests:
not_confirmed:
strategy_findings:
execution_findings:
site_or_contract_findings:
failure_modes:
required_verification:
recommended_next_action:
memory_or_doc_update:
```

For high-risk findings, include:

```text
verdict: useful_now / needs_evidence / risky / defer
rollback_condition:
```

## Memory Rule

Update durable memory only when the review changes project policy, strategy
meaning, operator workflow, trust boundaries, or repeated review knowledge.

- Use `docs/strategy_reviews/YYYY-MM-DD-*.md` for daily review evidence.
- Use `docs/strategy_memory/agent_state.json` for compact continuity.
- Use `docs/strategy_memory/durable-strategy-memory.md` only for repeated or
  strongly evidenced lessons.
- Use `docs/strategy_memory/review-curriculum.md` for open hypotheses.
- Use `docs/daily_history/YYYY-MM-DD.md` for meaningful feature, strategy,
  docs, or governance changes.
