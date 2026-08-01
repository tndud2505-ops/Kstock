# Preset Change Log

status: `template_only_inactive`

This empty template is retained for compatibility with older review workflows.
It is not current strategy truth and it does not authorize autonomous preset
changes. The active parameter contract lives in
`config/premarket_parameter_policy.json` and
`docs/strategy_memory/premarket-parameter-inventory.md`.

If an explicitly approved change still edits `shared/config/presets.py`, record
it here and in the current daily/decision evidence with a rollback note.

## Template

- Date:
- Change:
- Evidence:
- Expected impact:
- Rollback note:

## Logging Rules

- Never change `shared/config/presets.py` autonomously; explicit approval and a
  rollback path are required.
- Every approved change to that file must add one entry.
- Each entry should reference the review date or evidence files that justified
  the change.
- If no preset change was made, do not add filler entries.
