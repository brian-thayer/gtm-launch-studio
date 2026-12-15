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
  - **The over-cap notice named no cap when S27f was first committed** (the dry run had no `cap`). **Resolved the same day, on the user's request** (see "Follow-up: cap 25 and manual batching" below): the answer now carries `cap`, and the notice reads "N drafts is more than one request can queue. The limit is 25. Select fewer solutions or assets, then try again."
  - The launch Activity tab has no filters: that endpoint takes only a cursor.
  - `useLaunches` and `useBoard` use `refetchOnMount: "always"` (the card doesn't say): the board and Home's readiness follow drafts made on other pages, and the 30 s `staleTime` would show them stale.
  - The grid is a native table (headers with `scope`, Tab through the links), not an ARIA grid with arrow-key movement.
- **Colour check (dataviz validator, on the neutral theme's four segment colours):** adjacent separation passes (worst ΔE 8.6 deutan, with icons, text and a 2 px gap as the other encoding), the normal-vision floor passes, and contrast against the card passes 3:1 (the to-draft segment was darkened from 60% to 70% to get there). Its lightness and chroma checks fail because two segments are neutral on purpose (the validator is for categorical palettes). It was not run on the real brand theme.
- **Follow-ups:**
  - a "retry failed" scope for a launch-wide request (S32c's note): a `draft_failed` cell has nothing to open but the Plan tab, where Retry is per asset;
  - arrow-key movement in the grid, if the walk-through shows Tab through about 90 links is too slow;
  - the Home dashboard reads the readiness once per visit and doesn't poll; a long drafting run is watched on the board;
  - after S36 and S37 add statuses, `CELL_STATUS` needs a line each (the compiler will say so), and `done` becomes non-zero in the headline.
- **Follow-up: cap 25 and manual batching (user decision, 2026-12-14, after the L1 build; a second commit on this branch).** The user set the per-request cap to **25** (it was 40; a plain T1 solution is 14 drafts, a T1 with every trigger and the opt-in is 23 planned and 15 draftable) and asked that a launch with more than **100** assets still to draft be drafted in reviewed batches, not all at once. They chose **advice only**: nothing is blocked. The cap already makes each batch its own request, and above the threshold the dialog says so and the page repeats it after the batch is queued.
  - Backend (S32c's service, one small change): `GTM_LAUNCH_GENERATE_MAX_JOBS` default 25; new `GTM_LAUNCH_GENERATE_REVIEW_ABOVE` (default 100); `LaunchGenerateResponse` gains `cap`, `launch_missing` (every to-draft cell in the whole launch, read before the request queues anything) and `review_first` (`launch_missing` over the threshold; exactly the threshold is not over). The rule is the backend's, so the UI only words it. OpenAPI and the typed client regenerated.
  - Frontend: `DraftMissingDialog` names the limit in the capped notice and shows a `role="note"` ("This launch has 23 assets still to draft. Draft this batch of 5, review the drafts, then draft the next batch. The app never drafts the next batch for you."); `BoardTab`'s status line adds "Review these drafts before you ask for the next batch..." after "Queued N drafts...". 6 new tests in `BoardTab.test.tsx` (over, at and under the threshold, the whole-launch figure with a narrowed selection, after queuing, and the capped notice winning over the advice); 6 backend tests in `test_board.py` and 2 in `test_board_api.py`.
  - Not built, on purpose: a hard hold (blocking the next batch until a review), a per-day budget (that is S29b's job), and any record that a batch was reviewed.
- **Review:** `code-reviewer` gave PASS WITH NITS (every criterion met except that the over-cap notice didn't name the cap, since fixed; no invariant broken). Fixed: the hidden ticked solutions, the add-member id shared as `MEMBER_SEARCH_ID`, three long comments. The rest are the follow-ups above.

## Checkpoint L1 feedback

The user records their feedback here (the flow: `scripts/dev.ps1`; as Priya, import `fixtures/demo/aha/aha_launch_mix.xlsx` into two launches, set tiers for three solutions, draft missing assets for two of them, add Pat, check approver coverage). Revisit S36 to S46a before starting S36.
--Logged in as Peyton Product Enablement and uploaded a fresh Aha! export. Created R1.2027 launch and set the Tier on one solution. Then logged in as Priya and noticed she's unable to see the launch created by Peyton. All users, should be able to view and contribute towards each launch. Priya then attempted to upload the same export and received a message noting that another user had created a launch with the same rows. The UI allowed her to create the exact same launch with duplicate rows.
- **Follow-up (2026-12-15), reproduced with the real API:** Priya's launch list was empty and `GET /api/launches/{id}` was a 404, which is ADR-0010's access by membership working as designed. Her import blocked the three R1.2027 rows with "This solution is in a launch you are not a member of" (the message she read as another user having made the launch), and the "R1 2027" group, a near match, defaulted to a new launch of that name. A new launch with the exact name R1.2027 was already refused (409). **Decided with the user:** launches open to everyone (owners and admins keep managing), and a near match needs an explicit choice. Built as **S16c** (`docs/plan/steps/S16c-open-launches.md`, ADR-0011), before S36.
-
