# scan-analysis REALITY CHECK

## 확인해야 할 실제 조건

1. 일봉 수집이 실제 종목 샘플에서 정규화되는지
2. 짧은 데이터/빈 데이터/캐시 손상 시 안전하게 실패하는지
3. 스캔 결과가 snapshot/API/UI에서 같은 의미로 소비되는지

## 증거 예시

- 샘플 일봉 pickle 또는 JSON
- 파이프라인 테스트 결과
- `data-summary.json`

## 알려진 리스크

- 입력 데이터 품질에 따라 downstream 결과가 크게 달라진다.
- 핵심 feature 일부가 `feature_dict`에 숨어 있어 계약 추적이 어렵다.
