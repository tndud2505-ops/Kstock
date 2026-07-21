# Decisioning And Trading Implementation Notes

## TOP

### 현재 구조

- 추천: `domains/recommendation/*`
- 실행: `domains/execution/*`
- 포지션: `domains/position/*`
- 리스크: `domains/risk/*`

### 설계 원칙

1. 추천 결과와 주문 실행 입력을 같은 객체로 취급하지 않는다.
2. 상태 저장은 재시작 복구 가능한 이벤트/스냅샷 기준으로 본다.
3. 리스크 차단은 숨은 부작용 없이 명시적으로 기록한다.

### 핵심 계약

- `TradePlan`
- `AutoTradeCandidate`
- `PositionSnapshot`
- `OrderEvent`

## MID-DT-001

대표 시나리오:

- 엔진 정지 상태 매수 차단
- 동일 그룹 익스포저 차단
- 부분익절 후 잔량 유지
- stop-loss 전량 청산

## BOTTOM

주의:

- 실행 상태는 잘못 저장되면 다음 세션 회복이 어려우므로 필드 의미를 먼저 고정한다.
