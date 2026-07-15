# Broker And Market-Data Integration Ownership And Boundaries

## 목적

Kiwoom REST 읽기 전용 시세 수집과 OpenAPI 브로커 연동을 분리해 감싸고,
앱 나머지 부분이 각 API의 세부 제약에 덜 묶이게 한다.

## 소유 범위

- `kiwoom_client.py`
- `domains/market_data/kiwoom_rest_client.py`
- `domains/market_data/provider_factory.py`
- `domains/execution/account_service_application.py`
- `domains/execution/broker_client_infra.py`
- 계좌/브로커 연동 관련 서비스

## 읽기 우선순위

1. 읽기 전용 REST 시세 작업:
   `domains/market_data/kiwoom_rest_client.py`,
   `domains/market_data/provider_factory.py`
2. 계좌/주문/OpenAPI 작업: `kiwoom_client.py`,
   `domains/execution/account_service_application.py`,
   `domains/execution/broker_client_infra.py`
3. `docs/reference/kiwoom/kiwoom-openapi-collector-reference.md`
4. `docs/reference/kiwoom/kiwoom-openapi-plus-devguide-detailed.md`

## 수정 가능 범위

- REST OAuth 및 읽기 전용 TR 정규화
- 고정 outbound IPv4 사전 점검과 호출 제한/재시도
- OpenAPI 로그인/TR/계좌 조회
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
4. 주식 목록, 일봉, 대차, 공매도 읽기는 기본적으로 Kiwoom REST를 쓰고,
   허용된 API ID와 경로 밖의 호출은 차단한다.
5. REST App Key에 등록된 고정 outbound IPv4가 일치하지 않으면 무인 수집을
   중단한다. `8050`은 지정단말기/IP 인증 실패 코드이지 포트가 아니다.
6. 기존 OpenAPI Gateway는 레거시 읽기 경로의 롤백 수단이자 계좌/주문 세션
   경계로 유지한다.

## 변경 금지 경계

- 읽기 전용 REST 전환을 계좌, 주문, 취소, 포지션, 리스크, 실전 자동매매
  전환으로 해석하지 않는다.
- `KIWOOM_REST_LIVE_ORDERS`와 `KIWOOM_GATEWAY_ENABLE_LIVE_ORDERS`는 무인
  공개 데이터 파이프라인에서 항상 꺼져 있어야 한다.
- 실주문 경로 변경은 별도 명시적 승인, 롤백 경로, 검증 없이는 진행하지
  않는다.
