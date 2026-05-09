# KIWOM File Placement Guide

이 문서는 현재 KIWOM 저장소에서 문서, 코드, 캐시, 산출물을 어디에 두는지 정리한다.

## 운영 문서 위치

현재 운영 문서는 `docs/process/` 아래에 둔다.

- `docs/process/DEVELOPMENT_WORKFLOW.md`
- `docs/process/AI_HANDOFF_GUIDE.md`
- `docs/process/AGENT_COMMUNICATION_PROTOCOL.md`
- `docs/process/FILE_PLACEMENT_GUIDE.md`
- `docs/process/RESULT_CONTRACT.md`

## 구조 기준

- `app/`
  - 앱 조립과 실행 진입점
- `domains/`
  - 기능별 실제 구현
- `shared/`
  - 공용 모델, 분석 유틸, 설정
- `platform/`
  - 시스템 경계(API, persistence)
- `KIWOMWEB/`
  - 주 웹 프론트엔드
- `frontend/`
  - 레거시 웹 셸

## 문서 배치

현재 구조에서는 모듈 폴더마다 `docs/`를 넣기보다 중앙 문서 방식을 우선 사용한다.

- 전체 구조/제품/참조 문서: `docs/`
- 운영 프로세스 문서: `docs/process/`
- 매크로 모듈 문서: `docs/process/modules/<macro-module>/`
- 과거 리뷰/계획/템플릿: `docs/archive/`

권장 파일:

- `docs/process/modules/<macro-module>/ROLE.md`
- `docs/process/modules/<macro-module>/TASKS.md`
- `docs/process/modules/<macro-module>/IMPLEMENTATION.md`
- `docs/process/modules/<macro-module>/REALITY_CHECK.md`

## 실행 결과 배치

검증 산출물은 아래 위치에 둔다.

- `output/runs/<run_id>/run-summary.json`
- `output/runs/<run_id>/data-summary.json`
- `output/runs/<run_id>/contract-report.json`
- `output/runs/<run_id>/api-report.json`
- `output/runs/<run_id>/desktop-report.json`
- `output/runs/<run_id>/artifacts.json`
- `output/runs/<run_id>/report.md`

## 데이터 성격별 위치

- `cache/`
  - 재생성 가능한 런타임 상태
  - 예: latest scan, watchlist cache, event cache, positions, orders
- `data/`
  - 입력 원본, 시드 데이터, 수작업 보관 데이터
- `output/`
  - 검증 리포트, 스크린샷, 사람 검토용 산출물

## 금지 사항

- `cache/` 안에 공식 보고서 누적
- `output/` 안에 런타임 상태 저장
- `logic/`, `storage/`, `services/` 래퍼 위치를 새 기준 구현 폴더처럼 사용
- `node_modules/`, `.venv/`, `dist/` 직접 수정
