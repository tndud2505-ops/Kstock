# Kiwoom account authentication recovery — 2026-08-03

## Decision

The account connection and real engine are recovered. The incident was not
caused by incorrect deployed App Key/Secret values. BUY brakes were released
only after explicit operator approval, current-session profile/scan/account
reconciliation, guarded engine start, and a passing strict live audit.

## Confirmed evidence

- The externally managed local, server, and container-mounted credential
  fingerprints match. Official OAuth succeeds with this pair.
- The stale ignored repository-root credential pair is different and fails
  OAuth with `8001`, but it was not the credential mounted into the AWS trading
  container.
- Pre-restart trading API logs contain repeated account-prepare failures with
  broker code `8005` (invalid access token). Error handling performed a second
  live account probe and allowed the repeated exception to become HTTP 500.
- After the approved Lightsail reboot, `/api/account/prepare` returned HTTP 200:
  real server, auth ready, complete financial snapshot, three holdings, zero
  open orders, and zero order-history rows.
- Before activation, the engine was inactive and all scheduler/API/durable BUY
  brakes were engaged. After recovery, the real engine is active, scheduler and
  BUY brakes are released, three positions are monitored, and working orders
  remain zero.

## Cause assessment

Primary runtime cause: an invalid in-memory OAuth access token (`8005`). The
restart cleared that process state and issued a working token. The HTTP 500 was
a separate error-boundary defect: the recovery payload builder retried the
same live account read and leaked the second exception.

The exact external event that invalidated the prior token is not proven by the
available logs. Kiwoom documents a 24-hour access-token lifetime, but the
evidence does not establish expiry, explicit revocation, or another issuer as
the trigger.

## Changes and rollback

- Local launcher now honors the managed `KSTOCK_KIWOOM_REST_ENV_FILE` path from
  `.env`; removing that resolution block restores the former repository-root
  fallback behavior.
- REST account connection now converts a failed live bundle read directly into
  the existing fail-closed auth-probe payload. Reverting that one call restores
  the former behavior, including its HTTP 500 risk.
- No server credential was replaced and no trading gate was released.
- Later operator-approved recovery installed the missing host validation
  dependency, repaired private scan ownership at systemd activation start,
  rebuilt the profile-bound full scan, and released the two BUY brakes only
  after a guarded engine cycle and strict audit passed.
- A pre-release runtime-state backup and the deployment rollback backup were
  retained. Re-engaging `tmp/live_new_buys.paused`, enabling the API new-BUY
  pause, and stopping the engine remain the fail-closed rollback path.

## Verification

- 181 focused account/gateway/holdings/REST adapter/launcher tests passed.
- AWS credential manager verification passed with mode `0600`.
- AWS account preparation passed read-only reconciliation after restart.
- No order was submitted or cancelled during recovery.
- Final AWS audit: `ready=yes`, `live-orders=yes`, account auth ready, three
  monitored positions, zero pending orders, and zero orders for the session.
- Multiple post-release cycles completed with `last_cycle_status=OK` and no
  cycle error. No manual order or cancellation was submitted.
