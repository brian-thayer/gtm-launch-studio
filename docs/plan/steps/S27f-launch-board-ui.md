# S27f: Launch board UI and dashboard readiness (checkpoint L1)

Status: done (2026-12-14; **checkpoint L1, the user's walk-through, is open**: record it under "Checkpoint L1 feedback" below)
Milestone: ML
Depends on: S32c, S27d
Human in the loop: yes (**checkpoint L1**: the user walks through the launch flow on MockLLM and decides what changes before review and freshness are built)
Size budget: about 600–800 changed lines plus tests, one session.

## Goal
The launch page has a Board tab and an Activity tab. The Board tab is a solutions × assets grid of statuses with filters and a selective "Draft missing assets" action. The dashboard's launch cards show readiness.

## Why it matters
This is the screen the vision is about: the whole launch's asset array, and what is left to do, at a glance, for a team.

## Read first
- `docs/plan/steps/S32c-launch-board-read-model.md`: the contracts.
- `frontend/src/components/catalog/MatrixTab.tsx`: the grid pattern with `TableHead scope="row"`.
- `frontend/src/components/solutions/PlanTab.tsx`: `StatusLabel`, `JOB_STATUS` and the progress text.
- `frontend/src/hooks/useGeneration.ts` and `src/lib/polling.ts`: poll only while work is active.
- Load the `dataviz` skill before building the readiness bars.

## Create / modify
- **`src/components/StatusLabel.tsx`:** extracted from PlanTab (icon plus text, never colour alone). PlanTab imports it.
- **`src/components/launches/BoardTab.tsx`:**
  - The grid: a sticky first column of solutions (name, tier badge, Aha! reference, and a "Changed in the last import" marker). Asset columns are grouped by audience, with horizontal scroll.
  - Each cell is a link to `/solutions/$id?tab=drafts&asset=<key>` and shows the status label plus "by {name}, {relative time}" in the tooltip and the accessible name.
  - Filter chips by status, with counts from `summary`, and a solution search.
  - A selection mode: tick solutions and, optionally, asset columns. **Draft missing assets** gets the dry-run count and opens a confirmation ("Draft 23 assets for 5 solutions?"), handling the over-cap 422 with its message.
  - While any cell is drafting, the board refetches on the polling interval.
- **`src/pages/SolutionPage.tsx` and `DraftsTab.tsx`:** an `asset` search param selects that asset's inner tab.
- **`src/components/launches/ActivityTab.tsx`:** reuses `ActivityFeed.tsx` over the launch activity endpoint.
- **`src/components/launches/TeamTab.tsx`:** an approver coverage panel. For each asset type it shows who can approve, and flags "No member can approve {asset}" with an Add member shortcut.
- **`src/pages/HomePage.tsx`:** launch cards gain a readiness bar and the counts ("12/40 assets done", "8 ready for review", "3 failed"). Each segment has a text legend, never colour alone, and uses theme tokens only.
- `LAUNCH_TABS` becomes `board` (the default), `solutions`, `imports`, `team`, `activity`.
- **Tests:** `BoardTab.test.tsx`, `HomePage.test.tsx` and a polling-sequence test. Extend `e2e/launches.spec.ts` to import, set tiers, draft selectively and see cells become ready.

## Interfaces and contracts
- The S32c endpoints only. Status words and counts come from the API. The UI computes no readiness.

## Acceptance criteria
- [ ] The board renders the API's cells exactly. A column outside a solution's plan shows "(None)".
- [ ] Filtering by "Draft failed" shows only those cells' rows.
- [ ] A selective draft of 2 of 5 solutions queues only their missing assets, the cells move from drafting to ready, and polling stops when nothing is active.
- [ ] The over-cap message names the cap and suggests selecting fewer solutions.
- [ ] Opening a cell lands on that asset's draft.
- [ ] The readiness bar has a text equivalent, and the grid is navigable by keyboard with row and column headers announced.

## Verification
```bash
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
**Checkpoint L1 (manual, MockLLM):**
1. Run `powershell -File scripts/dev.ps1`.
2. As Priya, import `aha_launch_mix.xlsx` into two launches and set tiers for three solutions.
3. Draft missing assets for two of them.
4. Add Pat, and check approver coverage.

The user records their feedback in this card's Notes. Revisit S36 to S46a before starting S36.

## Out of scope
- Review controls (S38b).
- Staleness and severity (S38c).
- Dollar cost estimates (S29b).

## Notes

- **Built (frontend only; no backend or OpenAPI change):**
  - `components/launches/BoardTab.tsx`: the grid (a sticky checkbox column and solution column; columns grouped by audience; "(None)" for a column outside a plan), the status chips with the API's counts, the name or Aha! reference search, the "Assets to draft" picker and "Draft missing assets" (`DraftMissingDialog.tsx`: dry-run count, then confirm). `ApproverCoverage.tsx` in the Team tab, `ActivityTab.tsx`, `ReadinessBar.tsx` on Home's launch cards, `StatusLabel.tsx` extracted from `PlanTab`, `hooks/useBoard.ts` (polls only while a cell is drafting), `lib/board.ts`.
  - `?tab=board|solutions|imports|team|activity` (the Board is the default), and `?asset=<key>` on the solution route, which `DraftsTab` now reads and writes (it was local state).
  - Tests: `BoardTab.test.tsx` (20), `BoardPolling.test.tsx` (the polling sequence), readiness and coverage and Activity tests in `HomePage.test.tsx` and `LaunchPage.test.tsx`, two `?asset=` tests in `SolutionPage.test.tsx`, and a third test in `e2e/launches.spec.ts` (import, set tiers, draft one solution, watch its cells become ready, open a draft, read the dashboard card). The import steps of that spec are now shared helpers.
- **Deviations from the card:**
  - **A cell opens the Drafts tab only when it has a draft** (`version_id`). A cell with none (`to_draft`, `drafting`, `draft_failed`, `not_available`) opens `?tab=plan`, where the asset is drafted or retried: the Drafts tab has nothing for that asset, and a `draft_failed` cell never has a draft to fall back on.
  - **Selection**: the checkboxes are always there (no separate selection mode), and asset columns are chosen in an "Assets to draft" disclosure, not with checkboxes in the column headers (a checkbox in a header makes every cell's announced column name longer). Nothing ticked means every solution and asset, and the helper text says so. A ticked solution that a filter hides is still drafted; the text says how many are hidden.
  - **The over-cap message in the normal flow does not name the cap.** The dry run answers `capped: true` and the total but no `cap`, so a capped count shows "N drafts is more than one request can queue. Select fewer solutions or assets, then try again." and can't be confirmed. The 422 that names the limit is shown only if the real request is refused anyway (a test pins it). **Decide at checkpoint L1:** add `cap` to `LaunchGenerateResponse` (a small S32c change: the schema, the generated client, the notice) so the notice can name it.
  - The launch Activity tab has no filters: that endpoint takes only a cursor.
  - `useLaunches` and `useBoard` use `refetchOnMount: "always"` (the card doesn't say): the board and Home's readiness follow drafts made on other pages, and the 30 s `staleTime` would show them stale.
  - The grid is a native table (headers with `scope`, Tab through the links), not an ARIA grid with arrow-key movement.
- **Colour check (dataviz validator, on the neutral theme's four segment colours):** adjacent separation passes (worst ΔE 8.6 deutan, with icons, text and a 2 px gap as the other encoding), the normal-vision floor passes, and contrast against the card passes 3:1 (the to-draft segment was darkened from 60% to 70% to get there). Its lightness and chroma checks fail because two segments are neutral on purpose (the validator is for categorical palettes). It was not run on the real brand theme.
- **Follow-ups:**
  - the `cap` in the dry run (above);
  - a "retry failed" scope for a launch-wide request (S32c's note): a `draft_failed` cell has nothing to open but the Plan tab, where Retry is per asset;
  - arrow-key movement in the grid, if the walk-through shows Tab through about 90 links is too slow;
  - the Home dashboard reads the readiness once per visit and doesn't poll; a long drafting run is watched on the board;
  - after S36 and S37 add statuses, `CELL_STATUS` needs a line each (the compiler will say so), and `done` becomes non-zero in the headline.
- **Review:** `code-reviewer` gave PASS WITH NITS (every criterion met except that the over-cap notice doesn't name the cap, no invariant broken). Fixed: the hidden ticked solutions, the add-member id shared as `MEMBER_SEARCH_ID`, three long comments. The rest are the follow-ups above.

## Checkpoint L1 feedback

The user records their feedback here (the flow: `scripts/dev.ps1`; as Priya, import `fixtures/demo/aha/aha_launch_mix.xlsx` into two launches, set tiers for three solutions, draft missing assets for two of them, add Pat, check approver coverage). Revisit S36 to S46a before starting S36.

-
