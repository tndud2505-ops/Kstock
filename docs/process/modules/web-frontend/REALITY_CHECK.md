# web-frontend REALITY CHECK

## 확인할 사실

1. 서버가 실제로 `KIWOMWEB/dist`를 서빙하는지
2. `/scanner`, `/longterm`, `/stocks/:code`, `/autotrade` 라우트가 실제
   로드되는지
3. `KIWOMWEB/src/app/App.tsx`가 split page path를 직접 import하는지
4. 상태바, 주요 테이블, 상세 화면이 최신 API 계약과 맞는지
5. local-site validator와 split validator가 둘 다 통과하는지

## 현재 리스크

- 호환용 shim 파일이 남아 있으므로 문서가 옛 `src/pages/*.tsx` 경로를
  active implementation처럼 오해할 수 있다.
- 운영 웹 경로가 `KIWOMWEB/dist` 기준이라는 점이 문서와 검증 기록에
  일관되게 반영되어야 한다.
- 전용 브라우저 회귀 검증은 아직 얇고, 현재는 build/typecheck 및 contract
  validator 증거 의존도가 높다.
