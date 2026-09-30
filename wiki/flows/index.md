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
| Chat On Side local access | Separate approved-root drift, tunnel disconnects, and conversation-level developer MCP refusal | [Local access flow](chat-on-side-local-access.md) |
| Linux Docker / Pages / autotrade | 선행·후행 계산 재사용 → 후보 학습 → 조건부 채택 → 사이트/엔진 소비의 구분과 5개 서비스 | [운영 흐름](linux-docker-pages-autotrade.md) |

## Boundary

This page explains flow shape only. It does not replace required process docs or
validators.
