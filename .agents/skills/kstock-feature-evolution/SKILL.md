---
name: kstock-feature-evolution
description: Directly use TradingView, compare its filters and workflows with KSTOCK public-web, and maintain daily evidence-based feature recommendations. This daily research workflow does not implement or publish product changes.
---

# KSTOCK Feature Evolution

## Mission and authorization

Every day at 09:00 Asia/Seoul, directly use TradingView and compare its filters
and workflows with the current KSTOCK public site. Explain useful differences
and recommend what KSTOCK should add or improve. The user's latest correction
on 2026-10-20 supersedes the earlier automatic implementation request: this
daily workflow researches, records and recommends; it does not edit product
code or deploy. A later explicit implementation request is a separate task.
Named saved searches are only one unselected candidate, not the mission or a
fixed first priority. Do not treat TradingView feature count as a target.

Use `essential-guardrails-only`, `superpowers-aggressive-operator`, and relevant
UI skills. Native supporting agents remain `gpt-6-luna` / `xhigh`; the primary
owns all implementation. The scheduled heartbeat is the reasoning/execution
agent. `scripts/run_kstock_feature_agent.py` prepares its bounded evidence
packet; it is not a model, scheduler, or automatic publisher.

## Read first and outputs

Workspace: `C:/DeVelop/Kstock`. Read current `AGENTS.md`, the latest part of
`AI_CONTEXT.md`, `docs/project-map.md`, relevant sections of
`docs/process/operating-system.md`, and `docs/research/source-registry.md`.
Then read:

- `docs/research/tradingview-feature-evolution.md`: category definitions,
  established differences, evidence links, candidate decisions and schedule.
- The latest dated report in `docs/research/feature-evolution/`.
- `references/tradingview-aside-playbook.md` in this skill: verified Aside
  local Aside navigation and detailed-chart recipes. Build actual site-operating competence
  before judging feature gaps; extend the playbook with newly tested workflows.
- Only the mapped public source files relevant to today's comparison.

Run `python scripts/run_kstock_feature_agent.py prepare` from this checkout.
Its JSON packet under ignored `tmp/feature-evolution/` records observed source
identity, current relevant tracked changes, routes, and available Aside CLI.
Do not confuse source routes or an old preview receipt with rendered proof.
Do not print unrelated generated-data status, secrets, account records or logs.
The prepare packet's scoped source status is not a full data/asset inventory;
inspect only relevant tracked data/asset changes separately when needed.
Authenticated snapshots may contain user-specific interface details. Review and
redact them before sharing or committing; keep raw snapshots outside Git.

The verified Windows CLI location is
`%LOCALAPPDATA%/Aside/CLI/current/aside.exe`. The helper discovers it without a
PATH change; `ASIDE_CLI_PATH` can select another verified executable.
Read `aside guide repl` and any relevant `aside skills` documentation before
interactive use. `observe --url <official-source-or-preview-url>` uses only the
documented local `repl` open/snapshot/close calls, saves a bounded observation
receipt and the full snapshot under `tmp/feature-evolution/`, and does not launch
an Aside AI task. Inspect that output: exit zero alone is not page readiness.
Each observation has a timestamped snapshot/receipt pair so later URLs do not
overwrite earlier evidence. Preserve decisive files in the raw evidence layer.
Use direct REPL for multi-step interaction/screenshot verification; the snapshot
helper does not substitute for actual feature testing.

## Learn the site before comparing

The user's priority is reliable Aside operation of TradingView's detailed
charts. First exercise the playbook's navigation, interval, chart style,
indicator and comparison recipes. Drawing/measurement, data-window, scale,
layout and replay interactions are further learning tracks, not assumed passes.
Record verified, menu-only, blocked and untested separately. Maintain recipes
as actions plus visible success checks and cleanup, not hardcoded element IDs,
pixel coordinates, account layout IDs or today's result counts.

Read and preserve the original layout state before experimenting. Restore only
changes made by this run; never remove the user's existing indicators/drawings,
save an experiment over a named layout, or delete all objects. If autosave
occurs, restore the verified original state and confirm the recovery is saved. If safe cleanup cannot be
established, inspect controls without mutation and record the limitation.
When a recipe fails, inspect a fresh snapshot and repair the documented
navigation from real controls rather than blindly retrying old refs.

## Define and compare capabilities

Start with the category map in the comparison document. Refine it when observed
behavior warrants; merge duplicate concepts rather than create a new category
for every product label. A capability definition must answer:

1. Who uses it, for what concrete task?
2. What input/action produces what visible result?
3. What data, freshness, plan or access constraint matters?
4. What counts as equivalent behavior in KSTOCK?

Read official TradingView product/help/release pages. Use Aside's verified direct
browser MCP/REPL for page collection and UI observation when available. CLI
natural-language agent tasks require the global native-model/transport checks.
If unavailable, record why and use native search/browser tools; do not fabricate
Aside success or stop independent research. Keep local source and private
trading data out of third-party prompts.

Every day review product release changes and recently changed local public
code, then directly exercise a small useful category subset. Open the actual
TradingView product, change a filter or view, and inspect the resulting state.
Reading a help article or a menu label alone is not a completed usage test.
Record starting state, action, visible result and any login/plan/data limits.
Do not subscribe, purchase, send alerts, place orders or change account settings.
When an interaction is unavailable, mark it unverified and continue accessible
categories; never claim an untested premium feature was used.
Rotate toward the least
recently checked categories in the ledger; do not recrawl every feature daily.
Maintain coverage dates and distinguish a selective baseline from an exhaustive
inventory. Recheck assumptions before recommending a previously recorded gap.

Classify KSTOCK support as present / partial / not-found-in-checked-scope /
retired / unknown. Code absence alone is not proof that the user workflow is
missing. Check the actual route and main interaction through the existing site
harness. Keep local source, sealed preview and deployed production identities
separate. `/news` and `/simulation` retirement is intentional until explicitly
reconsidered; do not revive them just to imitate TradingView.

Retain source URL, check date, relevant local path/line, browser evidence and
uncertainty for material comparisons. Prefer Korean stock research utility over
matching TradingView branding, layouts, filter counts or proprietary data.
Data/embedding licenses are not implied by a competitor's product page.

## Compare and recommend

Rank candidates by concrete user benefit, frequency of use, existing data
support, implementation/maintenance cost, and risk. Use aggregate judgment,
not hard score thresholds. Reuse existing candidates and stable short IDs.
Update an existing decision when evidence changes; never republish an unchanged
suggestion as a new discovery.

Compare filter semantics, not just names: market/universe, field, unit, period,
operator, combination logic, missing-data behavior and result presentation.
Cover other workflows too: chart controls, comparison, heatmaps, watchlists,
events and research navigation. Prefer one reproducible user scenario over a
long untested feature list.

For each meaningful recommendation state TradingView's observed behavior,
KSTOCK's verified equivalent or gap, concrete Korean-stock research benefit,
required data and whether it already exists, a minimal useful version, cost/
risk and priority. Identify overlap with existing KSTOCK features and explain
when adding nothing is preferable. Recommend only the strongest useful items;
do not impose a daily discovery quota.

Write only the comparison ledger, dated report and necessary project memory.
Preserve unrelated dirty files and generated bundles. Product implementation,
new data/services and publication are outside this daily research run.

## Existing harness for comparison

Use `scripts/run_kstock_site_harness.ps1 -NoOpenBrowser` as the canonical
undeployed site entrypoint. Default URL is `http://127.0.0.1:4275/anomaly`.
Use a deliberately chosen route for today's feature. Reuse a running preview
only when its sealed receipt matches the intended artifact. Do not rebuild or
refresh data merely to collect screenshots. Do not compete with an existing
build/export/publication owner; retain that job identity and resume afterwards.

Use actual KSTOCK interaction evidence to compare the same scenario. If only an
older sealed preview is available, label its identity and treat current-source
parity as unverified. Do not run publication or implementation tests during a
read-only comparison. A later user-selected implementation follows the existing
project completion and release rules, not an automatic escalation of this run.

### Direct reference before recommending a UI

For a new or materially changed chart interaction, use the real TradingView
feature through Aside: add/apply it, change a meaningful setting, inspect its
numeric/date behavior and available hide/remove controls, then restore the
starting state. Verify the actual indicator/plot identity rather than relying
on similar translated names. Compare the same user action in KSTOCK and inspect
the returned captures yourself. Reuse recent evidence when the feature and
interaction are unchanged; a copy edit does not require another full tour.

Open relevant official help and, when available, its demonstration video.
Inspect the actual playback and record the publisher, URL, viewed time range
and behavior observed. A thumbnail, title or transcript alone is not video
viewing. If playback is unavailable or no relevant video is found, record that
limit and continue the direct site test. Video is supporting evidence, never
a substitute for applying the feature. Do not fabricate a viewed clip or make
video availability a deployment blocker. Preserve account/layout state under
the existing restoration rules.

## Daily report and continuation

### Explain with the actual screen

When delivering a recommendation, include the real TradingView and KSTOCK
captures inline in the reply, not only as saved files or Markdown links. Point
to the relevant column/control and say what changed, what KSTOCK currently
does, the concrete user benefit and the smallest useful proposal. Prefer one
clear comparison over many screenshots. Inspect the images before delivery;
do not use an upgrade dialog, loading page or old build as success evidence.
Label observation date, source/preview/production and access limits where they
matter. If a capture cannot be obtained, explain the missing evidence and keep
the corresponding claim unverified; continue useful research.

Reuse `scripts/run_kstock_feature_agent.py explain` to package reviewed images:
`--title`, `--finding`, repeated `--shot LABEL IMAGE CAPTION`, `--benefit`,
`--minimum`, optional `--date` and `--limitation`. Include actual-use observations
with `--source-url`, `--start-state`, repeated `--step ACTION RESULT` (name
TradingView/KSTOCK in the action when mixing surfaces) and
`--restore`. If a relevant video was viewed, include repeated
`--video URL TIME_RANGE PUBLISHER OBSERVATION`; verify the publisher yourself and record
inaccessible/unviewed scope in `--limitation`. These fields package reviewer
observations and do not make `observe()`'s one-shot snapshot an interaction test.
It writes the existing day's
`tmp/feature-evolution/YYYY-MM-DD/user-brief.md` with absolute image embeds.
Read that file and include its images and explanation in the final reply
(or in the meaningful heartbeat notification before its required XML block).
The helper packages evidence; it does not prove the feature or send the reply.
Keep the full observations in the dated report and update the same ledger ID.

Write or update one `docs/research/feature-evolution/YYYY-MM-DD.md` using Korean.
Record actual completion times in KST, not the scheduled time. Include:

- checked categories and source links; today's observed differences;
- actual TradingView steps and observed results, with comparable KSTOCK evidence;
- meaningful recommendations, usefulness, required data, cost/risk and priority;
- already-supported or unnecessary features, and an honest no-new-finding reason;
- source/preview identity, access limits, uncertainty and the next category.

Update the category/candidate ledger in place. Append meaningful changes to the
existing daily history and its index; no duplicate report for retries. Update
each existing feature ID with its observed action, support status and evidence
date. When a separately approved implementation is verified, mark that candidate
completed with its release evidence; retain its history and stop recommending it
as a missing feature. Add only successful Aside recipes to the playbook.
Update operator HTML only when its meaning changed. Keep the user informed on new
actionable recommendations, failures or required
decisions. If nothing changed, maintain the report quietly.

The daily heartbeat is recurring and remains active until the user stops it.
It is not a temporary job-completion timer. Do not create a separate waiting
alarm without explicit scheduling authorization. Retain one owner for pending
work and use its completion evidence; never start a duplicate job.

After a useful research checkpoint, commit reviewed reports/playbook updates as
documentation and push to main under the project's standing authorization.
Partial observations are publishable when verified and unverified scope is clear.
Keep executable helper changes in a separate code commit. Follow the existing
Git workflow in `docs/process/operating-system.md`; do not push another owner's
dirty files or advance an active sealed deployment target.
