# Wiki Log

Newest entries first.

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
