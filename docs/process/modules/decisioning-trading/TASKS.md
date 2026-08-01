# Decisioning And Trading Task Queue
Status: unverified backlog candidates.
Last reviewed: 2026-07-31

These items are not current commitments or proof that work is missing. Verify
the matching implementation and tests before promoting one into active work;
move completed outcomes to daily history rather than retaining them here.

## 현재 우선순위

### DT-001 AutoTradeCandidate 계약 정형화

목표:

- 설명용 view model과 실행 필수 입력을 분리한다.

완료 조건:

- 실행 입력 필드가 계약 문서에 고정된다.

### DT-002 Position/Order 상태 정형화

목표:

- dict 기반 저장을 명시 모델 기준으로 수렴시킨다.

완료 조건:

- `PositionSnapshot`, `OrderEvent` 핵심 필드가 고정된다.

### DT-003 자동매매 회귀 테스트 도입

목표:

- stop-loss, partial take, exposure 차단 등 핵심 판단을 자동 검증한다.

완료 조건:

- 실행 엔진의 대표 시나리오가 반복 검증 가능하다.
