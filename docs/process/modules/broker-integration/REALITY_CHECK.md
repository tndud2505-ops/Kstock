# broker-integration REALITY CHECK

## 확인해야 할 실제 조건

1. 32bit Python + OpenAPI 환경에서 로그인 가능한지
2. 계좌 개요 조회가 실제 TR 응답에서 안정적으로 파싱되는지
3. mock/paper/real 상태가 실제 운영 모드와 일치하는지

## 증거 예시

- 로그인 성공/실패 로그
- 계좌 overview 샘플 응답
- 브로커 상태 리포트

## 알려진 리스크

- 브로커 미연결 시 mock로 조용히 넘어갈 수 있다.
- `kiwoom_client.py` 내부 중복/과밀로 수정 반경이 크다.
