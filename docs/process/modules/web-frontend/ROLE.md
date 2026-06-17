# web-frontend ROLE

## 목적

로컬 운영 앱 `KIWOMWEB`를 관리하되, 공개 앱 `public-web`와 공유되는
검색/롱텀 읽기 UI는 `ui-shared` 기준으로 맞춘다.

## 소유 범위

- `KIWOMWEB/src/*`
- `KIWOMWEB/public/*`
- `ui-shared/*` 중 로컬 검색/롱텀에서 쓰는 public-safe 컴포넌트

## 읽기 우선순위

1. `KIWOMWEB/src/app/*`
2. `KIWOMWEB/src/pages/*`
3. `ui-shared/*`
4. `platform/api/api_server.py`

## 수정 가능한 범위

- 라우팅
- 사용자 화면
- 프런트 상태관리
- API 클라이언트
- 로컬 자동매매 화면 경계

## 직접 수정하지 않는 범위

- 추천 계산식
- 브로커 TR 처리
- 서버 데이터 저장 구조
- public-web 전용 안내/뉴스 화면
- public API 배포 경로

## 전달 책임

1. `KIWOMWEB`는 로컬 운영 앱으로 관리한다.
2. 로컬 검색/롱텀은 공개 웹과 같은 `ui-shared` 읽기 UI 기준을 따른다.
3. 자동매매는 로컬 `/autotrade` 전용으로 유지한다.
4. AI Lab / `/research-lab`는 활성 로컬 UI/API 계약으로 되살리지 않는다.
5. 같은 데이터를 화면마다 다르게 해석하지 않게 한다.
