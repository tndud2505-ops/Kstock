# Public Pages Monetization Design

Date: 2026-06-12
Branch: `web-service`
Scope: `public-web`, `ui-shared`, public read-only product positioning on Cloudflare Pages

## Goal

Turn the existing read-only public product into a Pages-friendly web service
that can be monetized without exposing autotrade, account, order, gateway, or
operator-only controls.

The target product is not a trading console. It is a public stock research
surface that sells better visibility, deeper filtering, and fuller research
access.

## Product Decision

We will use the recommended model:

- free preview + locked full access
- no public autotrade
- no public account or order features
- Pages-ready static frontend talking to the existing read-only public API

This means the public UI should feel like a product someone can subscribe to,
not like an internal dashboard accidentally made public.

## Approaches Considered

### 1. Free preview + locked full board + upgrade prompts

Recommended.

Why:

- fits Cloudflare Pages static delivery well
- does not require full user auth before product-market validation
- easiest way to show real value from live public data
- keeps the public boundary read-only and low risk
- lets the current scanner and long-term pages become monetizable with mostly
  UI/IA work first

Tradeoff:

- subscription enforcement is initially UX-level unless paired with auth later
- early version is best for validation/demo/manual sales rather than strict
  entitlement enforcement

### 2. Free signup required before any meaningful use

Not chosen for first pass.

Why not now:

- adds auth/account system work before value presentation is polished
- higher friction on first visit
- more backend/state work than needed for the current Pages stage

### 3. Marketing landing page first, product behind CTA second

Not chosen for first pass.

Why not now:

- weakens the current advantage, which is that we already have a usable
  read-only product surface
- the user asked to build the actual website/product for Pages, not only a
  marketing shell

## Product Positioning

The public site should present two clear products:

1. Recommendation Search
2. Long-Term Analyzer

Both are read-only research tools.

The public promise is:

- faster discovery
- cleaner ranking
- better review flow
- chart-supported inspection
- research-only confidence layer

The public site must not imply:

- guaranteed returns
- direct investment advice
- auto-execution
- brokerage linkage

## Information Architecture

Primary navigation:

- Scanner
- Long-term
- Pricing

Secondary actions:

- Upgrade
- View sample results

Optional later:

- Sign in

Not in public nav:

- autotrade
- account
- order
- gateway
- lab/operator tools

## Page Strategy

### 1. Scanner page

Purpose:

- act as the highest-conversion entry page
- show that there is real, sortable, multi-factor market coverage
- expose enough value for trust
- withhold enough depth to justify upgrade

Free surface:

- top summary metrics
- search
- limited filtering
- first N rows visible
- stock detail drill-in
- public-safe scores and labels

Locked surface:

- full ranked table beyond preview rows
- advanced filters
- saved views/watch buckets
- more sort combinations
- deeper historical snapshot context

UI direction:

- less "internal tool"
- more "research product"
- open layout, strong table, clear upgrade rail
- one persistent value strip above or beside results
- locked rows visually present but unavailable, with clear rationale

### 2. Long-term page

Purpose:

- feel premium and slower, more analytical
- sell depth of research rather than speed

Free surface:

- top candidate preview
- industry taxonomy preview
- evidence counts
- theme map preview

Locked surface:

- full candidate lists
- expanded research notes and deeper sections
- more theme and industry detail
- fuller evidence breakdown

UI direction:

- calmer than scanner
- stronger editorial/research feel
- still product-like, not blog-like

### 3. Stock detail page

Purpose:

- trust builder
- conversion support page
- show how one symbol is analyzed

Free surface:

- score summary
- chart with period switch
- signal reasons preview

Locked surface:

- deeper reason stack
- richer chart context/history
- comparative review modules

UI direction:

- inspection-first
- chart prominent
- upgrade CTA tied to deeper review access, not generic marketing copy

### 4. Pricing page

Purpose:

- make monetization explicit and simple
- explain free vs paid differences using product capability language

Initial plan presentation:

- Free
- Pro

Free:

- preview boards
- limited visible rows
- stock detail preview
- delayed or reduced breadth access

Pro:

- full scanner access
- full long-term board
- premium filters and expanded views
- deeper chart/research visibility

This page can be mostly static in the first pass.

## UX Monetization Rules

Upgrade prompts should appear:

- after preview rows end
- beside locked filters
- within long-term deeper sections
- on stock detail after the free summary

Upgrade prompts should not:

- block the first useful interaction
- spam every panel
- read like generic SaaS filler

The lock model should feel like:

- "you can already use this"
- "you pay to go deeper"

not:

- "you cannot do anything unless you pay"

## Pages Constraints

The site must stay compatible with Cloudflare Pages static deployment.

That means first-pass monetization should assume:

- static frontend
- read-only API calls only
- no server-rendered entitlement logic inside Pages
- no operator-session dependence in the browser

Therefore first pass gating will be UI-level and product-level:

- preview counts
- locked sections
- clear upgrade plan messaging

Strict paid enforcement can be added later with:

- auth
- payment
- token/session-backed entitlements
- gated API responses

But that is not required for the first monetizable product presentation pass.

## UI Changes Required

### Global shell

Change from current developer-facing shell:

- remove explanatory "read-only boundary" tone from the hero/header
- replace with product value language
- keep the safety boundary, but move it to restrained disclaimer placement
- add pricing entry point and stronger upgrade CTA

### Content model

Introduce reusable monetization UI primitives:

- upgrade rail
- locked section state
- preview cap badge
- plan comparison block
- inline "full access" CTA row

These should live in `ui-shared` if reusable across pages.

### Tone

Scanner:

- sharper, higher tempo

Long-term:

- calmer, richer, more deliberate

Stock detail:

- focused inspection

Pricing:

- short, direct, product-led

## Data and Gating Model

First pass should use a front-end entitlement config only.

Example public plan model:

- `free`
- `pro`

And per-surface gates such as:

- max visible scanner rows
- locked long-term sections
- detail reason limit
- advanced filter disabled flags

This keeps the implementation simple while making the UI structurally ready for
future real entitlements.

## Implementation Plan Shape

Expected implementation slices:

1. Public shell repositioning
2. Shared monetization/gating components
3. Scanner conversion-focused redesign
4. Long-term research-product redesign
5. Stock detail upgrade path polish
6. Pricing page
7. Pages build verification

## Testing and Verification

Verification must prove:

- Pages build still works
- routes still resolve
- scanner, long-term, and stock detail flows still render from public API
- monetization UI is visually coherent on desktop and mobile
- no operator-only language or controls leaked into public surfaces

Evidence required before implementation is called complete:

- `public-web` build passes
- rendered browser review on desktop and mobile
- main pages verified
- pricing route verified
- public-safe boundary preserved

## Risks

### Risk: feels too much like an internal dashboard

Mitigation:

- rework shell, hero, CTA hierarchy, and locked states around product value

### Risk: feels like marketing with no usable product

Mitigation:

- keep real table/board/chart value in the first viewport and core flow

### Risk: monetization is fake because enforcement is not backend-backed yet

Mitigation:

- be honest that first pass is product packaging and conversion UX
- keep the structure ready for real entitlements later

### Risk: public surface drifts too close to recommendation/advice tone

Mitigation:

- keep wording in terms of scores, signals, review, candidates, and research
- avoid guaranteed or directive phrasing

## Recommended Next Build

Implement the first pass as:

- product-positioned public shell
- scanner with preview rows + locked continuation
- long-term page with preview/deeper locked sections
- stock detail with free summary and deeper lock
- pricing page wired into header and inline CTAs

This is the fastest path to a Pages-deployable public product that looks
intentional, supports monetization, and still respects the public read-only
boundary.
