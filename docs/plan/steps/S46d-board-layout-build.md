# S46d: Board layout build

Status: todo (this card is completed after S46c: the layout is the user's pick)
Milestone: ML
Depends on: S46c, S46b
Human in the loop: no
Size budget: set by S46c's choice; one session.

## Goal
Build the board layout the user chose in S46c, so a launch's assets fit without much horizontal scrolling and every status is still readable.

## Why it matters
Checkpoint L2: the board needed too much horizontal scrolling to see each solution's required assets.

## Read first
- `docs/plan/steps/S46c-board-layout-design.md` (the measurement, the chosen mockup, the reasons).
- `docs/plan/steps/S46b-orientation-approvers-files.md` (the approver and file-type fields it adds to the columns).
- `frontend/src/components/launches/BoardTab.tsx`, `BoardTab.test.tsx`, `BoardPolling.test.tsx`, `lib/board.ts`, `DraftMissingDialog.tsx`, `UpdateDraftsDialog.tsx`, `ReadinessBar.tsx`.
- `frontend/e2e/launch-team.spec.ts` and `review.spec.ts`, which drive the board.

## Create / modify
To be written from S46c. It must at least:
- Build the chosen layout from the API as it is (the UI computes no status, count or approver).
- Keep every behaviour the board has: the status and severity filters, "Ready for my review", the Deferred chip, ticking solutions and assets for "Draft missing assets" and "Update drafts", polling while a cell is drafting, links to a draft or to the plan, the full accessible name of each cell.
- **Keep the board's filters in the URL** (search params), so coming back from a solution through the S46b breadcrumb restores them.
- Check every status colour pair again with the dataviz validator if a colour changes (see the S38b notes in `frontend/CLAUDE.md`).
- Test it at 1280 px and with a 76-solution launch (a generated fixture), and update the e2e specs that read the board.

## Interfaces and contracts
To be written from S46c. Prefer no API change.

## Acceptance criteria
To be written from S46c. At least: a T1 solution's assets show without horizontal scrolling at 1280 px; a status is never colour alone; every existing board test still has an equivalent; the e2e specs pass.

## Verification
```bash
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
(and the backend commands, if S46c asked for an API change)

## Out of scope
- Any change to a status, a rule or a permission.

## Notes
