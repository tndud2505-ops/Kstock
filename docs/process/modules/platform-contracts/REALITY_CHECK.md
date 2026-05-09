# platform-contracts REALITY CHECK

## 확인해야 할 실제 조건

1. API 응답 외형이 엔드포인트마다 일관적인지
2. `cache/latest_scan.json`, `cache/event_cache.json`, `cache/watchlist.json`, `cache/universe_today.json` 구조가 문서와 맞는지
3. `output/runs/<run_id>/` 리포트 구조가 실제로 생성되는지

## 증거 예시

- API 샘플 응답
- 캐시 파일 샘플
- contract report

## 알려진 리스크

- `api_server.py`에 직렬화/파생 계산이 과밀하다.
- `storage/*`와 실제 구현 경로가 달라 신규 수정자가 헷갈리기 쉽다.
