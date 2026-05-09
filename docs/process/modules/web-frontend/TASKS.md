# web-frontend TASKS

## 현재 우선순위

### WF-001 주 프런트엔드 기준점 고정

목표:

- `KIWOMWEB`를 주 프런트엔드로 명시한다.

완료 조건:

- 운영/문서/테스트 기준이 `KIWOMWEB` 중심으로 정리된다.

### WF-002 레거시 셸 격리

목표:

- `frontend/`를 운영 호환용 레거시 셸로 분리한다.

완료 조건:

- 웹 루트 해석과 운영 문서가 혼동되지 않는다.
- `frontend/*`가 현재는 비서빙 참고 구현이라는 점이 문서에 명시된다.

### WF-003 UI/계약 테스트 도입

목표:

- 최소 `/scan`, `/stocks/:code`, `/autotrade` 회귀 검증을 표준화한다.

완료 조건:

- 현재 기준 최소 자동화는 `scripts/stub_validation.py` 결과와 `KIWOMWEB` build/typecheck 증거다.
- 이후 전용 브라우저 smoke를 추가해 `output/runs/<run_id>/api-report.json` 및 `artifacts.json`에 남긴다.
