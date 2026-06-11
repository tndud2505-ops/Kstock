# KIWOM Public Web

Static public website for the read-only scanner, stock detail, and long-term
research surface.

## What this is

- frontend only
- safe for public hosting
- no account, order, gateway, or autotrade controls
- expects a separate hosted public API

## Local build

```bash
npm run build
```

Build output:

```text
dist/
```

## Cloudflare Pages

Recommended settings:

- Framework preset: `Vite`
- Build command: `npm run build`
- Build output directory: `dist`

Required environment variable:

```text
VITE_API_BASE=https://your-public-api.example.com
```

Notes:

- SPA fallback is already included through `public/_redirects`
- cache headers are included through `public/_headers`
- the public API must stay read-only and separate from operator endpoints

## Example deploy command

```bash
npx wrangler pages deploy dist --project-name kiwom-public-web
```

Use that only after the Cloudflare Pages project already exists and
`VITE_API_BASE` points at the hosted public API.
