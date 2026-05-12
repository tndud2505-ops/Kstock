# KIWOM 문서 인덱스

이제 문서를 현재 문서와 보관 문서로 다시 나눴다.

## 현재 문서 구조

- `strategy/`
  - 자동매매, 추천전략, 리스크, 청산 규칙

- `product/`
  - 현재 제품 기능과 화면 기준 문서

- `architecture/`
  - 프로젝트 구조, 책임 경계, 데이터 흐름

- `reference/`
  - Kiwoom API, 용어, 수치 기준 같은 참조 문서

- `process/`
  - 현재 운영 기준 문서
  - 에이전트 협업 규칙, 결과 계약, 모듈 분업 문서, 요청 기록

- `official/`
  - Kiwoom 공식 원문 PDF/HTML

- `archive/`
  - 과거 리뷰, 계획, 템플릿, 보관 문서

## 지금 가장 먼저 보는 문서

- `strategy/AUTOTRADE_RECOMMENDATION_AND_RISK_LOGIC_2026-05-05.md`
- `architecture/project_structure_and_dataflow.md`
- `process/DISCORD_REMOTE_AUTOTRADE_RUNBOOK.md`
- `process/AUTOTRADE_PREMARKET_READINESS_AND_AUTOSTART.md`
- `product/KIWOM_기능정리.md` (legacy desktop 참고용)
- `process/README.md`
- `process/DEVELOPMENT_WORKFLOW.md`
- `reference/kiwoom/KIWOOM_OPENAPI_COLLECTOR_REFERENCE.md`
- `reference/kiwoom/KIWOOM_OPENAPI_PLUS_DEVGUIDE_DETAILED.md`
- `reference/kiwoom/KIWOOM_OFFICIAL_API_SOURCE_INDEX.md`
- `reference/SERVICE_TERM_NUMERIC_GUIDE_2026-04-07.md`

## 공식 원문

- `official/kiwoom/kiwoom_openapi_plus_devguide_ver_1.7.pdf`
- `official/kiwoom/kiwoom_openapi_plus_service_intro.html`
- `official/kiwoom/kiwoom_rest_api_guide.html`
- `official/kiwoom/kiwoom_rest_service_info.html`

## 운영 문서

- `process/`
  - 현재 사용하는 협업 문서, 개발 워크플로, 결과 계약, 모듈 분업 문서, 요청 기록

## 아카이브

- `archive/reviews/`
  - UI 리뷰, 원본 리뷰, 리뷰 보드, 체크리스트

- `archive/plans/`
  - PWA 방향, 마이그레이션 메모 같은 계획 문서

- `archive/templates/`
  - 다른 프로젝트에 재사용하는 템플릿 문서

## 정리 원칙

- 루트 `docs/`에는 현재 제품 이해와 구현 검증에 직접 필요한 문서만 둔다.
- 현재 운영 프로세스 문서는 `process/`에 둔다.
- 계획성 문서는 `archive/plans/`로 보낸다.
- 리뷰성 문서는 `archive/reviews/`로 보낸다.
- 템플릿과 재사용 초안은 `archive/templates/`로 보낸다.
