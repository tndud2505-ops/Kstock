# Platform Contracts Ownership And Boundaries

## 목적

API, JSON 스냅샷, 캐시, 이벤트/워치리스트 persistence, 공용 모델과 외부 계약을 관리한다.

## 소유 범위

- `platform/*`
- `storage/*`
- `domains/events/*`
- `domains/watchlist/*`
- `shared/models/*`
- `shared/config/*`

## 읽기 우선순위

1. `platform/api/api_server.py`
2. `platform/persistence/snapshot_store.py`
3. `domains/events/*`
4. `domains/watchlist/*`
5. `shared/models/*`
6. `result-contract.md`

## 수정 가능 범위

- API adapter
- JSON schema
- event/watchlist persistence
- report 구조
- 공용 계약 문서

## 직접 수정하지 않는 범위

- 데스크톱 UI 오케스트레이션
- Kiwoom TR 세부 호출
- 프런트 화면 구성

## 핵심 책임

1. 기능 간 계약 변경을 가장 먼저 드러낸다.
2. API는 HTTP 어댑터 역할에 가깝게 유지한다.
3. `cache`, `data`, `output` 의미를 흐리지 않는다.
