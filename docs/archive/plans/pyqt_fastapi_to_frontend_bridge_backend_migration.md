# PyQt/FastAPI to Frontend/Bridge/Backend Migration

Date: 2026-04-28

## Goal

Move from the current PyQt desktop-first structure to a split model:

- `frontend/`: user-facing web UI
- `mcp/` or equivalent bridge layer: desktop/browser/Kiwoom boundary
- backend Python services: domain logic, snapshot/query APIs, storage

This document is intentionally conservative. The repo is already changing in parallel, so the migration should preserve working paths until each replacement is proven.

## Current to Target Map

| Current area | Current role | Target area | Migration note |
| --- | --- | --- | --- |
| `app.py` | PyQt process entrypoint, 32-bit runtime guard, Qt startup | bridge runtime entrypoint | Keep as the desktop host until the bridge can own Kiwoom login/session lifecycle. |
| `app/bootstrap/` | composition root for services and pages | bridge composition root | Reuse for wiring, but stop adding new UI-only dependencies here once frontend screens start landing. |
| `ui/` and `domains/*_ui.py` | PyQt widgets/pages | `frontend/` | Treat PyQt pages as the temporary operator UI; migrate page-by-page, not all at once. |
| `kiwoom_client.py` | Kiwoom OpenAPI access, main-thread sensitive | bridge adapter | This should remain on the desktop/bridge side because of the 32-bit COM constraint. |
| `platform/api/api_server.py` and `api_server.py` | HTTP API over snapshot/cache/domain services | backend API | Keep as the first web contract for the frontend; expand before replacing. |
| `domains/`, `shared/` | business logic and models | backend core | This is already the closest thing to the target backend. Keep moving logic here, not into frontend or bridge. |
| `storage/`, `cache/`, `platform/persistence/` | local persistence and snapshot files | backend persistence | Preserve file formats during migration so both PyQt and frontend flows can run together. |
| `mcp/` | browser/CDP automation utilities today | bridge seed | This is the most natural home for frontend-to-desktop orchestration, but do not force all bridge work into current files without a clear contract. |
| `frontend/` | placeholder directories today | target frontend | Safe place to land the new web UI without disturbing current PyQt behavior. |

## Target Shape

### Frontend

- Owns screens, navigation, and presentation state.
- Calls HTTP endpoints for query/read flows first.
- Calls bridge commands only for desktop-bound actions such as Kiwoom login, scan execution, or other main-thread/OpenAPI work.

### Bridge

- Owns the 32-bit desktop process boundary.
- Wraps `kiwoom_client.py`, scan triggers, account/execution triggers, and any browser or MCP automation needed by the web UI.
- Returns stable command/result payloads so the frontend does not import backend Python code directly.

### Backend

- Owns domain rules in `domains/` and shared models/helpers in `shared/`.
- Exposes read/query APIs from `platform/api/api_server.py`.
- Continues writing and reading snapshots/caches used by both old and new surfaces.

## Phased Migration

### Phase 1: Freeze boundaries, not behavior

- Keep `app.py`, `app/bootstrap/`, `ui/`, and `api_server.py` working as-is.
- Treat `platform/api/api_server.py` as the backend HTTP contract for the first frontend screens.
- Start documenting bridge-safe commands around existing flows: connect, scan, analyze, watchlist refresh, account snapshot.

Do not delete yet:

- `app.py`
- `ui/`
- `app/bootstrap/`
- `api_server.py`

### Phase 2: Frontend reads from backend first

- Build initial web pages in `frontend/` for snapshot-driven views such as signals, stock detail, chart summary, watchlist, and metadata.
- Prefer existing HTTP endpoints before inventing new bridge calls.
- Add backend endpoints only when the frontend cannot express a read flow with current snapshot/query APIs.

Do not delete yet:

- PyQt pages that show the same data
- snapshot files in `cache/`
- wrapper entrypoints that existing operators may still launch

### Phase 3: Introduce bridge commands for desktop-only actions

- Put Kiwoom/OpenAPI-sensitive actions behind a bridge API instead of calling PyQt handlers from new UI code.
- Start from existing `MainWindow` actions as the source of truth for command inventory:
  - connect/login
  - start/stop scan
  - analyze single code
  - autotrade refresh/start/stop
  - account snapshot refresh
- Keep the backend responsible for reusable business logic; the bridge should orchestrate, not reimplement scoring/risk/domain rules.

Do not delete yet:

- `MainWindow` handler methods
- `kiwoom_client.py`
- local cache formats used by both desktop and API flows

### Phase 4: Cut over page-by-page

- Replace one operator journey at a time:
  - recommendations/watchlist
  - chart/detail
  - scan control
  - autotrade/account
- After each cutover, verify the frontend path can run without a hidden dependency on a PyQt widget instance.
- Keep PyQt as fallback until the matching frontend + bridge flow is exercised end-to-end.

Do not delete yet:

- any legacy wrapper that still has live imports
- duplicate domain files currently being reorganized by other workstreams
- FastAPI compatibility wrapper `api_server.py`

### Phase 5: Retire legacy surfaces last

- Remove PyQt pages only after their frontend replacements are stable.
- Remove wrapper modules only after imports have converged on the final backend paths.
- Collapse temporary dual paths only after scan, chart, watchlist, and autotrade flows all pass through frontend + bridge + backend.

Delete candidates only after proof:

- `ui/`
- unused wrapper modules in `services/`, `logic/`, `renderers/`, `storage/`
- `api_server.py` compatibility shim
- PyQt-only page wiring in `app/bootstrap/`

## Practical Rules During Migration

- New business rules belong in `domains/` or `shared/`, not in `frontend/` or bridge glue.
- New Kiwoom/OpenAPI calls belong on the bridge side, not in the web frontend.
- New read models for the web should prefer backend HTTP endpoints over direct file access.
- Keep snapshot and watchlist storage backward-compatible until both PyQt and frontend operators stop using them.
- If both old package-style paths and new flat `domains/*_application.py` style paths are present, do not remove either set until the import direction is settled by the owning code changes.

## Exit Criteria

The old PyQt-first structure is safe to retire only when all of the following are true:

- the frontend can perform daily operator workflows without opening a PyQt page
- bridge commands fully cover Kiwoom-bound actions
- backend APIs cover the frontend's read/query needs
- snapshot/watchlist/event persistence works for the new flow
- no production path depends on legacy wrappers only
