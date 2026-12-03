# S27a: Brand theme from the catalog, app shell and UX copy

Status: done
Milestone: MV (see ADR-0007, ADR-0008)
Depends on: S15b
Human in the loop: yes (approve `npm install @fontsource/montserrat @fontsource/roboto @fontsource/roboto-mono`, and committing 13 brand pictograms; both agreed 2026-12-03)
Size budget: about 650 changed lines of source and tests, one session

## Goal
The app wears the loaded catalog's brand: palette, typefaces, logo, a brand stripe and pictograms. Its existing pages (login, home, catalog, activity, error pages) follow the UX content rules. The solution workspace steps (S27, S27c, S38) then build on a finished shell and shared components.

## Why it matters
The user wants the UI to sit alongside the company's other products. Doing the theme first means the workspace pages are styled once, not twice.

## Read first
- `docs/adr/0008-app-theme-from-catalog.md`, `docs/ux-content-rules.md`.
- `gtm_catalog/brand/visual.yaml`, `fixtures/demo/catalog/brand/visual.yaml` (neutral fallback case), `backend/src/gtm_studio/domain/catalog.py` (`Visual`), `domain/catalog_rules.py` (`_check_brand`), `catalog/source.py`, `services/catalog.py`, `services/ports.py` (`CatalogSource`), `api/routes/catalog.py`, `tests/api/test_auth.py` (open-route allowlist).
- `frontend/src/index.css`, `routes/index.tsx`, `components/AppLayout.tsx`, `pages/*`, `components/ServerErrorPage.tsx`, `ForbiddenPage.tsx`, `src/test/*`, `e2e/helpers.ts`.

## Create / modify
- **Catalog schema:** `Visual.ui: VisualUi` (`gradient: list[str] = []`, `icons: dict[str, str] = {}`).
  - Validator rules: colours are `#RRGGBB`; gradient names are keys of `colors`, and there are 0 or 2–3 of them; font stacks match `^[A-Za-z0-9 ,'"-]+$`; icon slot keys are `[a-z0-9_]+`; logo and icon paths are relative `.svg` or `.png` with no `..`.
  - `check_catalog`: the logo and icon files exist under the root.
- **Real catalog:** add the `ui` block to `gtm_catalog/brand/visual.yaml` and copy 13 pictograms into `gtm_catalog/brand/assets/icons/`. Slots: `welcome` Launch, `solutions` Target, `catalog` Guide, `activity` Analytics_Report, `notes` Notes, `documents` Document, `import` Integration, `generate` Ai, `drafts` Blog, `empty` Search, `error` Caution_Alert, `forbidden` Lock, `success` Verified. `uv run gtm catalog validate` stays at 0 errors, and `brand/visual.yaml` has no issue other than its TODO markers. `--strict` already fails on existing warnings: undefined asset types and missing gold examples.
- **Backend:**
  - `CatalogSource.read_asset(relative_path) -> bytes`, confined to the root (`FileCatalogSource`).
  - `CatalogService.branding_view()` and `branding_file(slot)`.
  - `api/routes/branding.py` (tag `branding`): `GET /api/branding`, `GET /api/branding/logo`, `GET /api/branding/icons/{slot}`, open and read-only, with the headers from ADR-0008.
  - Regenerate `openapi.json` and `schema.d.ts`.
- **Frontend theme:**
  - Install the three `@fontsource` packages: Montserrat 500/600, Roboto 400/500 and italic 400, Roboto Mono 400/500.
  - `index.css`: add font, `success`, `warning`, `brand-accent`, `brand-dark` and `brand-gradient` tokens with neutral defaults, plus heading and eyebrow base styles. Tracking is about -0.02em for headings and 0.025em for eyebrows.
  - `src/theme/branding.ts`: `useBranding`, plus the pure `themeFromBranding`, contrast helpers and `applyTheme`. Applied once from the root route.
- **Shared components:**
  - `BrandLogo` (decorative, at least 65 px wide, with clearspace).
  - `BrandIcon` (`slot` plus a lucide `fallback`; `alt=""`).
  - `PageHeader` (eyebrow, title, description, pictogram, actions).
  - `EmptyState` (pictogram, title, description, action).
- **Shell:** `AppLayout` becomes a full-height left sidebar with the logo at the top, the product name, nav links with lucide icons and an active state in the primary colour, and the user menu with roles at the bottom. A gradient stripe runs along the top of the main area. The skip link stays.
- **Copy pass**, following `docs/ux-content-rules.md`:
  - `LoginPage` becomes a branded card ("Log in", "Log in with SSO", "Log in as", errors as "Could not log in. ..."). The user menu says "Log out".
  - `HomePage`: a welcome header and cards linking to Catalog and Activity with pictograms. Drop the scaffold copy.
  - `NotFoundPage`: "We can't find this page" with links.
  - `ServerErrorPage`, `ForbiddenPage`, and the Catalog and Activity headers use `PageHeader` and `EmptyState`.
  - `lib/time.ts` `formatDateTime` gives "12 Feb 2026, 14:30" for absolute times in the activity feed.
  - `e2e/helpers.ts`: `signInAs` becomes `logInAs`.
- **Docs:** `frontend/CLAUDE.md` (theme tokens, never a hex colour in a component, `BrandIcon`, `PageHeader`, `EmptyState`, copy rules), `backend/CLAUDE.md` (branding routes, open-route list), `gtm_catalog/CLAUDE.md` (the `ui` block) and the root `CLAUDE.md` docs map.

## Interfaces and contracts
```
GET /api/branding (open) -> BrandingResponse
  colors: dict[str, str]            # only #RRGGBB values, keyed by the catalog's colour names
  gradient: list[str]               # resolved hex values, [] when none
  fonts: dict[str, str]             # heading, body, mono when given
  logo_url: str | None              # "/api/branding/logo?v=<hash>"
  icons: dict[str, str]             # slot -> "/api/branding/icons/<slot>?v=<hash>"
GET /api/branding/logo (open)              -> image/svg+xml | image/png, 404 when none
GET /api/branding/icons/{slot} (open)      -> same; slot matches [a-z0-9_]{1,40}, 404 when unknown
```

## Acceptance criteria
- [ ] With the real catalog, the shell shows the logo, the purple primary colour, the brand fonts and pictograms. With the demo catalog it shows the neutral theme with lucide fallbacks and no broken images.
- [ ] No component or CSS file holds a brand hex colour, company name or logo path. Colours come only from tokens.
- [ ] The branding routes need no login, serve files only by slot, and send `nosniff` and the sandbox CSP. A path-like slot is a 404 or 422.
- [ ] The validator rejects a non-hex colour, an unknown gradient name, a font stack with `;` or `{`, an absolute or `..` path, and a missing file.
- [ ] Text on primary, success, warning and danger fills reaches WCAG AA contrast (unit test over the real palette's values).
- [ ] Existing pages follow the copy rules: no "Sign in", "please", "Failed" or "!" in UI strings.
- [ ] `npm run lint`, `typecheck`, `format:check`, `test` and `e2e` pass. `uv run pytest -q`, `ruff`, `pyright` and `lint-imports` pass.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports && uv run gtm catalog validate --path ../gtm_catalog
cd ../frontend && npm run lint && npm run typecheck && npm run format:check && npm run test && npm run e2e
```
Manual check: run `powershell -File scripts/dev.ps1` on the real catalog. The login page shows the logo and brand colours. After logging in, the sidebar, the stripe and the home cards with pictograms are visible. Repeat with `-Catalog fixtures/demo/catalog`: the theme is neutral and nothing is broken.

## Out of scope
- The Solutions pages (S27), the import dialog (S27c) and the draft viewer (S38).
- A dark theme or white logo, a favicon from the logomark (it needs brand-team approval, p12), and Spezia font files.
- Rewriting backend `detail` messages to the copy rules (follow-up). Theming the rendered assets (S39).

## Notes
- **For the reviewer: three open routes are added deliberately** (ADR-0008, `tests/api/test_auth.py` allowlist). They are read-only, by slot only, and return catalog colours and images. File responses carry `nosniff` and a sandboxing CSP. `test_app.py`'s response-model rule now also accepts a route that declares its media types in `responses[200]`, for the two image routes.
- **Deviations:**
  - The UI uses Roboto Regular, not the guide's Roboto Light, for body text (accessibility first, as the UX guide orders).
  - The test harness's server now has two defaults, the empty theme and a healthy `/api/health`. `renderApp` no longer prepends `/api/health`, because that hid a test's own failing handler.
  - `HomePage.test.tsx` moved from a plain fetch mock to MSW and `renderApp`, because the page now reads `me` and the theme.
  - `catalog validate --strict` was already failing on existing warnings (undefined asset types and gold examples), so the card's check is non-strict. `visual.yaml` has no issue besides its TODO markers.
- **Manual check, done with Playwright screenshots against the real catalog:** the login page, home, catalog and 404 show the logo, the purple tokens, Montserrat and Roboto, the purple-to-peach stripe and the pictograms. No image is broken and no request leaves the machine.
- **Follow-ups:**
  - The `welcome` pictogram (`Launch.svg`) reads more like a profile than a rocket at 64 px. Swapping it is a one-line `ui.icons` change.
  - Rewrite backend `detail` strings shown to users to the copy rules (S27 shows upload errors as they are).
  - The `relativeTime` tooltips still say "5 minutes ago", not the guide's "5m ago".
  - `npm install` reported existing `npm audit` advisories, which were not addressed here.
  - The catalog matrix scrolls sideways at 1440 px now that the sidebar is wider.
  - From the review (PASS WITH NITS, nothing blocking):
    - add a symlink-escape test for `resolve_asset` (it may need a skip on Windows without symlink rights);
    - `ForbiddenPage` renders a second `h1` when it appears inside the Activity tab. This was already the case before this step; give it a heading-level prop.
