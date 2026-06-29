# Short-Term Simulation Public Web Design

## Goal

Add a new public-web short-term simulation surface that explains recommendation
quality in the right order for end users:

1. show actual post-recommendation outcomes first
2. show internal rule-based replay second

This page is not a live trading surface and must not read like one. The public
product recommends names; it does not expose broker execution controls or imply
that users received an explicit buy/sell automation workflow.

## Approved Visual Anchor

- Concept image:
  `C:\Users\local-user\.codex\generated_images\019f1285-08fc-7df0-9454-41b0437f7bec\_image_id_.png`
- Direction:
  restrained editorial fintech dashboard, desktop-first, recommendation
  validation first, research replay second

## Product Decision

### Why this page exists

The current public product exposes recommendation-oriented read-only surfaces
such as scanner and long-term pages. Users asked for a way to see "if this
logic had been applied, what kind of result would have happened?" but there is
an important trust boundary:

- users see recommendations, not an explicit trading engine
- a raw backtest-first page would create a meaning gap
- the safest public story is recommendation validation first, research replay
  second

### Scope locked for v1

- Include:
  - short-term only
  - actual recommendation outcome summary
  - rule-based replay summary
  - period / industry / preset controls
- Exclude:
  - long-term simulation
  - free-form user parameter sweeps
  - broker execution assumptions exposed as primary copy
  - order-entry, account, or autotrade controls

### Long-term exclusion rationale

Long-term outcome tracking exists internally, but public v1 should not present
it as a first-class simulation product yet because the usable validation window
is too thin relative to the intended 1-year interpretation. Public long-term can
remain a research/industry discovery lane until longer evidence is available.

## User-Facing Information Architecture

### Route and navigation

- New public-web route: `/simulation`
- New top-nav item: `추천 검증`
- New side-rail item: `Y`
- Route placement:
  - scanner
  - simulation
  - methodology

### Page identity

- Page title: `추천 검증`
- Page subtitle:
  `과거 추천이 실제로 어땠는지 먼저 보고, 아래에서 연구용 룰 리플레이를 함께 확인합니다.`

### Top control strip

Controls appear immediately under the page header in one compact horizontal
band.

- Period segmented control:
  - `5일`
  - `20일`
  - `60일`
  - `1년`
- Industry selector:
  - default `전체 산업`
- Preset selector:
  - default preset-oriented views only
- Primary action:
  - `결과 보기`

### Section order

#### Section 1: `추천 후 실제 성과`

This is the dominant section and must be visually larger than the replay block.

- Main KPIs:
  - `추천 건수`
  - `평균 수익률`
  - `상승 확률`
  - `최대 낙폭`
- Supporting visuals:
  - performance trend chart
  - ranked industry result table

#### Section 2: `룰 기반 리플레이`

This is secondary and must look like a research layer, not the main product
promise.

- Main KPIs:
  - `총 시그널`
  - `총 트레이드`
  - `승률`
  - `평균 R`
  - `최대 손실 R`
- Supporting table:
  - setup breakdown for `pullback`, `breakout`, `rebound`

#### Disclosure block

Show a persistent visible note near or inside the replay section:

`이 아래 결과는 연구용 가정 리플레이이며 실제 사용자 체결 결과가 아닙니다.`

This note is required, not optional helper copy.

## UX Behavior

### User mental model

The page should answer two different questions in sequence:

1. `우리 추천 자체가 어땠나?`
2. `내부 연구용 진입/청산 가정을 붙이면 어떤 그림이 나오나?`

The page should not begin with question 2.

### Preset-first interaction model

v1 uses a preset-first model instead of a free-form simulator.

- User chooses a bounded period
- User optionally narrows to an industry
- User optionally switches a preset
- User presses `결과 보기`
- Page refreshes both sections with the same filter context

### Why preset-first

- avoids exposing too many strategy knobs on a public surface
- keeps the recommendation trust story clean
- matches the existing scanner/public-web philosophy
- reduces risk of implying optimized or operator-only backtest controls

## Data and System Design

### Existing engines to reuse

#### Actual recommendation outcome layer

This needs a public-friendly aggregation layer built from recommendation
history and subsequent market outcomes. It is conceptually distinct from the
internal replay harness.

Expected output shape:

- recommendation count
- return windows for `5d`, `20d`, `60d`, `1y`
- positive rate
- max drawdown
- industry-level grouped results
- trend series for chart rendering

#### Rule-based replay layer

Reuse existing short-term replay primitives:

- `shared/testing/strategy_replay.py`
- `shared/testing/strategy_report.py`
- `shared/testing/strategy_report_compare.py`
- `scripts/run_strategy_replay_report.py`

These already support:

- historical daily-bar replay
- current recommendation logic recalculation
- actionable long-signal filtering
- win rate / average `R` / max loss `R`
- setup-level breakdown

### Required refactor boundary

The public API should not depend directly on test-harness-only naming or
fixture-centric orchestration. v1 should extract a reusable simulation service
from the harness while leaving the harness intact.

Recommended boundary:

- domain service:
  - `domains/recommendation/simulation_service.py`
- report service:
  - `domains/recommendation/simulation_report_service.py`
- harness adapters remain:
  - `shared/testing/strategy_replay.py`
  - `shared/testing/strategy_report.py`

That lets tests keep replay determinism while giving production/public API a
clean service boundary.

### Public API shape

Add a new public read-only endpoint family:

- `GET /api/simulation/shortterm/summary`
- optional query params:
  - `period`
  - `industry`
  - `preset`

Response should include two top-level payloads:

- `actual_outcomes`
- `rule_replay`

Suggested response structure:

```json
{
  "filters": {
    "period": "20d",
    "industry": "all",
    "preset": "default"
  },
  "actual_outcomes": {
    "recommendation_count": 124,
    "average_return_pct": 3.1,
    "positive_rate_pct": 58.9,
    "max_drawdown_pct": -7.4,
    "trend": [],
    "industries": []
  },
  "rule_replay": {
    "total_signals": 80,
    "total_trades": 42,
    "win_rate_pct": 52.4,
    "average_r": 0.18,
    "max_loss_r": -1.0,
    "setups": []
  },
  "disclosure": {
    "rule_replay_research_only": true
  }
}
```

### Shared frontend contract

Follow the existing public factory pattern:

- `ui-shared/api/publicSimulationApi.ts`
- `ui-shared/types/publicSimulation.ts`
- `public-web/src/api/simulationApi.ts`

This should mirror the current split used by:

- `ui-shared/api/publicSignalsApi.ts`
- `ui-shared/api/publicLongtermApi.ts`

## UI Component Design

### Route-level page

- `public-web/src/pages/public/SimulationPage.tsx`

Responsibilities:

- fetch summary data
- own filter state
- render the two stacked result sections
- handle empty/loading/error states

### Recommended component breakdown

- `SimulationHero`
  - title + subtitle
- `SimulationControlStrip`
  - period / industry / preset / button
- `ActualOutcomeSection`
  - primary KPI line
  - trend chart
  - industry performance table
- `RuleReplaySection`
  - secondary KPI line
  - setup breakdown table
  - disclosure note

### Layout rules

- desktop-first, then responsive stack on mobile
- avoid card overuse
- use open bands, metric lines, dividers, and tables
- actual outcome section gets stronger hierarchy
- replay section gets slightly quieter tones and denser table treatment

### Copy rules

- Use recommendation-validation language, not trading-promise language
- Avoid words that imply broker execution guarantees
- Keep replay labeled as:
  - `연구용`
  - `가정 리플레이`
  - `실제 체결 아님`

## Error Handling

### No outcome evidence

If actual outcome evidence is too sparse for a selected filter:

- show the filter state
- show neutral empty messaging
- keep replay section available if replay evidence exists

Suggested copy:

`선택한 조건의 실제 추천 성과 표본이 아직 충분하지 않습니다.`

### No replay evidence

If replay data is unavailable:

- keep actual outcome section visible
- show replay section in muted empty state

Suggested copy:

`이 조건의 연구용 리플레이 결과는 아직 준비되지 않았습니다.`

### Both unavailable

Show a single-page empty state with preserved controls and no broken layout.

## Testing and Verification

### Backend

- add API contract tests for `/api/simulation/shortterm/summary`
- verify period/industry/preset normalization
- verify replay disclosure flag is always present
- verify actual outcomes and replay sections can degrade independently

### Domain layer

- keep existing replay harness tests passing
- add tests for extracted simulation service
- add tests for public aggregation mapping

### Frontend

- route contract for `/simulation`
- nav contract for top-nav and side-rail entry
- rendering contract for:
  - actual outcome section first
  - replay section second
  - disclosure note present

### Browser validation

Required before implementation is called complete:

- desktop render check
- mobile render check
- no console errors
- filters visibly usable
- actual outcome section reads first without scrolling confusion
- replay disclosure remains visible

## Out of Scope for v1

- long-term simulation tab
- free-form parameter sweeps
- user-shareable custom simulation presets
- benchmark competition views
- optimization or parameter-mining UX
- order-preview or paper-trading actions

## Implementation Sequence

1. add public simulation types and API contract
2. extract reusable short-term simulation service from replay harness
3. build actual outcome aggregation service
4. expose `/api/simulation/shortterm/summary`
5. add public-web `/simulation` route and nav entry
6. build the two-section page
7. verify rendered desktop/mobile flow

## Open Decisions Resolved

- v1 is short-term only
- page title is recommendation-validation oriented
- actual recommendation outcomes appear above replay
- replay stays visible but secondary
- long-term simulation is deferred
- public page uses fixed-value preset controls rather than free-form tuning

## Success Criteria

The design is successful when a public user can land on `/simulation` and
understand, in order:

1. how past recommendations actually performed
2. how an internal research replay would have looked under fixed assumptions
3. that the second result is not a claim of actual user execution
