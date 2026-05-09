# RESULT CONTRACT

이 문서는 `<PROJECT_NAME>`에서 모듈 사이에 직접 맞물리는 핵심 출력 계약만 적는다.

## 사용 규칙

- 필드명, 타입, 필수 여부만 짧게 적는다.
- 구현 세부 설명은 각 모듈 `IMPLEMENTATION.md`에 둔다.
- 필드 추가/삭제/의미 변경 시 이 문서를 같이 갱신한다.

## 공통 result 경로

```text
merge/result/<module>/<run-id>/
```

## 공통 run-summary 예시

```json
{
  "run_id": "<RUN_ID>",
  "module": "<MODULE_NAME>",
  "status": "success | warning | failed | blocked",
  "started_at": "<ISO_DATETIME>",
  "finished_at": "<ISO_DATETIME>",
  "summary": "<SHORT_TEXT>"
}
```

## 공통 output 예시

```json
{
  "reality_status": "VERIFIED | PARTIAL | MOCK_ONLY | TARGET | BROKEN",
  "claims_checked": [],
  "evidence_refs": [],
  "data": {}
}
```

## 상태 의미

- `success`: 완료 조건 충족
- `warning`: 동작은 했지만 후속 확인 필요
- `failed`: 실패
- `blocked`: 사용자 결정이나 외부 조건이 필요

## 변경 기록

- 2026-04-28: initial template
