# KIWOM 공식 API 원본 문서 인덱스

작성일: 2026-05-02
대상 경로: `C:\DeVelop\KIWOM\docs\official\kiwoom`

이 문서는 `키움 공식 API 문서를 실제로 어디에 받아두었는지`와 `어떤 MD가 그 원본을 요약한 것인지`를 빠르게 찾기 위한 인덱스다.

---

## 1. 내려받아 둔 공식 원본

### OpenAPI+

- 원본 서비스 소개 HTML
  - `docs/official/kiwoom/kiwoom_openapi_plus_service_intro.html`
  - 원본 URL: `https://www.kiwoom.com/m/customer/download/VOpenApiInfoView`

- 원본 개발가이드 PDF
  - `docs/official/kiwoom/kiwoom_openapi_plus_devguide_ver_1.7.pdf`
  - 원본 URL: `https://download.kiwoom.com/web/openapi/kiwoom_openapi_plus_devguide_ver_1.7.pdf`

### REST API

- 원본 서비스 안내 HTML
  - `docs/official/kiwoom/kiwoom_rest_service_info.html`
  - 원본 URL: `https://openapi.kiwoom.com/intro/serviceInfo`

- 원본 API 가이드 HTML
  - `docs/official/kiwoom/kiwoom_rest_api_guide.html`
  - 원본 URL: `https://openapi.kiwoom.com/guide/apiguide`

---

## 2. 이 원본을 바탕으로 만든 작업용 MD

- OpenAPI+ / collector 작업 요약
  - `docs/reference/kiwoom/kiwoom-openapi-collector-reference.md`
  - 용도: 로그인, TR 조회, 연속조회, 실시간 등록, 조건검색, collector 개선 시 참고

- OpenAPI+ 개발가이드 장별 상세 정리
  - `docs/reference/kiwoom/kiwoom-openapi-plus-devguide-detailed.md`
  - 용도: 공식 PDF를 장 순서대로 다시 읽고, 실무 해석까지 붙여서 볼 때 사용

---

## 3. 지금 프로젝트에서 우선순위

현재 `C:\DeVelop\KIWOM` 프로젝트는 주 수집 경로가 `REST API`가 아니라 `OpenAPI+`다.
그래서 실무 우선순위는 아래 순서가 맞다.

1. `docs/official/kiwoom/kiwoom_openapi_plus_devguide_ver_1.7.pdf`
2. `docs/reference/kiwoom/kiwoom-openapi-plus-devguide-detailed.md`
3. `docs/reference/kiwoom/kiwoom-openapi-collector-reference.md`
4. `kiwoom_client.py`
5. `domains/scan/market_data_collector_infra.py`
6. `domains/scan/scan_service_application.py`

REST API 원본은 보조 참고용으로 보되, 현재 코드의 직접 기준 문서로 착각하지 않는 편이 좋다.

---

## 4. 주의 메모

- 이번에 저장소 안에는 `공식 원본 파일`과 `작업용 요약 MD`를 분리해서 두었다.
- 따라서 이후에는 "공식 원본이 어디 있지?"와 "실무 요약은 어디 있지?"를 따로 찾지 않아도 된다.
- OpenAPI+ 원본 PDF가 바뀌면, 요약 MD도 같이 갱신하는 것이 맞다.
