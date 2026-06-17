# Public API Boundary Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a new read-only `public_api.py` surface for public score/search access while leaving the existing Gateway, operator API, and live autotrade behavior unchanged.

**Architecture:** Keep `platform/api/kiwoom_session_gateway.py` as the only Kiwoom session/order owner. Keep `platform/api/api_server.py` as the operator API plus operator SPA host. Add `platform/api/public_api.py` as a second FastAPI app with a strict read-only whitelist and no account, gateway, autotrade, strategy-control, or operator-workbench routes.

**Tech Stack:** FastAPI, existing domain query services, existing long-term research services, unittest, existing PowerShell launch scripts

---

## Phase-1 Boundary Definition

**Keep in Gateway responsibility only**
- Kiwoom OpenAPI login/session ownership
- cached/live account snapshot access
- quote and order-preview requests
- live order submit
- chejan/order-history event access

**Operator-only API in phase 1**
- `/api/account/*`
- `/api/gateway/*`
- `/api/autotrade/*`
- `/api/strategy/*`
- `/api/dashboard`
- `/api/research-lab/summary`
- `/api/watchlist/*`
- `/api/longterm/groups`
- `/api/longterm/universe-audit`
- `/api/longterm/reviews`
- `/api/longterm/issues`
- every mutating `/api/longterm/*` endpoint
- operator SPA/static routes:
  - `/`
  - `/index.html`
  - `/assets/{asset_path:path}`
  - `/manifest.webmanifest`
  - `/sw.js`
  - `/{frontend_path:path}`

**Public read-only whitelist in phase 1**
- `/health`
- `/api/meta/snapshot`
- `/api/meta/filters`
- `/api/signals/bullish`
- `/api/signals/bearish`
- `/api/signals/breakdown`
- `/api/signals/search`
- `/api/scan/results`
- `/api/stocks/{code}`
- `/api/stocks/{code}/chart`
- `/api/longterm/summary`
- `/api/longterm/taxonomy`
- `/api/longterm/themes`
- `/api/longterm/theme-map`
- `/api/longterm/evidence`

**Phase-1 exclusions on purpose**
- Do not expose `/api/research-lab/summary` yet because it is operator-workbench oriented and links to internal review flows.
- Do not expose `/api/watchlist/*` yet because identity, ownership, and abuse controls are not defined.
- Do not expose `/api/longterm/issues`, `/reviews`, `/groups`, or `/universe-audit` yet because they support operator review and curation workflows.
- Do not reuse `KIWOM_RESEARCH_ONLY_API` as the full public boundary because it still serves the operator SPA and leaves non-public read paths mixed into the same app.

### Task 1: Lock the boundary with contract tests

**Files:**
- Create: `C:\DeVelop\Stock_Trading\tests\test_public_api_contract.py`

- [ ] Load `platform/api/public_api.py` directly with `spec_from_file_location` so the test does not depend on package path quirks.
- [ ] Assert the app registers every phase-1 public route from this plan.
- [ ] Assert the app does not register any `/api/account/`, `/api/gateway/`, `/api/autotrade/`, `/api/strategy/`, `/api/watchlist/`, `/api/research-lab/summary`, or operator SPA fallback routes.
- [ ] Assert the public app has no route handler for `/{frontend_path:path}`.

### Task 2: Create the public FastAPI entry point

**Files:**
- Create: `C:\DeVelop\Stock_Trading\platform\api\public_api.py`

- [ ] Create a second `FastAPI` app with its own title/description and CORS policy.
- [ ] Reuse only read-only domain/query imports already proven in `api_server.py`.
- [ ] Recreate a minimal `_ok()`/`_err()` envelope helper locally so `public_api.py` does not need the operator web-shell path.
- [ ] Do not import or call `_get_web_shell_service()`.
- [ ] Do not mount or serve the operator SPA build from the public app.

### Task 3: Implement the public whitelist only

**Files:**
- Create: `C:\DeVelop\Stock_Trading\platform\api\public_api.py`

- [ ] Add `/health` with a lightweight server-time response.
- [ ] Add the read-only meta/signal/scan/stock routes from the whitelist.
- [ ] Add only the read-only long-term routes from the whitelist.
- [ ] Keep response payloads compatible with the existing envelope style so a future public frontend can consume them with the current `apiRequest()` helper shape.
- [ ] Keep any long-term response safety flags such as `research_only` / `autotrade_eligible=False` intact where the existing builders already provide them.

### Task 4: Keep operator behavior unchanged

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\platform\api\api_server.py`

- [ ] Avoid route deletions or operator endpoint renames in phase 1.
- [ ] Avoid touching Gateway session ownership, account refresh logic, order preview/submit, or autotrade state/control code.
- [ ] If read-only helper extraction becomes necessary, limit edits to pure query/helper functions and leave `_get_web_shell_service()` call sites unchanged.
- [ ] Keep the operator SPA hosting routes in `api_server.py`.

### Task 5: Add a simple public-server launch path

**Files:**
- Create: `C:\DeVelop\Stock_Trading\scripts\ensure_public_api_server.ps1`
- Modify: `C:\DeVelop\Stock_Trading\docs\PROJECT_MAP.md`

- [ ] Add a small PowerShell helper that starts or verifies `public_api.py` on a dedicated port such as `8100`.
- [ ] Keep it separate from the existing Gateway/operator launch flow so the public server cannot accidentally control autotrade.
- [ ] Document the new public API entry point in `docs/PROJECT_MAP.md` under root entry points and API routing notes.

### Task 6: Verify the boundary end to end

**Files:**
- Create: `C:\DeVelop\Stock_Trading\tests\test_public_api_contract.py`
- Modify: `C:\DeVelop\Stock_Trading\docs\daily_history\2026-06-11.md`

- [ ] Run `C:\DeVelop\Stock_Trading\.venv\Scripts\python.exe -m unittest tests.test_public_api_contract`
- [ ] Run `C:\DeVelop\Stock_Trading\.venv\Scripts\python.exe -m unittest tests.test_api_server_proxy_contract tests.test_longterm_api_contract`
- [ ] Verify the operator API still imports and the public contract test proves the new whitelist/exclusion boundary.
- [ ] Record the boundary decision, public route whitelist, and verification commands in daily history.

### Task 7: Prepare the frontend follow-up without mixing scopes

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\docs\PROJECT_MAP.md`
- Modify: `C:\DeVelop\Stock_Trading\AI_CONTEXT.md`

- [ ] Record that the existing `KIWOMWEB` remains the operator console in phase 1.
- [ ] Record that the future public score/search frontend should target `public_api.py` only.
- [ ] Leave the actual public-web UI implementation for the next plan so the backend boundary lands first.
