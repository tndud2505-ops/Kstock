# web-frontend REALITY CHECK

## 확인해야 할 실제 조건

1. 서버가 실제로 어떤 웹 루트를 서빙하는지
2. `/scan`, `/stocks/:code`, `/autotrade` 라우트가 실제 로드되는지
3. 상태바가 backend/snapshot/broker/autotrade 상태를 혼동 없이 보여주는지

## 증거 예시

- 브라우저 스크린샷
- route smoke 결과
- API 응답 샘플

## 알려진 리스크

- `KIWOMWEB`와 `frontend`가 동시에 살아 있다.
- 빌드 상태에 따라 사용자가 다른 UI를 볼 수 있다.
