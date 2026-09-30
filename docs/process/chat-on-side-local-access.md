# Chat On Side Local Access Runbook

## Purpose

Preserve explicitly approved local folders across Windows and Chat On Steroids
restarts without widening access to an entire drive or development parent.
Keep filesystem permission, tunnel reachability, and ChatGPT conversation
capability as separate facts.

## Local Owners

- Managed allowlist:
  `%APPDATA%\chat-on-steroids\managed-roots.json`
- Runtime projection:
  `%APPDATA%\chat-on-steroids\config.json`
- Reconciliation harness:
  `%APPDATA%\chat-on-steroids\ensure-managed-roots.ps1`
- Last known good projection:
  `%APPDATA%\chat-on-steroids\config.managed-backup.json`
- User-login startup entry:
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\ChatOnSideManagedRoots`

At user sign-in, the startup entry runs the reconciliation harness before
starting Chat On Steroids. The harness validates names and duplicates, merges
missing approved roots without removing unrelated roots, enables automatic
connector refresh, writes the config atomically, and keeps a recovery copy.
An approved path that no longer exists is kept in the managed allowlist but is
not projected as a live root. If that exact folder returns, the next run adds it
again automatically.

## Managed Root Policy

The allowlist contains only folders the user explicitly approved. Never infer
approval for `C:\DeVelop`, a whole drive, or a newly discovered sibling folder.
When the user approves another project, add one stable virtual name and its
exact native path to `managed-roots.json`; later sign-ins preserve it.

Root names must match `^[a-z0-9][a-z0-9._-]*$`, remain at most 32 characters,
and be unique case-insensitively. A name collision with a different native path
fails closed instead of silently changing authority.

## Failure Classification

| Evidence | Owner | Response |
| --- | --- | --- |
| `404 · tunnel_client_not_connected` | Local app/tunnel | Start the app through the harness and require a new `core tunnel connected` log entry. |
| `FORBIDDEN: This conversation does not support developer MCPs` | Current ChatGPT conversation | Use a normal developer-MCP-capable conversation and attach `@ChatOnSide`. Filesystem changes cannot repair this capability. |
| Local config contains `/kstock`, but the conversation omits it | Connector/conversation snapshot | Refresh the connector or open a new MCP-capable conversation. Do not add a broader filesystem root. |
| Local config lacks an approved managed root | Managed projection | Run the harness, restart the app after active work finishes, and verify the new live root list. |

## Minimum Verification

1. Parse both JSON files; confirm every existing managed path is projected and
   every absent path is reported rather than exposed as a working root.
2. Run the harness twice and confirm the second run is idempotent.
3. Confirm the startup registry entry invokes the harness with `-StartApp`.
4. Confirm a current app process and a new `core tunnel connected` log entry.
5. In ChatGPT, confirm the active conversation exposes `@ChatOnSide` and the
   expected virtual root. This final conversation check cannot be proven from
   local config alone.

Do not interrupt an active connector-owned shell command merely to reload an
unchanged root list. Apply a needed restart only after the command finishes or
the user explicitly chooses to cancel it.
