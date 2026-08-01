# Platform Contracts Task Queue
Status: unverified backlog candidates.
Last reviewed: 2026-07-31

These items are not current commitments or proof that work is missing. Verify
the matching implementation and tests before promoting one into active work;
move completed outcomes to daily history rather than retaining them here.

## 현재 우선순위

### PC-001 Recommendation/Event/Universe 계약 고정

목표:

- 스냅샷/이벤트/유니버스 JSON 구조를 명확히 한다.

완료 조건:

- `result-contract.md`와 실제 파일 구조가 맞춰진다.

### PC-002 API 어댑터 슬림화

목표:

- `api_server.py`에서 직렬화/파생 계산 책임을 분리한다.

완료 조건:

- HTTP 처리와 DTO/집계 책임이 나뉜다.

### PC-003 run report 표준화

목표:

- 검증 결과를 `output/runs/<run_id>/` 형식으로 통일한다.

완료 조건:

- 최소 `run-summary`, `contract-report`, `api-report`가 구조화된다.
