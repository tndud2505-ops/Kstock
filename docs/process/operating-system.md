# KIWOM Operating System

Last updated: 2026-08-24

This is the main operating structure for KIWOM agents. Its purpose is to make
future work faster, more critical, and less dependent on the user remembering
old conversations.

## Core Purpose

The agent's job is to create and maintain a useful project structure, not to
become a document auditor.

### First Principle: Avoid Over-Fitted Management Points

The default decision is to keep one dynamic sealed identity and one existing
bounded harness. Do not turn a count, fingerprint, timestamp, duration, or
other value observed in one successful run into a second fixed policy value.

In this rule, a management point is mainly an observed value copied into a new
config field, environment variable, validator, test expectation, or approval
rule that must be changed again when normal data changes. Extra timers,
services, markers, or artifact pointers are the same problem when they exist
only to preserve that duplicated expectation.

For non-critical work:

- derive counts, fingerprints, sessions, and identities from the existing
  sealed input instead of hard-coding the latest observed value
- keep real invariants such as schema, authority, maximum capacity, and order
  safety separate from observations such as today's symbol count or artifact ID
- reuse the current owner, harness, schedule, config, and artifact
- prefer one bounded rule, warning, metric, or automatic recovery over a new
  exact-value hard stop
- do not modify a stable harness only to duplicate a bound or identity it
  already enforces
- keep the detailed rule here; entry docs may link to it but must not maintain
  competing copies

Example: `internal learning uses a sealed sample of at most 1,000 symbols` is
a capacity invariant. `internal learning must always contain exactly 946
symbols` overfits one observed artifact and becomes an unnecessary management
point. Likewise, the current 1,984-symbol runtime membership is evidence from
the active seal, not a new hard-coded target count.

A new or tighter management point is justified only when the failure can
directly cause one of these outcomes:

- an incorrect live order, position, pending-order, cash, or risk decision
- broker, account, credential, or public/private authority leakage
- destructive or non-atomic production deployment, activation, or rollback
- acceptance of tampered or mismatched evidence into a live authority path
- a measured resource or scheduling collision that can make a required live
  service unavailable

Before pinning an exact observed value or adding a duplicate control, record
why the dynamic sealed identity and existing bound cannot cover the failure,
who owns the new point, and how it is retired. If those answers are missing,
keep the existing harness unchanged.

### Public Static Release Rule

Public deployment uses dynamic partial success. An invalid stock detail,
chart, or optional artifact is quarantined without rebuilding successful
artifacts. By default, publish every coherent non-zero accepted subset. Apply
a positive coverage floor only when a special release explicitly requests it.

Count, version, and fingerprint observations are warnings when required fields
remain parse-compatible and no security or integrity boundary is crossed. Hard
blockers are limited to private trading-field leakage, an unreadable core
manifest or scanner snapshot, zero accepted stocks, coverage below an explicitly
requested floor, a declared seal/hash mismatch, and authentication or build
failure. Every
quarantine remains visible in the release warning report so a later run can
repair only the failed items.

Use documents only when they help agents:

- understand the current system quickly
- avoid blind repository-wide search
- challenge trading ideas with evidence
- route work to the right review lens
- preserve durable decisions and strategy memory

If a document does not help those jobs, merge its useful content into a core
file and delete or archive the original. A doc can be correct and still be
low-value if nobody should start there anymore.

## First Reading Path

### Completed UI Publication

The user's September 13 standing instruction is to publish completed public UI
edits without asking for a second deployment message. The agent still owns the
review and stages only its reviewed files; neither Git hooks nor a background
file watcher publishes unfinished saves. Preview-only requests and read-only
reviews remain unpublished.

After the reviewed commit is on remote main, run:

```powershell
python scripts/run_public_ui_release.py --project-root .
# Equivalent site-harness entrypoint:
powershell -NoProfile -File scripts/run_kstock_site_harness.ps1 -PublishCompletedUi
```

The wrapper reuses the existing build, seal, browser smoke and Pages deployer.
It admits only public presentation/documentation paths, preserves the current
production data by SHA-256, passes the verified snapshot directly to the build
without moving the checkout's data directory, and verifies www/apex release identities. A verified local data copy may
be passed with `--data-cache`; otherwise it downloads the current public bundle.
`--check-only` performs admission without a build or upload. Concurrent local
worktrees share one process-owned publication lock. An already deployed commit
is a no-op after checking both production aliases. A changed production marker
before upload aborts rather than publishing over a newer generation.

This does not change engine weights, broker permissions, AWS sources or scheduled
data publishers. Cross-host publications are not protected by the local lock;
the pre-upload marker check and post-upload alias checks detect conflicts, but
are not a distributed atomic lock. A failed upload or alias verification is not
success. Keep the prior Pages deployment and the run's `previous-production.json`
under `tmp/ui-release-*` for recovery; inspect the live marker before retrying or
rolling back to that exact prior deployment. Older interrupted source-data swaps
may leave `source-data` in their run directory; preserve that recovery evidence.

Codex and Claude use this same entrypoint and evidence. `CLAUDE.md` imports
`AGENTS.md`; it holds no parallel policy. Native CLI execution does not depend
on the Chat On Steroids companion. Instructions route the agent; the actual
seal, target, authentication and receipt checks are enforced by the scripts.

Data-validation depth and browser-test depth are independent. The UI wrapper
passes its existing live-baseline receipt and verified data input to the profile
resolver. Byte-identical data with no calculation/contract change uses `ui-fast`
data checks; changed or unverifiable data/calculation inputs promote to `full`.
Both retain the private-field boundary, coherent core indexes and final seal.
Scheduled data publication still uses full validation. Publication uses
the existing `ui-fast` browser profile for core routes, rendered content, assets
and public/private boundaries. The
existing `full` browser profile retains feature interactions for feature review
before promotion. An unrun feature suite must not be reported as passed. Both
profiles bind their successful receipt to the same sealed commit/data/assets;
a changed artifact or failed browser result cannot authorize upload.

When the scheduled public publisher uses an immutable public-source image, it
builds the installed UI again on its next data run; pushing main and publishing
Pages alone do not update that image. To retain an approved UI change across
scheduled releases, also use the existing public-only source handoff for that
reviewed commit and verify private services are preserved. Reuse its plan/apply
receipts; do not trigger collection or create a second deployment pipeline.

If the wrapper fails after sealing but before uploading, recover from the exact
sealed artifact: correct the failed check's execution environment, run the
existing sealed browser smoke, verify the live baseline and source identity,
then call the existing deployer once under the release lock. Do not rerun the
wrapper and rebuild a valid artifact merely to repeat an interrupted later step.

Source data timestamps remain unchanged; allowing the same existing public data
through this UI-only lane does not make it fresh or authorize trading. Public
data/formula changes and private execution releases use their owning workflows.

For almost every KIWOM task, read in this order:

1. `AGENTS.md`
2. `AI_CONTEXT.md`
3. `docs/project-map.md`
4. `docs/process/operating-system.md`
5. `docs/strategy_memory/strategy-catalog.md` when strategy behavior matters

Do not crawl the whole repo first. Use the map and this file to choose the
smallest useful code and evidence set.

## Knowledge Layers

The project now uses three knowledge layers:

- Internal Vault: repository root (current checkout: `C:\DeVelop\Kstock`)
  - project truth
  - current strategy state
  - project-specific UX decisions
  - review entrypoints
  - decision history
  - operator communication assets
- Common external knowledge vault: `C:\DeVelop\Common_Knowledge_Vault`
  - reusable stock-market knowledge
  - reusable UI and UX knowledge
  - review methods, papers, and case studies inside each domain
- Raw data layer: `C:\DeVelop\Kstock\.local-data` (excluded from Git and Docker builds)
  - trade logs
  - screenshots
  - market CSV or JSON
  - replay and review raw outputs

The old `C:\DeVelop\KIWOM_Data` path is a hidden compatibility junction to the
same local directory. Preserve it for historical receipts, existing commands and
scheduled work; do not create another raw-data copy. The tracked `data/` folder
contains source code and must not be merged with raw artifacts. This local
filesystem arrangement does not change server data paths or trading behavior.

Trust rule:

- The repository root is the Internal Vault boundary for KIWOM truth.
- Within that boundary, `docs/` holds durable truth and raw record layers.
- `wiki/` inside the Internal Vault explains system meaning and project
  understanding; `.workbench/` explains validation, review, capture, and
  promotion support.
- Common external knowledge is reference-only until internal review promotes it.
- Raw data should be linked from durable notes, not copied into them.

## Wiki And Overlay Rule

Use the repo root as the Internal Vault and keep existing durable docs in place.

- `wiki/` is the physical project-understanding wiki. Its index routes to the
  active docs map or the record-layers guide before any deeper leaf page.
- `00_Hubs/` owns entry routing and layer explanations.
- `10_Project_Truth/` through `70_Communication/` are compatibility and
  vault-entry lanes, not replacements for `docs/` or `wiki/`.
- `90_Templates/` stores note templates and frontmatter conventions.
- `.workbench/` is outside the wiki layer. It owns validators, review/result
  artifacts, site checks, candidates, and promotion counters.
- New vault notes get frontmatter first. Existing core docs can be upgraded
  progressively when the surrounding workflow is already being touched.
- Raw record layers stay in `docs/daily_history/`, `docs/decision_history/`,
  and `docs/strategy_reviews/`; the wiki points to them but does not retell
  them entry by entry.

Default communication rule:

- When a change materially alters operator workflow, strategy meaning, trust
  boundaries, runtime rules, or durable knowledge routing, update the relevant
  internal docs and operator-facing HTML or deck by default.
- Ask only when there are multiple plausible communication targets or the user
  explicitly wants to defer the communication update.

## Request Classifier

Classify each user request before acting:

- `ui`: screen, table, status, button, operator understanding
- `strategy`: CTX, pullback, breakout, rebound, preclose, sector, ranking
- `recommendation`: candidate score, trade plan, wait/now, position suggestion
- `execution`: live buy/sell, pending order, account sync, broker, risk
- `trading_review`: trading result review, strategy review, loss review,
  post-market review, replay/simulation review, long-term or short-term
  recommendation outcome review
- `contract`: API, snapshot, dataclass, frontend type, persistence
- `research`: news, disclosure, official source, sector evidence
- `docs_memory`: project map, strategy memory, daily history, cleanup

One request can have multiple labels. The labels decide which review board
roles are needed.

## Review Board

Use these roles as review lenses. They do not require separate agents every
time, but for broad or high-risk work they can be assigned to subagents.

### Chief Router

- Purpose: scope the request, choose review lenses, prevent overlapping edits.
- Use when: the task spans multiple modules or the user asks for structure.
- Output: task split, owned files, review bundle, final synthesis.

### UI Operator Reviewer

- Purpose: check whether a real operator can understand the screen.
- Use when: UI wording, status display, candidate tables, warnings, or buttons
  change.
- Critiques:
  - Is stale data clearly marked?
  - Is a strategy over-described as predictive?
  - Are wait/block/watch reasons visible?
  - Can the user tell what action is safe now?

### Strategy Edge Critic

- Purpose: challenge whether a trading idea actually helps.
- Use when: CTX, sector weakness, preclose, breakout, rebound, pullback, or
  ranking logic changes.
- Critiques:
  - Is this alpha, risk control, or just a display hint?
  - What evidence is missing?
  - What false-positive and false-negative cases exist?
  - What is the safest first implementation?

### Recommendation Quality Reviewer

- Purpose: review candidate ranking and trade-plan quality.
- Use when: recommendation scores, setup labels, wait/now behavior, or position
  suggestions change.
- Critiques:
  - Does the change reduce bad candidates or only reduce all candidates?
  - Does it preserve pullback/breakout/rebound intent?
  - Does the UI explain ranking changes?

### Execution Safety Reviewer

- Purpose: protect real money paths.
- Use when: live orders, broker calls, account sync, pending orders, sells,
  risk limits, or autotrade start/stop change.
- Critiques:
  - Can duplicate orders happen?
  - Can sells be skipped because account state is stale?
  - What happens when an order stays pending?
  - What is the rollback or kill-switch path?

### Contract And Data Reviewer

- Purpose: keep data fields from disappearing between domains.
- Use when: scan/recommendation/gateway/API/UI/snapshot fields change.
- Critiques:
  - Is the field present in dataclass, serializer, snapshot, API, and UI type?
  - Are old snapshots compatible?
  - Is there a contract test?

### QA Evidence Reviewer

- Purpose: decide whether the claim is backed by tests, replay, or runtime
  evidence.
- Use when: the user asks whether something really works or when a trading
  behavior is changed.
- Critiques:
  - Which tests cover this?
  - What runtime evidence is still missing?
  - Does the test prove behavior or only serialization?

### Research Source Reviewer

- Purpose: control where search agents look and how claims are trusted.
- Use when: news, disclosure, sector, macro, broker/API facts, or public data
  support is needed.
- Critiques:
  - Is the source official, secondary, or speculative?
  - Does the source date match the claim?
  - Is the claim strong enough to affect live trading?
- Source list: `docs/research/source-registry.md`.

### Docs And Memory Curator

- Purpose: keep durable memory compact and delete/merge low-value docs.
- Use when: project structure, history, strategy memory, or cleanup is involved.
- Critiques:
  - Is this daily history, durable strategy memory, or temporary evidence?
  - Does a new doc duplicate an existing core doc?
  - Can this be merged and deleted?

## Review Bundles

Use these default bundles:

- UI change: UI Operator Reviewer + Contract And Data Reviewer.
- CTX or sector strategy: Strategy Edge Critic + Recommendation Quality
  Reviewer + Contract And Data Reviewer + UI Operator Reviewer.
- Preclose strategy: Strategy Edge Critic + QA Evidence Reviewer + Execution
  Safety Reviewer.
- Recommendation/ranking change: Recommendation Quality Reviewer + Strategy
  Edge Critic + QA Evidence Reviewer.
- Live trading or order change: Execution Safety Reviewer + Contract And Data
  Reviewer + QA Evidence Reviewer.
- Trading result or strategy review: Strategy Edge Critic + Recommendation
  Quality Reviewer + Execution Safety Reviewer + QA Evidence Reviewer. Add
  Research Source Reviewer for long-term, news, disclosure, or official
  evidence claims.
- Research-backed strategy: Research Source Reviewer + Strategy Edge Critic +
  Docs And Memory Curator.
- Documentation restructure: Chief Router + Docs And Memory Curator.

## Required Critical Format

For strategy, recommendation, execution, and high-risk UI changes, produce this
shape internally or in the final review:

```text
verdict: useful_now / needs_evidence / risky / defer
confirmed_from_code:
confirmed_from_test:
confirmed_from_docs:
not_confirmed:
failure_modes:
required_verification:
rollback_condition:
recommended_next_action:
```

Do not say "yes" just because the user suggested an idea. If the idea is weak,
say so and offer a safer version.

## Trading Review Agent Rule

`거래 리뷰`, `전략 리뷰`, `매매 결과`, `손실 검토`, `큰손해`,
`장기 추천`, `단기 추천`, `추천 전략`, `시뮬레이션`, `리플레이`,
`postmarket`, and trading review requests must route through the
`kiwom-trading-review-agent` workflow when the local skill exists.

This workflow reviews:

- actual trade outcomes, orders, positions, pending state, and broker/account
  sync
- short-term scan/recommendation/autotrade setup quality
- long-term research-only recommendation quality and paper outcomes
- replay/simulation evidence when available
- whether any lesson belongs in strategy memory or only in a one-day review

It must not change live trading behavior during the review unless the user
explicitly approves an implementation change.

## Strategy Catalog Rule

`docs/strategy_memory/strategy-catalog.md` is the current strategy menu. It must
answer:

- what exists
- what is implemented
- what is only a hypothesis
- which tests or evidence support it
- which review board roles own it
- where it appears in UI

Future agents should introduce relevant strategies from the catalog before
making major strategy changes.

## Memory Rule

Use memory files with different purposes:

- `docs/daily_history/YYYY-MM-DD.md`: what changed today and why.
- `docs/decision_history/YYYY-MM.md`: durable project-level decisions.
- `docs/strategy_memory/durable-strategy-memory.md`: repeated strategy lessons.
- `docs/strategy_memory/review-curriculum.md`: open hypotheses and review
  tasks.
- `docs/strategy_memory/agent_state.json`: compact state for the next agent.
- `docs/strategy_reviews/`: daily market/trading evidence.

Do not put raw logs into durable memory. Summarize evidence, decision, risk, and
next check.

Before creating a new durable document, first ask whether the information can
fit into an existing core destination:

- `docs/project-map.md` for navigation and ownership.
- `docs/process/operating-system.md` for operating rules.
- `docs/strategy_memory/strategy-catalog.md` for current strategy behavior.
- `docs/daily_history/YYYY-MM-DD.md` for daily change rationale.
- `docs/decision_history/YYYY-MM.md` for durable project decisions.
- `docs/strategy_reviews/` for market or trading evidence.

Create a separate document only when the content would make a core file harder
to use or when it is a bounded artifact that needs its own review trail.

For wiki and Obsidian overlay notes:

- put project-understanding explanations under `wiki/`
- keep repo-root routing and compatibility lane notes under `00_Hubs/` and
  `10_*` through `70_*`
- put reusable cross-project knowledge in
  `C:\DeVelop\Common_Knowledge_Vault`
- keep raw logs, screenshots, and large evidence in `C:\DeVelop\Kstock\.local-data`
- keep day-by-day, decision-by-decision, and review-by-review records in their
  own `docs/` record layers instead of rewriting them into wiki prose

Keep `docs/daily_history/daily-history-index.md` current. It should summarize
recent weeks, link all active daily files, and prevent agents from opening
every daily note just to understand the current state.

## Routing Rule

Default reading routes:

- `strategy`: entry docs, strategy catalog, then only relevant strategy notes
- `trading_review`: entry docs, review protocol, agent state, matching review
  notes, and linked raw data
- `ui`: entry docs, project UX lane, relevant frontend module docs, then
  optional Common Vault UI support
- `docs_memory`: entry docs, knowledge layer map, `wiki/index.md`, then either
  the active docs map or the record-layers guide, daily history index, task
  validation matrix, and only then workbench support if validation artifacts or
  candidates are relevant
- `research` or `strategy_ideation`: internal truth first, then selective
  Common Vault stock knowledge

`.workbench/` is excluded by default and is read only for validation artifacts,
promotion candidates, or previous review support.

## Workbench Rule

Use `.workbench/` as a lightweight development support layer, not as a second
project knowledge base.

- Exclude `.workbench/` from the default Internal Vault reading path.
- Start workbench-specific work from `.workbench/content-map.md`.
- Keep durable memory in `docs/daily_history/`, `docs/decision_history/`,
  `docs/strategy_memory/`, and `docs/strategy_reviews/`.
- Use `.workbench/validators/`, `.workbench/results/`, and `.workbench/reviews/`
  for repeatable checks and concise validation or review artifacts.
- Use `.workbench/skill-candidates/` and
  `.workbench/routing/routing-candidates/` for unpromoted workflow ideas.
- Keep `.workbench/events/` optional; use it only for incidents or other
  high-risk work that benefits from append-only chronology.
- Do not save a workbench artifact after every task. Use
  `scripts\recommend_workbench_capture.ps1` to choose `auto_create` or `skip`
  from concrete safety, recovery, or reusable verification evidence. File
  counts and repetition alone do not justify a saved artifact.
- Default to `skip` for routine docs-only edits, small UI wording changes,
  ordinary passing test runs, and one-off implementation notes. Save harness
  artifacts mainly for high-risk trading/session work, rollback-sensitive
  changes, or verification evidence that will be reused.
- When a meaningful review is already complete and the evidence should become
  reusable project memory, use
  `scripts\capture_post_review_artifacts.ps1` to save the workbench review,
  save the validation result when useful, and push any real next-session risk
  into `docs\strategy_memory\agent_state.json`.
- `scripts\capture_post_review_artifacts.ps1` must not be treated as a
  write-everything button. Use `-SaveReview`, `-SaveResult`, and
  `-UpdateDailyHistory` only when that layer is actually warranted.
- Judge reusable workflow improvements from their evidence and task scope,
  not occurrence thresholds. Record useful lessons in the existing durable
  documents. Existing promotion ledgers and candidate drafts remain historical
  evidence; capture no longer increments counters or creates candidates.
  Explicit `Promotion*` options are accepted for compatibility and emit a
  warning that they have no effect. An actual policy or skill change still
  follows its applicable authorization and verification requirements.

## Local file retention

Use `C:\DeVelop\Kstock` as the permanent local checkout. Use an isolated worktree
only when concurrent edits or a sealed build require it. At handoff, keep the
source in Git, preserve any needed evidence at its established path, and remove
the temporary checkout after confirming the job has ended and its work is
recoverable. Keep the main checkout and the shared test environment available.

Reuse one existing scratch folder per task or producer. Keep one accepted local
output per purpose at a stable path and remove redundant drafts once the final
file is verified. Ordinary development and preview logs older than 30 days can
be removed at task completion when the producer has stopped and no incident or
active record depends on them. Use the existing producer or release process to
keep the recovery evidence it needs. Preserve distinct order and market records,
active seals, rollback inputs, and unique work. Judge duplicates by content or
confirmed reproducibility. Keep bulky retained evidence in `.local-data` and
link to it from durable notes.

## Document Cleanup Rule

The project preference is to keep structure sharp, not to preserve every doc.

Delete or archive a document when:

- it duplicates a core doc
- it is stale or misleading
- it is operationally unused even though the facts are still technically true
- it is mojibake or hard for agents to parse
- it describes a workflow no longer used
- its useful content has been merged elsewhere

Do not casually delete:

- official Kiwoom/API/reference documents
- strategy review evidence
- decision history
- current strategy memory
- files needed by automations or tests

When deleting a referenced doc, update references in entry docs, automations,
and the global local skill.

Treat Superpowers plans/specs as implementation planning history, not as a
growing source of truth. After a plan or spec is completed, absorb any durable
lessons into the core docs above, then delete the standalone artifact unless it
is still needed for active execution.

## Verification Rule

### Git-managed strategy and operational truth

The October20 user instruction keeps code, strategy decisions and harness
instructions separately readable in this same repository. Do not create another
repository, parallel registry, status service or approval checklist.

- Code/config describes what executes. `docs/strategy_memory/strategy-catalog.md`
  routes each strategy to its BUY/SELL rules, producers, planner/submitter,
  meaningful tests and known gaps. Keep rule definitions in their existing owner
  documents rather than copying thresholds into every entry page.
- `docs/decision_history/` records why behavior was approved or superseded.
  Preserve the decision date and conversation/reference when available. A code
  commit or an assistant's assertion is not evidence of user approval. Mark
  approval provenance as unverified when it cannot be recovered.
- `docs/process/aws-operations-strategy.md` owns deployment/recovery harness
  selection; `docs/strategy_memory/trading-operations-strategy.md` owns trading
  clocks. Each points to the existing executable owner, completion receipt and
  rollback. Do not copy commands into a competing runbook.
- Today's daily history links changed rules/code, checks and actual deployment
  receipts. Raw account/order/log evidence remains outside Git in `.local-data`;
  commit only useful, non-secret conclusions and evidence paths.

Before reporting a rule absent or asking the user to specify it again, compare
the current producer-to-order path with prior decisions, `git log -S`/`git blame`
and the relevant earlier conversation. Distinguish approved intent, implemented
behavior, deployed behavior and observed execution. A healthy scheduler or a
unit test alone cannot prove that BUY and SELL both work. Record a missing
producer/connection explicitly instead of silently calling the whole engine
normal, treating an old rule as new, or restoring it without checking whether a
later approved decision superseded it.

Update the affected authoritative paragraph with its code change and commit
reviewed files explicitly. Record deployment results afterward. During an active
exact-source handoff, retain its sealed target: a documentation-only commit may
wait locally until that owner permits main to advance. Documentation-only changes
do not trigger another production deployment or a new regression suite.

The October25 user instruction authorizes agents to commit and push their reviewed,
task-scoped work to remote main without a routine confirmation. Separate executable
code/tests/harness changes (`feat:`, `fix:`, `chore(tooling):`) from documentation
(`docs:`) commits. Skill instructions and operator guides belong to documentation;
executable skill helpers belong with code. Keep related commits adjacent and link
implementation/verification in the daily history. Do not rewrite older mixed commits.
Useful partial research or documentation may be pushed on its own: label the actual
scope, verified facts, open questions and next work; never call a draft deployed.

Use the existing folders rather than parallel code/docs repositories:
- Product code stays with its existing owner (`public-web`, `ui-shared`, domains).
- Executable harnesses/helpers stay in `scripts/`, meaningful tests in their owners.
- Research conclusions/candidate decisions stay in `docs/research/`, daily feature
  observations in `docs/research/feature-evolution/`, and implementation/release
  progress in `docs/daily_history/`. Update the existing index and project map.
- Operating rules stay in `docs/process/`, reusable project instructions in
  `.agents/skills/`, and user-facing guides in `project-communication/`.
- Raw captures/logs/data stay in `.local-data` or ignored task scratch space. Git
  keeps useful conclusions and evidence references; product patch-note images are
  the deliberate small-asset exception. Do not commit credentials or raw accounts.

Stage only explicit reviewed paths/hunks. Merge missing notes into the newest
document instead of replacing it with an older checkout's copy. Do not sweep up
another owner's dirty files, reset their checkout, force-push, or publish a runtime
because a document was pushed. Verify remote main contains both commits and report
any scoped backlog that remains. During an active sealed deployment, retain its
exact source until its owner finishes, then push the queued documentation.

### Daily public feature research

The daily09:00 Asia/Seoul task researches TradingView through Aside, compares actual
KSTOCK workflows and recommends features; implementation/publication requires a
separate selected task. `.agents/skills/kstock-feature-evolution/SKILL.md` owns the
workflow, its reference playbook owns verified site operations, and
`docs/research/tradingview-feature-evolution.md` owns candidate status. Reuse the
existing site harness and distinguish source, sealed preview and production.
Keep the daily schedule until the user stops it; do not create a new waiting alarm
without explicit scheduling authorization. Operator guide:
`project-communication/kstock-feature-evolution.html`.

Verification is a support function, not the goal.

Use lightweight checks for docs-only structure changes:

- core files exist
- deleted files are no longer referenced by active entry docs
- `agent_state.json` remains valid JSON
- global skill validates if edited

Use stronger checks for code, UI, contracts, or trading behavior:

- backend tests for domain behavior
- typecheck/build for frontend changes
- browser check for important UI changes
- contract tests for API/snapshot/data fields

## Handoff Contract

### Automatic Operational Delegation

The user's 2026-10-07 instruction makes delegation the default for routine,
already-authorized deployment execution and waits. A supporting agent may run
the exact existing deployment command after the primary has reviewed its target,
sealed artifact and recovery path. This bounded execution is authorized; general
implementation or strategy changes still belong to the primary.

Use one owner for each job. Supply a durable log/status/receipt path as well as
any session ID, since session handles may not be shared or survive interruption.
For an existing job, assign read-only supervision and never launch another copy.
The worker returns completion or an actionable failure without autonomously
changing targets, bypassing a gate, retrying a deployment or expanding authority.
The primary continues independent work and verifies the actual final receipt.
After interruption, reconcile the remote job and recovery state before retrying.

The user's October21 correction removes automatic waiting handoffs: do not create
an alarm or end the turn merely because an existing job is pending. Use bounded
tool completion waits or terminal evidence, then continue authorized recovery and
verification. A supervisor assignment alone is not proof that a job is running.
If progress stops, diagnose the actual stage rather than repeating status reports;
timeout remains a failure boundary, not a completion estimate or retry permission.

The user's further October21 clarification restricts operational subagent work
to simple, explicitly bounded command execution, evidence collection and exit
notification. A one-line command does not make deployment diagnosis simple.
The primary directly owns bottleneck analysis, recovery choices, implementation
and final verification; do not expand a supervisor into an autonomous recovery
or diagnosis owner.

When assigning a subagent, use:

```text
task:
owned_files:
read_first:
do_not_touch:
expected_output:
verification:
report_format:
```

Subagents must not revert or overwrite unrelated changes.
