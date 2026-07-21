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
  - project-communication/kiwom-rest-live-pilot-operator-guide.html
  - project-communication/kiwom-public-local-ui-boundary-reveal.html
  - project-communication/kiwom-shortterm-autotrade-strategy-operator-guide.html
  - project-communication/kiwom-trading-review-agent-guide.html
related_data_paths: []
---

# Communication Hub

This lane indexes operator-facing communication assets and points to the
communication artifact status map.

Start here:

- [project-communication/README.md](../project-communication/README.md)

Current operator guides:

- [project-communication/kiwom-rest-live-pilot-operator-guide.html](../project-communication/kiwom-rest-live-pilot-operator-guide.html)
- [project-communication/kiwom-public-local-ui-boundary-reveal.html](../project-communication/kiwom-public-local-ui-boundary-reveal.html)
- [project-communication/kiwom-shortterm-autotrade-strategy-operator-guide.html](../project-communication/kiwom-shortterm-autotrade-strategy-operator-guide.html)
- [project-communication/kiwom-trading-review-agent-guide.html](../project-communication/kiwom-trading-review-agent-guide.html)

Historical or concept artifacts stay in `project-communication/`, but they
should be classified in the README before being treated as active guides.
Keep the folder flat until the communication index says the artifact volume is
large enough to justify a deliberate link-update pass across hubs, route docs,
and routing config.

Use this lane when a project meaning change should be reflected in operator
explanation, onboarding, or review communication.
