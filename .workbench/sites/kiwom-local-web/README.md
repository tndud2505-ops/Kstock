# kiwom-local-web

Validation surface for the private `KIWOMWEB` trading-engine console.

## Boundary

- The only active local route is `/autotrade`.
- `AutoTradePage.tsx` owns the short-term engine console.
- `LongTermEnginePanel.tsx` supplies the embedded long-term engine lane.
- Unknown local paths redirect to `/autotrade`.
- Public scanner, anomaly, RS, simulation, long-term research, methodology, and
  stock-detail routes live only in `public-web`.
- Broker, order, risk, Gateway, and engine controls never move into public
  shared components.

## Use

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-local-web\validators\validate_local_web_service.ps1
```

Use `.workbench\validators\validate_web_surface_split.ps1` when a change also
touches the public/private import boundary.
