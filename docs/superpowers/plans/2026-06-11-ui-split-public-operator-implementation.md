# Public And Operator UI Split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the first executable UI split by keeping `KIWOMWEB` as the operator console, scaffolding a separate `public-web` read-only app, and extracting the first shared read-only UI/data contracts without exposing autotrade, account, order, or gateway controls.

**Architecture:** Keep the existing operator app and API intact while introducing a new `public-web` app that talks only to `platform/api/public_api.py`. Add a repo-level `ui-shared` layer for presentational components and public read models, then migrate the scanner, long-term, and stock-detail public flows onto those shared contracts incrementally.

**Tech Stack:** React, TypeScript, Vite, TanStack Query, FastAPI read-only public API, unittest, existing KIWOMWEB component patterns

---

## File Structure Lock

**Create**

- `C:\DeVelop\Stock_Trading\public-web\package.json`
- `C:\DeVelop\Stock_Trading\public-web\tsconfig.json`
- `C:\DeVelop\Stock_Trading\public-web\vite.config.ts`
- `C:\DeVelop\Stock_Trading\public-web\index.html`
- `C:\DeVelop\Stock_Trading\public-web\src\main.tsx`
- `C:\DeVelop\Stock_Trading\public-web\src\app\App.tsx`
- `C:\DeVelop\Stock_Trading\public-web\src\app\AppLayout.tsx`
- `C:\DeVelop\Stock_Trading\public-web\src\api\client.ts`
- `C:\DeVelop\Stock_Trading\public-web\src\api\signalsApi.ts`
- `C:\DeVelop\Stock_Trading\public-web\src\api\longtermApi.ts`
- `C:\DeVelop\Stock_Trading\public-web\src\api\stocksApi.ts`
- `C:\DeVelop\Stock_Trading\public-web\src\pages\ScannerPage.tsx`
- `C:\DeVelop\Stock_Trading\public-web\src\pages\LongTermPage.tsx`
- `C:\DeVelop\Stock_Trading\public-web\src\pages\StockDetailPage.tsx`
- `C:\DeVelop\Stock_Trading\ui-shared\components\StatusBadge.tsx`
- `C:\DeVelop\Stock_Trading\ui-shared\components\Panel.tsx`
- `C:\DeVelop\Stock_Trading\ui-shared\components\EmptyState.tsx`
- `C:\DeVelop\Stock_Trading\ui-shared\components\MetricCard.tsx`
- `C:\DeVelop\Stock_Trading\ui-shared\components\ScoreBar.tsx`
- `C:\DeVelop\Stock_Trading\ui-shared\components\FreshnessHint.tsx`
- `C:\DeVelop\Stock_Trading\ui-shared\types\apiEnvelope.ts`
- `C:\DeVelop\Stock_Trading\ui-shared\types\publicSignals.ts`
- `C:\DeVelop\Stock_Trading\ui-shared\types\publicLongterm.ts`
- `C:\DeVelop\Stock_Trading\ui-shared\types\publicStocks.ts`
- `C:\DeVelop\Stock_Trading\ui-shared\utils\formatters.ts`
- `C:\DeVelop\Stock_Trading\tests\test_public_ui_split_contract.md`

**Modify**

- `C:\DeVelop\Stock_Trading\platform\api\public_api.py`
- `C:\DeVelop\Stock_Trading\docs\PROJECT_MAP.md`
- `C:\DeVelop\Stock_Trading\AI_CONTEXT.md`
- `C:\DeVelop\Stock_Trading\docs\daily_history\2026-06-11.md`

**Leave untouched in this plan**

- `C:\DeVelop\Stock_Trading\platform\api\kiwoom_session_gateway.py`
- `C:\DeVelop\Stock_Trading\platform\api\api_server.py` trading/account/gateway behavior
- `C:\DeVelop\Stock_Trading\KIWOMWEB\src\pages\AutoTradePage.tsx`
- `C:\DeVelop\Stock_Trading\KIWOMWEB\src\pages\ResearchLabPage.tsx`

### Task 1: Lock the UI ownership contract in docs

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\docs\PROJECT_MAP.md`
- Modify: `C:\DeVelop\Stock_Trading\AI_CONTEXT.md`
- Modify: `C:\DeVelop\Stock_Trading\docs\daily_history\2026-06-11.md`

- [ ] Add a `public-web` entry under core folders and note that `KIWOMWEB` is the operator console while `public-web` is the read-only public app.
- [ ] Add a short AI-context note that public UI work must not import or expose account, autotrade, order, gateway, or research-lab controls.
- [ ] Record the ownership decision in daily history with the `public-web`, `KIWOMWEB`, and `ui-shared` split.
- [ ] Commit:

```bash
git add docs/PROJECT_MAP.md AI_CONTEXT.md docs/daily_history/2026-06-11.md
git commit -m "docs: record public and operator UI ownership"
```

### Task 2: Extract shared public read models first

**Files:**
- Create: `C:\DeVelop\Stock_Trading\ui-shared\types\apiEnvelope.ts`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\types\publicSignals.ts`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\types\publicLongterm.ts`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\types\publicStocks.ts`
- Test: `C:\DeVelop\Stock_Trading\tests\test_public_ui_split_contract.md`

- [ ] Define the public envelope and public read-only models so `public-web` never depends on operator types.
- [ ] Keep `PublicSignalRow` limited to read-only screener fields.
- [ ] Keep `PublicLongTermBoard` limited to summary/evidence/theme data and preserve `research_only` / `autotrade_eligible`.
- [ ] Keep `PublicStockDetail` free of watchlist mutation and operator runtime data.
- [ ] Add a markdown contract note listing the allowed model fields and explicitly banning account/order/gateway/autotrade fields.
- [ ] Commit:

```bash
git add ui-shared/types tests/test_public_ui_split_contract.md
git commit -m "feat: add shared public read models"
```

### Task 3: Extract the first shared presentational primitives

**Files:**
- Create: `C:\DeVelop\Stock_Trading\ui-shared\components\StatusBadge.tsx`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\components\Panel.tsx`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\components\EmptyState.tsx`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\components\MetricCard.tsx`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\components\ScoreBar.tsx`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\components\FreshnessHint.tsx`
- Create: `C:\DeVelop\Stock_Trading\ui-shared\utils\formatters.ts`

- [ ] Copy only presentational logic from operator-safe components.
- [ ] Remove imports tied to `accountApi`, `autotradeApi`, runtime stores, or operator-specific status language.
- [ ] Keep props generic enough for both screener and long-term screens.
- [ ] Prefer formatter helpers that return display strings only and do not know about operator workflow.
- [ ] Commit:

```bash
git add ui-shared/components ui-shared/utils
git commit -m "feat: add shared public UI primitives"
```

### Task 4: Scaffold the `public-web` app shell

**Files:**
- Create: `C:\DeVelop\Stock_Trading\public-web\package.json`
- Create: `C:\DeVelop\Stock_Trading\public-web\tsconfig.json`
- Create: `C:\DeVelop\Stock_Trading\public-web\vite.config.ts`
- Create: `C:\DeVelop\Stock_Trading\public-web\index.html`
- Create: `C:\DeVelop\Stock_Trading\public-web\src\main.tsx`
- Create: `C:\DeVelop\Stock_Trading\public-web\src\app\App.tsx`
- Create: `C:\DeVelop\Stock_Trading\public-web\src\app\AppLayout.tsx`

- [ ] Mirror the minimal Vite/React baseline from `KIWOMWEB` without carrying over operator routes or status shell logic.
- [ ] Create routes only for `/scanner`, `/longterm`, and `/stocks/:code`.
- [ ] Give the public layout its own neutral navigation without autotrade/account concepts.
- [ ] Keep the app ready to point at `VITE_API_BASE` for `public_api.py`.
- [ ] Commit:

```bash
git add public-web/package.json public-web/tsconfig.json public-web/vite.config.ts public-web/index.html public-web/src
git commit -m "feat: scaffold public web app"
```

### Task 5: Add the public-web API clients

**Files:**
- Create: `C:\DeVelop\Stock_Trading\public-web\src\api\client.ts`
- Create: `C:\DeVelop\Stock_Trading\public-web\src\api\signalsApi.ts`
- Create: `C:\DeVelop\Stock_Trading\public-web\src\api\longtermApi.ts`
- Create: `C:\DeVelop\Stock_Trading\public-web\src\api\stocksApi.ts`
- Modify: `C:\DeVelop\Stock_Trading\platform\api\public_api.py`

- [ ] Keep the client envelope shape compatible with the current `apiRequest()` pattern.
- [ ] Point every `public-web` client only at read-only public endpoints.
- [ ] Do not create any account, autotrade, watchlist-write, research-lab, or gateway clients in `public-web`.
- [ ] If `public_api.py` is missing any required read-only payload, add only the missing read route there.
- [ ] Commit:

```bash
git add public-web/src/api platform/api/public_api.py
git commit -m "feat: wire public web to read-only api"
```

### Task 6: Implement the public scanner page

**Files:**
- Create: `C:\DeVelop\Stock_Trading\public-web\src\pages\ScannerPage.tsx`
- Modify: `C:\DeVelop\Stock_Trading\platform\api\public_api.py`

- [ ] Build the page around `PublicSignalRow` and shared display components.
- [ ] Support read-only filter/search flows using public meta and scan/signal routes.
- [ ] Do not call `refreshAutoTradeScan` or any operator action.
- [ ] Route row clicks to `/stocks/:code`.
- [ ] Commit:

```bash
git add public-web/src/pages/ScannerPage.tsx platform/api/public_api.py
git commit -m "feat: add public scanner page"
```

### Task 7: Implement the public long-term page

**Files:**
- Create: `C:\DeVelop\Stock_Trading\public-web\src\pages\LongTermPage.tsx`
- Modify: `C:\DeVelop\Stock_Trading\platform\api\public_api.py`

- [ ] Build the page from `PublicLongTermBoard` plus shared score/freshness components.
- [ ] Show only candidate/theme/taxonomy/evidence summary views.
- [ ] Exclude groups, queue state, reviews, issue actions, mapping actions, and promotion controls.
- [ ] Preserve `research_only` messaging and keep `autotrade_eligible` visibly false where appropriate.
- [ ] Commit:

```bash
git add public-web/src/pages/LongTermPage.tsx platform/api/public_api.py
git commit -m "feat: add public longterm page"
```

### Task 8: Implement the public stock detail page

**Files:**
- Create: `C:\DeVelop\Stock_Trading\public-web\src\pages\StockDetailPage.tsx`
- Modify: `C:\DeVelop\Stock_Trading\platform\api\public_api.py`

- [ ] Reuse read-only stock detail and chart payloads only.
- [ ] Remove watchlist writes and any operator workflow CTA.
- [ ] Keep score and chart panels aligned with the scanner and long-term public visual language.
- [ ] Commit:

```bash
git add public-web/src/pages/StockDetailPage.tsx platform/api/public_api.py
git commit -m "feat: add public stock detail page"
```

### Task 9: Keep operator-only code internal by rule

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\app\App.tsx`
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\api\scanApi.ts`
- Modify: `C:\DeVelop\Stock_Trading\KIWOMWEB\src\api\longtermApi.ts`

- [ ] Add light comments or module-level organization only where needed to make read-only vs operator-only ownership obvious.
- [ ] Do not remove operator pages yet.
- [ ] Keep watchlist writes and long-term operator mutations in the operator app only.
- [ ] Avoid importing anything from `public-web` back into `KIWOMWEB`.
- [ ] Commit:

```bash
git add KIWOMWEB/src/app/App.tsx KIWOMWEB/src/api/scanApi.ts KIWOMWEB/src/api/longtermApi.ts
git commit -m "refactor: mark operator-only ui ownership"
```

### Task 10: Verify the split boundary

**Files:**
- Modify: `C:\DeVelop\Stock_Trading\docs\daily_history\2026-06-11.md`

- [ ] Run `C:\DeVelop\Stock_Trading\.venv\Scripts\python.exe -m unittest tests.test_public_api_contract`
- [ ] Run `C:\DeVelop\Stock_Trading\.venv\Scripts\python.exe -m unittest tests.test_api_server_proxy_contract tests.test_longterm_api_contract`
- [ ] Run `C:\DeVelop\Stock_Trading\public-web> npm run build`
- [ ] Run `C:\DeVelop\Stock_Trading\KIWOMWEB> npm run build`
- [ ] Confirm by inspection that `public-web` contains no imports from:
  - `accountApi`
  - `autotradeApi`
  - `researchLabApi`
  - operator runtime stores
- [ ] Record the completed migration slice and verification evidence in daily history.

## Plan Self-Review

Spec coverage:

- operator vs public UI boundary: covered by Tasks 1, 4, and 9
- shared components and contracts: covered by Tasks 2 and 3
- safe public subset only: covered by Tasks 5 through 8
- preserve internal trading controls: covered by Tasks 1, 5, 9, and 10

Placeholder scan:

- no `TODO`, `TBD`, or implied future code steps without a named task

Type consistency:

- public UI uses `PublicSignalRow`, `PublicLongTermBoard`, and
  `PublicStockDetail`
- operator UI stays on existing internal contracts until later migration
