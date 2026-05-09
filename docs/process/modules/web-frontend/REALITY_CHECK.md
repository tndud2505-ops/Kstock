# web-frontend REALITY CHECK

## 확인해야 할 실제 조건

1. 서버가 실제로 `KIWOMWEB/dist`를 서빙하는지
2. `/scan`, `/stocks/:code`, `/autotrade` 라우트가 실제 로드되는지
3. 상태바가 backend/scan/autotrade 중심 상태를 혼동 없이 보여주는지
4. 전용 브라우저 smoke가 없더라도 최소 build/typecheck/API 접근 증거가 남는지

## 증거 예시

- 브라우저 스크린샷
- route smoke 결과
- API 응답 샘플

## 알려진 리스크

- `frontend/*`가 여전히 완전한 보조 UI처럼 남아 있어 신규 작업자가 운영 경로로 오해할 수 있다.
- 전용 E2E 하네스가 없어 현재는 build/typecheck 및 API 기반 smoke 증거에 의존한다.
