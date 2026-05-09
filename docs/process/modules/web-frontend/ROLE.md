# web-frontend ROLE

## 목적

현재 서빙되는 웹 사용자 표면을 유지하고, `KIWOMWEB` 주 프런트엔드와 `frontend` 레거시 참고 구현의 경계를 관리한다.

## 소유 범위

- `KIWOMWEB/src/*`
- `KIWOMWEB/public/*`
- `frontend/*`

## 읽기 우선순위

1. `KIWOMWEB/src/app/*`
2. `KIWOMWEB/src/pages/*`
3. `platform/api/api_server.py`
4. `docs/archive/plans/KIWOM_PWA_plan.md`
5. `docs/archive/reviews/KIWOMWEB_UI_리뷰_패키지.md`

## 수정 가능 범위

- 라우팅
- 사용자 화면
- 프런트 상태관리
- API 클라이언트
- 레거시 웹 셸 격리

## 직접 수정하지 않는 범위

- 추천 계산식
- 브로커 TR 처리
- 서버 데이터 의미 변경

## 핵심 책임

1. `KIWOMWEB`를 주 프런트엔드로 관리한다.
2. 현재 FastAPI는 `KIWOMWEB/dist`만 서빙한다는 운영 사실을 문서와 테스트에 반영한다.
3. `frontend`는 레거시 셸로 격리하고, 신규 운영 경로로 오해되지 않게 한다.
4. 같은 데이터를 화면마다 다르게 해석하지 않게 한다.
5. 페이지 작업은 서브 에이전트로 나누되 공용 레이어 소유권을 명확히 유지한다.
