# KIWOM Public Web Site Harness

This folder holds validation and review artifacts for the Cloudflare Pages
public site.

It is intentionally separate from the general harness because this site has its
own launch boundary:

- `public-web` is the public read-only product.
- `KIWOMWEB` remains the operator console.
- Public API access is read-only.
- Cloudflare Pages should not expose broker, account, order, Gateway, risk, or
  autotrade controls.

## Validator

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .harness\sites\kiwom-public-web\validators\validate_public_web_service.ps1
```

Use this before claiming the Pages site is ready for review or launch.

## Folders

- `validators/`: repeatable site checks.
- `reviews/`: UX, launch, and boundary reviews.
- `results/`: saved validation evidence when it is worth keeping.

