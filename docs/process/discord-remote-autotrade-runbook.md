# Discord Remote Autotrade Runbook

Status: Windows/OpenAPI workstation rollback and diagnostic lane.

Current AWS/Linux trading ownership lives in
`docs/process/aws-operations-strategy.md` and
`docs/process/kiwoom-rest-live-general-runbook.md`. This runbook defines how
Discord may hand requests to the Windows fallback workstation; it is not the
current AWS scheduler or REST-general operating contract.

## Operating Model

- Discord is a session mediator, not a hardcoded trading bot. It forwards normal user messages to the selected Codex project session.
- Codex interprets the request, runs the local safe command if appropriate, and returns a human-readable summary to Discord.
- In this fallback lane, trading authority remains in the Windows local API
  server and its readiness checks.
- The PC must be powered on, Windows must be logged in, and the Kiwoom desktop session must be available for real trading.
- For Kiwoom operations, Codex should prefer `scripts/discord_autotrade_ops.ps1` instead of ad-hoc PowerShell/API calls.
- For Discord bridge and registration verification, use `scripts/discord_remote_ready_check.ps1` in addition to workstation-side `doctor`.
- Never expose passwords, certificate passwords, account passwords, or raw environment variables in Discord.

## Codex Command Mapping

When the Discord user sends ordinary language, map it like this:

- "status", "ready?", "why blocked?" -> `status`
- "prepare again", "reconnect account", "refresh Kiwoom" -> `prepare`
- "safe start", "start autotrade" -> `safe-start`
- "arm live orders", "enable live orders" -> `arm-live-orders`
- "stop", "stop engine" -> `stop`
- "audit", "why bought?", "why no trades?", "summarize logs" -> `audit`
- "restart server", "open server again" -> `restart-server` (API/strategy server only; in external Gateway mode it is allowed when the Gateway owns the Kiwoom session, the real engine is stopped, and no pending or live working orders exist)
- "doctor", "workstation check" -> `doctor`
- "remote ready", "discord bridge check" -> `discord_remote_ready_check.ps1`
- "full remote check" -> `doctor` then `discord_remote_ready_check.ps1`

## Local Safe Commands

Run from the repository root (current checkout: `C:\DeVelop\Kstock`):

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\discord_autotrade_ops.ps1 -Command status
```

Supported commands:

- `status`: Read-only health, account, readiness, engine, cash, blocker, and log path summary.
- `prepare`: Ensure API server is alive, re-enable Kiwoom auto-login/auto-prepare if needed, run one account preparation pass, then report readiness.
- `safe-start`: Run `conditional_real_autotrade_start.ps1`; it now behaves as the one-shot real start path. When the only missing gate is external Gateway live-order arming, it auto-arms live orders with the configured caps, refreshes live sync/account state, and then starts real trading only when readiness and time gates pass.
- `arm-live-orders`: Explicitly arm Gateway live order submission through the running API/Gateway runtime without restarting the Gateway or reopening the login session. This command requires a connected real-server Gateway account session, ready account auth/snapshot state, and a stopped autotrade engine. It uses `KIWOM_GATEWAY_MAX_ORDER_QTY` and `KIWOM_GATEWAY_MAX_ORDER_VALUE` when present, otherwise falls back to the current default guardrails (`10000`, `1500000`).
- `stop`: Stop the autotrade engine. This does not cancel already submitted live broker orders.
- `audit`: Summarize order storage and return the key debug log paths used to explain buys, sells, and skipped buys.
- `restart-server`: Restart the local API server process only when the session guard says it is safe. In external Gateway mode this is API-only and should preserve a healthy Gateway session. It is blocked when the real engine is active, any pending order exists, any live working order exists, Gateway restart would be required, or live session state cannot be verified. Existing live positions alone do not block API-only restart once the Gateway owns the Kiwoom session. Forced restarts are workstation-only emergency actions.
- `doctor`: Collect server, account, scheduler, automation, and audit state in one command. This is a workstation-side diagnostic and does not validate the Discord bridge itself.

Gateway login/session actions are local workstation actions. Discord commands
must not restart the Gateway, enter account passwords, or force a Kiwoom login
window; `arm-live-orders` only arms the already running Gateway process and
must not restart it; use the Gateway Session Console on the workstation for
login/session actions.

For Discord bridge verification:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\discord_remote_ready_check.ps1 -Json
```

- `discord_remote_ready_check.ps1`: Validate Discord bot liveness, Kiwoom channel registration, Codex channel usability, ops script availability, strict real-trading readiness, and separate safe-start readiness signals together. The script auto-detects `C:\DeVelop\Discord_Remote_Agent` first, then the older `C:\DeVelop\discord_agent` path.

For machine-readable Discord responses:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\discord_autotrade_ops.ps1 -Command doctor -Json
```

## Commands That Must Not Exist

- No `force-buy`.
- No `ignore-readiness`.
- No command that prints secrets.
- No command that sends arbitrary broker orders from Discord.
- No command that cancels or amends broker orders unless it has a separate explicit broker-order safety design.

## Windows Fallback Morning Flow

This is an optional workstation recovery flow, not the canonical AWS morning
clock. Verify it with `doctor` before relying on it.

1. Windows logon starts the scheduled task `KIWOM Auto Prepare Elevated`.
2. The task runs `scripts\start_kiwoom_auto_prepare_session.ps1`.
3. The bootstrap starts the API server and `scripts\run_kiwoom_auto_prepare_forever.ps1`.
4. The prepare loop applies runtime account credentials and checks account readiness.
5. If enabled on this machine, Codex automations may run at 08:55, 09:15, 09:20, and 15:35 KST for readiness, safe start, morning review, and close audit.
   - Use `doctor` to verify whether those automations are currently active or paused before relying on them.
6. Discord forwards user text to Codex; Codex can call `status`, `prepare`, `safe-start`, `stop`, `audit`, `restart-server`, `doctor`, or `discord_remote_ready_check.ps1` at any point.

## Failure Policy

- If `status` reports `connected=false`, run `prepare`.
- If `prepare` still reports `connected=false`, treat it as a Kiwoom GUI/session problem and request manual intervention.
- If `password_configured=false`, do not start trading. Run `prepare`; if still blocked, request manual intervention.
- If `financial_snapshot_ready=false`, do not start trading. Run `prepare` or `status` again after the TTL window.
- `prepare` is not a read-only check. It can clear pause/breaker markers and restart the auto-prepare path, so do not use it casually during an intentional trading pause.
- If `safe-start` is blocked, do not retry in a tight loop. Report the blocker and wait for the next meaningful market checkpoint.
- Prefer `safe-start` over telling the operator to run `arm-live-orders` first when the operator intent is plainly "start now"; direct `arm-live-orders` remains for explicit maintenance or inspection flows.
- If `restart-server` is blocked by the session guard, do not bypass it from Discord. Use `status`, `doctor`, and `audit`; only a local operator should force a restart after accepting that the Kiwoom session may need a fresh login.
- If Kiwoom shows over-request warnings, use `stop`, then `audit`, and avoid repeated account/chart refreshes.

## Audit Locations

- `tmp\discord_autotrade_ops_YYYY-MM-DD.log`: Discord/Codex command execution log.
- `cache\debug\discord_ops.jsonl`: structured Discord/Codex command events.
- `cache\debug\session_guard.jsonl`: API restart allow/block decisions used to preserve the logged-in Kiwoom session.
- `tmp\conditional_real_autotrade_start_YYYY-MM-DD.log`: 09:15 safe-start result.
- `tmp\pre_market_readiness_YYYY-MM-DD.log`: 08:55 readiness result.
- `cache\runtime-events\YYYY-MM-DD.jsonl`: compact errors, warnings, order
  actions, state transitions, and sampled cycle summaries.
- `scripts\search_runtime_events.py`: streams and filters runtime evidence;
  use this instead of opening a complete event file.
- `cache\orders.json`: local order and position ledger.

## Acceptance Checklist

- `status` returns account and autotrade state without exposing secrets.
- `safe-start` before the buy window returns blocked with a reason.
- `safe-start` never starts real trading when readiness is false.
- `audit` preserves enough evidence to explain bought, sold, skipped, or no-action outcomes.
- `doctor` shows whether the Windows scheduled task and Codex automations exist.
- `full remote check` means both workstation-side `doctor` and Discord-side `discord_remote_ready_check.ps1` pass, which implies strict real-trading readiness rather than merely an autofixable safe-start path.
- `discord_remote_ready_check.ps1` fails when the Discord bot is down, the Kiwoom project is not registered to a Discord channel, the channel cannot start/continue a Codex session, or the KIWOM runtime is not strictly trade-ready.
