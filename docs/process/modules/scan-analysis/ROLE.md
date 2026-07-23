# Scan Analysis Ownership And Boundaries

## 목적

시장 데이터 수집부터 특징 계산, 스캔, 필터, RS, 차트 payload까지 분석 파이프라인을 책임진다.

## 소유 범위

- `domains/scan/*`
- `domains/rs/*`
- `domains/chart/*`
- `domains/universe/*`
- `shared/analysis/*`

## 읽기 우선순위

1. `domains/scan/market_data_collector_infra.py`
2. `domains/scan/analysis_logic_domain.py`
3. `domains/scan/signal_logic_domain.py`
4. `domains/scan/scan_service_application.py`
5. `shared/models/*`

## 수정 가능 범위

- 수집/정규화
- 특징 계산
- 시그널/필터
- RS
- 차트 payload
- 유니버스 구성

## 직접 수정하지 않는 범위

- 주문 저장
- API envelope
- 프런트 라우팅

## 핵심 책임

1. 입력은 정규화하고 출력은 안정된 read model로 넘긴다.
2. 실패 종목이 전체 파이프라인을 불필요하게 중단시키지 않게 한다.
3. 분석 규칙 변경은 골든 데이터로 회귀 검증 가능해야 한다.
