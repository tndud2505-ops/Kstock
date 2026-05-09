# REALITY CHECK

이 문서는 `<MODULE_NAME>`의 외부 I/O 또는 실제 운영 동작이 현재 어느 수준까지 검증되었는지 적는다.

## 상태 라벨

- `VERIFIED`: 코드와 실행 증거가 확인됨
- `PARTIAL`: 코드 또는 증거가 일부만 확인됨
- `MOCK_ONLY`: mock 환경에서만 성립
- `TARGET`: 목표 상태지만 아직 미구현 또는 미검증
- `BROKEN`: 의도는 있으나 현재 실패 상태

## 핵심 주장

### `<CLAIM_1>`

- status: `PARTIAL`
- 설명: `<what is currently true>`
- code_refs:
  - `<path>`
- evidence:
  - `<test or run artifact>`
- gaps:
  - `<what is still missing>`

### `<CLAIM_2>`

- status: `TARGET`
- 설명: `<desired future behavior>`
- code_refs:
  - `<path>`
- evidence:
  - `<none yet>`
- gaps:
  - `<what must be implemented or verified>`

## 작성 규칙

- 목표 상태와 현재 상태를 섞어 쓰지 않는다.
- 외부 API, 브라우저 자동화, 크롤러, DB 기록, 스케줄러 운영 같은 문장은 가능하면 증거를 붙인다.
- 증거가 없으면 기본값은 `VERIFIED`가 아니다.
