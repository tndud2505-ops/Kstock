# AI Intel UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add FinNLP/FinGPT-style research overlays to existing KIWOM UI and isolate FinRL-style work into a separate paper-only research tab.

**Architecture:** Reuse the existing stock event pipeline as the source of truth, add a deterministic AI digest layer on top for structured NLP and operator-facing GPT-style summaries, then surface that digest in the stock detail page and a separate research-lab page. Keep every new output explicitly research-only and disconnected from live order paths.

**Tech Stack:** FastAPI, Python domain modules, React, TypeScript, React Query, existing KIWOM web shell styles, Python unittest/contract tests

---

### Task 1: Backend AI digest contract

**Files:**
- Create: `domains/events/ai_digest_domain.py`
- Modify: `platform/api/api_server.py`
- Test: `tests/test_ai_intel_contract.py`

- [ ] Add failing backend tests for stock AI digest payload shape and research lab summary payload.
- [ ] Run targeted backend tests and confirm the new tests fail for missing functions/routes.
- [ ] Implement deterministic digest builders from existing event payload fields only.
- [ ] Expose `/api/stocks/{code}/intel` and `/api/research-lab/summary`.
- [ ] Re-run targeted backend tests until green.

### Task 2: Frontend API and type wiring

**Files:**
- Create: `KIWOMWEB/src/api/researchLabApi.ts`
- Create: `KIWOMWEB/src/types/researchLab.ts`
- Modify: `KIWOMWEB/src/api/stockApi.ts`
- Modify: `KIWOMWEB/src/types/chart.ts`
- Test: `tests/test_ai_intel_contract.py`

- [ ] Add failing contract assertions for the new frontend route/type tokens.
- [ ] Run the contract test and confirm it fails on missing client/type references.
- [ ] Add stock-intel and research-lab frontend API helpers and types that match backend payloads.
- [ ] Re-run the contract test until green.

### Task 3: Existing UI AI overlay

**Files:**
- Modify: `KIWOMWEB/src/pages/StockDetailPage.tsx`
- Modify: `KIWOMWEB/src/styles/global.css`
- Test: `tests/test_ai_intel_contract.py`

- [ ] Add failing UI contract assertions for AI intel panel tokens in stock detail.
- [ ] Run the contract test and confirm it fails on missing UI tokens.
- [ ] Render a new stock-detail AI intel panel with NLP extraction, GPT digest, and explicit watch-only guardrails.
- [ ] Re-run the contract test until green.

### Task 4: Separate paper-only RL research tab

**Files:**
- Create: `KIWOMWEB/src/pages/ResearchLabPage.tsx`
- Modify: `KIWOMWEB/src/app/App.tsx`
- Modify: `KIWOMWEB/src/components/layout/SideNav.tsx`
- Modify: `KIWOMWEB/src/styles/global.css`
- Test: `tests/test_ai_intel_contract.py`

- [ ] Add failing UI contract assertions for the new research-lab route and navigation label.
- [ ] Run the contract test and confirm it fails on missing page/route/nav tokens.
- [ ] Add a separate paper-only research tab showing FinNLP/FinGPT readiness and FinRL blockers.
- [ ] Re-run the contract test until green.

### Task 5: Verification and project memory

**Files:**
- Modify: `docs/daily_history/2026-05-28.md`
- Test: `tests/test_ai_intel_contract.py`

- [ ] Run the targeted Python contract suite for the feature.
- [ ] Run `npm run build` in `KIWOMWEB` if the frontend compile path is available.
- [ ] Record the shipped scope, verification evidence, and remaining risk in daily history.
