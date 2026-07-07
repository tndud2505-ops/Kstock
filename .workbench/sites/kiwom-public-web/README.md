# KIWOM Public Web Site Workbench

This folder holds validation and review artifacts for the Cloudflare Pages
public site.

It is intentionally separate from the general workbench layer because this site
has its own launch boundary:

- `public-web` is the public read-only product.
- `KIWOMWEB` remains the operator console.
- public page implementations live under `public-web/src/pages/public/*`
- Public API access is read-only.
- Cloudflare Pages should not expose broker, account, order, Gateway, risk, or
  autotrade controls.

Use the sibling site workbench `.workbench/sites/kiwom-local-web/` for local
operator-only checks. Use `.workbench/validators/validate_web_surface_split.ps1`
when the task touches both surfaces or `ui-shared`.

## Validator

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1
```

Use this before claiming the Pages site is ready for review or launch.

The validator now also acts as the public AdSense ownership contract gate. It
fails when any of these drift:

- `public-web/index.html` meta tag `google-adsense-account`
- `public-web/index.html` AdSense script client id
- `public-web/public/ads.txt` publisher line

`scripts/deploy_public_pages_bundle.ps1` runs this validator before every Pages
deploy and aborts the deploy when the contract fails.

## Folders

- `validators/`: repeatable site checks.
- `reviews/`: UX, launch, and boundary reviews.
- `results/`: saved validation evidence when it is worth keeping.
