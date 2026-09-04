# KIWOM Public Web Site Workbench

This folder holds validation and review artifacts for the Cloudflare Pages
public site.

## Canonical User Entry

사용자가 `사이트`라고 말하면 이 작업공간에서는 배포된 Cloudflare Pages나
`KIWOMWEB`가 아니라, 현재 `public-web` 코드로 다시 빌드한 **배포 전 KSTOCK**을
뜻한다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_kstock_site_harness.ps1
```

- 기본 검토 URL:
  `http://127.0.0.1:4275/methodology?view=loan`
- 루트 원클릭 실행기: `start_kstock_site_harness.bat`
- 하네스 상태 파일: `tmp/kstock_site_harness.json`
- 하네스는 현재 작업공간을 한 번 빌드하고 선택한 브라우저 프로필로 검증하지만
  Cloudflare 배포는 수행하지 않는다.

`start_public_web_app.bat`의 `5174` 개발 서버는 소스 개발용이며, 사용자가
말하는 기본 `사이트` 진입점이 아니다.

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

`scripts/build_public_pages_bundle.ps1` performs the release quality/build
sequence once and seals `dist`. The upload wrapper verifies that seal instead
of rerunning this entire validator.

## Folders

- `validators/`: repeatable site checks.
- `reviews/`: UX, launch, and boundary reviews.
- `results/`: saved validation evidence when it is worth keeping.
