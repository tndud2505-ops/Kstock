# Short-Term Simulation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a public-web short-term simulation page that shows actual post-signal outcomes first and rule-based replay second.

**Architecture:** Build a read-only short-term simulation summary in the public API, powered by a reusable recommendation-domain simulation service that reuses the replay harness logic without exposing test-harness-only entry points to the frontend. Render the result through a new public-web `/simulation` route with static fallback support.

**Tech Stack:** Python, FastAPI, unittest, React, TypeScript, Vite

---

### Task 1: Lock the public API and route contract

**Files:**
- Modify: `tests/test_public_api_contract.py`
- Modify: `tests/test_public_web_scaffold_contract.py`
- Modify: `tests/test_shared_public_ui_contract.py`

- [ ] Add failing contract coverage for the new public route and `/simulation` page.
- [ ] Verify the contract fails before implementation.

### Task 2: Build the reusable short-term simulation domain service

**Files:**
- Create: `domains/recommendation/simulation_service.py`
- Add or update tests: `tests/test_shortterm_simulation_service.py`

- [ ] Add failing service tests for:
  - actual outcome aggregation by period
  - replay aggregation by period
  - setup-level summaries
  - preset threshold filtering
- [ ] Implement the minimal service to pass those tests.

### Task 3: Expose the public simulation endpoint

**Files:**
- Modify: `platform/api/public_api.py`
- Modify: `tests/test_public_api_contract.py`

- [ ] Add failing public API test coverage for `/api/simulation/shortterm/summary`.
- [ ] Implement the endpoint and response projection.
- [ ] Verify the API contract tests pass.

### Task 4: Add shared frontend types, API client, and static fallback

**Files:**
- Create: `ui-shared/types/publicSimulation.ts`
- Create: `ui-shared/api/publicSimulationApi.ts`
- Create: `public-web/src/api/simulationApi.ts`
- Modify: `public-web/src/api/staticFallback.ts`
- Modify: `scripts/export_public_pages_static_snapshots.ps1`
- Add static data: `public-web/public/data/shortterm-simulation-summary.json`

- [ ] Add failing contract checks for the new frontend API files and static fallback route.
- [ ] Implement shared types and API factory.
- [ ] Add static fallback mapping and export support.

### Task 5: Add the public `/simulation` page

**Files:**
- Modify: `public-web/src/app/App.tsx`
- Modify: `public-web/src/app/AppLayout.tsx`
- Create: `public-web/src/pages/public/SimulationPage.tsx`
- Modify: `public-web/src/styles/global.css`

- [ ] Add failing route/nav/page contract checks.
- [ ] Implement the page with:
  - `추천 검증` hero
  - period control
  - recommendation-strength preset control
  - actual outcomes section first
  - rule replay section second
  - required replay disclosure
- [ ] Verify route and contract tests pass.

### Task 6: Verify runtime and render

**Files:**
- Verify only: public API and public web files above

- [ ] Run focused Python contract/service tests.
- [ ] Run public-web build or typecheck.
- [ ] Verify the page in the browser if the local API/runtime is available.
