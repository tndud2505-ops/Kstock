# Anomaly Completion Handoff

## Change Summary

- `/anomaly` is already wired in both public and local shells, with a shared
  contract and a read-only public API route.
- The current implementation is a minimal scaffold, not a finished product
  surface.
- This handoff is meant to let another Codex session complete the page without
  re-discovering the current state.

## Current Confirmed State

- Public page:
  - `public-web/src/pages/public/AnomalyPage.tsx`
- Local page:
  - `KIWOMWEB/src/pages/public-safe/AnomalyPage.tsx`
- Shared contract:
  - `ui-shared/types/publicAnomaly.ts`
  - `ui-shared/api/publicAnomalyApi.ts`
- Public API route:
  - `platform/api/public_api.py` -> `/api/anomaly/summary`
- Static fallback payload:
  - `public-web/public/data/anomaly-summary.json`
- Route/nav wiring exists in both shells.
- Confirmed verification already passed for the scaffold state:
  - `python -m unittest tests.test_public_anomaly_contract tests.test_local_anomaly_contract -v`
  - `npm run build` in `public-web`
  - `npm run build` in `KIWOMWEB`

## Gap To Finish

- The page still reads like a mockup-first scaffold.
- The data source is still static-summary oriented, so the UI should stay
  explicit about being read-only observation data.
- There is no captured completion definition for:
  - final UX shape
  - public/local parity expectations
  - empty/error/loading polish
  - browser QA targets
  - what counts as "done" for this surface

## Finish Direction

- Keep the page compact and list-first.
- Do not add a hero block or duplicate route title inside the main panel.
- Keep the surface research-only and non-advisory.
- Use one rhythm:
  - compact meta row
  - loan pressure block
  - short pressure block
  - news/disclosure catalyst block
- Prefer stronger interpretation copy per row or section over adding more
  decorative containers.
- Public and local should share the same read-only core structure; only shell
  wrappers, metadata handling, and route container differences should diverge.

## Handoff Contract

```text
task:
Finish the /anomaly public/local read-only surface so it feels like a shippable
Korean-stock anomaly monitor, not just a scaffold. Keep it compact, research-only,
and aligned with the existing table/list-first UI rules already promoted for other
read-heavy pages.

owned_files:
- public-web/src/pages/public/AnomalyPage.tsx
- KIWOMWEB/src/pages/public-safe/AnomalyPage.tsx
- public-web/src/api/anomalyApi.ts
- KIWOMWEB/src/api/anomalyApi.ts
- ui-shared/types/publicAnomaly.ts
- ui-shared/api/publicAnomalyApi.ts
- public-web/public/data/anomaly-summary.json
- platform/api/public_api.py
- public-web/src/styles/global.css
- KIWOMWEB/src/styles/global.css
- tests/test_public_anomaly_contract.py
- tests/test_local_anomaly_contract.py

read_first:
- AGENTS.md
- AI_CONTEXT.md
- docs/project-map.md
- docs/process/operating-system.md
- .workbench/content-map.md
- docs/daily_history/2026-07-03.md
- .workbench/reviews/2026-07-04-anomaly-completion-handoff.md

do_not_touch:
- live order, risk, broker, Gateway, autotrade, or operator execution behavior
- public/local shell boundary beyond what is needed for this read-only page
- advisory wording that implies buy/sell recommendations

expected_output:
- a finished /anomaly page in both public/local shells
- shared anomaly UX tightened enough to look intentional, not placeholder-like
- route still read-only and research-safe
- contract/tests updated only if the shape genuinely changes
- daily history updated if the implementation materially changes product behavior

verification:
- python -m unittest tests.test_public_anomaly_contract tests.test_local_anomaly_contract -v
- npm run build (public-web)
- npm run build (KIWOMWEB)
- browser QA on both /anomaly routes
- confirm no duplicate page title/hero band was introduced

report_format:
- what changed
- what still uses static/mock data
- exact verification run
- remaining risk or follow-up
```

## Copy-Paste Prompt For Another Session

```text
/anomaly 마감 작업을 이어서 진행해줘.

현재 상태:
- public/local 둘 다 /anomaly 라우트는 이미 연결돼 있음
- 기준 파일:
  - public-web/src/pages/public/AnomalyPage.tsx
  - KIWOMWEB/src/pages/public-safe/AnomalyPage.tsx
  - platform/api/public_api.py
  - ui-shared/types/publicAnomaly.ts
  - ui-shared/api/publicAnomalyApi.ts
  - public-web/public/data/anomaly-summary.json
- scaffold 수준 검증은 이미 통과했음:
  - python -m unittest tests.test_public_anomaly_contract tests.test_local_anomaly_contract -v
  - npm run build in public-web
  - npm run build in KIWOMWEB

이번 세션 목표:
- /anomaly를 "공매도/대차/뉴스 이상징후 관찰 허브"로 마감
- UI는 compact/list-first로 유지
- route title을 본문 안에서 중복하지 말 것
- hero/과한 카드 UI 금지
- research-only, non-advisory wording 유지
- public/local은 같은 read-only 코어 UX를 공유하고, shell 차이만 최소 유지

완료 기준:
1. 로딩/에러/빈 상태가 제품형 문구와 구조로 정리돼 있을 것
2. loan pressure / short pressure / news 블록이 현재보다 읽기 쉽게 정리돼 있을 것
3. 메타 정보(as_of_date, collected_at, source_note) 표시가 더 자연스러울 것
4. static data를 쓰는 구간과 실제 API route를 쓰는 구조가 혼동되지 않게 정리될 것
5. public/local 둘 다 브라우저에서 봤을 때 같은 제품 패턴으로 보일 것
6. 계약/빌드/브라우저 검증까지 직접 끝낼 것

주의:
- autotrade, broker, Gateway, risk, live execution 건드리지 말 것
- "매수 후보", "급등 확정" 같은 투자권유성 문구 쓰지 말 것
- 필요한 경우에만 타입/테스트 갱신
- 작업 끝나면 docs/daily_history/2026-07-04.md에 반영

읽고 시작할 파일:
- AGENTS.md
- AI_CONTEXT.md
- docs/project-map.md
- docs/process/operating-system.md
- .workbench/reviews/2026-07-04-anomaly-completion-handoff.md

검증 필수:
- python -m unittest tests.test_public_anomaly_contract tests.test_local_anomaly_contract -v
- npm run build in public-web
- npm run build in KIWOMWEB
- browser QA on both /anomaly routes

중간 피드백 묻지 말고 끝까지 구현 후 검증까지 진행해줘.
```

## Risk

- The current payload is still static-summary based, so visual polish alone does
  not make the data source production-grade.
- If the page later shifts from static summary to real batch generation, the
  shared contract may need one more tightening pass.

## Validation

- Confirmed from current repo state:
  - `/api/anomaly/summary` exists in `platform/api/public_api.py`
  - public/local page files exist
  - public/local contract tests exist
  - shared anomaly type/API files exist

## Missing Tests

- No browser-level regression artifact is saved yet for `/anomaly`.
- No stronger semantic test yet proves the page moved beyond scaffold quality.

## Rollback Point

- Remove or revert only `/anomaly` page, shared read-only contract, and related
  styling/test changes if the finish pass regresses the public/local read-only
  surface.

## Follow-Up Candidate

- After UI completion, decide whether anomaly should remain a static-summary
  page or gain a real batch-generation pipeline for loan/short/news signals.
