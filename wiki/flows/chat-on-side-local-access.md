# Chat On Side Local Access

Chat On Side access crosses three independent boundaries:

1. The local approved-root list decides which folders the connector may use.
2. The local tunnel decides whether ChatGPT can reach this workstation.
3. The active ChatGPT conversation decides whether developer MCP calls are
   supported and which connector snapshot it sees.

This distinction explains why adding `/kstock` again cannot repair
`This conversation does not support developer MCPs`, and why a connected tunnel
does not prove that an older conversation has refreshed its connector snapshot.

The workstation preserves the user's explicitly approved roots through a
managed startup projection. It does not approve every folder under
`C:\DeVelop`; a future folder joins the projection only after explicit user
approval.

For the owner files, recovery procedure, evidence classification, and current
managed aliases, read
[`docs/process/chat-on-side-local-access.md`](../../docs/process/chat-on-side-local-access.md).
