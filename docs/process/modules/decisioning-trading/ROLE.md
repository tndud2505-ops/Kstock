# Decisioning And Trading Ownership And Boundaries

## 목적

추천 점수, 트레이드 플랜, 자동매매 후보 판단, 주문/포지션/리스크 상태를 통합 관리한다.

## 소유 범위

- `domains/recommendation/*`
- `domains/analysis_gateway/*`
- `domains/execution/execution_service_application.py`
- `domains/execution/order_logic_domain.py`
- `domains/execution/order_store_infra.py`
- `domains/execution/autotrade_state_store_infra.py`
- `domains/position/*`
- `domains/risk/*`
- `domains/autotrade/*`

## 읽기 우선순위

1. `domains/recommendation/recommendation_service_application.py`
2. `domains/execution/execution_service_application.py`
3. `domains/position/*`
4. `domains/risk/*`
5. `shared/models/recommendation.py`

## 수정 가능 범위

- 추천 계산
- 트레이드 플랜
- 자동매매 판단
- 주문/포지션/리스크 로직
- 상태 저장 형식

## 직접 수정하지 않는 범위

- 브로커 TR 세부 처리
- 프런트 라우팅
- 웹 정적 파일 서빙

## 핵심 책임

1. 추천과 실행 사이 입력 계약을 분리한다.
2. 주문/포지션/리스크 상태는 복구 가능한 형식으로 남긴다.
3. paper/mock/real 의미를 혼동하지 않게 한다.
