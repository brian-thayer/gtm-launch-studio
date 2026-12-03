# ADR-0008: The app's own theme comes from the catalog's visual identity

- Status: accepted (2026-12-03)
- Amends: ADR-0002 (three more open routes, all read-only), ADR-0005 (an optional `ui` block in `brand/visual.yaml`), ADR-0007 (S27 is split into S27a, S27, S27c and S38).

## Context
The UI should look like the company's other products: its palette, typefaces, logo and pictograms, and its UX content style guide. Invariant 7 keeps company and product names, and other brand material, out of code. The catalog's `brand/visual.yaml` already holds the palette (with semantic roles), the font stacks and the logo, for the renderers (S39). The frontend's placeholder theme was written for this swap: every colour is a CSS variable (`frontend/src/index.css`).

The login page needs the theme before anyone signs in, so it can't read the catalog through `catalog:read`. The 453 brand pictograms are 500×500 gradient graphics, too detailed for 16 px controls. The brand typeface (Spezia) is licensed, and no web font files were supplied. The e2e test must fail if any request leaves the machine, so fonts can't come from a CDN.

## Decision
- **One source.** The app's theme is the loaded catalog's `brand/visual.yaml`. Code holds no brand colours, logo or name. A catalog without one (the demo catalog, `catalog_min`) gives the neutral placeholder theme, so tests and e2e stay brand-free.
- **`visual.yaml` gains an optional `ui` block.** `ui.gradient` lists 2 or 3 colour names from `colors` for the thin brand stripe. `ui.icons` maps a UI slot (`[a-z0-9_]+`, for example `documents`, `empty`, `error`) to a pictogram file under the catalog folder. Slot names are UI vocabulary, not GTM taxonomy. The validator checks that colours are `#RRGGBB`, that gradient names exist, that font stacks hold only safe characters, and that logo and icon paths are relative `.svg` or `.png` files inside the folder. `catalog/source.py` checks that the files exist.
- **Three open, read-only routes:**
  - `GET /api/branding`: the colours, gradient, font stacks, and URLs for the logo and each icon slot. With no catalog loaded, it returns empty values.
  - `GET /api/branding/logo` and `GET /api/branding/icons/{slot}`: the files. They are served by slot, never by path. They are sent as `image/svg+xml` or `image/png` with `X-Content-Type-Options: nosniff` and `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; sandbox`, so an SVG opened directly can't run script in the app's origin. URLs carry `?v=<catalog version_hash>` so a reload busts the cache.

  They hold nothing about users or solutions. They join the allowlist in `tests/api/test_auth.py`. Every other route still needs `current_actor`.
- **The frontend maps roles to tokens.** `src/theme/branding.ts` turns the palette's role names (`primary`, `accent`, `text`, `text_muted`, `background`, `surface`, `border`, `success`, `warning`, `danger`, `dark`) into the shadcn CSS variables at start-up. Unknown names are ignored. The app is a light theme (the logo is supplied in black only), so a role is applied only when it keeps the contrast the slot needs. A dark `surface`, such as the demo catalog's slide colours, is skipped. Text on a coloured fill is black or white, whichever has the higher WCAG contrast. This is presentation only: no business rule moves to the frontend.
- **Fonts.** The frontend bundles the guide's fallbacks for the licensed typeface: Montserrat (headings), Roboto (body) and Roboto Mono (eyebrows, CTAs). They are self-hosted through `@fontsource`. The catalog's font stacks name Spezia first, so it is used wherever it is installed. Body text uses Roboto Regular rather than the guide's Light, because the UX guide puts accessibility first and Light is hard to read at UI sizes.
- **Icons.** Brand pictograms are used at 32 px and larger (page headers, empty states, home cards) and are always decorative (`alt=""`). Small controls keep `lucide-react`, tinted with the theme. A slot the catalog doesn't map falls back to a lucide icon, so the UI never depends on a pictogram existing. A curated set of 13 pictograms is committed under `gtm_catalog/brand/assets/icons/` (the user agreed, 2026-12-03). The rest stay in the git-ignored sources.
- **Copy.** UI text follows `docs/ux-content-rules.md`, a committed summary of the UX Content Style Guide. For example, "Log in", not "Sign in".
- **Steps.** The original S27 card (workspace, import preview and draft viewer) was already at its size budget, so it is split into four steps:
  - S27a: theme, app shell and the copy pass on existing pages;
  - S27: solutions list and workspace (context, tier, plan, Generate with progress);
  - S27c: the Aha! import preview;
  - S38: the draft viewer, the end-to-end flow and checkpoint 3.

## Consequences
- A catalog reload re-themes the app on the next page load, with no frontend build. Changing brands is a catalog change, reviewed like any other.
- On first load the page renders with the neutral tokens until `/api/branding` answers, which is one local request. Acceptable for an internal tool. A server-rendered theme can come with hosting if the flash matters.
- The renderers (S39) can read the same `ui.icons` and gradient, or ignore them.
- The guide's white logo for dark backgrounds isn't supplied, which rules out a dark shell for now (a `visual.yaml` TODO).
