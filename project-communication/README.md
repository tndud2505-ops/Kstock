# Project Communication

## October30 entry-evidence guide update

The three current guides explain the two short-term strategies, quantity
coefficients versus capital allocation, BUY-only holds on evidence failure,
long-term runup waitlist review and conditional loss exit, and candidate returns
versus actual realized/unrealized PnL. They link the
[record contract](../docs/strategy_memory/entry-evidence-and-performance.md)
and [deployment/live-proof status](../docs/daily_history/2026-10-30.md).
The pages contain operating rules and synthetic examples, not private order
payloads. Normal live fills are needed for post-release end-to-end confirmation.
The follow-up clarifies current-risk sizing on waitlist release, BUY/holding
reconciliation, all contributing BUY references, original adjustment provenance
and exclusion of incomplete or ambiguously ordered fills from closed statistics.
The existing entry-evidence harness covers these repairs; actual deployment
receipts are recorded separately in the linked daily history.

Last rechecked: 2026-10-30 KST

The whole-system and short-term guides describe the October7 shared geometric
chart/trend factors, fixed 120 completed candles, neutral/unavailable distinctions
and source-deployment weight boundary. The first public release is complete;
server integration activation receipts belong in `../docs/daily_history/2026-10-07.md`.

This folder holds human-facing communication artifacts for KIWOM.

- [산업군 분리 패널 시안](industry-detachable-panel-concept.html): 2026-11-07 사용자 승인 디자인 참고. PC 분리·이동·크기 조절·복귀와 모바일 시트 예시이며, 실제 화면에는 중앙 패널과 조작만 적용한다. 현재 사용법은 차트 읽기 가이드에서 확인한다.

- [KSTOCK 매일 기능 비교·추천](kstock-feature-evolution.html): Aside 조사,
  추천 범위, 기록 폴더와 코드/문서 분리 커밋 안내. 현재 후보는 연구 원장을 확인한다.

Use this folder for:

- operator-facing HTML guides
- dated change decks that explain a specific refactor or policy shift
- UX concept boards that help compare directions before implementation

Do not treat these files as the primary source of truth. Confirm current meaning
from:

1. `AGENTS.md`
2. `AI_CONTEXT.md`
3. `docs/project-map.md`
4. `docs/process/operating-system.md`

## Current Structure Decision

Keep this folder flat for now.

- current file count is still small enough to scan from one README
- active hub docs and route docs already point at these names
- existing daily-history and record-layer links already point at these names
- scenario routing config also hard-codes at least one current guide path
- splitting into subfolders now would add link churn without reducing much
  reading cost

Split only when one of these becomes true:

- active guides grow beyond a small handful and need their own sub-index
- historical change decks start to dominate the folder
- concept boards become a repeated workflow instead of occasional references
- a deliberate link-update pass is approved for hubs, route docs, config, and
  historical records

## Canonical And Current Guides

### Strategy proposal — not active runtime policy

- [kstock-chart-structure-strategy-proposal.html](kstock-chart-structure-strategy-proposal.html)
  - 2026-10-12 chart structure entry/stop/protection redesign, independent offline
    evaluator and 19-entry evidence; live activation and profitability unverified.

These are the current operator-facing communication entrypoints:

- `kstock-chart-reading.html`
  - audience: public-site user / reviewer
  - role: pattern candidate, confirmation and termination dates, failure
    conditions, actual score inclusion, and RSI search/chart/help reading
- `kstock-operations-data-trading-handbook.html`
  - audience: operator / reviewer / future maintainer
  - role: canonical whole-system handbook for server lifecycle, data
    collection and recovery, static deployment, short- and long-term trading
    logic, scoring, weekly-research process isolation, R2 migration boundaries,
    safety gates, and 43 normal/failure/recovery scenarios
- `kiwom-trading-review-agent-guide.html`
  - audience: operator / reviewer
  - role: current trading-review workflow explainer
- `kiwom-shortterm-autotrade-strategy-operator-guide.html`
  - audience: operator
  - role: current short-term autotrade operating guide, including the four score factors, adjustable public comparison controls, fixed internal formulas, and live deployment boundary
- `internal-canary-operations.html`
  - audience: operator / reviewer
  - role: strict relative-winner internal-weight canary schedule, comparison,
    risk limits, and fallback guide
- `kiwom-public-local-ui-boundary-reveal.html`
  - audience: operator / reviewer
  - role: current local-vs-public UI and read-only REST operating-boundary
    explainer, including the fixed-IP public pipeline, private REST execution
    services, and the Gateway rollback boundary

## Quick Routing

- Whole-system operation, data recovery, deployment, and cross-strategy
  scenarios: `kstock-operations-data-trading-handbook.html`
- Short-term candidate scoring, BUY budgets, execution gates, fills, and
  recovery: `kiwom-shortterm-autotrade-strategy-operator-guide.html`
- Internal-weight search, strict baseline comparison, and one-BUY canary:
  `internal-canary-operations.html`
- Trading-result, loss, recommendation, and replay review:
  `kiwom-trading-review-agent-guide.html`
- Public/local/private UI and service ownership:
  `kiwom-public-local-ui-boundary-reveal.html`
- One-share rollback or REST connection diagnostics only:
  `kiwom-rest-live-pilot-operator-guide.html`
- Public visitor guidance belongs on the KSTOCK `/methodology` route; this
  folder explains operator and reviewer workflows.

## Review Status

Document roles and stable code contracts were rechecked on 2026-09-05.
Volatile AWS counts, service state, and real order/fill evidence must still be
confirmed from the latest runtime audit and daily-history evidence.

| Artifact | Status | Use |
| --- | --- | --- |
| `kstock-operations-data-trading-handbook.html` | canonical operator handbook | Start here for server, data, deployment, short-term, long-term, and recovery behavior. |
| `kiwom-public-local-ui-boundary-reveal.html` | current boundary guide | Public/local/private runtime ownership and Docker service boundaries. |
| `kiwom-shortterm-autotrade-strategy-operator-guide.html` | current specialist guide | Source-bound four-factor profile, neutral handling of missing lead/lag evidence while confirmed zeroes stay zero, fail-closed readiness, active continuous BUY allocation, anomaly shadow control, buy/sell, partial-fill, and recovery rules. |
| `internal-canary-operations.html` | current canary guide | Complete 10-point outer grid, sealed relative-baseline comparison, bounded one-new-BUY canary, and fail-closed fallback. |
| `kiwom-trading-review-agent-guide.html` | current review guide | Evidence-first trading review workflow, bounded runtime-event search, and safe audit tools. |
| `kiwom-rest-live-pilot-operator-guide.html` | retained rollback/diagnostic lane | One-share pilot only; not the default general Linux execution mode. |
| `kiwom-loss-reassessment-trading-logic-guide.html` | historical change deck | Preserve the 2026-06-06 loss-reassessment design context. |
| `kiwom-public-web-ux-comparison-board.html` | historical concept board | Compare earlier UI directions; do not use as route or runtime truth. |

## Historical Change Decks

These are still useful, but they are not the main current truth:

- `kiwom-loss-reassessment-trading-logic-guide.html`
  - status: historical change deck
    - role: explains the 2026-06-06 loss-reassessment refactor

## Retained Rollback And Diagnostic Lanes

- `kiwom-rest-live-pilot-operator-guide.html`
  - audience: operator / reviewer
  - role: retained one-share pilot rollback/diagnostic lane; the normal Linux
    execution path is `kiwoom_rest_live_general`

## UX Concept Boards

These are proposal or comparison artifacts, not evergreen operator guides:

- `kiwom-public-web-ux-comparison-board.html`
  - status: concept board
  - role: public-web layout comparison and direction material

## Maintenance Rules

- Prefer keeping existing filenames when a record-layer file already links to
  them.
- If a historical deck becomes mojibake or no longer carries unique value,
  preserve the history note in daily history and retire the file instead of
  keeping a misleading artifact in the active communication folder.
- If an HTML file becomes historical, mark that clearly here and in the file
  itself before considering deletion.
- Keep the current flat filenames unless a later reclassification justifies a
  full link-update pass.
- If a new operator guide is created, add it here and update
  `70_Communication/00_Hub.md`.
- Keep volatile runtime snapshots and one-day outcomes in `docs/daily_history/`
  or `docs/strategy_reviews/`, not as evergreen claims inside these decks.
- Current guides must show their status, last-reviewed date, and source-of-truth
  route on the first screen. Historical and rollback decks must identify that
  status inside the HTML, not only in this README.
- Reveal decks currently load reveal.js from a CDN. Do not describe them as
  offline/self-contained deliverables unless a local or embedded Reveal bundle
  has been produced and checked without network access. For ordinary repository
  use, keep relative guide links intact and verify the CDN-backed deck in a
  connected browser before sharing.

## Mobile UI design reference (2026-10-03)

- [kstock-mobile-ui-proposal.html](kstock-mobile-ui-proposal.html): historical first mobile concept, superseded by the compact revision below; example data only. The actual site uses saved public observations. Current interaction and field contracts are in `../docs/process/modules/public-web-service/IMPLEMENTATION.md`.

- October 3 compact mobile concepts: [chart](assets/mobile-compact-v2/chart.png), [lists](assets/mobile-compact-v2/list.png), [industry](assets/mobile-compact-v2/industry.png). Generated reference images with illustrative values; implementation uses saved observations, distinguishing average return (%) from relative differences (%p).
