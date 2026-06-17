# 2026-06-05 Friday Loss Autopsy

## Verdict

손실 원인은 하나가 아니다.

1. 기존 보유종목 손절과 평가손익 하락이 실제 체감 손실을 만들었다.
2. 장 초반 연속 손절 후 `risk_off`가 너무 빨리 풀려 신규 매수가 다시 허용됐다.
3. 시장/스캔 컨텍스트는 위험 신호가 강했지만 경고에 머물렀고, 매수 차단으로 충분히 연결되지 않았다.
4. `minimum_order_notional=300,000 KRW` 때문에 원래 작은 매수 예산이 강제로 커졌다.
5. 033560 블루콤은 부분체결 상태를 잘못 해석해 cleanup sell이 parent BUY 완료 전에 나간 실행 버그였다.
6. 리뷰 에이전트도 처음에는 실현손익과 계좌 총손익 변화를 분리해 말하지 못했다. 이것은 관측/보고 실패다.

## PnL Reconciliation

`cache/orders.json` 기준 금요일 확정 실현손익:

- realized PnL: `-33,104 KRW`
- 12 filled orders: 9 sells, 3 buys
- major realized losses:
  - 032640 LG유플러스: `-21,620 KRW`
  - 383310 에코프로에이치엔: `-9,800 KRW`
  - 496090 KIWOOM 코리아밸류업: `-5,310 KRW`
- realized winner:
  - 001450 현대해상 target_1: `+3,600 KRW`

`cache/positions.json` 기준 현재 보유 미실현손익:

- current open unrealized PnL: `-11,485 KRW`
- realized + current open unrealized: `-44,589 KRW`

User-observed account change:

- user observed roughly `+150,000 KRW -> +50,000 KRW`
- likely account-level total PnL delta: about `-100,000 KRW`
- this can be explained by realized loss plus existing-position unrealized PnL deterioration.

Evidence gap:

- The Friday start-of-day account total PnL snapshot was not preserved in the current cache.
- `cache/autotrade_state.json` was later overwritten by a 2026-06-06 disconnected account snapshot.
- Future reviews must capture start/end account snapshots before they are overwritten.

## Market Clock

Official market reference:

- KRX regular session is `09:00-15:30 KST` except holidays and Saturdays.
- Kiwoom domestic-stock summary also describes regular exchange/KOSDAQ/KONEX hours as `09:00-15:30`.

Project runtime clock:

- `08:55:59`: real autotrade cycle had started before open.
- `08:59:05`: stop requested during `PRICE_WARMUP`, reason `arm_live_orders_and_refresh_scan_before_open`.
- `09:00:00`: regular market open.
- `09:09:05`: start scan refresh completed. The scan took about `759 sec`, so the first usable post-open full scan arrived about 9 minutes after the open.
- `09:09:52`: first real sell fills: 383310 and 496090 stop-loss.
- `09:09:53`: engine entered `risk_off`; new buy cap was `0`.
- `09:12:09`: 001450 target_1 sell filled.
- `09:12:10`: regime returned to `defensive`; buy cap became `1`.
- `09:22:13`: first real buy fill: 483570 KCGI 미국S&P500 TOP10.
- `09:24:37`: second real buy fill: 104520 KIWOOM 블루칩.
- `09:39:44`: 032640 LG유플러스 stop-loss filled.
- `12:07:39`: 033560 블루콤 buy submitted.
- `12:15-12:16`: Bluecom cleanup sells submitted while the buy order lifecycle was still unsafe.
- `13:52`: new buys paused for Bluecom same-price round-trip investigation.
- `13:56`: new buys paused until Bluecom partial-fill fix verification.

## Market And News Context

External news context is supporting evidence, not a direct order rule.

The week of 2026-06-01 to 2026-06-05 was described by news as a test of whether the KOSPI rally above 8000 could keep momentum through election, AI, US employment, Nvidia GTC, and Microsoft Build variables. The same article highlighted that market attention was on whether semiconductor and AI-centered flows could broaden into batteries, defense, shipbuilding, and power equipment.

Local runtime context was more directly important:

- `cache/latest_scan.json` had `market_risk_off_score=100` for all 2492 rows.
- `context_weakening_score` median was about `74.4`; 1770 of 2492 rows were at or above `70`.
- `group_breadth_weakness_score=100` median and all rows were at or above `75`.
- Bluecom candidate itself showed warning text: `Broad market risk-off conditions reduce late follow-through.`

Interpretation:

- The engine saw broad risk-off/context weakness.
- But the risk signal acted mostly as warning/size dampening, not as a hard post-loss buy block.
- In a small live account after early stop-losses, that was too permissive.

## Research And Theory Context

Use these as review methodology only, not as live buy/sell proof.

- Jegadeesh and Titman style momentum research supports reviewing 3- to 12-month winner/loser persistence, but this does not validate intraday rebound buys by itself.
- Moskowitz and Grinblatt industry momentum research says industry or sector momentum can explain much of individual-stock momentum. This supports checking group/sector breadth before trusting a single-stock signal.
- Daniel and Moskowitz momentum-crash research supports state-dependent momentum risk: static momentum can fail badly in panic/rebound or regime-shift states, so drawdown and market-state gating matter.
- Lo, Mamaysky, and Wang technical-analysis research supports treating chart patterns as testable signals. A label like `EARLY_TURN` or `rebound` is not enough unless local replay/outcome evidence proves it works under that market state.

Implication for KIWOM:

- `rebound` should not be treated like `pullback` after same-day loss pressure.
- Sector/breadth weakness should be a gate, not only helper text, when the account is already in drawdown.
- Pattern labels need replay by regime: open window, post-stop-loss state, market risk-off, and minimum-notional uplift.

## Root Causes

### 1. Account-level loss was under-reported

The first review stated `-33,104 KRW` as realized loss, which is true but too narrow. The user observed an account-level profit drop of about `100,000 KRW`. The missing piece is the change in open-position evaluation.

Fix:

- Every future loss review must show:
  - realized PnL
  - current unrealized PnL
  - account total PnL delta
  - missing snapshot warning

### 2. Opening scan arrived after the noisy first 9 minutes

The market opened at `09:00`, but the refreshed full scan completed at `09:09:05`. The first sell decisions happened immediately after that.

This is not automatically wrong, but it means the engine was making first live decisions after a long opening refresh, during a volatile window.

Safer counterfactual:

- Before open, prepare a holdings-only risk plan.
- From `09:00-09:15`, allow protective sells only.
- Do not allow new buys until:
  - scan is fresh,
  - account sync is fresh,
  - opening-range volatility is stable,
  - no consecutive stop-loss state is active.

### 3. `risk_off` was not reassessment-oriented enough

At `09:09`, two stop-losses forced `risk_off`.

By `09:12`, the system was back to `defensive` and allowed one new buy per cycle. That enabled buys at `09:22` and `09:24`.

Safer counterfactual:

- After two same-day stop-losses, switch new-buy authority into automated `loss_reassessment`.
- Re-score the market, groups, and candidates with fresh intraday evidence before allowing any new buy.
- If the loss is broad/correlated, keep buys blocked or sell-only.
- If the loss is idiosyncratic and fresh re-ranking finds stronger leaders, allow only reduced-size, higher-quality setups after confirmation.
- A target_1 sell should not clear risk-off by itself.
- Log the exact field that releases risk-off.

### 4. Market risk signals warned but did not block

Snapshot-wide market risk-off and breadth weakness were extreme, but Bluecom still became actionable.

Safer counterfactual:

- If `market_risk_off_score >= 70` and account has same-day loss pressure, block `rebound` and `breakout`.
- Allow only sell management, or only high-quality pullback with lower size after automated recovery evidence.

### 5. Minimum-order uplift enlarged weak trades

Bluecom order plan at `12:07:39` showed:

- computed notional before minimum: about `134,160 KRW`
- minimum-order notional: `300,000 KRW`
- actual notional: about `302,720 KRW`
- capped_by: `minimum_notional_uplift`

This means the account wanted a small trade, but the execution rule forced a trade more than twice the original computed notional.

Safer counterfactual:

- If intended notional is below 70% of minimum order notional, skip instead of uplift.
- Or automatically block minimum-notional uplift after a daily drawdown.
- Or paper-trade those signals until account size supports the minimum notional cleanly.

### 6. Bluecom cleanup was an execution-state bug

Bluecom BUY 88 shares was followed by three cleanup sells totaling the same 88 shares while the buy lifecycle was still unsafe.

This was not a normal strategy exit. It was order-state interpretation failure.

Safer counterfactual:

- Never run under-minimum cleanup while same-symbol BUY is still working.
- Cleanup must wait until terminal buy state is known.
- Partial-fill cleanup must be idempotent by parent order id and symbol.

### 7. Group classification may distort exposure review

Current positions show suspicious group labels:

- 000270 기아 as `shipbuilding`
- 001450 현대해상 as `auto`
- 005990 매일홀딩스 as `steel`

This can weaken group exposure logic and sector-momentum review.

Safer counterfactual:

- Treat suspicious taxonomy as `data_check`, not as a valid exposure gate.
- Do not let broken group labels support additional positions.

## What Should Have Happened

Best safe behavior for 2026-06-05:

1. At open, run sell/protection only until 09:15 or until the first fresh scan/account sync is stable.
2. After two stop-losses at 09:09, enter `loss_reassessment` instead of blindly freezing or blindly buying.
3. Re-rank charts, sector breadth, market context, and current open-position risk before allowing any new buy.
4. Keep `risk_off` sticky until reassessment finishes; do not let target_1 profit sell unlock new buys.
5. Convert high market risk-off and weak breadth into a hard block for `rebound` unless the reassessment proves a separate high-quality reversal regime.
6. Skip Bluecom because:
   - setup was `rebound`,
   - market risk-off warning existed,
   - account had loss pressure,
   - intended notional was below the minimum order floor.
7. Preserve a start/end account snapshot so the review can explain the exact `+150k -> +50k` account change.

## Agent Improvement

The trading review agent now has a `Loss Autopsy Mode`.

Trigger terms include:

- `원인`
- `왜`
- `어떻게 했어야`
- `뉴스`
- `시장`
- `논문`
- `이론`
- `장시작`
- `실제 거래`
- `cause`
- `loss autopsy`
- `market`
- `paper`
- `actual trade time`

Required automatic analysis:

- PnL reconciliation: realized, unrealized, total account delta, missing snapshots.
- Market clock: official open/close, actual engine start, scan completion, first sell, first buy.
- Runtime timeline: regime, buys, sells, blockers, pauses.
- Market/news context: official first, news second.
- Research/theory context: methodology only.
- Root causes: market, strategy, sizing, execution, data, process.
- Counterfactual: what should have blocked or paused.
- Next gate: what must be verified before live buys resume.

## 2026-06-06 Implementation Follow-Up

The live-buy path now uses automated `loss_reassessment` instead of manual
approval after same-day stop-loss or drawdown pressure.

- `market_or_sector_breakdown`: blocks new buys.
- `reversal_candidate_needs_confirmation`: keeps rebound setups watch-only.
- `idiosyncratic_failure_rerank`: allows isolated pullback/breakout candidates
  at reduced size.
- `unknown_wait`: holds cooldown until cleaner market, sector, or chart evidence.
- Minimum-order-notional uplift is blocked during reassessment so a reduced-size
  buy cannot be enlarged back into a normal order by the broker/order floor.

Operator communication deck:

- `project-communication/kiwom-loss-reassessment-trading-logic-guide.html`

## Sources

- KRX trading hours: https://global.krx.co.kr/contents/GLB/06/0604/0604010100/GLB0604010100T2.jsp
- Kiwoom domestic stock summary: https://download.kiwoom.com/deploy/AG003/pdf/AG003_27.pdf
- NewsPim weekly market context: https://www.newspim.com/news/view/20260529000961
- Jegadeesh and Titman, momentum reference via RePEc/IDEAS: https://ideas.repec.org/p/nbr/nberwo/7613.html
- Moskowitz and Grinblatt, industry momentum: https://onlinelibrary.wiley.com/doi/10.1111/0022-1082.00146
- Daniel and Moskowitz, Momentum Crashes: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2632705
- Lo, Mamaysky, and Wang technical-analysis methodology: https://ideas.repec.org/p/nbr/nberwo/7613.html
