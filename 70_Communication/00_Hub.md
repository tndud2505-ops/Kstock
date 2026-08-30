---
vault: internal
doc_type: communication
read_when:
  - docs_memory
  - ui
  - trading_review
status: active
durability: durable
trust_level: confirmed_project
owner: process
source_paths:
  - project-communication/README.md
  - project-communication/kstock-operations-data-trading-handbook.html
  - project-communication/kiwom-rest-live-pilot-operator-guide.html
  - project-communication/kiwom-public-local-ui-boundary-reveal.html
  - project-communication/kiwom-shortterm-autotrade-strategy-operator-guide.html
  - project-communication/kiwom-trading-review-agent-guide.html
  - project-communication/kiwom-rs-lead-lag-operator-guide.html
related_data_paths: []
---

# Communication Hub

This lane indexes operator-facing communication assets and points to the
communication artifact status map.

Start here:

- [project-communication/README.md](../project-communication/README.md)

Current operator guides:

- [project-communication/kstock-operations-data-trading-handbook.html](../project-communication/kstock-operations-data-trading-handbook.html) — 서버 운영, 데이터 복구·배포, 단기·장기 전략과 43개 시나리오를 한 번에 보는 종합 안내서
- [project-communication/kiwom-public-local-ui-boundary-reveal.html](../project-communication/kiwom-public-local-ui-boundary-reveal.html)
- [project-communication/kiwom-shortterm-autotrade-strategy-operator-guide.html](../project-communication/kiwom-shortterm-autotrade-strategy-operator-guide.html)
- [project-communication/kiwom-trading-review-agent-guide.html](../project-communication/kiwom-trading-review-agent-guide.html)
- [project-communication/kiwom-rs-lead-lag-operator-guide.html](../project-communication/kiwom-rs-lead-lag-operator-guide.html) — 선행주·후행주 계산, 브라우저 전용 가산, 지문 검증, 성과 승격 차단과 롤백 기준

Rollback and diagnostic guides:

- [project-communication/kiwom-rest-live-pilot-operator-guide.html](../project-communication/kiwom-rest-live-pilot-operator-guide.html) — 단일 종목 1주 파일럿 rollback·연결 진단 전용이며 현재 기본 실행 경로가 아님

Historical or concept artifacts stay in `project-communication/`, but they
should be classified in the README before being treated as active guides.
Keep the folder flat until the communication index says the artifact volume is
large enough to justify a deliberate link-update pass across hubs, route docs,
and routing config.

Use this lane when a project meaning change should be reflected in operator
explanation, onboarding, or review communication.
