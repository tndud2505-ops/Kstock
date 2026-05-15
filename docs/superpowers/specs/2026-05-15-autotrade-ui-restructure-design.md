# AutoTrade UI Restructure Design

Date: 2026-05-15
Area: `KIWOMWEB/src/pages/AutoTradePage.tsx`

## Goal

Restructure the AutoTrade page so the first thing users perceive is the current operating state, not a pile of cards. The page should feel like an operator console with a clear status strip, a secondary setup area, and data-first working surfaces.

## Problem Summary

The current page already has a large panel container, but many inner regions are also rendered as visually heavy cards. This causes three UX problems:

1. Status, account preparation, and engine control all compete for first attention.
2. Structural regions are over-boxed, so the screen reads like repeated rounded rectangles rather than one operating surface.
3. Account preparation is always expanded with nearly the same visual weight as the main system status, even when the account is already ready.

## Design Direction

Use a flatter layout hierarchy guided by `ui-layout-no-card-overuse`:

- Make the top area a compact status strip rather than six equal cards.
- Keep account preparation available, but demote it to a secondary support section.
- Preserve data-heavy panes for watch/recommendation/positions/orders, but let tables and tabs define structure more than card chrome.
- Keep engine control visible, while collapsing detailed readiness explanations behind disclosure by default.

## Information Hierarchy

### 1. Primary: operating state

The top of the page should immediately answer:

- Is login connected?
- Is the account ready?
- Is cash available?
- Does scan data need refresh?
- Is the engine running?
- Can real trading start?

These items should be displayed as compact status pills or bands with short labels, short values, and one-line support text. Normal states should use calm neutral or positive treatment. Only warning and blocking states should attract stronger color attention.

### 2. Secondary: account preparation

Account preparation remains important, but it should not dominate the page when the system is already ready. This section should behave like a support rail for setup and recovery:

- show a concise readiness summary
- show the two credential inputs
- show the primary account actions
- reduce visual weight versus the top status strip
- allow detailed or exceptional messaging to be present without acting like a major hero block

### 3. Tertiary: operating workspace

The working area should continue to focus on:

- watch board and recommendations
- positions and orders
- start/stop control
- readiness details only when needed

This area should read as an operator workspace, not a collection of marketing cards.

## Layout Changes

### Top status area

Replace the current oversized readiness card row with a denser horizontal strip:

- keep six status items
- reduce height significantly
- reduce radius and shadows
- allow one-line supporting detail
- align the strip visually with the command bar above it

The target feel is closer to a console status bar than a metric dashboard.

### Account preparation section

Restructure the current three-column account area into a flatter support section:

- summary block on the left
- account hint and password form in the center
- action stack on the right
- lighter borders and backgrounds than current cards
- no nested "card inside card inside panel" feeling

When the account is already ready, the section should still exist but feel subdued. When there are warnings or blockers, those messages can surface inline inside this section.

### Main operator area

Keep the current split between main data and side controls, but simplify container treatment:

- retain tabs and tables as the dominant structure
- reduce decorative framing around panes
- keep the right-side engine control visible
- move verbose readiness explanations into disclosure content

## Component Impact

### `AutoTradePage.tsx`

This file remains the main implementation target. Changes will mostly be structural class changes and rendering hierarchy adjustments, not business-logic changes.

### Shared components

No component API change is required for `Panel` or `StatusBadge` unless a very small class-level refinement becomes useful. The main improvement should come from page composition and CSS, not from new abstraction for its own sake.

### Styles

Most work will happen in `src/styles/global.css`:

- flatten panel styling in autotrade-specific sections
- reduce radius/shadow intensity in status and support sections
- rebalance spacing between summary, support, and workspace
- improve mobile stacking so dense strips become readable vertical groups

## Data Flow

No API or state contract changes are planned. Existing derived state such as `topReadinessItems`, `readinessRows`, and `controlSurface` remains intact. The redesign is presentation-oriented.

## Error Handling And States

- Warning and blocked states must remain obvious, especially for real-trading readiness.
- When account or summary data fails to load, the fallback message must remain visible.
- Simulation server warnings must stay prominent enough to prevent accidental misread.
- Disabled action reasons should still be surfaced, but not dominate the page when everything is healthy.

## Testing Strategy

### Functional

- verify status refresh buttons still work
- verify account actions still render enabled/disabled states correctly
- verify real-trading start gating still shows correct warning copy
- verify tab switching for watch/recommendation and positions/orders still works

### Visual

- check desktop spacing and hierarchy on the AutoTrade page
- check tablet/mobile stacking of the top strip and account support section
- confirm warning and danger states remain clearly distinguishable
- confirm the page feels flatter and less card-heavy than before

## Out Of Scope

- changing account/auth business rules
- changing autotrade control logic
- changing query contracts or backend APIs
- redesigning unrelated scan/detail pages

## Recommended Implementation Sequence

1. Simplify the top status strip markup and styling.
2. Flatten the account preparation section and reduce its visual dominance.
3. Lighten workspace pane chrome and tighten spacing.
4. Run visual and functional verification on the AutoTrade page.
