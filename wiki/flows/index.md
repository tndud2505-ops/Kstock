# Flow Understanding Index

Use this page when a task needs a mental model of how work moves through KIWOM.

## Flow Map

| Flow | Meaning | Read Next |
| --- | --- | --- |
| Request routing | Classify the user request, choose minimum docs, then inspect code/evidence | `00_Hubs/10_Request_Routing.md` |
| Wiki-seeded GraphRAG maintenance | Keep `docs/project-map.md`, scenario coverage, and graph indexing aligned when code routes change | `docs/project-map.md` and `config/wiki_code_rag_scenarios.json` |
| Knowledge routing | Internal Vault vs Common Vault vs raw data vs workbench support | `wiki/maps/knowledge-layers.md` |
| Review routing | Choose review-board lenses for UI, strategy, recommendation, execution, or docs work | `docs/process/operating-system.md` |
| Validation routing | Choose the quick core, one primary test lane, slow checks, and scenario-specific escalation | `docs/process/task-validation-matrix.md` and `scripts/run_test_suite.py` |
| Workbench capture | Decide whether review/result/candidate artifacts are worth saving | `.workbench/content-map.md` |
| Linux Docker / Pages / autotrade | AWS 부팅, REST 수집, 정적 Pages 배포, 자동매매 게이트의 실제 운영 흐름 | `wiki/flows/linux-docker-pages-autotrade.md` |

## Boundary

This page explains flow shape only. It does not replace required process docs or
validators.
