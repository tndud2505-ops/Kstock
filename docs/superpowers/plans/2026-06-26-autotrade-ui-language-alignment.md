# Autotrade UI Language Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align the local `/autotrade` operator surface with the shared local/public UI language while keeping execution behavior, account controls, and broker boundaries local-only.

**Architecture:** Reuse existing `KIWOMWEB` common presentation primitives instead of moving autotrade controls into `ui-shared`. Codify the rule in docs and validators so future UI cleanup keeps the same split: shared read-only language, local-only execution behavior.

**Tech Stack:** React, TypeScript, Vite, PowerShell validators, Python unittest contracts

---

### Task 1: Lock the new UI-boundary contract in tests

**Files:**
- Modify: `tests/test_operator_ui_copy_contract.py`
- Modify: `tests/test_web_split_docs_contract.py`

- [ ] **Step 1: Add a failing operator UI contract for shared local presentation primitives**

```python
    def test_autotrade_uses_local_shared_metric_cards_without_ui_shared_runtime(self) -> None:
        content = self.read(AUTOTRADE_PAGE)
        metric_card = self.read(ROOT / "KIWOMWEB" / "src" / "components" / "common" / "MetricCard.tsx")

        self.assertIn('import { MetricCard } from "../../components/common/MetricCard";', content)
        self.assertIn("<MetricCard", content)
        self.assertNotIn("autotrade-summary-card", content)
        self.assertNotIn("ui-shared", content)
        self.assertIn("metric-card-", metric_card)
```

- [ ] **Step 2: Add a failing docs contract for the shared-UI-language rule**

```python
        self.assertIn("same visual language as the public product", role)
        self.assertIn("local shared presentation primitives", implementation)
        self.assertIn("same UI language as the public product", harness_readme)
```

- [ ] **Step 3: Run the focused tests and confirm they fail for the expected reasons**

Run: `.venv\Scripts\python.exe -m unittest tests.test_operator_ui_copy_contract tests.test_web_split_docs_contract -v`
Expected: FAIL because `AutoTradePage.tsx` does not yet use `MetricCard` and the docs/readmes do not yet mention the shared UI-language rule.

### Task 2: Refactor the autotrade summary shell onto shared local presentation primitives

**Files:**
- Modify: `KIWOMWEB/src/components/common/MetricCard.tsx`
- Modify: `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`
- Modify: `KIWOMWEB/src/app/AppLayout.tsx`
- Modify: `KIWOMWEB/src/styles/global.css`

- [ ] **Step 1: Extend `MetricCard` for toned and compact operator summaries**

```tsx
type MetricCardTone = "positive" | "warning" | "danger" | "muted" | "info";

export function MetricCard({
  label,
  value,
  hint,
  accent = false,
  extra,
  className = "",
  tone = "muted",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  accent?: boolean;
  extra?: ReactNode;
  className?: string;
  tone?: MetricCardTone;
}) {
  return (
    <article className={`metric-card metric-card-${tone}${accent ? " metric-card-accent" : ""}${className ? ` ${className}` : ""}`.trim()}>
```

- [ ] **Step 2: Replace the custom autotrade summary-card markup with `MetricCard`**

```tsx
            <div className="autotrade-summary-grid autotrade-summary-grid-inline">
              {[
                operatorSummary.current,
                operatorSummary.engine,
                operatorSummary.account,
                operatorSummary.scan,
                operatorSummary.issue,
                operatorSummary.action,
              ].map((item) => (
                <MetricCard
                  key={item.label}
                  label={item.label}
                  value={item.value}
                  hint={item.detail}
                  tone={item.tone}
                  className="metric-card-compact"
                />
              ))}
            </div>
```

- [ ] **Step 3: Tighten the route-band copy so the operator boundary is explicit**

```tsx
          <strong>{isOperatorOnlyRoute ? "공개 웹과 같은 UI 언어 · 자동매매 전용 화면" : "공개 웹과 같은 읽기 화면"}</strong>
          <span>
            {isOperatorOnlyRoute
              ? "같은 화면 언어를 쓰되 계좌, 주문, Gateway 상태와 실행 제어는 이 화면에만 둡니다."
              : "검색과 산업군 화면은 공개 웹 UI와 같은 읽기 전용 기준을 따릅니다."}
          </span>
```

- [ ] **Step 4: Remove dead summary-card-specific CSS and add reusable metric-card tone/compact styling**

```css
.metric-card-positive .metric-card-value {
  color: #1b7a57;
}

.metric-card-warning .metric-card-value,
.metric-card-info .metric-card-value {
  color: #9a6a18;
}

.metric-card-danger .metric-card-value {
  color: #9f2f2f;
}

.metric-card-compact {
  gap: 6px;
  padding: 10px 12px;
}
```

- [ ] **Step 5: Run the focused UI contract tests and confirm they pass**

Run: `.venv\Scripts\python.exe -m unittest tests.test_operator_ui_copy_contract -v`
Expected: PASS

### Task 3: Update docs and validators so the boundary stays durable

**Files:**
- Modify: `docs/process/modules/web-frontend/role.md`
- Modify: `docs/process/modules/web-frontend/implementation.md`
- Modify: `.workbench/README.md`
- Modify: `.workbench/sites/kiwom-local-web/README.md`
- Modify: `.workbench/sites/kiwom-local-web/validators/README.md`
- Modify: `.workbench/sites/kiwom-local-web/validators/validate_local_web_service.ps1`
- Create: `docs/daily_history/2026-06-26.md`

- [ ] **Step 1: Add the UI-language rule to frontend docs and local harness docs**

```md
- Operator-only pages may share the same visual language as the public product through local shared presentation primitives, but execution controls stay local-only.
```

- [ ] **Step 2: Teach the local validator to check the new presentation boundary**

```powershell
foreach ($token in @("../../components/common/MetricCard", "<MetricCard", "공개 웹과 같은 UI 언어")) {
    if ($content -notlike "*$token*") {
        Add-Failure "operator surface must retain shared UI-language token $token"
    }
}
```

- [ ] **Step 3: Record the change in today’s daily history**

```md
## Autotrade UI Language Alignment
- Moved the `/autotrade` operator summary strip onto shared local presentation primitives so the local operator page reads closer to the public-safe surfaces without moving execution controls into `ui-shared`.
- Updated frontend docs and local workbench validators to state that operator-only pages may share the same UI language as the public product while keeping autotrade, account, order, and Gateway behavior local-only.
```

- [ ] **Step 4: Run the docs and validator contracts**

Run: `.venv\Scripts\python.exe -m unittest tests.test_web_split_docs_contract -v`
Expected: PASS

Run: `powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-local-web\validators\validate_local_web_service.ps1`
Expected: `kiwom-local-web validator passed`

### Task 4: Verify the rendered autotrade screen

**Files:**
- Verify only: `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`

- [ ] **Step 1: Build the local operator app**

Run: `npm run build`
Expected: build succeeds in `KIWOMWEB`

- [ ] **Step 2: Start or reuse the local app and inspect `/autotrade`**

Run: the repo’s existing local launcher or dev server path for `KIWOMWEB`
Expected: `/autotrade` loads with the compact metric-card summary strip and no route-boundary regression

- [ ] **Step 3: Check desktop and mobile rendered states**

Run: browser or Playwright validation against `/autotrade`
Expected: page identity correct, no blank shell, no framework overlay, no relevant console errors, summary strip renders with the shared local metric-card language, and the main candidate/ledger/operator controls still work visually.
