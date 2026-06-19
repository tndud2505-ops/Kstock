# KIWOM Public Web Site Harness

This folder holds validation and review artifacts for the Cloudflare Pages
public site.

It is intentionally separate from the general harness because this site has its
own launch boundary:

- `public-web` is the public read-only product.
- `KIWOMWEB` remains the operator console.
- public page implementations live under `public-web/src/pages/public/*`
- Public API access is read-only.
- Cloudflare Pages should not expose broker, account, order, Gateway, risk, or
  autotrade controls.

Use the sibling site harness `.harness/sites/kiwom-local-web/` for local
operator-only checks. Use `.harness/validators/validate_web_surface_split.ps1`
when the task touches both surfaces or `ui-shared`.

## Validator

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .harness\sites\kiwom-public-web\validators\validate_public_web_service.ps1
```

Use this before claiming the Pages site is ready for review or launch.

## Folders

- `validators/`: repeatable site checks.
- `reviews/`: UX, launch, and boundary reviews.
- `results/`: saved validation evidence when it is worth keeping.
