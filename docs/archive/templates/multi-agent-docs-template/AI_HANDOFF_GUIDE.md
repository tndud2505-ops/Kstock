# AI HANDOFF GUIDE

이 문서는 `<PROJECT_NAME>`에서 여러 AI 또는 여러 작업자가 분업할 때
읽기 범위, 수정 범위, 결과 위치를 통일하기 위한 핸드오프 규칙이다.

## 기본 역할

- `chief` 또는 `coordinator`: 사용자와 대화, 작업 범위 정리, 최종 설명
- `worker`: 지정된 모듈 수정 및 테스트
- `reviewer`: 결과 검토, 누락 문서와 계약 충돌 확인

## 공통 규칙

1. 작업 시작 전에 담당 모듈의 `docs/ROLE.md`, `docs/TASKS.md`, `docs/IMPLEMENTATION.md#TOP`을 먼저 읽는다.
2. 수정 범위는 기본적으로 자기 모듈의 `docs/`와 `logic/`만 허용한다.
3. `dist/`, 빌드 산출물, 캐시 폴더는 직접 수정하지 않는다.
4. 실행 결과는 `merge/result/<module>/<run-id>/`에 저장한다.
5. 외부 I/O 관련 설명을 바꿨다면 `docs/REALITY_CHECK.md`를 같이 갱신한다.
6. 사양이 모호하면 추측해서 넓게 수정하지 말고 `blocked` 상태와 질문을 남긴다.

## chief / coordinator

- 읽기:
  - 프로젝트 루트 운영 문서
  - 관련 모듈 `docs/*`
  - 최신 `merge/result/**/*`
- 수정:
  - 기본적으로 루트 문서
  - 필요 시 관련 모듈 문서
- 책임:
  - 작업 ID 정리
  - 순서와 의존성 결정
  - 최종 결과 설명

## module worker

- 읽기:
  - 자기 모듈 `docs/*`
  - 필요한 계약 문서
- 수정:
  - 자기 모듈 `docs/*`
  - 자기 모듈 `logic/*`
- 금지:
  - 다른 모듈 핵심 로직 수정
  - 루트 정책 문서 임의 변경

## reviewer

- 읽기:
  - 관련 모듈 `docs/*`
  - `merge/result/**/*`
  - `RESULT_CONTRACT.md`
- 책임:
  - 완료 조건 충족 여부 확인
  - 문서와 코드의 불일치 확인
  - 테스트 누락과 위험 지점 표시

## 결과 파일 최소 규칙

각 run 폴더는 가능하면 아래 3개를 가진다.

- `run-summary.json`
- `output.json`
- `report.md`

## blocked 기록 규칙

작업을 멈춰야 하면 아래만 남긴다.

- `status=blocked`
- `blocker_type=<reason>`
- `question_for_user=<single question>`
