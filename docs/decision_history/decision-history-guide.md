# Decision History Guide

This folder stores compact rationale records for decisions that should outlive
one daily history file.

Daily files answer "what happened today?" Decision history answers "why does
the project work this way?"

Keep this layer compact and rationale-focused. Do not rewrite it into wiki
prose unless the decision changed the active reading route.

## Naming

- Monthly file: `YYYY-MM.md`

## Entry Template

```text
## Decision:

- Date:
- Context:
- Alternatives considered:
- Why chosen:
- Risk if wrong:
- Rollback or revisit trigger:
- Affected docs/code:
```
