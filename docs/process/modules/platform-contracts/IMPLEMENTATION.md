# Platform Contracts Implementation Notes

## TOP

### 현재 구조

- API 어댑터: `platform/api/api_server.py`
- 스냅샷 저장: `platform/persistence/snapshot_store.py`
- 레거시 래퍼: `storage/*`
- 이벤트/워치리스트 저장: `domains/events/*`, `domains/watchlist/*`

### 설계 원칙

1. 내부 계산 모델과 외부 JSON DTO를 구분한다.
2. API 응답 envelope를 통일한다.
3. 파일 포맷은 schema version을 가진다.
4. alias 필드는 축소하고 표준 키로 수렴한다.

### 우선 계약

- `RecommendationSnapshot`
- `ScanResultRow`
- `EventPayload`
- `WatchlistEntry`
- `PositionSnapshot`
- `OrderEvent`
- `RunReportBundle`

## MID-PC-001

표준 키:

- `group_key`
- `pattern_name`
- ISO 8601 시간
- nullable는 `null`

## BOTTOM

주의:

- `storage/*`는 실제 구현이 아니라 호환 래퍼일 수 있으므로 신규 수정 지점을 혼동하지 않는다.
