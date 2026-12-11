# S27b: Launches dashboard and launch page shell

Status: done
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

**Still needs the user (Human in the loop).** Review the structure before the board (S27f) and the import (S27d) are built on it: the dashboard cards, the launch page header (breadcrumb, target date, Rename and Archive), the Solutions and Team tabs. Screenshots were taken from the e2e backend and read; the manual check (`powershell -File scripts/dev.ps1`, log in as Priya Marketing, create a launch, add Pat Product, then open it as Pat) is the user's to run.

**Deviations**
- **The name hint is generic, and warnings show only after creation.** The card asks for the config example "before and after creation". No S16b endpoint checks a name or exposes the example, and the example lives in `config/launch_naming.yaml` (invariant 7). So the hint says a non-matching name is still created with a warning; the API's own text (with the example) shows in the "Launch created" dialog and on the launch page. Follow-up: a naming-rules endpoint or a name check, to show the example up front.
- **Hook names.** `useRenameLaunch` (card: `useUpdateLaunch`), `useAddMember` and `useRemoveMember` (`useLaunchMembers`), `useRemoveAlias` (`useLaunchAliases`; no add: aliases come from the import mapping, S17b). `useMoveSolution()` takes the solution at call time because one dialog serves every row. `useCreateSolution(launchId?)` in `useSolutions.ts` creates inside a launch.
- **Rename and Archive launch** are in the page header, owner-only. The card lists their hooks but no UI. The API can't unarchive, so an archived launch has no way back in the UI (the dialog says its page still opens from a link).
- **Admin is `user:admin`.** `canManageLaunch` (`lib/launches.ts`) treats `user:admin` as admin, where the backend checks the admin role. They agree because only the admin role holds that permission.
- **Dashboard reads.** Each launch card calls `useLaunch(id)` for its `name_warnings` (one request per launch), and counts come from filtering `GET /api/solutions` by `launch_id`, as the list endpoint carries neither.
- **A dialog bug the e2e caught.** `CreateLaunchDialog` first lived inside the empty state, which the first created launch replaced, so the warning vanished. It is now a root around the section with `CreateLaunchButton` triggers (as `AhaImportDialog`), and `SolutionsTab` keeps one Create solution button in its header. Unit tests start from an empty world to pin both.
- **Test setup.** `src/test/setup.ts` sets Testing Library's `asyncUtilTimeout` to 5000 ms. The first test of a file renders the app cold, and with every file in parallel it passed the 1 s default now and then (ActivityPage's first test, then LaunchPage's). `server.ts` also gained empty `GET /api/launches` and `GET /api/solutions` defaults, because Home reads both.
- **Size.** About 1,300 lines of production code against 500 to 700; most of it is Rename and Archive (`LaunchActions.tsx`) and the member combobox (`UserCombobox.tsx`).
- The empty-state copy comes from the card and mentions importing an Aha! export, which arrives with S27d.
- The Aha! reference column shows "(None)" for every row until S17b adds the field.

**Review** (`code-reviewer`: PASS WITH NITS, nothing blocking). Its nits are recorded above (the name hint, `user:admin`, the N+1, the global timeout, the size, the hook names) or in the follow-ups below.

**Follow-ups**
- Backend: put `name_warnings` and `solution_count` in the `GET /api/launches` answer (removes the N+1 and the client-side count); add `can_manage` to `LaunchDetailResponse` (so the UI doesn't repeat `can_manage`); add a way to read a launch's solutions (or a `launch_id` filter on `GET /api/solutions`); add a naming-rules read or a name check; add unarchive. Together they are one small backend step before S27f.
- **A solution that is in no launch can't be moved into one from the UI.** "Move to launch" is only on a launch's Solutions tab, and a solution made before launches shows under "Not in a launch". Add Move to launch to the solution page or the Solutions page (reuse `MoveSolutionDialog` with the current launch optional).
- The member picker sends one request per keystroke (no debounce) and lists at most 20 people (the API default); a launch with many members will want a limit and paging.
- `e2e/auth.spec.ts` "an admin sees other users' actions under their own names" failed once in a parallel full run (it passed alone and on the rerun): it looks for Val's login on the Activity feed's first page while other specs write events into the same database.
