# Module Understanding Index

Use this page to choose the smallest module leaf page when project structure is
unclear.

## Current Module Map

| Area | Meaning | Start Elsewhere |
| --- | --- | --- |
| Scan and sector context | Snapshot rows, pattern/risk/context scoring, RS support | `docs/process/modules/scan-analysis/` |
| Recommendation and trade plan | Candidate ranking, setup labels, preclose entry, trade plan | `docs/process/modules/decisioning-trading/` |
| Short-term simulation | Replay-only short-term summary API, shared simulation UI, public/local `/simulation` surfaces | `docs/project-map.md` and `docs/process/modules/public-web-service/` |
| Execution, broker, risk, position | Money-risk paths, orders, account sync, Gateway safety | `docs/process/kiwoom-session-gateway-plan.md` |
| Automation readiness and long-term engine | Pre-live verification, tomorrow go/no-go, long-term close refresh, next-session rebalance submit | `docs/strategy_memory/strategy-catalog.md` and `docs/project-map.md` |
| Local operator web | Local scanner, long-term, stock detail, autotrade operator surfaces | `docs/process/modules/web-frontend/` |
| Public web service | Read-only public scanner, long-term, stock detail, Cloudflare Pages path | `docs/process/modules/public-web-service/` |
| Long-term research | Research-only industry list/detail workflow, manual-universe-only audit, supporting evidence and taxonomy diagnostics | `docs/strategy_memory/strategy-catalog.md` and long-term code paths from `docs/project-map.md` |

## Boundary

This page explains ownership only. Use the process/module docs for actions and
validation.
