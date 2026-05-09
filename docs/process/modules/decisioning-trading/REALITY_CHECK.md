# decisioning-trading REALITY CHECK

## 확인해야 할 실제 조건

1. paper/mock/real 모드에서 주문 상태 의미가 같은지
2. 추천 후보와 실제 실행 입력 사이 정보 손실이 없는지
3. 포지션/주문/리스크 JSON이 재시작 후 복구 가능한지

## 증거 예시

- `orders.json`, `positions.json`, `autotrade_state.json`
- 자동매매 시나리오 테스트 결과
- `desktop-report.json`

## 알려진 리스크

- 일부 상태 저장이 느슨한 dict 기반이다.
- 현재 가격이 실시간 체결가가 아니라 스냅샷 추정값에 가까울 수 있다.
