# S27b: Launches dashboard and launch page shell

Status: todo
Milestone: ML
Depends on: S16b
Human in the loop: yes (review the dashboard and launch page structure before the board is built on it)
Size budget: about 500–700 changed lines plus tests, one session.

## Goal
After login, the user lands on a dashboard of their launches. From there they can create a launch and open its page, where the team manages solutions, tiers, members and the launch's Aha! names.

## Why it matters
This turns the app from "one solution at a time" into "a launch the team works in", which is the product's vision. The board (S27f) and the import (S27d) plug into this shell.

## Read first
- `docs/adr/0010-launches.md`.
- `frontend/CLAUDE.md` and `docs/ux-content-rules.md`: copy rules, permissions shown as disabled controls with a `PermissionNote`, and no business logic in the UI.
- `frontend/src/routes/index.tsx` (the route tree, `validateSearch`) and `frontend/src/lib/navigation.ts` (`SOLUTION_TABS`).
- `frontend/src/pages/HomePage.tsx` (`AreaCard`) and `frontend/src/pages/SolutionsPage.tsx` (table, empty state, 403).
- `frontend/src/components/solutions/PlanTab.tsx` `TierSection` (the tier select to extract).
- `frontend/src/components/brand.tsx` (`PageHeader`, `EmptyState`, `BrandIcon`).

## Create / modify
- `src/hooks/useLaunches.ts`: `useLaunches`, `useLaunch`, `useCreateLaunch`, `useUpdateLaunch`, `useArchiveLaunch`, `useLaunchMembers` (add and remove), `useLaunchAliases`, `useUserSearch` and `useMoveSolution`. Query keys go under `["launches", ...]`. Mutations also invalidate `["solutions"]` where a solution changes.
- `src/pages/HomePage.tsx` becomes the dashboard:
  - "Your launches" cards: name, target date, solution count, and a naming-warning badge (icon plus text).
  - A "Create launch" button.
  - A "Not in a launch" card linking to `/solutions` when such solutions exist.
  - The Catalog and Activity cards stay, smaller.
- `src/components/launches/CreateLaunchDialog.tsx`: name (the hint shows the config example from the API warnings), target date and description. It shows the API's warning text before and after creation.
- `src/pages/LaunchPage.tsx` with route `/launches/$launchId?tab=`:
  - `LAUNCH_TABS = ["solutions", "team"]` in `lib/navigation.ts`. S27d and S27f add `imports`, `board` and `activity`.
  - A breadcrumb back to Home.
  - 404 shows "Launch not found".
- `src/components/launches/SolutionsTab.tsx`:
  - a table with name (link), tier (inline select), Aha! reference (shown once S17b adds it, "(None)" until then) and Last updated;
  - Create solution in this launch;
  - Move to launch (a dialog with a select of the user's launches).
- `src/components/solutions/TierSelect.tsx`: extracted from `TierSection`. PlanTab reuses it.
- `src/components/launches/TeamTab.tsx`:
  - members with role badges and an Owner badge;
  - Add member (a search combobox over `GET /api/users`, plus an owner or member choice) and Remove member (a confirmation dialog);
  - an "Aha! launch names" list of the aliases, with Remove.
- `src/components/AppLayout.tsx`: no new nav item (Home is the dashboard). Check that the active state works for `/launches/...`.
- Tests: `HomePage.test.tsx`, `LaunchPage.test.tsx`, MSW handlers and fixtures (`launchWorld()`) in `src/test/`.
- `e2e/launches.spec.ts`.
- Docs: `docs/ux-content-rules.md` (the area and page names Launches, Solutions, Team) and `frontend/CLAUDE.md`.

## Interfaces and contracts
- Uses only the S16b endpoints through the generated client. No hand-written fetch calls or types.
- **Copy** (from the UX rules):
  - "Create launch", "Add member", "Remove member", "Move to launch".
  - Empty state: "Launches you create or are added to appear here. Create a launch or import an Aha! export to start."
  - No-permission note: "Ask the launch owner to add you."

## Acceptance criteria
- [ ] A user who belongs to no launch sees the empty state with a Create launch action.
- [ ] Creating `WF-R-5 2027 R!` shows the naming warning and still creates the launch.
- [ ] The launch page tabs live in the URL and survive a reload.
- [ ] A solution's tier can be set from the Solutions tab. The same API call as PlanTab is used, and PlanTab still works (its tests pass).
- [ ] Owner-only controls are disabled, with a `PermissionNote`, for a member who isn't an owner.
- [ ] e2e: Priya creates a launch and adds Pat. Pat sees it on the dashboard. Val (not a member) doesn't, and gets "Launch not found" at its URL.
- [ ] Keyboard: every control is reachable and labelled, and the dialogs return focus.

## Verification
```bash
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
Manual check: run `powershell -File scripts/dev.ps1`, log in as Priya Marketing, create a launch, add Pat Product, then log in as Pat and open it.

## Out of scope
- Import (S27d).
- Board and readiness bars (S27f).
- Activity tab (S27f).
- Approvals (S38b).

## Notes
