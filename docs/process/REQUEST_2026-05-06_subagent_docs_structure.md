# Request Record: Sub-Agent Docs Structure

작성일: 2026-05-06
요청자: user
성격: 문서 위치 확인 + 멀티 에이전트 운영 구조 파악

## 원문 요청

- 해당 프로젝트에서 서브 에이전트를 활용해 문서 중심으로 작업하는 방식이 어디에 정리돼 있는지 확인
- 전체적인 구조 문서를 함께 찾기
- 이번 요청도 문서에 남기기

## 핵심 답변

### 1. 전체 구조를 먼저 볼 문서

- `docs/README.md`
  - 현재 문서 체계 인덱스
- `docs/architecture/project_structure_and_dataflow.md`
  - 프로젝트 전체 구조, 책임 경계, 데이터 흐름

### 2. 멀티 에이전트 운영 구조를 볼 문서

- `docs/process/AI_HANDOFF_GUIDE.md`
  - `chief`, `module-owner`, `contract-reviewer`, `qa-reviewer` 역할 정의
- `docs/process/DEVELOPMENT_WORKFLOW.md`
  - 작업 시작, 문서 확인, 모듈 분업, 결과 기록 순서
- `docs/process/AGENT_COMMUNICATION_PROTOCOL.md`
  - `need:` / `answer:` 기반 질의응답 규칙
- `docs/process/modules/README.md`
  - 매크로 모듈 문서 구조 인덱스

### 3. 서브 에이전트 분업 예시를 직접 볼 문서

- `docs/process/modules/web-frontend/SUB_AGENTS.md`
  - 페이지 단위 서브 에이전트 분리 예시
- `docs/process/modules/web-frontend/TASKS.md`
  - 실제 task id 기반 요청 기록 예시

### 4. 템플릿 원본

- `docs/archive/templates/multi-agent-docs-template/README.md`
- `docs/archive/templates/multi-agent-docs-template/DEVELOPMENT_WORKFLOW.md`
- `docs/archive/templates/multi-agent-docs-template/module-docs/TASKS.md`

## 이 저장소에서 REQUEST를 남기는 방식

전용 `REQUEST.md`보다는 아래 두 방식이 기준에 가깝다.

1. 작업 요청/우선순위는 각 모듈 `TASKS.md`에 `task_id` 단위로 기록
2. 모듈 간 짧은 질의는 `need: <single question>` 형식으로 기록

관련 기준 문서:

- `docs/process/DEVELOPMENT_WORKFLOW.md`
- `docs/process/AGENT_COMMUNICATION_PROTOCOL.md`

## 후속 권장

- 문서만 빠르게 따라가려면 아래 순서로 읽기
  1. `docs/README.md`
  2. `docs/architecture/project_structure_and_dataflow.md`
  3. `docs/process/AI_HANDOFF_GUIDE.md`
  4. `docs/process/modules/README.md`
  5. `docs/process/modules/web-frontend/SUB_AGENTS.md`

- 앞으로 요청 기록을 계속 남길 계획이면
  - 공용 `REQUEST_LOG.md`를 새로 만들기보다
  - 관련 모듈 `TASKS.md`에 task id 기반으로 누적하는 쪽이 현재 저장소 규칙과 더 잘 맞는다.
