# Long-Term Industry Trend Stock Interpretation Review

## Change Summary

- The industry tab should be treated as an industry-trend strategy surface, not
  as a generic candidate score table.
- The selected industry state decides what the stock list is trying to prove:
  - `상승 추세`: whether a stock is still leading and not weakening recently.
  - `회복 진행`: whether a stock is joining the recovery and holding recent
    follow-through.
  - `전환 초입`: whether a stock is leading before the industry is fully
    confirmed.
  - `혼조 구간`: whether a stock is clearly stronger than the mixed industry
    backdrop.
  - `과열 후 둔화`: whether a stock is defending against recent weakness rather
    than being chased for old returns.
  - `약세 지속`: whether a stock is only a recovery-watch exception or should
    remain excluded.
- UI should favor state-specific judgment labels and raw evidence over visible
  score columns: industry-relative returns, 5D/1M/3M flow, MA120 position, and
  volatility/drawdown.

## Risk

- If the UI keeps showing only `사용자 점수`, `추세 회복`, `산업 전환`, and
  `변동성 안정`, users can mistake repeated high scores for useful stock-level
  discrimination.
- The highest-risk mismatch is `과열 후 둔화`: old 3M/6M/12M strength can look
  attractive even when the real task is avoiding stocks whose 1M/5D flow is
  already weakening.

## Validation

- Confirmed current code exposes the needed raw stock fields:
  `return_5d_pct`, `return_1m_pct`, `return_3m_pct`,
  `industry_excess_return_*_pct`, `above_ma120`, `volatility_60d_pct`, and
  `max_drawdown_6m_pct`.
- Confirmed current backend scores can stay as internal sort inputs:
  `stock_recovery_score`, `industry_turnaround_score`, and
  `liquidity_risk_score`.
- Implemented the selected-industry stock table as:
  `종목 | 판단 | 산업 대비 | 최근 흐름 | 추세 위치 | 변동성/낙폭 | 보기`.
- Kept the score fields out of the visible selected-industry stock table while
  preserving them for internal ordering.

## Missing Tests

- Add state-specific sample expectations for at least `전환 초입`, `상승 추세`,
  and `과열 후 둔화`.

## Rollback Point

- This review is documentation only. Rollback is deleting this workbench review
  and reverting the corresponding `STRATEGY_CATALOG.md` note.

## Follow-Up Status

- `LongTermStockWorkspace` now follows the recorded table shape.
- Remaining follow-up: add targeted fixture tests for each industry-state
  judgment label once stable sample rows are available.
