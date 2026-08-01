# Scan Analysis Task Queue
Status: unverified backlog candidates.
Last reviewed: 2026-07-31

These items are not current commitments or proof that work is missing. Verify
the matching implementation and tests before promoting one into active work;
move completed outcomes to daily history rather than retaining them here.

## 현재 우선순위

### SA-001 입력 정규화 계약 고정

목표:

- 수집 결과의 canonical 컬럼과 실패/경고 전파 규칙을 고정한다.

완료 조건:

- `CollectedSymbolData` 전후 계약이 문서/테스트로 확인된다.

### SA-002 파이프라인 서비스 테스트 도입

목표:

- `collect -> analyze -> decide -> row` 흐름을 자동 검증한다.

완료 조건:

- 대표 종목 샘플로 서비스 레벨 검증이 가능하다.

### SA-003 골든 데이터 회귀 세트

목표:

- 규칙 기반 계산의 회귀를 빠르게 잡는다.

완료 조건:

- 고정 샘플 몇 개로 `MainRowData` 비교가 가능하다.
