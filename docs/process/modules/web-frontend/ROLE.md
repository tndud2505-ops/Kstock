# web-frontend ROLE

## 목적

로컬 운영 앱 `KIWOMWEB`를 관리하되, 공개 앱 `public-web`와 공유되는
검색/롱텀/종목상세 읽기 UI는 `ui-shared` 기준으로 맞춘다.

## 소유 범위

- `KIWOMWEB/src/app/*`
- `KIWOMWEB/src/pages/public-safe/*`
- `KIWOMWEB/src/pages/operator/*`
- `KIWOMWEB/src/pages/longterm/*`
- `KIWOMWEB/public/*`
- `KIWOMWEB/src/api/*` 중 로컬 웹 전용 클라이언트
- `ui-shared/*` 중 로컬 읽기 화면에서 재사용하는 public-safe 컴포넌트
- `.workbench/sites/kiwom-local-web/*`

## 읽기 우선순위

1. `KIWOMWEB/src/app/*`
2. `KIWOMWEB/src/pages/public-safe/*`
3. `KIWOMWEB/src/pages/operator/*`
4. `KIWOMWEB/src/pages/longterm/*`
5. `ui-shared/*`
6. `.workbench/sites/kiwom-local-web/validators/*`
7. `platform/api/api_server.py`

## 화면 경계

- public-safe 읽기 화면:
  - `/scanner`
  - `/longterm`
  - `/stocks/:code`
- operator 전용 화면:
  - `/autotrade`
- 비활성 계약:
  - `AI Lab`
  - `/research-lab`

## 수정 가능한 범위

- 로컬 라우팅
- 운영자 화면 구성
- 로컬 웹 상태관리
- 로컬 전용 API 클라이언트
- local/public route band 같은 경계 표시
- local-site validator와 split contract 정리

## 직접 수정하지 않는 범위

- 추천 계산식
- 브로커 TR 처리
- 서버 데이터 저장 구조
- `public-web` 전용 소개/뉴스/정책 화면
- public API 배포 경로
- Cloudflare Pages 배포 절차

## 전달 책임

1. `KIWOMWEB`는 로컬 운영 앱이다.
2. 로컬 읽기 화면은 `ui-shared` public-safe UI를 우선 재사용한다.
3. 자동매매는 `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`와
   `/autotrade`에만 남긴다.
4. AI Lab / `/research-lab`는 활성 로컬 UI/API 계약으로 되살리지 않는다.
5. local/public split은 문서, 테스트, 하네스 validator까지 같은 말로
   유지한다.
