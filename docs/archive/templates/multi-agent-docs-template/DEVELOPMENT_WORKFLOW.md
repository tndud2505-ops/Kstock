# DEVELOPMENT WORKFLOW

## 목적

이 문서는 `<PROJECT_NAME>`에서 여러 AI 또는 여러 작업 단위가 동시에 움직일 때,
누가 무엇을 읽고 어떤 순서로 수정하며 어떤 파일에 결과를 남기는지 통일하기 위한 기준이다.

핵심 목표:

1. 매번 저장소 전체를 다시 읽지 않게 한다.
2. 문서와 코드의 우선순위를 고정해 충돌을 줄인다.
3. 변경 영향도를 빠르게 판단하게 한다.

## 기본 원칙

1. 문서 우선: 코드 수정 전에 `TASKS.md`와 `IMPLEMENTATION.md`를 먼저 정렬한다.
2. 범위 고정: 각 작업자는 자기 모듈의 `docs/`와 `logic/`만 수정한다.
3. 결과 중앙화: 실행 산출물은 `merge/result/<module>/<run-id>/`에만 저장한다.
4. 상단 우선 읽기: `IMPLEMENTATION.md`는 `TOP -> 필요한 MID` 순서로만 읽는다.
5. 현실 분리: 외부 I/O 주장은 `REALITY_CHECK.md` 증거와 함께 관리한다.

## 전체 흐름

```text
사용자 요청
  ->
chief / coordinator가 요청 정리
  ->
관련 모듈 TASKS / IMPLEMENTATION TOP 갱신
  ->
작업 분배
  ->
각 모듈 수정 및 테스트
  ->
merge/result에 결과 저장
  ->
최종 교차 검토
```

## 기본 파일 구성

프로젝트 루트:

- `DEVELOPMENT_WORKFLOW.md`
- `AI_HANDOFF_GUIDE.md`
- `FILE_PLACEMENT_GUIDE.md`
- `RESULT_CONTRACT.md` (필요 시)

각 모듈:

- `docs/ROLE.md`
- `docs/TASKS.md`
- `docs/IMPLEMENTATION.md`
- `docs/REALITY_CHECK.md` (외부 I/O가 있으면)
- `logic/`

## IMPLEMENTATION.md 읽기 규칙

- `TOP`: 항상 읽음
- `MID-<TASK_ID>`: 현재 작업과 관련된 블록만 읽음
- `BOTTOM`: 회귀 조사, 계약 충돌, 깊은 리팩터링 때만 읽음

## 작업 시작 체크리스트

1. 현재 작업 ID를 정한다.
2. 관련 모듈 `ROLE.md`를 읽는다.
3. `TASKS.md`에서 완료 조건을 확인한다.
4. `IMPLEMENTATION.md#TOP`을 읽는다.
5. 필요한 경우에만 해당 `MID-<TASK_ID>`를 읽는다.

## 문서 갱신 규칙

- 코드 변경 전에 `TASKS.md`와 `IMPLEMENTATION.md`를 먼저 맞춘다.
- 외부 시스템 동작 설명을 바꾸면 `REALITY_CHECK.md`도 같이 갱신한다.
- 계약 필드가 바뀌면 `RESULT_CONTRACT.md`도 같이 갱신한다.

## 금지 사항

- 근거 없이 저장소 전체를 훑는 작업
- 담당 모듈 밖 문서 수정
- 실행 결과를 임의 위치에 저장
- 외부 I/O를 검증 없이 완료 상태로 서술
