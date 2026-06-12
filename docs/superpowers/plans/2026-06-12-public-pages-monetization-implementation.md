# Public Pages Monetization UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the existing `public-web` app into a Cloudflare Pages-friendly public product with free preview limits, upgrade prompts, and a pricing route while keeping the public boundary read-only.

**Architecture:** Keep the current static Vite app and existing read-only public API contract. Add a small monetization config layer plus reusable public-web UI components for preview caps, locked sections, and upgrade CTAs, then apply them across scanner, long-term, stock detail, and a new pricing page.

**Tech Stack:** React 18, React Router, TanStack Query, TypeScript, Vite, Python contract tests

---

### Task 1: Extend the public route and scaffold contract

**Files:**
- Modify: `tests/test_public_web_scaffold_contract.py`
- Modify: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\app\App.tsx`
- Create: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\pages\PricingPage.tsx`

- [ ] **Step 1: Write the failing contract assertions**

```python
app_content = (PUBLIC_WEB / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
for route in ('"/scanner"', '"/longterm"', '"/stocks/:code"', '"/pricing"'):
    self.assertIn(route, app_content)

self.assertTrue((PUBLIC_WEB / "src" / "pages" / "PricingPage.tsx").is_file())
```

- [ ] **Step 2: Run the contract test and verify it fails**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: FAIL because `"/pricing"` and `PricingPage.tsx` do not exist yet.

- [ ] **Step 3: Add the route and pricing page**

```tsx
import { PricingPage } from "../pages/PricingPage";

<Route path="/pricing" element={<PricingPage />} />
```

```tsx
export function PricingPage() {
  return <div>...</div>;
}
```

- [ ] **Step 4: Re-run the contract test**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: PASS for the new route/file contract.

- [ ] **Step 5: Commit**

```bash
git add tests/test_public_web_scaffold_contract.py public-web/src/app/App.tsx public-web/src/pages/PricingPage.tsx
git commit -m "feat: add pricing route to public web"
```

### Task 2: Add shared preview gating and upgrade UI

**Files:**
- Create: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\config\monetization.ts`
- Create: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\components\UpgradePrompt.tsx`
- Create: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\components\LockedFeaturePanel.tsx`
- Create: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\components\PreviewLimitBanner.tsx`
- Modify: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\styles\global.css`

- [ ] **Step 1: Write the failing scaffold assertions for monetization UI primitives**

```python
for path in (
    PUBLIC_WEB / "src" / "config" / "monetization.ts",
    PUBLIC_WEB / "src" / "components" / "UpgradePrompt.tsx",
    PUBLIC_WEB / "src" / "components" / "LockedFeaturePanel.tsx",
    PUBLIC_WEB / "src" / "components" / "PreviewLimitBanner.tsx",
):
    self.assertTrue(path.is_file(), f"missing monetization UI file: {path}")
```

- [ ] **Step 2: Run the contract test and verify it fails**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: FAIL because the monetization files do not exist yet.

- [ ] **Step 3: Create the config and components with minimal props**

```ts
export const FREE_PREVIEW_LIMITS = {
  scannerRows: 12,
  longTermCandidates: 6,
  longTermThemes: 6,
  industries: 8,
  stockReasons: 3,
} as const;
```

```tsx
export function UpgradePrompt({ ...props }) {
  return <section className="upgrade-prompt">...</section>;
}
```

- [ ] **Step 4: Re-run the contract test**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: PASS for the new file contract.

- [ ] **Step 5: Commit**

```bash
git add public-web/src/config/monetization.ts public-web/src/components/UpgradePrompt.tsx public-web/src/components/LockedFeaturePanel.tsx public-web/src/components/PreviewLimitBanner.tsx public-web/src/styles/global.css tests/test_public_web_scaffold_contract.py
git commit -m "feat: add public preview gating ui primitives"
```

### Task 3: Rework the Pages-facing shell and scanner conversion path

**Files:**
- Modify: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\app\AppLayout.tsx`
- Modify: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\pages\ScannerPage.tsx`
- Modify: `tests/test_public_web_scaffold_contract.py`

- [ ] **Step 1: Write the failing content assertions**

```python
layout_content = (PUBLIC_WEB / "src" / "app" / "AppLayout.tsx").read_text(encoding="utf-8")
for token in ("Pricing", "Upgrade", "Scanner", "Long-term"):
    self.assertIn(token, layout_content)

scanner_page = (PUBLIC_WEB / "src" / "pages" / "ScannerPage.tsx").read_text(encoding="utf-8")
for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt", "PreviewLimitBanner"):
    self.assertIn(token, scanner_page)
```

- [ ] **Step 2: Run the contract test and verify it fails**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: FAIL because the layout and scanner page do not contain the monetization tokens yet.

- [ ] **Step 3: Implement the shell and scanner preview flow**

```tsx
<NavLink to="/pricing">Pricing</NavLink>
<a className="nav-cta" href="/pricing">Upgrade</a>
```

```tsx
const visibleRows = filteredRows.slice(0, FREE_PREVIEW_LIMITS.scannerRows);
const hiddenRowCount = Math.max(filteredRows.length - visibleRows.length, 0);
```

- [ ] **Step 4: Re-run the contract test**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: PASS with the new navigation and scanner monetization wiring present.

- [ ] **Step 5: Commit**

```bash
git add public-web/src/app/AppLayout.tsx public-web/src/pages/ScannerPage.tsx tests/test_public_web_scaffold_contract.py
git commit -m "feat: rework public shell and scanner preview flow"
```

### Task 4: Apply preview limits to long-term and stock detail

**Files:**
- Modify: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\pages\LongTermPage.tsx`
- Modify: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web\src\pages\StockDetailPage.tsx`
- Modify: `tests/test_public_web_scaffold_contract.py`

- [ ] **Step 1: Write the failing content assertions**

```python
longterm_page = (PUBLIC_WEB / "src" / "pages" / "LongTermPage.tsx").read_text(encoding="utf-8")
for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt", "LockedFeaturePanel"):
    self.assertIn(token, longterm_page)

stock_page = (PUBLIC_WEB / "src" / "pages" / "StockDetailPage.tsx").read_text(encoding="utf-8")
for token in ("FREE_PREVIEW_LIMITS", "UpgradePrompt"):
    self.assertIn(token, stock_page)
```

- [ ] **Step 2: Run the contract test and verify it fails**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: FAIL because the long-term and stock detail pages are not using preview gating yet.

- [ ] **Step 3: Implement the preview limits**

```tsx
<LongTermPublicOverview
  candidateLimit={FREE_PREVIEW_LIMITS.longTermCandidates}
  themeLimit={FREE_PREVIEW_LIMITS.longTermThemes}
/>
```

```tsx
<StockDetailReasonList
  reasons={detail.signal_reasons}
  limit={FREE_PREVIEW_LIMITS.stockReasons}
/>
```

- [ ] **Step 4: Re-run the contract test**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py -q`
Expected: PASS with both pages wired to the shared preview model.

- [ ] **Step 5: Commit**

```bash
git add public-web/src/pages/LongTermPage.tsx public-web/src/pages/StockDetailPage.tsx tests/test_public_web_scaffold_contract.py
git commit -m "feat: apply preview gates to long-term and stock detail"
```

### Task 5: Verify the Pages-ready build and record the change

**Files:**
- Modify: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\docs\daily_history\2026-06-12.md`

- [ ] **Step 1: Run the public contract tests**

Run: `python -m pytest tests/test_public_web_scaffold_contract.py tests/test_public_runtime_launch_contract.py -q`
Expected: PASS

- [ ] **Step 2: Run the frontend type/build verification**

Run: `npm run build`
Working directory: `C:\Users\local-user\.codex\worktrees\9d9b\KIWOM\public-web`
Expected: Vite build completes and emits `dist`

- [ ] **Step 3: Record the Pages monetization UI work**

```markdown
- public-web monetization pass:
  - added pricing route
  - added free preview caps and upgrade prompts
  - reworked public shell copy for Pages-facing product use
```

- [ ] **Step 4: Commit**

```bash
git add docs/daily_history/2026-06-12.md
git commit -m "docs: record public pages monetization ui rollout"
```

- [ ] **Step 5: Final review**

Confirm:
- `/scanner`, `/longterm`, `/stocks/:code`, `/pricing` all exist
- no autotrade/account/gateway/operator routes leaked into public-web
- the UI reads as a product, not an internal operator console
- free preview remains useful before upgrade prompts appear
