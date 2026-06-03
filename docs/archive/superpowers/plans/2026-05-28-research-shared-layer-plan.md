# Research Shared Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a shared research data layer so long-term research and AI Research Lab stop reading separate stores independently.

**Architecture:** Keep `gateway/session` responsible for live broker and scan context, then add `domains/research_shared/` as a watch-only aggregation layer over long-term board, issue queue, event cache, and vendored AI4Finance snapshot data. Refactor `api_server` so `/api/longterm/*`, `/api/stocks/{code}/intel`, and `/api/research-lab/summary` consume that shared layer instead of duplicating store reads.

**Tech Stack:** Python domain services, FastAPI route helpers, existing JSON stores, Python unittest, React/TypeScript consumers already wired to the same routes

---

### Task 1: Shared research service contract

**Files:**
- Create: `domains/research_shared/__init__.py`
- Create: `domains/research_shared/research_shared_models.py`
- Create: `domains/research_shared/research_shared_service.py`
- Test: `tests/test_research_shared_contract.py`

- [ ] Add a small contract test for normalized shared research items and upstream snapshot loading.
- [ ] Implement a focused service that loads long-term board, issue queue, event cache count, and vendored upstream snapshot.
- [ ] Expose normalized research items for both evidence and issue queue entries.

### Task 2: API refactor onto the shared layer

**Files:**
- Modify: `platform/api/api_server.py`
- Modify: `domains/events/ai_digest_domain.py`
- Test: `tests/test_ai_intel_contract.py`
- Test: `tests/test_longterm_api_contract.py`

- [ ] Add route/helper contract coverage for the shared layer hook-up.
- [ ] Refactor stock AI intel and research-lab summary builders to accept shared research state.
- [ ] Refactor long-term evidence/theme/issue helpers and routes to read from the shared service.

### Task 3: Verification and memory

**Files:**
- Modify: `docs/daily_history/2026-05-28.md`
- Test: `tests/test_research_shared_contract.py`
- Test: `tests/test_ai_intel_contract.py`
- Test: `tests/test_longterm_api_contract.py`

- [ ] Run targeted unit and contract tests.
- [ ] Re-run `npm run typecheck` and `npm run build` to confirm frontend contracts still hold.
- [ ] Record the shared-layer refactor and remaining runtime risk in daily history.
