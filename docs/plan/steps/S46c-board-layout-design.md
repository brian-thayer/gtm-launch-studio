# S46c: Board layout design (mockups, no code)

Status: todo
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
- [ ] Notes hold the measurement (width, columns, cause).
- [ ] Three mockups exist, each covering every status, both launch sizes and the accessibility behaviour.
- [ ] The user has picked one (or a mix), and the choice and why are in Notes.
- [ ] `docs/plan/steps/S46d-board-layout-build.md` is written from the choice, with its acceptance criteria.

## Verification
No code. `git status` shows only files under `docs/`.

## Out of scope
- Any change to the application.
- The board's data and rules: the UI still computes no status.

## Notes
