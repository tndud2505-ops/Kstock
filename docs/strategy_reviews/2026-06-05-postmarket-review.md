# 2026-06-05 Postmarket Trading Strategy Review

## Verdict

`risky`: Friday damage was not only a bad market call. The evidence shows three separate issues:

1. Realized loss came mostly from stop-loss exits on existing positions.
2. New buys were allowed again after an early risk-off sequence.
3. 033560 Bluecom exposed a live partial-fill cleanup bug: an under-minimum intermediate fill was sold while the original buy was still working.

Do not treat this session as cleared for normal next-day live buys until the Bluecom guard and the risk-off reset behavior are verified in the running API/runtime, not only in source files.

## Evidence Checked

- `cache/orders.json`
- `cache/positions.json`
- `cache/autotrade_state.json`
- `cache/latest_scan.json`
- `cache/latest_scan_preclose.json`
- `cache/debug/autotrade_decision.jsonl`
- `cache/debug/autotrade_loop.jsonl`
- `docs/daily_history/2026-06-05.md`
- `domains/execution/execution_service_application.py`
- `platform/api/web_shell_service.py`
- `tests/test_real_sell_safety.py`
- `tests/test_live_holdings_sync.py`

## Confirmed Loss Picture

Friday order cache has 12 filled orders:

- 9 sells, 3 buys.
- Realized PnL sum: `-33,104 KRW`.
- Main realized losses:
  - 032640 LG유플러스 stop-loss: `-21,620 KRW`
  - 383310 에코프로에이치엔 stop-loss: `-9,800 KRW`
  - 496090 KIWOOM 코리아밸류업 stop-loss: `-5,310 KRW`
- One realized winner:
  - 001450 현대해상 target_1: `+3,600 KRW`

Open positions at the postmarket cache snapshot had total unrealized PnL near `-11,485 KRW`.

Largest open losses:

- 000270 기아: `-25,078 KRW`
- 005990 매일홀딩스: `-19,446 KRW`
- 033780 KT&G: `-11,552 KRW`

Largest open gains:

- 001800 오리온홀딩스: `+27,748 KRW`
- 037760 쎄니트: `+11,327 KRW`
- 000430 대원강업: `+6,204 KRW`

## Finding 1: Bluecom Partial-Fill Cleanup Was A Real Execution Bug

Severity: `P0`

033560 Bluecom sequence:

- `12:07:39`: BUY 88 shares at `3,440 KRW`, reason `rule_engine_buy`.
- `12:15:28`: SELL 26 shares at `3,440 KRW`, reason `under_minimum_partial_fill_cleanup`.
- `12:16:01`: SELL 21 shares at `3,440 KRW`, same cleanup reason.
- `12:16:39`: SELL 41 shares at `3,440 KRW`, same cleanup reason.

The three cleanup sells match the same 88-share buy size. The decision log also showed the buy was still treated as pending during the partial-fill window. That means the cleanup rule acted on intermediate fills before the parent buy was complete.

This is worse than the small realized PnL shown in the order cache. It proves the execution layer could create same-symbol round trips from state interpretation, not from strategy intent.

Status from project evidence:

- `docs/daily_history/2026-06-05.md` says this bug was found and fixed.
- Source evidence shows guards around same-symbol working BUY orders before under-minimum cleanup sells.
- Regression tests exist for the Bluecom-style partial-fill case.

Remaining risk:

- This review did not prove the running API process already had the fixed code loaded.
- Before next live buys, verify runtime behavior or restart safely after Kiwoom session conditions allow it.

## Finding 2: Risk-Off Reset Was Too Easy To Escape

Severity: `P1`

At `09:09`, after two stop-loss sells, the engine entered `risk_off`:

- engine state: `PAUSED`
- regime: `risk_off`
- reason: consecutive stop-loss limit tightened the engine into risk-off mode
- buy cap: `0`

By `09:12`, after a target_1 sell on Hyundai Marine & Fire, the engine was back to `defensive` with a buy cap of `1`. That allowed later new buys:

- `09:22`: 483570 KCGI 미국S&P500 TOP10 BUY
- `09:24`: 104520 KIWOOM 블루칩 BUY
- `12:07`: 033560 블루콤 BUY

This may match current code behavior, but it is strategically too forgiving after same-day consecutive stop losses. The log does not give enough operator-facing explanation for why risk-off was released so quickly.

Recommendation:

- After consecutive stop-losses or daily realized drawdown breach, keep new buys blocked until manual resume or an explicit cooldown expires.
- Do not let a single target_1 sell automatically neutralize a same-morning risk-off state.
- Add log fields that explain which exact rule released risk-off.

## Finding 3: Rebound Buy Quality Was Too Weak After Loss

Severity: `P1`

Bluecom was a `rebound` setup under `defensive` regime and was marked actionable. Rebound setups can be valid, but after a morning with stop-losses and daily drawdown pressure they should need stronger confirmation than ordinary defensive eligibility.

Recommendation:

- Block `rebound` buys for the rest of the day after consecutive stop-losses unless manually resumed.
- Or require stronger context evidence: fresh scan, no pending same-symbol order, stronger liquidity confirmation, and positive market/risk context.

## Finding 4: Stop-Loss Exits Were Mostly Strategy-Consistent

Severity: `P2`

The large realized losses were mainly stop-loss exits. Based on available cache evidence, those sells were not obviously wrong as risk exits.

But the LG유플러스 sell was ordered earlier and filled later, so the exact broker-side order lifecycle should be checked if raw Chejan/order history is available.

## Not Confirmed

- Broker raw fill events were not reviewed.
- Exact live deployment state of the Bluecom fix was not proven.
- The reason why risk-off reset to defensive at `09:12` was inferred from logs, not proven from a single explicit release field.
- This review is strategy/runtime analysis, not financial advice.

## Next Live-Buy Gate

Before allowing normal live buys again:

1. Verify the running API blocks under-minimum cleanup sells while a same-symbol BUY is still working.
2. Verify the Bluecom regression tests pass.
3. Verify consecutive stop-loss risk-off cannot be cleared by an unrelated target_1 sell alone.
4. Keep `new_buys_paused` or sell-only posture active until the above is checked.
5. Review any remaining 000270, 005990, and 033780 exposure before adding new risk.

