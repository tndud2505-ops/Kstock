# kiwom-local-web

Local operator web validator surface for `KIWOMWEB`.

Use this site folder for checks that belong to the local operator console and
should stay separate from the public read-only site validator.

## Boundary

- `KIWOMWEB` is the local operator app.
- public-safe read pages live under `KIWOMWEB/src/pages/public-safe/*`.
- the active public-safe route set includes `/scanner`, `/anomaly`,
  `/simulation`, `/rs`, `/longterm`, `/longterm/:industry`, and
  `/stocks/:code`.
- key public-safe files include `ScanPage.tsx`, `AnomalyPage.tsx`,
  `SimulationPage.tsx`, `RsLeaderboardPage.tsx`, `LongTermPage.tsx`, and
  `StockDetailPage.tsx`.
- operator-only pages live under `KIWOMWEB/src/pages/operator/*`.
- operator-only pages may reuse the same shell language through local shared
  presentation primitives, but that does not claim the same component tree or
  content parity as public-web.
- `ui-shared` is allowed only for read-only public-safe UI such as scanner,
  anomaly, RS, simulation, long-term, and stock-detail surfaces.
- broker, order, risk, Gateway, and autotrade execution controls stay outside
  `ui-shared`.

## Use

- local-only validator:
  `powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-local-web\validators\validate_local_web_service.ps1`
- cross-surface validator:
  `powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\validators\validate_web_surface_split.ps1`

## Folders

- `validators/`: repeatable local operator checks.
- `reviews/`: saved operator UX/boundary reviews when they are worth keeping.
- `results/`: saved validation evidence when it is worth keeping.
