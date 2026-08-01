# Broker Integration Task Queue
Status: unverified backlog candidates.
Last reviewed: 2026-07-31

These items are not current commitments or proof that work is missing. Verify
the matching implementation and tests before promoting one into active work;
move completed outcomes to daily history rather than retaining them here.

## 현재 우선순위

### BI-001 KiwoomClient 책임 분리 설계

목표:

- `kiwoom_client.py`를 시장/계좌/주문/세션 어댑터 축으로 나누는 준비를 한다.

완료 조건:

- 최소한 내부 책임 구분과 진입 인터페이스가 문서화된다.

### BI-002 mock/real 상태 표준화

목표:

- 조용한 mock 폴백을 운영자가 오해하지 않게 만든다.

완료 조건:

- 상태 코드와 UI 표시 기준이 계약으로 고정된다.

### BI-003 브로커 통합 검증 표준화

목표:

- 로그인/계좌/TR 핵심 시나리오 결과를 구조화한다.

완료 조건:

- 브로커 검증이 run report에 남는다.
