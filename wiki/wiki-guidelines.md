# Wiki Guidelines

The KIWOM wiki is the project-understanding layer.

## Page Rules

- Keep `index.md` as a map, not a long explanation.
- Prefer leaf pages that answer one question.
- Read only the 1-2 leaf pages needed for the current task.
- Put unconfirmed observations in `inbox/observations.md`.
- Promote stable understanding into `modules/`, `flows/`, `concepts/`, or
  `maps/`.

## What Belongs Here

- structure
- flows
- terminology
- module relationships
- historical rationale after it is no longer just a temporary note

## What Does Not Belong Here

- hard rules
- validation commands
- scratch artifacts
- generated reports
- candidate skills or routing candidates
- raw logs, screenshots, CSV, JSON, or replay exports

## Naming

- Existing convention files such as `00_Hub.md` and
  `00_Internal_Vault_Home.md` may keep their current names.
- New wiki leaf markdown should use lowercase kebab-case.
- Use short names based on the question the page answers.

## Anti-Bloat Rule

A wiki page becomes a split candidate when it exceeds about 150 lines or owns
more than two responsibilities. Split by question, not by file inventory.
