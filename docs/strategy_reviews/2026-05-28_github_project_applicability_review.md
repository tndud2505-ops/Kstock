# 2026-05-28 GitHub Project Applicability Review

## Scope

- Goal: find GitHub projects that can strengthen recommendation quality,
  pre-trade review, and short-term intraday caution without changing live
  order behavior first.
- Review lens:
  - recommendation
  - strategy
  - research
  - docs_memory
- Source policy:
  - local project docs and code for current-state facts
  - GitHub repository pages and READMEs for external project facts

## Current KIWOM Facts

### Confirmed From Code

- `kiwoom_client.py` already imports `pykiwoom`, so wrapper replacement is not
  a free swap.
- `domains/recommendation/recommendation_service_application.py` already has
  recommendation ranking and `preclose_entry_score`.
- `shared/testing/strategy_replay.py` already provides local replay support for
  offline strategy validation.

### Confirmed From Docs

- Broad "buy tomorrow risers near the close" logic does not exist now.
- The only close-time exception is a constrained `preclose pullback` entry.
- Real intraday VWAP, live leader monitoring, and minute-level breadth are
  still future work.
- The Kiwoom reference docs explicitly say `OnReceiveRealData` based collection
  is absent in the current implementation.

### Inference

- The highest-value gap is not another scoring formula first.
- The highest-value gap is better intraday context evidence and faster offline
  validation around the current recommendation and defensive-brake logic.

## Reviewed GitHub Projects

### 1. FinanceData/FinanceDataReader

```text
verdict: useful_now
confirmed_from_code:
- The current repo does not already include FinanceDataReader.
- The current short-term lane already uses defensive context fields and can
  benefit from better read-only market context inputs.
confirmed_from_test:
- No local test currently proves market-index or macro enrichment through this
  library because it is not integrated yet.
confirmed_from_docs:
- The repo exposes KRX listings, KOSPI/KOSDAQ indices, market snapshots,
  exchange rates, and CLI/data-reader usage.
not_confirmed:
- Exact reliability for every Korean-market endpoint under our runtime pattern.
failure_modes:
- Treating convenience data as live-order truth.
- Pulling extra data into runtime without freshness controls.
required_verification:
- Research-only script first.
- Cache snapshots and compare with current context-weakening inputs.
- Keep it outside broker, order, and autotrade start paths.
rollback_condition:
- Remove the research script and ignore the snapshots if data quality is noisy.
recommended_next_action:
- Use it only for read-only market-context and post-market review enrichment.
```

Why it helps now:

- Strong fit for KOSPI/KOSDAQ index context, FX, and listing-level enrichment.
- Best used to improve review evidence before changing any recommendation or
  execution rule.

Safe first use:

- Add read-only scripts that snapshot market index, FX, and listing context for
  post-market analysis and next-session caution review.
- Phase 1 is now implemented as
  `scripts/review_market_context_alignment.py`, backed by
  `shared/testing/market_context_review.py` and
  `shared/testing/market_context_sources.py`.

Project:

- [FinanceData/FinanceDataReader](https://github.com/FinanceData/FinanceDataReader)

### 2. sharebook-kr/pykrx

```text
verdict: useful_now
confirmed_from_code:
- The current repo does not already include pykrx.
- The project already uses Korean-market group/context logic that can benefit
  from KRX-side evidence checks.
confirmed_from_test:
- No local test covers pykrx because it is not integrated yet.
confirmed_from_docs:
- The repo is a Python library for scraping stock and bond data from KRX/Naver.
- The README includes explicit caution that data can differ from official data
  and that heavy calls should be avoided.
not_confirmed:
- Which exact breadth/turnover endpoints are the best long-term fit for our
  context brake review.
failure_modes:
- Overusing scraping endpoints.
- Mistaking research data for authoritative live execution data.
required_verification:
- Use it only in offline validators or daily evidence scripts first.
- Compare pykrx-derived breadth and turnover with current
  `context_weakening_score` behavior.
rollback_condition:
- Stop using the enrichment if scrape instability or mismatch noise is high.
recommended_next_action:
- Build a read-only breadth validator for sector/group weakness review.
```

Why it helps now:

- Best Korea-specific fit for sector breadth, market-cap, turnover, and
  component-level review inputs.
- More directly aligned than generic global-data tools when reviewing Korean
  short-term setups.

Safe first use:

- Research-only validator that checks whether current wait/brake decisions line
  up with exchange-side breadth or turnover deterioration.
- The phase-1 alignment script currently supports this in a safe review-only
  form and degrades cleanly when optional `pykrx` is not installed.

Project:

- [sharebook-kr/pykrx](https://github.com/sharebook-kr/pykrx)

### 3. polakowo/vectorbt

```text
verdict: useful_now
confirmed_from_code:
- The repo already has a local replay harness in `shared/testing/strategy_replay.py`.
- Current recommendation and trade-plan rules are deterministic enough to be
  replayed in batch.
confirmed_from_test:
- Local tests cover trade-plan and intraday execution behavior, but not large
  parameter sweeps or robustness scans.
confirmed_from_docs:
- VectorBT is built for vectorized backtesting, parameter sweeps, signal
  analysis, and walk-forward style experimentation.
not_confirmed:
- The exact effort needed to map current wait/now/preclose semantics into a
  clean research adapter.
failure_modes:
- Chasing optimizer output without preserving current execution semantics.
- Producing attractive but unrealistic fills.
required_verification:
- Use cached snapshots or fixtures only first.
- Preserve current entry/stop/target semantics from local trade-plan logic.
- Compare new outputs against the existing report-comparison thresholds.
rollback_condition:
- Drop the adapter if it starts forcing strategy simplification that hides real
  execution constraints.
recommended_next_action:
- Build a research-only adapter for parameter sweeps on current pullback,
  breakout, rebound, and preclose penalties.
```

Why it helps now:

- Strong complement to the existing replay harness, not a replacement for live
  execution code.
- Best candidate for testing threshold choices like context weakening cutoffs
  and `preclose_entry_score` penalties before changing production rules.

Safe first use:

- Separate research script or notebook that consumes cached bars and current
  trade-plan outputs only.
- This remains the next phase after the new external-context review path.

Project:

- [polakowo/vectorbt](https://github.com/polakowo/vectorbt)

### 4. elbakramer/koapy

```text
verdict: needs_evidence
confirmed_from_code:
- The current repo already depends on `pykiwoom`.
- The current implementation still lacks `OnReceiveRealData` based collection.
confirmed_from_test:
- No local proof exists yet that KOAPY can replace or safely sit beside the
  existing Kiwoom session/runtime split.
confirmed_from_docs:
- KOAPY is a Kiwoom OpenAPI Python package/tooling set.
- Its README shows `OnReceiveRealData` event usage.
- Its README also says the project is alpha-stage and should be sufficiently
  self-tested before real trading use.
not_confirmed:
- Migration cost for session ownership, TR handling, chejan handling, and order
  semantics in this repo.
failure_modes:
- Breaking login/session stability.
- Regressing existing order/account behavior while chasing better real-time
  events.
- Splitting event ownership across two wrappers.
required_verification:
- Proof-of-concept only.
- No live-order path changes.
- Separate branch and isolated real-time capture test before any architecture
  decision.
rollback_condition:
- Stop at the spike stage if the wrapper complicates Gateway/session ownership.
recommended_next_action:
- Read-only spike for minute-level breadth and leader monitoring only.
```

Why it may matter later:

- It targets the exact future-work gap named in local docs: real-time event
  capture, live leader monitoring, and minute-level context.

Why it should not be adopted immediately:

- This would touch the highest-risk Kiwoom/session boundary.
- It is more of a broker-session architecture experiment than a recommendation
  feature add.

Project:

- [elbakramer/koapy](https://github.com/elbakramer/koapy)

### 5. kernc/backtesting.py

```text
verdict: defer
confirmed_from_code:
- The current repo already has replay and report-comparison utilities.
confirmed_from_test:
- Existing tests already cover important local trade-plan behavior.
confirmed_from_docs:
- The repo offers a simple API, built-in optimizer, and detailed backtest
  reporting.
not_confirmed:
- Whether its bar-by-bar trade model maps cleanly to current wait/now/preclose
  exception semantics without simplification.
failure_modes:
- Creating a second overlapping validation stack with different assumptions.
required_verification:
- Only use if we want a very small standalone experiment for one setup.
rollback_condition:
- Drop it if it duplicates local replay work without adding robustness value.
recommended_next_action:
- None now.
```

Why it is not first priority:

- Good library, but it overlaps too much with the local replay lane and is less
  compelling than `vectorbt` for broad threshold sweeps.

Project:

- [kernc/backtesting.py](https://github.com/kernc/backtesting.py)

### 6. microsoft/qlib

```text
verdict: defer
confirmed_from_code:
- The current repo is a short-term Korean-stock trading assistant with a custom
  recommendation/execution stack, not a blank-slate ML lab.
confirmed_from_test:
- No local test or data pipeline currently supports Qlib integration.
confirmed_from_docs:
- Qlib covers the full ML pipeline, model zoo, backtesting, online serving, and
  even 1-minute/high-frequency examples.
not_confirmed:
- Fit to our Korean-market data realities and current operator workflow.
failure_modes:
- Heavy environment and data-prep cost.
- False confidence from opaque factors or model outputs.
- Project drift away from current operator-facing trading control needs.
required_verification:
- Separate sandbox only.
- No production integration unless it beats the existing rule stack in local
  evidence and stays explainable.
rollback_condition:
- End the sandbox if setup cost outweighs recommendation-quality gain.
recommended_next_action:
- None now.
```

Why it is not a near-term fit:

- It is powerful, but it is a research-platform commitment, not a surgical
  upgrade to the current recommendation lane.

Project:

- [microsoft/qlib](https://github.com/microsoft/qlib)

### 7. nautechsystems/nautilus_trader

```text
verdict: risky
confirmed_from_code:
- The current repo already has a custom Kiwoom session split, Gateway, and
  execution path.
confirmed_from_test:
- No local proof exists that a full engine migration would preserve current
  Kiwoom and operator contracts.
confirmed_from_docs:
- NautilusTrader is a production-grade, deterministic, event-driven research to
  live engine with live/deployment parity.
not_confirmed:
- Any practical short path to a Kiwoom adapter that preserves current behavior.
failure_modes:
- Multi-month platform migration disguised as a library adoption.
- Broker/session integration debt.
- Focus loss from recommendation quality into infrastructure rewrite.
required_verification:
- Only consider if we intentionally decide to rewrite the execution platform.
rollback_condition:
- Do not start unless the project goal changes to a platform rebuild.
recommended_next_action:
- None now.
```

Why it is risky now:

- Impressive engine, wrong timing. It solves a larger platform problem than the
  user asked for.

Project:

- [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader)

## Ranked Recommendation

### Best Near-Term Adds

1. `FinanceDataReader`
2. `pykrx`
3. `vectorbt`

Reason:

- These improve evidence, breadth/context review, and offline validation
  without touching live broker/order behavior.

### Research Spike Only

1. `koapy`

Reason:

- It may help the real-time context gap, but only if handled as a separate
  broker-session architecture spike.

### Do Not Prioritize Now

1. `backtesting.py`
2. `qlib`
3. `nautilus_trader`

Reason:

- They are either overlapping, too heavy, or too close to a platform rewrite.

## Safest First Implementation Order

1. Add a read-only market-context snapshot script using `FinanceDataReader`
   and/or `pykrx`.
2. Add a research-only validator that compares current
   `context_weakening_score` and wait/block behavior against exchange-side
   breadth or turnover evidence.
3. Add a `vectorbt` research adapter that reuses current fixture/cache data and
   local trade-plan rules for threshold sweeps.
4. Only if the real-time gap remains top priority, do a separate `koapy`
   spike for event capture with no live-order integration.

## Explicit Non-Recommendations

- Do not replace `pykiwoom` in the live path now.
- Do not route live orders through any newly adopted external framework.
- Do not start with RL or opaque ML ranking models before the current
  rule-based lane has stronger post-market evidence.
- Do not adopt a new execution engine just to solve recommendation-quality
  questions.

## Source Links

### Local

- `AI_CONTEXT.md`
- `docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md`
- `docs/reference/kiwoom/KIWOOM_OPENAPI_COLLECTOR_REFERENCE.md`
- `domains/recommendation/recommendation_service_application.py`
- `shared/testing/strategy_replay.py`

### External

- [FinanceData/FinanceDataReader](https://github.com/FinanceData/FinanceDataReader)
- [sharebook-kr/pykrx](https://github.com/sharebook-kr/pykrx)
- [polakowo/vectorbt](https://github.com/polakowo/vectorbt)
- [elbakramer/koapy](https://github.com/elbakramer/koapy)
- [kernc/backtesting.py](https://github.com/kernc/backtesting.py)
- [microsoft/qlib](https://github.com/microsoft/qlib)
- [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader)
