# web-frontend TASKS

### WF-001 기준 경로 고정

목표:

- `KIWOMWEB`를 주 프런트엔드로 명시한다.

완료 조건:

- 운영, 문서, 테스트 기준이 `KIWOMWEB` 중심으로 정리된다.

### WF-002 운영 경로 단일화

목표:

- 운영 웹 경로를 `KIWOMWEB` 기준으로 단일화한다.

완료 조건:

- 웹 루트 해석과 운영 문서가 혼동되지 않는다.
- 문서와 검증 기록이 `KIWOMWEB/dist` 기준으로 정리된다.

### WF-003 최소 검증 루프 유지

목표:

- 프런트 변경 후 최소 검증 루프를 항상 남긴다.

완료 조건:

- 현재 기준 최소 자동화는 `scripts/stub_validation.py` 결과와 `KIWOMWEB` build/typecheck 증거다.
- 이후 전용 브라우저 smoke를 추가해 `output/runs/<run_id>/api-report.json` 및 `artifacts.json`에 남긴다.
