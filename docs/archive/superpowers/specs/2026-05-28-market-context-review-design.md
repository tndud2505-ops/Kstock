# Market Context Review Design

**Date:** 2026-05-28

## Goal

Add a read-only external market-context review path that helps inspect whether
the current recommendation snapshot's defensive context signals are broadly
aligned with Korea-market index, FX, and breadth conditions.

## Scope

This design covers:

- optional external data fetch helpers for `pykrx` and `FinanceDataReader`
- a normalized market-context snapshot contract
- a pure review/alignment summary built from the external snapshot and the
  internal recommendation snapshot
- a CLI script for operator or AI review use
- tests for normalization, alignment, and missing-dependency behavior

This design does not cover:

- live broker integration
- autotrade/execution/risk behavior changes
- score-weight or trade-plan changes
- automatic writing into `cache/latest_scan.json`
- automatic dependency installation

## Current Context

The repo already has:

- recommendation snapshots in `cache/latest_scan.json`
- context-risk fields on `RecommendationRowData`
- replay/report utilities under `shared/testing/`
- a documented gap around true real-time leader monitoring and minute-level
  breadth

The repo does not currently have:

- a read-only external market-context snapshot contract
- a validator that compares internal context-brake tone against external market
  breadth/index tone
- installed `pykrx` or `FinanceDataReader` in the current environment

## Recommended Approach

Use a narrow review-only utility rather than a new trading domain.

The implementation should:

1. keep external fetch logic isolated behind optional-import helpers
2. normalize all fetched data into a small Python dataclass contract
3. load the current recommendation snapshot through the existing snapshot-store
   path
4. produce a human-readable and JSON-safe alignment summary
5. stay useful even when optional dependencies are missing by surfacing an
   explicit skipped/degraded status

This keeps the work safe and immediately useful for post-market review and
future threshold tuning, without implying any new alpha or execution authority.

## Architecture

### 1. External source helpers

Create a helper module responsible only for:

- checking whether `pykrx` and `FinanceDataReader` are importable
- calling them through thin wrapper functions
- returning normalized raw dictionaries for:
  - KOSPI / KOSDAQ / KOSPI200 index levels and daily change
  - USD/KRW daily level and change
  - KOSPI / KOSDAQ breadth counts from price-change tables

If an optional dependency is missing, return a skipped status rather than
raising.

### 2. Review model + summary builder

Create a pure review module responsible only for:

- dataclasses for the external snapshot and alignment summary
- transforming external raw rows into normalized review payloads
- computing internal snapshot aggregates such as:
  - average `context_weakening_score`
  - high-risk candidate counts
  - top groups by average weakness
- deriving review-only tones:
  - external market tone
  - internal context tone
  - alignment verdict

These outputs are descriptive, not prescriptive.

### 3. CLI script

Add one script that:

- loads `cache/latest_scan.json` by default
- fetches external context through the source helper
- builds the alignment summary
- prints text by default or JSON with `--json`
- optionally writes the payload to `output/market_context_review.json`

The script must not modify snapshot cache or any live-trading state.

## Safety Model

Allowed writes:

- `output/market_context_review.json`
- docs and tests added for this feature

Forbidden behavior:

- placing orders
- mutating autotrade state
- mutating recommendation snapshots
- changing recommendation/execution logic

If dependencies are missing, the script should degrade to a partial review and
say so clearly.

## Testing Strategy

Use `unittest` with injected fake source payloads.

Test:

- normalization of breadth/index/fx inputs
- missing-dependency skip behavior
- alignment summary shape and verdicts
- CLI JSON output on synthetic data

Do not require real network calls in tests.

## Success Criteria

The work is successful when:

- a new review script exists and runs without touching live paths
- tests prove the normalized contract and alignment summary shape
- the script still runs meaningfully when optional libraries are absent
- today's daily history records the new review capability
