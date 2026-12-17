# S46c: Board layout design (mockups, no code)

Status: done (2026-12-17; the user picked A with B's summary, and S46d's card is written)
Milestone: ML
Depends on: S46a
Human in the loop: yes (**the user picks a layout**: show the options with `AskUserQuestion` previews, or as pages in `docs/design/board/`)
Size budget: no application code. Half a session.

## Goal
Three mockups of the launch board that don't need much horizontal scrolling, built on real data shapes, and the user's choice recorded here so S46d can build it.

## Why it matters
Checkpoint L2: "The array of assets shown on the board view has an excessive amount of horizontal scrolling needed to view every asset defined as required, by tier, for each Solution. We need a more elegant mechanism for displaying the status of each asset." Building before choosing would waste a step.

## Read first
- `docs/plan/steps/S46a-team-launch-demo.md`, "Checkpoint L2 feedback".
- `docs/plan/steps/S27f-launch-board-ui.md` and `S38c-freshness-in-app.md`: what a cell must still say (status, severity, deferred, who and when) and the filters.
- `frontend/src/components/launches/BoardTab.tsx`, `lib/board.ts` (`CELL_STATUS`, `cellText`, `cellDescription`), `ReadinessBar.tsx`.
- `docs/ux-content-rules.md`.

## Create / modify
- **Measure first.** Open the demo launch (`R1.2099`: 3 solutions with 3, 5 and 14 assets) at 1280 px and at 1920 px, and say how wide the grid is, how many columns it has and what makes them wide (the asset names, the status text in each cell, or the number of columns). Write the numbers in Notes. The cause decides which option helps.
- **Three mockups**, each drawn for two launches: the demo launch above and a large one shaped like the user's `R1.2027` (76 solutions across T1, T2 and T3). Start from these ideas and replace any that the measurement rules out:
  - **A. Compact matrix.** One narrow icon cell per asset, headers grouped by gate (and audience), the full status, severity and who/when in a popover or a side panel, a legend. The same grid, far narrower.
  - **B. Review queue plus overview.** A list grouped by what the person should do ("Ready for you to review: 12", "Needs update: 4", "To draft: 30") with the solution, asset, approver role and a link per row, and the matrix reduced to a small overview. It also answers "which assets am I expected to review".
  - **C. Solution rows with gate strips.** One row per solution, one segment per gate (each a small bar of its assets' statuses), expanding to the asset list.
- Each mockup shows: a cell in every status (to draft, drafting, draft failed, ready for review, changes requested, approved, needs update with severity, deferred, not available), the approver role, the file type (S46b), the selection checkboxes for "Draft missing assets" and "Update drafts", the filters, and the keyboard and screen-reader behaviour (a real table with headers, or a list with a name for every row).
- Judge each against: no horizontal scroll at 1280 px for a T1 solution's assets; a status is never colour alone; works for 76 solutions; everything the board does today is still reachable; the cost to build.
- Present them to the user, record the pick and the reasons under Notes, and write S46d's card from it.

## Interfaces and contracts
None. The board API stays as S46b leaves it unless the chosen layout needs a field, and then S46d's card says which.

## Acceptance criteria
- [x] Notes hold the measurement (width, columns, cause).
- [x] Three mockups exist, each covering every status, both launch sizes and the accessibility behaviour.
- [x] The user has picked one (or a mix), and the choice and why are in Notes.
- [x] `docs/plan/steps/S46d-board-layout-build.md` is written from the choice, with its acceptance criteria.

## Verification
No code. `git status` shows only files under `docs/`.

## Out of scope
- Any change to the application.
- The board's data and rules: the UI still computes no status.

## Notes

### Measurement (2026-12-17, headless Edge, the real catalog, MockLLM, a copy of the dev database)
- **Demo launch `R1.2099` at 1280 px:** the grid is **2,458 px** in a **976 px** content area (it scrolls 1,482 px). It has **15 asset columns**, a 40 px checkbox column and a 224 px solution column.
- **At 1920 px:** still 2,458 px, in a content area capped at **1,088 px** (it scrolls 1,370 px). A bigger screen does not help.
- **What sets the width: the status text, then the column count.** Cells do not wrap. "Ready for review" is 130 px of text plus 16 px of padding, which is the 146 px every column has (the header's `min-w-36` is 144). Stale statuses are wider: "Needs update · Minor" 161 px, "Needs update · Moderate" 187 px, "Approved, needs update · Moderate" 255 px (each plus 16 px), so the grid gets wider again once drafts go stale. Asset names are **not** the cause: they wrap (their one-line widths run from 59 to 294 px). 15 columns of at least 146 px is 2,188 px.
- **The matrix is mostly empty.** Columns are the union of every asset any solution plans. The demo has 22 empty ("(None)") positions out of 45; a launch of 8 T1, 22 T2 and 46 T3 solutions would have about 68% empty (about 770 of 1,140), because a T3 solution plans 3 assets and a T2 solution 5.
- **Height and the page around it:** rows are 69 to 109 px (name, tier badge, reference, "Changed in the last import" badge). The real launch `R1.2027` (76 solutions, only one tier set, so only 5 columns and 996 px wide) is **7,227 px tall**. The grid starts **815 px down the page** at 1280 x 800, below "Who approves what" and two rows of status chips.
- **Almost every asset is in one gate.** 15 of the 16 defined asset types are in `solution_asset_plan` (G1); `onboarding_guide` is in `early_access_readiness` (G4) and only a trigger plans it (a solution with `needs_workflow_change`). Every asset on the demo launch's board is G1, so the card's option C ("one segment per gate") would be a single segment, and the measurement ruled that idea out: C groups by the **approver role** instead (two roles today). Gate can come back as a second grouping once more types in other gates are defined.
- **The column count can grow with today's catalog** (checked by the reviewer against `gtm catalog show`, not by running the planner): the board's columns are the union of every solution's plan, and each trigger adds its assets for every tier, so one solution with a trigger flag adds a column. The catalog has 16 defined types (T1 also takes the optional `internal_launch_video`) and 10 asset keys with no folder (`customer_email`, `team_heads_up` and the eight that triggers plan), so a launch can reach about 16 defined columns plus the undefined ones. S46d's card treats this as a requirement, not a later risk.

### What was built
- `docs/design/board/`: `index.html` (the measurement, the three options side by side, what they share, assumptions), `a-compact-matrix.html`, `b-review-queue.html`, `c-solution-rows.html`, `board.css` and a `README.md`. Static HTML in the live theme's colours. Each option page draws the demo launch (every status at least once, including deferred and not available) and a 76-solution launch (8 T1, 22 T2 and 46 T3, **an assumption**, invented names, seeded), with the approver role, the file type, row ticks for "Draft missing assets" and "Update drafts", the filters, a verdict table against the card's tests, and the keyboard and screen-reader behaviour.
- **Checked** in headless Edge at 1280 and 1920 px: no page scrolls sideways; A's grid is 936 px (32 + 244 + 15 x 44) of 976, C's is about 926 px; B has no grid. Every control has an accessible name, no ID repeats, every table has a name, the tier and "Show assets" toggles work and A's card shows on keyboard focus. No automated accessibility checker is installed (not added: out of scope), so contrast and the screen-reader wording were reasoned through, not machine-tested.
- **The three options in one line each.** **A, compact matrix:** the same grid, a 44 px icon cell per asset, columns grouped by approver role, words on hover and focus, no API change, lowest cost; its risk is that the width grows with asset types (a 16th column does not fit at 1280 px, and 12 types are still to be defined). **B, review queue and overview:** no matrix, a list by what to do, the best answer to "which assets do I review" and the highest cost (it needs counts by role and by tier from the API); the single row per solution is gone. **C, solution rows with role strips:** a row per solution, a bar and icon counts per role, opening to the asset list; medium cost (counts by role on each row); words are not on the row beside the icons.
- **Common to all three** (the user said yes on 2026-12-17): the nine status chips become one labelled Status select that keeps the API's counts, and "Who approves what" starts closed. Row ticks mean a solution, because the generate and update requests take solutions and assets, not pairs.

### The pick (2026-12-17)
The user said: **"Option A, but let's include the high level summary (attached) from option B above each launch."** The attachment was B's two cards, "Where the launch stands" (the readiness headline and bar, a count per status, a table by tier) and "Who needs to act" (a role x status table and "Ready for you to review: n").
- **What is built from it:** the compact matrix (A) with a collapsible summary above the toolbar. `docs/design/board/a-compact-matrix.html` draws it for both launches, and `index.html` records the decision. The status list in the summary uses the same icon chips as the grid, so it doubles as the key to the icons, and A's own key keeps only what the summary does not show (deferred, not available, severity dots, the outline, the dash, the foundation and external marks).
- **Why (the recommendation the user took):** A fixes the measured problem (status text that cannot wrap) at the lowest cost, keeps the solutions-by-assets picture, and its grouping of columns by approver role answers the "which assets do I review" feedback; the summary's role table and its "Waiting for your review" link add the part of B the user wanted, without B's list and without losing the single row per solution.
- **API consequence:** the grid needs none. The summary needs counts **by tier and by approver role**, which `GET /api/launches/{id}/board` does not send (only the launch-wide `summary`), and the UI must not count. S46d adds `by_tier` and `by_role` to `BoardResponse` (additive; the card spells out the shape and the constant-query rule), so S46d has two parts: the grid, then the summary.
- **Not built, kept as the record:** B's review list and C's rows with role strips (`b-review-queue.html`, `c-solution-rows.html`). B's list is the first follow-up if reviewers want one.
- **Common to every option** (the user said yes on 2026-12-17): one labelled Status select with the API's counts replaces the status chips, and "Who approves what" starts closed.

### Deviations
- **Option C groups by role, not gate** (see the measurement).
- `S46d-board-layout-build.md` already existed as a stub; it was filled in rather than created.
- The user asked for low-fidelity HTML mockups at the pick question, so the choice was made on these pages and not on `AskUserQuestion` previews (the card allowed either).

### Follow-ups
- S46d builds it. Two risks are in its card: A's width (15 columns fit in 976 px at 44 px a cell, and the catalog can already plan more: see the measurement; the card asks for 40 px cells from the 16th column and the undefined types folded into one column) and a sticky header that the shared `Table`'s `overflow-x-auto` wrapper would defeat.
- The throwaway generator that wrote the mockup pages is in `storage/s46c-scratch/` (git-ignored, not committed). It can be deleted; the pages are plain HTML and are edited by hand from here.
- No automated accessibility checker (axe) is installed, so the mockups' contrast and screen-reader wording were reasoned, plus a script for the chip contrast (15 to 16:1 on the status tints, 6:1 for the muted chip, 3.3:1 for the dashed "to draft" border and 5.7:1 for the outline). S46d's tests and its Edge check are where a real build gets checked.
- Add `docs/design/` to the repo map in the root `CLAUDE.md` (this step may only change `docs/`, so S46d does it when it updates the frontend's CLAUDE.md).
