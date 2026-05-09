# Multi-Agent Docs Template

이 폴더는 다른 프로젝트에 복사해서 바로 쓸 수 있는 멀티 에이전트 문서 템플릿 세트다.

## 포함 파일

- `DEVELOPMENT_WORKFLOW.md`
- `AI_HANDOFF_GUIDE.md`
- `FILE_PLACEMENT_GUIDE.md`
- `RESULT_CONTRACT.md`
- `module-docs/ROLE.md`
- `module-docs/TASKS.md`
- `module-docs/IMPLEMENTATION.md`
- `module-docs/REALITY_CHECK.md`

## 빠른 시작

1. 이 폴더의 루트 문서 4개를 새 프로젝트 루트로 복사한다.
2. 기능 단위 폴더마다 `docs/`를 만들고 `module-docs/*`를 복사한다.
3. `<PROJECT_NAME>`, `<MODULE_NAME>`, `<TASK_ID>` 같은 placeholder를 실제 값으로 바꾼다.
4. 작업 시작 전에는 각 모듈의 `TASKS.md`와 `IMPLEMENTATION.md#TOP`을 먼저 맞춘다.

## 추천 최소 세트

작은 프로젝트:

- `DEVELOPMENT_WORKFLOW.md`
- `AI_HANDOFF_GUIDE.md`
- 모듈별 `ROLE.md`
- 모듈별 `TASKS.md`
- 모듈별 `IMPLEMENTATION.md`

외부 API, 브라우저, 크롤러, DB, 배치가 있으면 추가:

- 모듈별 `REALITY_CHECK.md`
- 필요 시 `RESULT_CONTRACT.md`

## 폴더 예시

```text
my-project/
  DEVELOPMENT_WORKFLOW.md
  AI_HANDOFF_GUIDE.md
  FILE_PLACEMENT_GUIDE.md
  RESULT_CONTRACT.md
  merge/
    result/
  collector/
    docs/
      ROLE.md
      TASKS.md
      IMPLEMENTATION.md
      REALITY_CHECK.md
    logic/
  api/
    docs/
      ROLE.md
      TASKS.md
      IMPLEMENTATION.md
    logic/
```
