# Review Execution Board

Date: `2026-05-05`
Owner: `chief`
Mode: implementation plus reviewer loop until closure

## Completion rule

A review item is only complete when all of the following are true:

- the user comment is reflected in visible UI or runtime behavior
- the change is wired to real backend data or an explicit empty/error/blocked state
- legacy fallback behavior no longer makes an old path look valid
- targeted verification passes
- reviewer signs off or returns a concrete rework note

## Workstreams

### 1. Scan page rework

Owner: `web-frontend` plus `scan-analysis`
Status: in progress

- Merge old scan detail and scan result areas into one workspace.
- Place filters above the table, not in separate large panels.
- Keep only active filter chips after apply.
- Remove repeated rule-card flows.
- Prevent stale snapshot and missing-meta states from looking valid.

### 2. Autotrade console and backend control

Owner: `web-frontend` plus `broker-integration` plus `decisioning-trading`
Status: in progress

Target architecture for this workstream is the web-shell backend control path defined in:

- `docs/strategy/AUTOTRADE_RECOMMENDATION_AND_RISK_LOGIC_2026-05-05.md`

Required runtime outcomes:

- page centers on account, engine, positions, orders, and daily activity
- backend exposes explicit `mode`, `start`, and `stop` control endpoints
- runtime account credentials are injected without persisting secrets to repo files
- real mode cannot start without explicit confirmation and readiness
- real accepted orders are represented as `SUBMITTED`, not fake-filled
- paper mode remains usable as the safe default
- known live-sync gaps are visible and reviewable, not hidden

### 3. Sidebar and shell cleanup

Owner: `web-frontend`
Status: in progress

- Simplify left sidebar visual design.
- Remove noisy marketing and MVP copy.
- Keep shell focused on operator workflow.

### 4. Legacy runtime and stale-screen prevention

Owner: `desktop-runtime` plus `platform-contracts`
Status: in progress

- Ensure only the current workspace server can own port `8000`.
- Prevent stale shell rendering when backend is unavailable.
- Keep cache policy split between shell HTML and hashed assets.
- Ensure workspace signature gating is part of the runtime validation path.

## Agent assignments

- `Poincare`: `platform/api/api_server.py`, static serving, cache, legacy fallback removal
- `Euclid`: startup/runtime path, `api_server.py`, `start_kiwoom_web_app.bat`, port `8000` ownership
- `Erdos`: frontend fallback/state cleanup, stale UI prevention, shell behavior
- `Noether`: scan page implementation owner
- `Bohr`: autotrade page implementation owner
- `Laplace`: scan/autotrade data-contract and API wiring checker
- `reviewer-ui-runtime`: independent reviewer for user comments, visible UI, and runtime closure

## Reviewer protocol

Reviewer owner: `Pauli`

Every implementation handoff must follow this order:

1. Implementation agent finishes its owned change.
2. The implementation agent reports changed files and visible or runtime outcome.
3. `Pauli` reviews the exact workstream against user intent and runtime behavior.
4. Only `approved` allows the chief to close that item.
5. `rework` or `blocked` must be routed back to the owner with the reviewer note attached.

The reviewer must return one of the following per workstream:

- `approved`
- `rework`
- `blocked`

The reviewer is not allowed to approve based only on code structure.

See also:

- `docs/archive/reviews/REVIEWER_AGENT_CHECKLIST.md`
- `docs/strategy/AUTOTRADE_RECOMMENDATION_AND_RISK_LOGIC_2026-05-05.md`

## Reviewer checklist focus for autotrade

The reviewer must explicitly check the following before approving the autotrade workstream.

### Control plane

- `POST /api/autotrade/mode` exists and is wired to backend truth
- `POST /api/autotrade/start` exists and enforces confirmation/readiness
- `POST /api/autotrade/stop` exists and actually stops the engine
- `GET /api/autotrade/state` exposes engine state, mode, and readiness blockers

### Real-money safeguards

- real mode is never active by accident or default
- real start fails closed if backend, login, server mode, account, password, or auth readiness is missing
- blocker reasons are visible to the operator
- runtime credentials are memory-only and not persisted into repo files

### State machine correctness

- `STOPPED` and `RUNNING` transitions behave correctly
- mode change while running is rejected
- pending submitted orders are not treated as filled positions
- duplicate pending submissions for the same symbol are blocked

### Watch levels and decision states

- blocked, watch, actionable, submitted, open, and exit-watch states are distinguishable
- target-1 partial exit cannot fire forever
- real submitted orders stay visibly pending until synchronization exists

### Account and order synchronization

- runtime credentials take precedence over env vars for the active session
- resolved account number is visible in account/autotrade payloads
- paper mode orders show `FILLED`
- real mode orders show `SUBMITTED` on acceptance
- any missing fill/holdings synchronization is called out as an open gap

## Current closure target

Round closure for autotrade requires these runtime truths:

- the web path owns explicit autotrade backend control
- paper mode is safe and usable
- real mode requires deliberate confirmation and readiness
- accepted real orders go through real Kiwoom submission plumbing
- the system does not pretend submitted real orders are already filled
- reviewer can point to any remaining live-sync gap as a documented blocker or approved limitation
