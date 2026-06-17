# Public Web Validators

Validators here are site-specific. They should answer whether `public-web` is
still a safe, read-only public Pages product.

The first validator checks:

- required public web files exist
- Pages config exists and points at `dist`
- public routes avoid operator-only destinations
- public API clients do not import or call account/order/Gateway/autotrade APIs

