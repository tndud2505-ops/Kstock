# Broker Integration Implementation Notes

## TOP

### 현재 구조

- 핵심 어댑터: `kiwoom_client.py`
- 계좌 서비스: `domains/execution/account_service_application.py`

### 설계 원칙

1. 브로커 원본 응답을 바로 퍼뜨리지 않는다.
2. 정규화된 시계열/계좌/주문 조회 결과를 계약으로 넘긴다.
3. 운영 복구 유틸과 브로커 조회 로직을 한 파일에 계속 누적하지 않는다.

### 리스크

- 책임 과밀
- 중복 정의
- mock 폴백 은폐 위험
- 32bit/COM 제약 집중

## MID-BI-001

권장 분리 축:

- session adapter
- market data adapter
- account query adapter
- order query adapter

## BOTTOM

주의:

- 브로커 관련 코드는 작은 편의 리팩터링도 운영 위험이 될 수 있으므로 contract-first로 진행한다.
