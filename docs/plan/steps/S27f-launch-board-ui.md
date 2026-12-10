# S27f: Launch board UI and dashboard readiness (checkpoint L1)

Status: todo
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
