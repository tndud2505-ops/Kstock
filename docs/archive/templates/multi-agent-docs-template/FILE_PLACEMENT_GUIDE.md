# FILE PLACEMENT GUIDE

이 문서는 `<PROJECT_NAME>`에서 문서, 로직, 실행 결과를 어디에 둬야 하는지 정리한다.

## 기본 배치

루트:

- `DEVELOPMENT_WORKFLOW.md`
- `AI_HANDOFF_GUIDE.md`
- `FILE_PLACEMENT_GUIDE.md`
- `RESULT_CONTRACT.md` (선택)

모듈:

- `<module>/docs/`
- `<module>/logic/`
- `<module>/tests/` (선택)

실행 결과:

- `merge/result/<module>/<run-id>/`

## 문서 배치 규칙

- 모듈 책임: `docs/ROLE.md`
- 현재 작업: `docs/TASKS.md`
- 구현 기준: `docs/IMPLEMENTATION.md`
- 외부 I/O 현실: `docs/REALITY_CHECK.md`

## 로직 배치 규칙

- 실제 수정 대상 소스는 `logic/`
- 빌드 결과는 별도 산출물 폴더에 둔다
- 임시 디버그 파일은 커밋 대상 폴더 밖에 두거나 빠르게 정리한다

## 실행 결과 배치 규칙

예시:

```text
merge/result/api/2026-04-28T10-30-00Z__api__run/
  run-summary.json
  output.json
  report.md
```

## 금지 사항

- 결과 파일을 모듈 루트에 흩뿌리기
- 문서를 `logic/` 안에 섞어 넣기
- 임시 메모를 공식 계약 문서처럼 쓰기
