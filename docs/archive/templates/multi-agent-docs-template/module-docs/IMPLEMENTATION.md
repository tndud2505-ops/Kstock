# IMPLEMENTATION

## TOP SUMMARY

- version: `2026-04-28.1`
- updated_at: `2026-04-28`
- module_status: `ACTIVE`
- contract_changed: `no`
- active_tasks:
  - `<TASK_ID>`
  - `<TASK_ID_2>`

### Impact Summary

| Task ID | Change | Side Effect | Read More |
|---------|--------|-------------|-----------|
| `<TASK_ID>` | `<short change>` | `<affected module or contract>` | `MID-<TASK_ID>` |
| `<TASK_ID_2>` | `<short change>` | `<affected module or contract>` | `MID-<TASK_ID_2>` |

### Re-read Rules

- TOP은 항상 읽는다.
- 현재 작업에 해당하는 MID만 읽는다.
- BOTTOM은 회귀 분석이나 대형 수정 때만 읽는다.

### Related Docs

- `ROLE.md`
- `TASKS.md`
- `REALITY_CHECK.md` (있다면)
- `RESULT_CONTRACT.md` (계약 변경 시)

## MID-<TASK_ID>

### Goal

- `<what this task changes>`

### Current Behavior

- `<current behavior summary>`

### Target Behavior

- `<target behavior summary>`

### Edit Scope

- `<logic file 1>`
- `<logic file 2>`
- `<doc file 1>`

### Tests

- `<command>`
- `<command>`

## MID-<TASK_ID_2>

### Goal

- `<what this task changes>`

### Current Behavior

- `<current behavior summary>`

### Target Behavior

- `<target behavior summary>`

### Edit Scope

- `<logic file>`
- `<doc file>`

### Tests

- `<command>`

## BOTTOM

- 안정화된 상세 구현 메모
- 과거 결정 배경
- 회귀 조사 시 참고할 내용
