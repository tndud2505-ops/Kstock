# web-frontend ROLE

## 목적

현재 서빙되는 웹 사용자 표면을 유지하고, `KIWOMWEB` 프런트엔드를 기준 경로로 관리한다.

## 소유 범위

- `KIWOMWEB/src/*`
- `KIWOMWEB/public/*`

## 읽기 우선순위

1. `KIWOMWEB/src/app/*`
2. `KIWOMWEB/src/pages/*`
3. `platform/api/api_server.py`
4. `docs/archive/plans/KIWOM_PWA_plan.md`
5. `docs/archive/reviews/KIWOMWEB_UI_리뷰_패키지.md`

## 수정 가능한 범위

- 라우팅
- 사용자 화면
- 프런트 상태관리
- API 클라이언트

## 직접 수정하지 않는 범위

- 추천 계산식
- 브로커 TR 처리
- 서버 데이터 저장 구조

## 전달 책임

1. `KIWOMWEB`를 주 프런트엔드로 관리한다.
2. 현재 FastAPI가 `KIWOMWEB/dist`만 서빙한다는 운영 사실을 문서와 테스트에 반영한다.
3. 같은 데이터를 화면마다 다르게 해석하지 않게 한다.
4. 페이지 작업을 나누더라도 공용 레이어 소유권을 명확하게 유지한다.
