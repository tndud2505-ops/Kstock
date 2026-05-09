# KIWOM Module Docs Index

이 디렉터리는 KIWOM 유지보수를 위한 매크로 모듈 운영 문서 모음이다.

## 모듈 목록

1. `desktop-runtime`
2. `web-frontend`
3. `broker-integration`
4. `scan-analysis`
5. `decisioning-trading`
6. `platform-contracts`

## 각 모듈 문서

각 모듈은 아래 4개 문서를 가진다.

- `ROLE.md`
- `TASKS.md`
- `IMPLEMENTATION.md`
- `REALITY_CHECK.md`

필요한 경우 아래 보조 문서를 추가할 수 있다.

- `SUB_AGENTS.md`

## 사용 순서

1. `ROLE.md`로 책임 범위를 확인한다.
2. `TASKS.md`로 현재 우선순위와 완료 조건을 확인한다.
3. `IMPLEMENTATION.md`의 `TOP`부터 읽는다.
4. 외부 I/O, mock, 운영 증거가 중요하면 `REALITY_CHECK.md`를 읽는다.
5. 타 모듈과 소통이 필요하면 `AGENT_COMMUNICATION_PROTOCOL.md` 형식을 따른다.

## 분업 원칙

- 기능 수정은 가급적 한 모듈 안에서 끝낸다.
- 공통 계약 수정은 `platform-contracts`가 먼저 처리한다.
- 다른 모듈은 계약을 소비하는 쪽으로 따라간다.
