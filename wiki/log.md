# Wiki Log

Newest entries first.

## 2026-11-13

### type: paper-50m-evaluation

Approved advisory harness: each evening the scheduler replays recorded short-term
rejections (chase, RR1, score) and a long-term decision-independent -15% stop on
daily bars at the KRW50m plan, priced at session open and high with costs. The
first eleven sessions show every relaxation losing in this decline; adoption needs
30 closed trades and four weeks. See
[the evaluation](../docs/strategy_memory/paper-50m-evaluation.md). The long-term
market strength reads 100 because risk inputs default to 0 without actionable
candidates; its fix awaits approval.

## 2026-11-12

### type: cloudflare-bot-control

Operator-enabled Cloudflare bot control now covers the public zone. From AWS,
unnamed Python requests get 403 (1010) and HeadlessChrome gets a managed
challenge; named harness agents pass, so 11/11 post-close and 11/12 morning
publication verification succeeded. Server fetchers must send a User-Agent and
server browser checks stay on the sealed local preview. See
[the operating rule](../docs/process/aws-operations-strategy.md#cloudflare-bot-control-and-server-side-site-checks-november-12).

## 2026-10-31

### type: verified-entry-evidence-release

Sealed recovery completed and source23ecc43ab7 actually released with
`source_handoff=ok` (70470, exit0). Independent postflight confirms all four
services, current profile parity, regenerated v4 long-term plan,1,973 new
long-term facts with original price basis and unchanged841-order ledger/5holdings.
Historical unknown facts remain unknown; no normal new BUY/fill or trial order.
Exact receipts, warning scope and rollback are in[the final daily record](../docs/daily_history/2026-10-31.md).

### type: deployment-recovery-contract

The existing harness now permits a session rollover only for identical financial
identity with zero pending orders and valid chronological KST observations.
Sealed recovery verifies actual historical receipts and a fresh stopped baseline;
it preserves evidence and BUY fences. Full/all releases refresh account state
once after publication, before the unchanged strict audit. Code validation is
104 tests and131 subtests; actual recovery/release receipts remain required.
See [the operating procedure](../docs/process/aws-operations-strategy.md#fenced-handoff-recovery-and-session-rollover).

### type: failed-release-recovery

The bf8939bfbf public release passed, but the final account audit failed and the
private runtime returned to f31. A midnight receipt-date mismatch retained the
recovery markers and BUY fences. Financial identity fields agree; recovery must
prove the permitted comparison semantics and fresh account state before another
handoff. Follow [the daily recovery record](../docs/daily_history/2026-10-31.md).

## 2026-10-30

### type: entry-evidence-release-repair

Routed the six-defect follow-up to the independent release audit and original
record contract: BUY/holding reconciliation, current waitlist sizing, original
long-term price provenance, incomplete-fill statistics, chronology and all-BUY
holding references. Validation belongs to the existing entry-evidence harness;
actual release and normal live-fill evidence remain separate.

### type: entry-evidence-performance-routing

Added routes for immutable BUY facts, actual-fill/average-cost episodes, selected
long-term waitlist review, corrected historical statistics and retained DBs.
Exact policies/calculations stay in their owning docs and code. Updated the
existing Code GraphRAG scenarios; deployment and normal live-fill proof remain
separate from document completion.

## 2026-10-04

### type: public-history-boundary-routing

summary: Distinguished five-year chart viewing from unchanged recent analysis
and trading inputs; availability is per stock, not a completed full-universe claim.
Linked the existing public-service contract and named `chart-history` test bundle.
Corrected the runtime flow to four services (the research service is retired).

touched: `wiki/flows/linux-docker-pages-autotrade.md`, `wiki/maps/docs-map.md`

source: Approved five-year scope, deployed public archive, code-backed operating
review and existing lead/lag configuration. Canonical docs own the contract;
daily history owns the dated 19-stock rollout and automatic-run limitations.

## 2026-09-08

### type: agreement-routing-correction

summary: Routed daily lead/lag, planning-capital, factor reuse, weight validation,
conditional adoption and publication agreements into the strategy catalog and
existing verification runner. Replaced stale three-service/whole-pipeline-stop
wiki guidance with five-service ownership and scoped failure handling.

touched: `wiki/flows/linux-docker-pages-autotrade.md`, `wiki/flows/index.md`,
`wiki/maps/docs-map.md`, `wiki/index.md`, `00_Hubs/10_Request_Routing.md`

source: September 7-8 operator agreements and code-backed automation audit.

result: Wiki explains and routes; canonical docs own policy, dated records own
job receipts, and the named `leadlag` bundle reuses existing tests without a new
live gate. No deployment, profile promotion, or order setting changed.

## 2026-07-31

### type: route-update

summary: Routed test maintenance and verification through one fast-default
runner with explicit safety, strategy, contract, UI, operations, tooling, and
slow lanes.

touched: `wiki/maps/docs-map.md`, `wiki/flows/index.md`,
`docs/process/task-validation-matrix.md`, `docs/project-map.md`

source: The repository had more than one hundred Python test files, broad
discovery could enter temporary dependency trees, and file-name regex
classification made ownership ambiguous.

result: The wiki now points to the canonical test runner and catalog while the
process docs retain exact commands and escalation rules.

### type: validation-policy

summary: Changed scanner-versus-long-term universe drift from a blocking
count-equality check to an operator-visible alignment warning.

touched: `wiki/flows/linux-docker-pages-autotrade.md`,
`docs/process/modules/public-web-service/IMPLEMENTATION.md`,
`.workbench/sites/kiwom-public-web/validators/validate_public_web_service.ps1`,
`tests/test_public_web_scaffold_contract.py`

source: Operational listing, exclusion, as-of, and collection scope can change
the valid research universe independently of the active scanner universe.

result: Count/membership drift logs counts and sample codes; empty, duplicate,
minimum-scale, required-field, and internal manifest errors remain blocking.
The canonical validator exposes the warning in JSON and text output as well as
pytest.

## 2026-07-20

### type: route-update

summary: Added a single wiki entrypoint for the AWS Linux Docker factory,
Cloudflare Pages publication, and private autotrade gate flow.

touched: `wiki/index.md`, `wiki/flows/index.md`,
`wiki/flows/linux-docker-pages-autotrade.md`

source: The deployment HTML, systemd unit, scheduler, and read-only harnesses
were already present but were not discoverable from the wiki flow map.

result: Future operators can start from one route while the code, runbook, and
runtime logs remain the authoritative verification surfaces.

## 2026-07-03

### type: route-update

summary: Updated the wiki entry maps and hub routing so the new simulation lane
and the automation / long-term engine lane are discoverable before agents fall
back to the older review or generic execution buckets.

touched: `wiki/maps/docs-map.md`, `wiki/modules/index.md`,
`wiki/flows/index.md`, `00_Hubs/10_Request_Routing.md`

source: The repo-local wiki-seeded GraphRAG was expanded to cover recent
simulation and pre-live / long-term engine changes, so the human-facing wiki
entrypoints needed to reflect the same route truth.

result: Wiki navigation and request routing now match the newer
`docs/project-map.md` task lanes instead of relying on implicit discovery.

## 2026-06-19

### type: structure

summary: Created the physical `wiki/` root so KIWOM has a real
project-understanding wiki instead of only labeling the overlay lanes as wiki.

touched: `wiki/index.md`, `wiki/wiki-guidelines.md`, `wiki/log.md`,
`wiki/inbox/observations.md`, `wiki/modules/index.md`, `wiki/flows/index.md`,
`wiki/concepts/index.md`, `wiki/maps/index.md`

source: User correction that the previous overlay-only change was not an
actual wiki structure.

result: The wiki is now a map-first explanation layer; `.workbench/` remains the
validation/review/candidate support layer.
