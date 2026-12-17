# S46d: Board layout build

Status: done (2026-12-17)
Milestone: ML
Depends on: S46c, S46b
Human in the loop: no
Size budget: one session, about 700 to 1,000 changed lines. Build in the order under **Create / modify** and commit the grid (part 1) before the summary (part 2) if the session runs long: the grid needs no API change, so it ships alone.

## Goal
Build the launch board the user picked in S46c: **option A, the compact matrix, with option B's two summary cards above it.** The grid shrinks from 2,458 px to about 936 px, so a launch's assets fit in the 976 px content area at 1280 px with no sideways scroll, and a launch summary says where the launch stands and who needs to act.

## Why it matters
Checkpoint L2: the board needed too much horizontal scrolling to see each solution's required assets. S46c measured the cause: the status text in each cell does not wrap, so every column is 146 px, and the demo launch's 15 columns need 2,458 px (a 1,920 px screen does not help: the content area is capped at 1,088 px). The mockups are the spec: open `docs/design/board/a-compact-matrix.html` in a browser at 1280 px.

## Read first
- `docs/plan/steps/S46c-board-layout-design.md` (the measurement, the pick, the reasons) and `docs/design/board/a-compact-matrix.html` with `board.css` (the layout to build; the page's own panels list its behaviour, the keyboard and screen-reader notes and what changes). `index.html` has the side-by-side verdict and the assumptions. `b-review-queue.html` is the source of the summary cards only; the rest of B and all of C are not built.
- `docs/plan/steps/S46b-orientation-approvers-files.md` (the approver and file-type fields on the columns).
- `docs/ux-content-rules.md` (sentence case, no directional words such as "on the left").
- `frontend/CLAUDE.md`, the "Launch board" and "Freshness in the app" bullets (what the board must keep) and `backend/CLAUDE.md`, "Launch board, readiness and launch-wide generate" (the read model and the **constant-query rule**).
- `frontend/src/components/launches/BoardTab.tsx`, `BoardTab.test.tsx`, `BoardPolling.test.tsx`, `lib/board.ts`, `lib/freshness.ts`, `lib/approvers.ts`, `WhoApprovesWhat.tsx`, `ReadinessBar.tsx`, `DraftMissingDialog.tsx`, `UpdateDraftsDialog.tsx`.
- `backend/src/gtm_studio/domain/readiness.py`, `services/board.py`, `api/schemas/board.py`, `tests/unit/test_readiness.py`, `tests/service/test_board.py`, `tests/api/test_board_api.py`.
- `frontend/e2e/freshness.spec.ts`, `launch-team.spec.ts`, `launches.spec.ts` and `review.spec.ts`: each finds the grid with `getByRole("table", { name: "Launch board" })` and reads status text from the cells.

## Create / modify

### Part 1: the grid (no API change)
Rebuild the grid in `BoardTab.tsx` (split it into components under `components/launches/` as it grows: for example `BoardMatrix.tsx`, `BoardCellButton.tsx`, `BoardCellCard.tsx`) from the API as it is. Every label, count, status and approver is the API's; the UI computes none.
- **Columns.** A group header per approver role (`column.approver_roles`; a column that two roles share goes under the first and its header and card say "also {other role}", as `WhoApprovesWhat` does), in the API's column order inside each group. The role the signed-in person holds (`me.role_info`) carries a "You" badge. A column with no approver (an asset type that is not defined yet, or has left the catalog) goes in a last group, "Not defined yet". The asset name is rotated and may take two lines; a row above the cells shows the file type (`primary_format_label`) and the foundation and external-audience marks, which also carry text for a screen reader. `<thead>` is sticky at the top of the page so the headers stay in view in a long launch. **Check it works:** the shared `Table` (`components/ui/table.tsx`) wraps the `<table>` in a `div` with `overflow-x-auto`, and `position: sticky` then sticks to that div, not to the page. Use a plain `<table>` for the board (or a wrapper with no overflow, which is fine once the grid fits), and test it in the browser by scrolling the 76-solution launch.
- **More than 15 columns is a case to build, not a risk to note.** The columns are the union of every solution's plan, and each trigger adds its assets for every tier (S46c's measurement: `onboarding_guide` for a workflow change, and `internal_launch_video` for T1 if opted in; the catalog also has 10 asset keys with no folder yet, which show as "Not available"). So a launch with a few trigger flags passes 15 columns today. The build must: **(1)** make the cell 44 px up to 15 columns and **40 px from the 16th** (the chip is 30 px, so it still fits; 17 columns are 32 + 244 + 17 x 40 = 956 px, inside 976); **(2)** fold the "Not defined yet" group, which holds only "Not available" cells with nothing to act on, behind a toggle button on its header (collapsed by default, `aria-expanded`, text "Not defined yet" and the count of columns taken from the API's list, no cell drawn while it is closed); open, the grid may scroll sideways inside its own container (the sticky header then sticks to that container: acceptable for an opt-in view). **(3)** Test with 16 and 17 defined columns and with the group open and closed. This is the assistant's proposal for the width, not something the user chose; the user may prefer a column set per tier (a T3 plans 3 assets, a T2 plans 5), which is the alternative.
- **Cells.** A 44 px icon cell per plan item, one icon per status from `CELL_STATUS` on a tinted chip (the tints and 16:1 to 6:1 contrast are in `board.css`; measured in S46c). Severity is one to three dots (minor, moderate, major) next to the icon, and a deferred cell has the pause icon, as today. A cell where `can_review` is true has an outline. A position outside the solution's plan is a "-" with screen-reader text "Not in this solution's plan" (today's "(None)"). A cell is a link to the draft, or to the Plan tab where there is no draft, exactly as today. **A status is never colour alone**: icon, shape and the accessible name carry it.
- **Cell accessible name and title** from the API: the asset, its file type, the status (`label`) with severity and deferred, who drafted or reviewed it and when, who approves it, and "You can review it" when `can_review`. `cellDescription` in `lib/board.ts` is the starting point; keep every fact it names today.
- **Hover and focus card** with the full words (the same text as the accessible name, laid out as in the mockup). Render it through a portal: a child of the scrolling table is clipped. It shows on hover and on keyboard focus, hides on Esc and when focus or the pointer leaves, and stays open while the pointer is over the card (WCAG 1.4.13: dismissible, hoverable, persistent). Do not use `title` as the only source of the words.
- **Rows.** Two lines per solution: the name (link to the solution), then the tier, the Aha! reference and the "Changed in the last import" badge. Rows are grouped under a tier heading (`row.tier_label`; "No tier set" last, in the API's row order otherwise) that collapses with a button (`aria-expanded`, `aria-controls`); the heading shows the solution count. Collapsed state is in the page only. The row tick means **a solution**, and a tick on a column header means an asset: "Draft missing assets" and "Update drafts" take solutions x assets (`solution_ids` x `asset_keys`, a cross product, as today). The "Assets to draft" disclosure and both dialogs are unchanged. Do not add per-asset selection of single cells: the requests cannot say it.
- **Key.** A key line under the toolbar for what the cells show beyond the summary's status list (part 2): deferred, not available, severity dots, the outline, the dash, the foundation and the external-audience marks. Until part 2 lands the key lists every status too.
- **Filters.** Replace the row of status chips with **one labelled "Status" select** that keeps the API's counts in its options ("Ready for review (7)"), with an "All" option; the Deferred option appears only while a cell is deferred, with no count (unchanged: the API gives none). Keep search, "Filter by severity" (once a draft is stale), "Ready for my review: n" (`aria-pressed`) and "Draft missing assets" / "Update drafts". "Who approves what" now starts **closed**. A cell the filter hides is dimmed or its row hidden exactly as today (read `cellFilter`); do not change what a filter means.
- **Filters in the URL.** Keep the board's filters (status, severity, my review, search, and the collapsed tiers if cheap) in the route's search params (`validateSearch` on `/launches/$launchId` already drops unknown values: extend it), so coming back from a solution through the S46b breadcrumb restores them. Unknown or invalid values fall back to no filter.
- **Keep:** polling while a cell is drafting (`useBoard`), links to the draft or the plan, the "Changed in the last import" badge, the dialogs' behaviour and the full accessible names.
- **Not in this slice:** arrow-key roving focus inside the grid (Tab visits each cell link; add a "Skip the board" link before the grid so a keyboard user can pass 76 rows). Put it in Notes as a follow-up.

### Part 2: the summary above the grid (additive API change)
- **Backend** (additive; no endpoint, permission or audit change). `BoardResponse` gains `by_tier` and `by_role` (not `ReadinessResponse`: the launches list uses that and stays light):
  - `by_tier: list[TierSummaryResponse]`: `tier_key` (null for no tier set), `tier_label`, `solutions` (the count of rows) and a `ReadinessResponse` over that tier's cells (`ready_for_my_review` included). Tiers in the catalog's order, "no tier set" last, only tiers that have a solution.
  - `by_role: list[RoleSummaryResponse]`: `role` (`RoleRefResponse`) and a `ReadinessResponse` over the cells of the columns that list that role in `approver_roles`. **A cell two roles can approve counts under each**, so the rows can add up to more than the launch's total; the summary's text says so in one sentence. Columns with no approver are not in any row. Roles in the order the columns first name them.
  - Compute in `domain/readiness.py` with the existing `summarize` (pure); group in `services/board.py` from the rows and columns already loaded. **Add no query, and no query per tier or role:** `test_the_board_runs_the_same_queries_for_3_solutions_as_for_12` must still pass, and add one test that the count does not grow with tiers or roles.
  - Regenerate the API client: `uv run gtm openapi > ../frontend/openapi.json`, then `npm run gen:api`, and commit both files with the change (the contract test fails on drift). Update `backend/CLAUDE.md` (the board bullets) and `frontend/CLAUDE.md`.
- **Frontend.** A `<details open>` above the toolbar (summary text "Launch summary") with two cards, as in the mockup:
  - **"Where the launch stands"**: today's `ReadinessBar` content (headline "n/m assets done", the bar, the status list with an icon chip and "{label}: {count}" per status; the list doubles as the key to the icons) and a "Progress by tier" table (tier, solutions, done/plannable and a bar), all from `by_tier`.
  - **"Who needs to act"**: a role x status table from `by_role` (the role's label, a "You" badge for a role the signed-in person holds, one column per status the API lists, hiding a status that is zero for the whole launch), and a link "Waiting for your review: n" (n is `summary.ready_for_my_review`; the link turns on the "Ready for my review" filter and shows only while n is above 0). The UI **sums nothing**: the mockup merges "Needs update" with "Approved, needs update" to fit, and the build shows one column per API status instead. Name the table ("Assets by approver role and status") and give every header cell a scope.
  - The summary is inside the Board tab only. Home's launch cards keep `ReadinessBar` unchanged.

## Interfaces and contracts
- **Frontend contracts:** the board query, the generate and update requests and the routes are unchanged. New: search params on the launch route (names to choose, for example `status`, `severity`, `mine`, `q`; keep `tab`).
- **API (part 2 only):** `BoardResponse.by_tier` and `BoardResponse.by_role` as above, response models named `Board...` or `...Summary...` so the OpenAPI schema names stay unique (see `backend/CLAUDE.md`).
- **Layering:** the grouping is domain and service code. The frontend renders the lists as sent.
- **Colours:** a status keeps its theme token. If any status colour or tint changes, run the dataviz validator again (see the S38b note in `frontend/CLAUDE.md`) and record the result.

## Acceptance criteria
- [x] At 1280 px the demo launch `R1.2099` on the real catalog (`gtm_catalog/`, 15 columns) shows its whole grid with **no horizontal scroll** (measured in headless Edge: the table is no wider than its container), and at 1920 px as well. A T1 solution's 14 assets are visible together. **A launch whose solutions plan 16 or 17 defined columns also fits at 1280 px**, with the "Not defined yet" group closed.
- [x] A generated 76-solution launch (8 T1, 22 T2, 46 T3; build it in a test or an e2e helper, not as a committed fixture file) renders, filters and ticks correctly, with the grid about 4,440 px tall rather than 7,227 px; tiers collapse and the headers stay in view.
- [x] Every status, severity, deferred and not-available cell has an icon and an accessible name with the status in words; no status is told by colour alone; the focus card shows on keyboard focus and closes on Esc.
- [x] Every board behaviour has a test that still passes or a replacement: the filters (one Status select with the API's counts, severity, Deferred, search, Ready for my review), "Draft missing assets", "Update drafts" and their ticks, polling while a cell is drafting, links to the draft or the plan, the accessible names, and "Who approves what" (now closed by default).
- [x] The filters are in the URL and survive a trip to a solution and back through the breadcrumb (an e2e check).
- [x] The summary shows the API's counts by status, tier and role, and "Waiting for your review: n" applies the filter; the UI sums nothing (a unit test feeds a `by_role` whose rows do not add up to the total and checks the numbers shown are the API's).
- [x] The board runs the same number of queries whatever the solutions, tiers and roles; `frontend/openapi.json` and `schema.d.ts` match the backend.
- [x] The e2e specs that read the board pass (`freshness`, `launch-team`, `launches`, `review`), changed where a selector read status text from the cell.
- [x] Copy follows `docs/ux-content-rules.md`; no directional words.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
cd backend && uv run gtm openapi > ../frontend/openapi.json   # then: cd ../frontend && npm run gen:api, and git diff shows no change beyond part 2
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
Check the ports first (the e2e run reuses an API on 8000 and writes test data into the user's dev database; see the memory note). Then look at it yourself: start the dev stack, open a launch at 1280 px in headless Edge, and measure the table's width and the page's `scrollWidth` (the numbers in S46c's Notes are the baseline); take a screenshot of the demo launch and of the 76-solution case, and tell the user what to click.

## Out of scope
- Any change to a status, a rule or a permission, or to what a filter means.
- Option B's review list ("Ready for you to review" as a list of rows) and option C's rows with strips: not built. B's list is the first follow-up if reviewers want one.
- **Per-asset selection** of single cells for "Draft missing assets" and "Update drafts" (the requests take solutions x assets; a pair needs a new request field).
- **Arrow-key roving focus** in the grid, and a user setting that remembers collapsed tiers between visits.
- **A column set per tier and a role's columns that fold.** Not built here (the "Not defined yet" fold and the 40 px cell above are what this step builds). They are the next answer if a launch passes 17 defined columns once more asset types are written (`/add-asset-type`); put it in Notes.

## Notes
- The pick, the measurement and the reasons are in S46c's Notes.
- Assumptions in the mockup that the build must check against real data: the 76-solution mix (8 T1, 22 T2, 46 T3) is assumed, because the real launch `R1.2027` has set only one tier; names and statuses in it are invented.
- Contrast was measured in S46c: icon on tint 15 to 16:1 (primary, success, warning, destructive) and 6:1 (muted); the dashed "to draft" border 3.3:1 and the outline 5.7:1, both above the 3:1 non-text minimum. The old board's bare warning icon on white was 2.7:1, which the chip fixes.

### Built (S46d, 2026-12-17)
- **Measured in headless Edge** (the real catalog, MockLLM, a scratch database; the numbers are S46c's baseline against today's build):

  | Case | Before | After |
  |---|---|---|
  | Demo launch `R1.2099`, 1280 px: table width | 2,458 px in a 976 px area | 908 px in 976 px, page `scrollWidth` 1280 = `clientWidth` 1280 |
  | Same, 1920 px | 2,458 px in 1,088 px | 908 px in 1,088 px, no overflow |
  | 76 solutions (8 T1, 22 T2, 46 T3): grid height | 7,227 px | 4,443 px at both widths |
  | Same: sticky header after scrolling 1,111 px | not tested | `thead` top 0 (header rows 38 + 149 + 44 px) |

  Wider grids (extra columns injected through `page.route`): 14 defined columns 908 px; 16 closed 932 / open 948; 17 closed 972 / open 988 (the wrapper becomes `overflow-x-auto` only at 17 open); 18 closed 1,012 / open 1,028. The page never overflows.
- Part 1 (grid) and part 2 (summary) are both in. Part 2 adds `by_tier` and `by_role` to `BoardResponse` (additive; no endpoint, permission or audit change; `openapi.json` and `schema.d.ts` regenerated).

### Deviations from the card
- **Branch.** `step/S46d-board-layout-build` was made from the tip of `step/S46c-board-layout-design`, not from `main`: `main` has no S46c commit, and the mockups the card names are in it. A later fast-forward of `main` carries both steps.
- **Widths.** The card's 32 px tick column and 244 px solution column are 28 px and 240 px, and the folded "Not defined yet" slot is 24 px, so that 17 defined columns still fit a 1280 px window (972 px closed). 17 columns with the fold open scroll inside the table's own container (988 px), as the card allowed.
- **Overflow only when needed.** The wrapper gets `overflow-x-auto` only while the grid is wider than its container (a `ResizeObserver`), because an element that scrolls takes `position: sticky` away from the page's scroll and the headers would stop following.
- **Rows.** The tier is in the tier heading and is not repeated on each solution row. The second line is the Aha! reference and the "Changed in the last import" badge.
- **Shared assets.** The column header has screen-reader text "Also approved by {role}" and a column goes under the first of its roles; the hover card says "Approved by A or B", not "also {role}". "Who approves what" keeps the "(also {role})" wording.
- **Cells have an `aria-label` and no `title`** (the card replaces the native tooltip, and a `title` would repeat the name).
- **The summary's role table** has one column for each API status that is not zero in **any** role row, not "zero for the whole launch" as the card words it. The two differ only for `not_available`, which the launch total counts and no role row may. It sums nothing.
- **Collapsed tiers are not in the URL** (the card said "if cheap"). The filters (`status`, `severity`, `mine`, `q`) are, and they survive a trip to a solution and back through the breadcrumb. The memory behind the breadcrumb is a module-level `Map` in `lib/boardFilters.ts`: it holds only filter text, is cleared on login and logout, and is lost on reload (the board's own address still has the filters). No ADR was written for it; say so if it needs one.
- **Select-all and the folded tiers.** The select-all tick covers the solutions drawn, so a folded tier's solutions are not ticked behind the person's back. The "hidden by the filters" help text counts only the solutions a filter hides, not those in a folded tier.
- **Response model names** are `TierSummaryResponse` and `RoleSummaryResponse` (OpenAPI schema names are global).
- **The "roles don't add queries" test proves tiers only.** `test_the_summary_by_tier_and_role_adds_no_query_as_tiers_grow` shows the query count stays level as tiers grow; roles need no query by construction (both summaries are computed in memory from rows, columns and cells already loaded), and the test's docstring says so.
- **Colours.** No status colour or tint changed, so the dataviz validator was not run again; S46c's `board.css` contrast figures apply. Nothing was machine-tested for contrast in the build.

### Found and fixed while building
- The filters were remembered for the breadcrumb only when they changed, so a board opened from a link carried the **previous** board's filters back through the breadcrumb. `BoardTab` now records the address's values on every render (a test caught it).
- The hover card was a snapshot of the cell when it opened. It now re-reads the cell from the polled board and goes with it.
- The first select-all drew ticks on solutions inside a folded tier.

### Follow-ups
- **Arrow-key roving focus** in the grid (Tab visits every cell link; a "Skip the board" link lets a keyboard user pass the rows). Per-asset selection of single cells (the generate requests take solutions x assets).
- **More than 17 defined columns:** a column set per tier, or a fold per role, as the card said. 10 asset keys have no folder yet, so this arrives as `/add-asset-type` adds them.
- **Option B's review list** ("Ready for you to review" as a list of rows), if reviewers want one.
- A user setting that remembers folded tiers between visits.
- A tier heading counts the solutions drawn after the filters ("3 solutions"), while the summary's tier table shows the API's total (22). Word the heading "3 of 22" or "3 shown" if that confuses (the API's `by_tier[].solutions` has the total).
- "No tier set" is the backend's `NO_TIER_LABEL` and a frontend fallback for a row missing from `by_tier` (`NO_TIER_LABEL` in `lib/board.ts`); the two can drift.
- The breadcrumb's filter memory is a module-level `Map`, and `frontend/CLAUDE.md` says no global stores without an ADR. It holds only filter text and is cleared on login and logout. Decide whether it needs an ADR or a sentence in an existing one.
- The select-all and "hidden by the filters" wording could count the solutions in folded tiers.
- There is **no e2e for the 76-solution launch**: a unit test (`BoardMatrix.test.tsx`, "a large launch") and the browser measurement above cover it.
- `storage/s46d-scratch*` (git-ignored: a scratch database, the measurement scripts and screenshots) can be deleted when convenient.
