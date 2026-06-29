# Broker Integration Ownership And Boundaries

## 목적

Kiwoom/OpenAPI 브로커 연동을 안정적으로 감싸고, 앱 나머지 부분이 브로커 세부 제약에 덜 묶이게 한다.

## 소유 범위

- `kiwoom_client.py`
- `domains/execution/account_service_application.py`
- `domains/execution/broker_client_infra.py`
- 계좌/브로커 연동 관련 서비스

## 읽기 우선순위

1. `kiwoom_client.py`
2. `domains/execution/account_service_application.py`
3. `domains/execution/broker_client_infra.py`
4. `docs/reference/kiwoom/kiwoom-openapi-collector-reference.md`
5. `docs/reference/kiwoom/kiwoom-openapi-plus-devguide-detailed.md`

## 수정 가능 범위

- 로그인/TR/계좌 조회
- 브로커 모드 구분
- mock/real 폴백 제어
- 브로커 어댑터 분리

## 직접 수정하지 않는 범위

- UI 오케스트레이션
- 추천 점수식
- 프런트 API 렌더링

## 핵심 책임

1. 브로커 원본 응답을 정규화된 계약으로 넘긴다.
2. mock/paper/real 상태를 숨기지 않는다.
3. OpenAPI 제약을 다른 모듈로 퍼뜨리지 않는다.
