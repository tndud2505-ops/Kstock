# web-frontend IMPLEMENTATION

## 기준 경로

- 로컬 운영 앱: `KIWOMWEB/src/*` -> build output `KIWOMWEB/dist/*`
- 공개 앱: `public-web/src/*` -> build output `public-web/dist/*`
- 공유 읽기 UI/API factory: `ui-shared/*`
- 로컬 서버 웹 루트 해석: `platform/api/api_server.py`
- 로컬 사이트 하네스: `.workbench/sites/kiwom-local-web/*`
- split 경계 하네스: `.workbench/validators/validate_web_surface_split.ps1`

## 실제 페이지 구조

- `KIWOMWEB/src/pages/public-safe/`
  - `ScanPage.tsx`
  - `LongTermPage.tsx`
  - `StockDetailPage.tsx`
- `KIWOMWEB/src/pages/operator/`
  - `AutoTradePage.tsx`
- `KIWOMWEB/src/pages/longterm/`
  - long-term 내부 탭/도우미 컴포넌트
- `KIWOMWEB/src/pages/*.tsx`
  - 경로 호환용 shim re-export

`KIWOMWEB/src/app/App.tsx`는 split 폴더를 직접 import해야 한다.
루트 `src/pages/*.tsx` 파일은 점진 이행용 호환층으로만 취급한다.

## 경계 원칙

1. 사용자 작업 기준으로 모듈을 나눈다.
2. 공용 레이어와 화면 전용 view model을 구분한다.
3. API 오류는 화면별 ad-hoc 처리보다 공용 규칙을 우선한다.
4. scanner/long-term/stock detail의 public-safe UI는 `ui-shared`에서 먼저
   재사용한다.
5. autotrade/account/order/Gateway/risk UI는 `KIWOMWEB` 로컬 경계 밖으로
   내보내지 않는다.
6. AI Lab / `/research-lab` route, menu, page, API client는 활성 계약으로
   추가하지 않는다.
7. public-safe 화면은 읽기 전용 데이터 계약만 공유하고, operator 정책은
   route/copy/data-window에만 남긴다.

## 권장 담당 구분

- `frontend-shell`
- `frontend-scan-page`
- `frontend-stock-detail-page`
- `frontend-chart-panel`
- `frontend-autotrade-page`
- `watchlist-issues`
- `api-contracts`

## 페이지 분할 원칙

1. 페이지 담당자는 자기 라우트와 그 하위 컴포넌트를 책임진다.
2. 공용 레이아웃, 공용 API 클라이언트, 공용 타입은 `frontend-shell`이
   먼저 조율한다.
3. 차트는 상세 페이지에 보이더라도 데이터 계약과 렌더링 복잡도가 커서
   별도 소유자로 둔다.
4. local/public split을 건드리면 app import, page 위치, validator, contract
   test를 함께 갱신한다.

## 운영 사실

- 현재 서버는 `KIWOMWEB/dist`만 서빙한다.
- `dist`가 없으면 FastAPI는 `FRONTEND_BUILD_REQUIRED` 오류를 반환하므로,
  운영 검증은 `KIWOMWEB` build 상태를 기준으로 한다.
- `public-web`은 별도 Pages/preview 경로로 검증한다.
- 페이지 담당자가 공용 타입과 API 클라이언트를 직접 수정할 때는
  public/local 양쪽 계약 테스트를 같이 갱신한다.
