# Context Packet Template

Use this when assigning KIWOM work to another agent.

```text
task:
why_now:
owned_files:
read_first:
do_not_touch:
allowed_changes:
forbidden_changes:
expected_output:
verification:
report_format:
handoff_deadline:
```

## Report Format

```text
status: approved | rework | blocked | implemented
target:
files_checked:
files_changed:
runtime_checked:
findings:
- severity:
  file:
  line:
  evidence:
  recommendation:
verified:
- ...
unmet:
- ...
next_action:
- ...
```
