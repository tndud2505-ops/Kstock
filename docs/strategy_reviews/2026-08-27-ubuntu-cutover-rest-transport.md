# 2026-08-27 Ubuntu cutover and REST transport review

review_date: 2026-08-27 KST

evidence_checked:
- Ubuntu 4 container health and exact image/source commit
- sanitized Kiwoom token/account response metadata
- primary and helper account-session status
- positions, pending orders, working orders, and current-session order count
- strict runtime audit and public production routes
- former AWS systemd and Docker state

confirmed_from_code:
- The execution transport remains HTTPS-only, globally rate-limited, and no-retry.
- The fix adds only the stable JSON Accept and KSTOCK User-Agent headers.
- Order authorization, idempotency, journal, reconciliation, notional, quantity, and symbol gates are unchanged.

confirmed_from_runtime_or_cache:
- Default `urllib` identity reproduced HTTP 400 `text/html` at the token endpoint; the stable identity returned HTTP 200 JSON with the same host and credentials.
- After deployment, primary authentication and the complete financial snapshot are ready.
- Six positions are synchronized; pending and working orders are zero; current-session orders are zero.
- All five new-host services are healthy on `c2db2954609798263c4be83eaa87d76f2f5271bd`.
- The former host timer/pipeline are disabled and Docker/socket/containerd are masked and inactive.

confirmed_from_tests:
- 98 execution adapter/factory tests passed with 20 subtests.
- The focused transport contract verifies the exact compatibility headers.

not_confirmed:
- The 2026-08-27 08:20 profile application and 08:40 automatic engine start have not occurred yet.
- No new order or fill was created for testing, so no strategy edge or fill success is inferred.

execution_findings:
- The repeated account-auth failure was transport compatibility, not DNS, IP registration, account balance, or order logic.
- Runtime is ready outside the execution window; today’s monitoring cycle remains a scheduled follow-up.

verdict: useful_now

rollback_condition:
- Re-engage all three BUY brakes if primary authentication, same-session profile parity, live synchronization, or the first monitoring cycle fails.

required_verification:
- Confirm exact prepared/active/consumer profile fingerprint parity after 08:20.
- Confirm the short-term engine is active and live sync is fresh after 08:40.
- Require strict audit critical 0; do not manufacture an order.
