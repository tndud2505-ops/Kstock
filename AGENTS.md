# KIWOM Agent Instructions

## Runtime-specific startup gates

Keep Chat On Steroids bridge checks separate from native coding CLI work.

### When using Chat On Steroids

1. If `read` or `apply_patch` reaches this project, do not diagnose a missing
   approved folder. Folder access and command publication are separate.
2. Before local commands routed through Chat On Steroids, confirm that Core
   published `exec_command`, then run
   `powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\local-user\AppData\Roaming\chat-on-steroids\ensure-managed-roots.ps1" -RequireCommand`.
   If the tool is absent, stop and report a stale/missing Core tool snapshot; do
   not blame the PC, login, Cloudflare, or project permissions.
3. Run the same harness with `-RequireHealthy` only for browser QA that actually
   uses the Chat On Steroids Chrome companion. `connection.ok` proves the
   tunnel and companion pairing for that browser path.

### When using native Codex or Claude Code

- Use the current runtime's published command and browser tools directly. Do not run the Chat
  On Steroids managed-roots harness and do not require its Chrome companion.
- The model/provider does not select a different release workflow. Use the
  existing site harness and its build/seal/smoke/deploy receipts; do not replace
  it with ad hoc npm/Wrangler commands or create model-specific wrappers.

### Production deployment in either runtime

- KSTOCK production runs on N95 `NUCBOX_G3S`, in Windows `KstockUbuntu`,
  at Linux checkout `/home/ubuntu/Kstock`. Use the pinned Windows SSH transport
  and explicitly enter WSL. AWS-named scripts do not select the former AWS host.
- Read the current-host section of `docs/process/aws-operations-strategy.md`
  for the existing Compose chain, single Windows keepalive task and verified
  activation scope. Do not add a parallel boot or deployment owner.
- AWS KSTOCK remains persistently fenced for recovery. Do not release its
  fences without a reconciled reverse handoff; other AWS projects are outside
  this migration's scope.
- Chrome companion pairing is not a deployment prerequisite unless the actual
  deployment mechanism uses that browser companion.
- Fail closed on deployment authentication, target identity, sealed artifact
  integrity, duplicate publication, destructive changes, and recovery.
- A passing unit test is not browser proof, and a preflight is not a deployment.
  Report completion only from the actual deploy tool call and its production
  marker or equivalent receipt.

This repository is a trading system. Treat every recommendation, risk, broker,
order, and autotrade change as potentially loss-making until verified.

## Start Here

Before broad repository search, read:

1. `AI_CONTEXT.md`
2. `docs/project-map.md`
3. `docs/process/operating-system.md`
4. The code paths named by the project map for the current task

Do not scan all folders by default. Use the context map to choose the smallest
useful code and document set.

## Operating Principles

- First principle: do not overfit a contract by turning an observed count,
  fingerprint, timestamp, or current state into another fixed management
  value. Prefer a dynamic sealed identity and one existing bounded harness.
  Pin an exact observed value only when a direct money, authority, credential,
  destructive-deployment, data-integrity, or proven availability risk requires
  it. The detailed decision rule lives only in
  `docs/process/operating-system.md`.
- Be useful, not agreeable. Challenge trading ideas before implementing them.
- Separate code facts, document facts, inference, and unverified hypotheses.
- Prefer warning/scoring/review-first changes before live execution blocks.
- Keep the document structure sharp. Merge/delete stale or duplicate docs when
  their useful content is preserved in core files.
- Never change live order, broker, risk, or position behavior without explicit
  user approval and a rollback path.
- Deployment admission is state-based, never wall-clock-based. Do not block a
  private deployment merely because the Korean market is open. Mid-session
  activation must instead use BUY fences, engine quiescence, exact
  broker/local pending reconciliation, and pre/post runtime receipts. Keep the
  engine's normal trading schedule separate from deployment admission.
- Update durable memory when a conversation or implementation changes project
  direction.
- When a change materially alters strategy meaning, operator workflow, trust
  boundaries, recommendation logic, execution gating, Long-Term research
  semantics, AI Lab semantics, or durable knowledge routing, update the
  relevant internal docs and operator-facing HTML/deck by default.
- Ask only when there are multiple plausible communication targets or the user
  explicitly wants to defer the operator-facing explanation work.

## Canonical Site Vocabulary

- When the user says `사이트`, `site`, or `KSTOCK`, interpret it as the current
  undeployed KSTOCK public site built from `public-web`, unless the user
  explicitly says production, deployed site, live site, or local operator app.
- Use the `KSTOCK pre-deploy site harness` at
  `scripts/run_kstock_site_harness.ps1` as the canonical review entrypoint.
- The default review URL is
  `http://127.0.0.1:4275/anomaly`. Port-only dev servers and the
  deployed Cloudflare site are not the default meaning of `사이트`.

## Knowledge Architecture

- Use one permanent checkout per project. For KSTOCK, start in this checkout
  and follow the [local file retention rules](docs/process/operating-system.md#local-file-retention)
  when an isolated checkout or scratch output is needed.
- The repository root is the Internal Vault for project truth. The current
  checkout is `C:\DeVelop\Kstock`; do not hardcode a sibling clone name in
  scripts or runbooks.
- `C:\DeVelop\Common_Knowledge_Vault` is the reusable external knowledge vault.
- `C:\DeVelop\Kstock\.local-data` is the local raw data layer for logs,
  screenshots, CSV, JSON, and large evidence artifacts. It is excluded from Git
  and Docker builds. `C:\DeVelop\KIWOM_Data` is a hidden compatibility junction
  to this same directory; retain it for existing commands and evidence links.
  The tracked `data/` directory contains source code, not this raw-data layer.
- `00_Hubs/` contains the Internal Vault entry lanes and routing notes.
- `.workbench/` remains support-only and is excluded from default reading unless
  the task explicitly needs validation artifacts or promotion history.

## UI Review Triggering

For requested public search/chart feature implementation, use the project-local
`kstock-feature-delivery` skill. It owns numeric/date evidence, contextual-help
placement and search-to-detail verification; daily competitive research remains
in `kstock-feature-evolution`.

When the user asks in Korean or English to review the KIWOM UI from the real
operator point of view, treat that as a forced UI-workflow request, not a
generic code review.

Common trigger phrases include:

- `ui 보여줘`
- `불편한점`
- `사용하기 편한지`
- `버튼이 필요한지`
- `정보가 너무 흩어져있지 않은지`
- `불필요한 문구`
- `각 기능`
- `시나리오`
- `사이트 구성에서 검토`
- `화면 검토`
- `사용자 입장에서`

For these requests:

1. Load the project-local `kiwom-project-operator` skill when available.
2. If that skill is absent, follow the same UI-review workflow directly.
3. Route into `ui-workflow-orchestrator`.
4. Prefer Browser-based rendered inspection over code reading alone.
5. If the request asks for multiple scenarios, multiple reviewer roles, or
   broad UX critique, also load `superpowers-aggressive-operator`.
6. Review the UI for:
   - real operator usability
   - button necessity
   - information grouping distance
   - unnecessary helper copy
   - stale or misleading wording
   - scenario coverage across recommendation, autotrade, and long-term pages

## UI Defaults

- For read-only table-first pages, do not repeat the route title inside another
  large panel title when the shell navigation or page context already names the
  surface.
- When the main content is a ranking or ledger table, prefer a compact
  search/meta row above the table and keep the table itself as the visual
  primary surface.
- For long table pages, prefer internal vertical table scrolling with sticky
  table headers before adding more helper bands, duplicate section titles, or
  extra card wrappers.
- If a row opens child rows or detail content, keep that expansion in the same
  table rhythm instead of breaking the flow into a second summary section.

## Trading Review Triggering

When the user asks for `거래 리뷰`, `전략 리뷰`, `매매 결과`, `손실 검토`,
`큰손해`, `장기 추천`, `단기 추천`, `추천 전략`, `시뮬레이션`,
`리플레이`, `postmarket`, or trading result review, treat the request as a
forced trading-review workflow.

For these requests:

1. Load the project-local `kiwom-trading-review-agent` skill when available.
2. If that skill is absent, follow the trading-review protocol directly.
3. Read `docs/process/autonomous-review-agent-protocol.md`,
   `docs/strategy_memory/strategy-catalog.md`, and
   `docs/strategy_memory/agent_state.json` before inspecting runtime evidence.
4. Review with at least:
   - `strategy-edge-critic`
   - `recommendation-quality-reviewer`
   - `execution-safety-reviewer`
   - `qa-evidence-reviewer`
5. Add `research-source-reviewer` for long-term, news, disclosure, or official
   evidence claims.
6. Separate confirmed runtime/code facts from inference and do not turn review
   findings into live behavior without explicit approval.

## Required Reading By Task

- Feature change: `AI_CONTEXT.md`, `docs/project-map.md`,
  `docs/process/operating-system.md`, relevant code.
- Trading strategy: `docs/process/operating-system.md`,
  `docs/strategy_memory/strategy-catalog.md`, strategy memory.
- Review or multi-agent work: `docs/process/operating-system.md`.
- Research/news/disclosure work: `docs/research/source-registry.md`.
- Documentation cleanup: `docs/process/operating-system.md`.
- Obsidian / knowledge routing: `00_Hubs/00_Internal_Vault_Home.md`,
  `00_Hubs/10_Request_Routing.md`, `docs/process/operating-system.md`.
- AI memory/self-learning: `docs/process/operating-system.md`,
  `docs/strategy_memory/agent_state.json`.
- UI verification: `docs/process/operating-system.md`.

## Handoff Contract

### Automatic deployment and waiting delegation

- Delegate routine, already-authorized deployment commands and long-running job
  supervision automatically to a supporting agent. This is the user's standing
  task-scoped authorization for that bounded operational execution.
- Give one agent the reviewed command, exact target/artifact, existing recovery
  path and completion receipt. Do not run or restart the same job in parallel.
- Keep implementation, strategy changes, recovery decisions and independent
  final verification with the primary agent. Delegation does not authorize a new
  release target, broader trading permissions or bypassing deployment gates.
- See `docs/process/operating-system.md#automatic-operational-delegation`.

When handing work to another agent or future session, include:

```text
task:
owned_files:
read_first:
do_not_touch:
expected_output:
verification:
guardrail_budget: essential-guardrails-only "변경 직전 점검" verbatim; narrow an existing gate before adding one; at most 3 tests per fix; report added/removed checks and tests
report_format:
```

## Public Deployment Tolerance

- Public static releases are artifact-tolerant. Quarantine a malformed stock
  detail and publish the coherent accepted subset; do not rebuild or reject
  every successful artifact because one item failed.
- Treat literal version, fingerprint, and item-count differences as warnings
  when the deployed reader can parse the schema. Block only an actually
  incompatible contract, not a different label or generated count.
- Keep the accepted manifest, scanner rows, detail files, and reported counts
  internally coherent. Coverage is recorded as a warning/receipt metric, not a
  default percentage gate: publish every coherent accepted stock even when
  many independent stock artifacts were quarantined. Zero accepted stocks,
  malformed core indexes, integrity/tamper failures, authentication/build
  failures, and leakage of private trading fields remain hard blockers. A
  non-zero coverage floor may be requested explicitly for a special release.
- Do not add exact-universe-count gates, retry-all loops, or tests that require
  every independent public artifact to succeed. A failed item must produce an
  explicit quarantine/warning record so the next run can repair only that item.
- UI-only releases use one release build and upload that sealed `dist` without
  rebuilding it. Escalate to full data validation only when public data,
  formulas, or simulation inputs changed.

## Completion Rule

- The user authorizes task-scoped Git publication without another prompt.
  Keep code/tests/executable harness changes and documentation in separate,
  clearly named commits, then push reviewed work to remote main without force.
  Publish a useful partial document with its verified/pending scope instead of
  waiting for the entire task. Preserve other owners' changes and any active
  sealed deployment target. Git push is not production deployment. Follow
  `docs/process/operating-system.md#git-managed-strategy-and-operational-truth`
  for folder ownership, evidence boundaries and completion verification.
- Record user-visible public-site changes in
  `public-web/src/pages/public/ChangelogPage.tsx`: newest release date first,
  one short Korean sentence per change describing what a user can now do or
  what was fixed. Include verified released changes (or changes shipping with
  the same release), not plans, internal deployment details, or private trading
  operations. Technical evidence stays in the daily history.
- Every new user-visible feature must include concise contextual help, an actual
  screenshot with a short expandable patch-note explanation, and desktop/mobile
  verification through the existing site harness. Follow
  `.agents/skills/kstock-feature-delivery/SKILL.md`; keep these checks in the
  existing flow rather than adding a separate release framework.

For completed public UI-only edits, the user has authorized automatic publication
without another deployment prompt. Commit only the owned/reviewed files, merge or
fast-forward them to remote main without force, then run
`scripts/run_kstock_site_harness.ps1 -PublishCompletedUi` (or its
`scripts/run_public_ui_release.py` entrypoint). This is a task-completion step,
not a file-save watcher. Respect explicit preview-only requests. Read-only review
does not trigger publication. Do not use this lane for scoring/data/backend/AWS
or trading changes. See `docs/process/operating-system.md#completed-ui-publication`.

Before saying work is complete, verify:

- changed files are real and in the intended locations
- tests or validation were run when applicable
- docs point to real paths
- strategy changes have evidence and rollback notes
- today's `docs/daily_history/YYYY-MM-DD.md` records meaningful feature,
  strategy, docs, or governance changes and why they were made
- follow-up tasks or alarms are disabled when no longer needed
