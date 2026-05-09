# KIWOM Agent Communication Protocol

이 문서는 KIWOM 저장소에서 여러 에이전트가 토큰을 아끼면서도 서로 소통할 수 있게 만드는 최소 규칙이다.

## 목적

1. 에이전트끼리 긴 대화를 하지 않게 한다.
2. 공용 계약과 결과 파일을 통해 간접 소통하게 한다.
3. 꼭 필요한 경우에만 짧은 질의응답을 허용한다.

## 기본 구조

- `chief`
  - 전체 문맥 보유
  - 작업 분배
  - 교차 질문 라우팅
  - 최종 통합 판단
- `platform-contracts`
  - 공용 계약 소유
  - 필드, enum, error code, JSON 스키마 기준 관리
- `module agents`
  - 자기 모듈 문서와 자기 결과만 읽고 작업

## 기본 원칙

1. 에이전트끼리 긴 자연어 대화를 하지 않는다.
2. 기본 소통은 문서와 결과 파일로 한다.
3. 교차 모듈 질문은 `chief`를 통해서만 전달한다.
4. 질문은 한 줄, 답변도 한 줄 원칙을 따른다.
5. 계약 이슈는 `platform-contracts`가 최종 기준을 가진다.

## 우선 읽기 범위

각 에이전트는 시작할 때 아래만 읽는다.

1. `docs/process/modules/<module>/ROLE.md`
2. `docs/process/modules/<module>/TASKS.md`
3. `docs/process/modules/<module>/IMPLEMENTATION.md`
4. 필요 시 `docs/process/modules/<module>/REALITY_CHECK.md`
5. 필요 시 `docs/process/RESULT_CONTRACT.md`의 관련 섹션
6. 최신 `output/runs/<run_id>/` 산출물 중 자기 작업과 관련된 파일

금지:

- 저장소 전체 재탐색
- 다른 모듈 코드 전체 정독
- 긴 히스토리 재요약

## 소통 우선순위

1. 문서 확인
2. 계약 확인
3. 최신 run 산출물 확인
4. 그래도 불명확할 때만 질의응답

## 질문 형식

질문은 아래 형식만 허용한다.

```text
need: <single question>
```

예시:

```text
need: field current_price nullable 여부 확인
need: endpoint /api/stocks/{code} error_code 목록 확인
need: enum signal_state 허용값 확인
need: latest_scan.json schema_version 기준 확인
```

## 답변 형식

답변은 아래 형식만 허용한다.

```text
answer: <single answer>
```

예시:

```text
answer: nullable
answer: [NOT_FOUND, STALE_SNAPSHOT, NO_CHART_DATA]
answer: [BULLISH, WATCH, BEARISH, BREAKDOWN]
answer: schema_version=3
```

## 질문이 필요한 경우

- 필드 의미가 문서와 코드에서 다르게 보일 때
- enum 허용값이 불명확할 때
- API error code가 고정되지 않았을 때
- JSON 파일 구조가 문서와 다른 것 같을 때
- 타 모듈 결과를 소비해야 하는데 필수 필드가 누락됐을 때

## 질문이 필요 없는 경우

- 자기 모듈 내부 구현 선택
- 문서에 이미 적힌 값 재확인
- 스타일/구조 선호 차이
- 아직 계약 변경 제안 단계인 경우

## 공용 결과 파일

모듈 간 간접 소통은 아래 파일로 한다.

- `output/runs/<run_id>/run-summary.json`
- `output/runs/<run_id>/contract-report.json`
- `output/runs/<run_id>/api-report.json`
- `output/runs/<run_id>/desktop-report.json`
- `output/runs/<run_id>/report.md`

## report.md 최소 형식

```text
task_id: <TASK_ID>
module: <MODULE_NAME>
status: success | warning | failed | blocked
changed_contracts: []
open_questions: []
next_consumer: <module-name | none>
summary: <short text>
```

## blocked 형식

추측으로 넓게 수정하지 말고 아래 형식으로 멈춘다.

```text
status=blocked
blocker_type=<reason>
question_for_user=<single question>
```

## chief 라우팅 규칙

1. `module A`가 질문을 만들면 `chief`에게 전달한다.
2. `chief`는 문서로 해결 가능한지 먼저 확인한다.
3. 문서로 안 풀리면 해당 소유 모듈에 한 줄 질의한다.
4. 답을 받은 뒤 `chief`가 필요한 모듈에만 전달한다.

즉, 모듈 간 직접 다자 대화는 하지 않는다.

## platform-contracts 특별 규칙

아래 항목은 `platform-contracts`가 최종 기준을 가진다.

- JSON 필드명
- nullable 여부
- enum 허용값
- API response envelope
- error_code 목록
- schema_version
- 시간 포맷

## 토큰 절약 규칙

1. 질문/답변은 한 줄 유지
2. 동일 질문 반복 금지
3. 답이 문서화되면 다시 질문하지 않고 문서를 참조
4. 긴 설명이 필요하면 계약 문서를 갱신하고 링크만 공유
5. 리뷰는 차이와 결정만 기록하고 배경 설명은 최소화

## 문서 갱신 규칙

반복 질문이 2번 이상 나오면 아래 중 하나를 갱신한다.

- `docs/process/RESULT_CONTRACT.md`
- `docs/process/modules/<module>/IMPLEMENTATION.md`
- `docs/process/modules/<module>/REALITY_CHECK.md`
- 이 문서 `AGENT_COMMUNICATION_PROTOCOL.md`
