# web-frontend REALITY CHECK

## 확인할 사실

1. 서버가 실제로 `KIWOMWEB/dist`를 서빙하는지
2. `/scan`, `/stocks/:code`, `/autotrade` 라우트가 실제 로드되는지
3. 상태바, 주요 테이블, 상세 화면이 최신 API 계약과 맞는지

## 현재 리스크

- 운영 웹 경로가 `KIWOMWEB/dist` 기준이라는 점이 문서와 검증 기록에 일관되게 반영되어야 한다.
- 전용 E2E 하네스가 없어 현재는 build/typecheck 및 API 기반 smoke 증거에 의존한다.
