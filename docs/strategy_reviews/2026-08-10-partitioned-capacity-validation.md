# Partitioned 1,985/2,000 capacity validation

review_date: 2026-08-10 KST

verdict: useful_now for research capacity; needs_evidence for production activation

## Evidence checked

- Fresh Kiwoom `ka10099` market 0/10 stock master after the completed session.
- Fresh KIND listed-company table and exact normalized-row receipts.
- Sealed 252-session daily-history inputs for the trusted active 946 and legacy 1,058 common-equity evidence sets.
- Isolated AWS `t3.small` capacity container with a 700 MiB hard memory limit, one CPU, no network, and no broker/R2/Pages credentials.
- Installed Chrome 151 in 390x844, DPR 2 mobile emulation using the real feature-tape decoder, partition merge provider, MessageChannel, Web Worker, and latest-wins path.

## Confirmed from runtime evidence

- The two trusted lists contain 2,003 unique codes and overlap by one code.
- Current official intersection plus 252-session coverage produced 1,985 maximum-safe current members: 943 active-list codes and 1,042 legacy-list codes.
- Membership fingerprint: `9f016ad61016c8af98b1f8a10ad468d49a30fffdd5296a04d1dbf67d177dc83c`.
- Three active codes were excluded: `014950` lacked 252 sessions; `088980` and `094800` were absent from the current Kiwoom master.
- The isolated synthetic 2,000 x 252 x 7-profile AWS batch completed in 138.226688 seconds with peak process RSS 138,256,384 bytes. It retained no full-horizon row graph and selected global TOP-N before one portfolio.
- Chrome 2,000 x 1-year completed twice in 8.071 and 8.285 seconds with identical summary SHA-256 `7d946da113326dba5bc78d2d2b11105018f96105e0c5f9e58a461962b466fe93`.
- Chrome 2,000 x 1-year process-tree RSS delta peaked at 401,190,912 to 406,712,320 bytes. After the 30-second settle run, RSS delta was about 59.9 MiB. Console and page errors were zero.
- Rapid 1-year to 1-month input rejected the stale request with `ShorttermSimulationSupersededError` and returned only the latest 21-session result.

## Not confirmed

- The 1,985 membership is current-membership evidence, not dated point-in-time membership for historical folds.
- Synthetic rows prove capacity and deterministic mechanics, not trading edge or expected return.
- Desktop Chrome mobile emulation does not replace a physical low-memory Android Chrome test.
- The public site, production manifest, runtime universe, and live-order allowlist have not been changed from 946 symbols.

## Strategy and execution findings

- Storage partitioning is valid only when all partition rows feed one global TOP-N and one portfolio. Partition returns must never be added or averaged.
- The measured AWS batch is small enough for the 700 MiB research-child ceiling, but it remains a disconnected research tool and grants no broker authority.
- The sealed universe explicitly records `research_only=true`, `live_authority=false`, `activation_allowed=false`, `orders_authorized=false`, and `point_in_time_membership=false`.

## Required verification before production activation

1. Dated listing/delisting and classification snapshots for point-in-time membership.
2. Real 1,985-symbol feature tape and strategy-output parity, not only synthetic capacity.
3. Physical low-memory Android Chrome cold 1-year and rapid-cancel runs.
4. Preview-only R2/Pages immutable publication with exact block hashes and no legacy full-year fallback.
5. Separate reviewed activation that updates site/runtime/execution membership atomically; no current evidence authorizes that step.

rollback_condition: Any PIT, fingerprint, parity, memory, cancellation, or block-integrity failure keeps the existing 946-symbol production path and ignores the research artifact.

Evidence roots:

- `C:\DeVelop\KIWOM_Data\shadow-universe\20260810\official-combined-active-legacy`
- `C:\DeVelop\KIWOM_Data\capacity\20260810\partitioned-global-simulation`
