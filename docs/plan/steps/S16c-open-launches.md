# S16c: Open launches: every signed-in person can see and work on every launch

Status: done
Milestone: ML
Depends on: S27f
Human in the loop: no (decided at checkpoint L1, 2026-12-15: owners and admins keep managing; a near match needs a choice)
Size budget: about 400-600 changed lines plus tests, one session. Backend and frontend.

## Goal
Remove launch membership as an access gate (ADR-0011). Any signed-in person sees every launch and its solutions and, within their global role, works on them. Owners and admins still manage a launch. The Aha! import stops blocking rows for "a launch you are not a member of" and stops defaulting a near-match launch name to a second launch.

## Why it matters
Checkpoint L1: Peyton created R1.2027 and Priya couldn't see it. Her import of the same file blocked the rows that belong to it and defaulted the "R1 2027" group to a look-alike launch. The user wants one shared view of each launch.

## Read first
- `docs/adr/0011-open-launches.md` (this change) and `docs/adr/0010-launches.md`.
- `backend/src/gtm_studio/services/launches.py` (`LaunchAccess`, `list_for_actor`, `get`) and `domain/launch.py` (`can_access`, `can_manage`).
- `backend/src/gtm_studio/services/aha.py` (`_Env`, `_groups`, `_preview_rows`, `_resolve_groups`, `_import_one`) and `domain/aha_launch.py` (`REASON_NOT_YOURS`).
- `backend/tests/api/test_launch_access_matrix.py`.
- `frontend/src/components/imports/MatchStep.tsx`, `ImportWizard.tsx`, `lib/imports.ts`, `pages/HomePage.tsx`, `pages/LaunchPage.tsx`.

## Create / modify
**Backend**
- `LaunchAccess`: `require_launch` returns the launch and its members for any signed-in person (`NotFoundError` only for an unknown ID). `require` (a solution) and `visible` go: every caller drops the call. `require_manage` keeps the owner-or-admin check and now answers **403** to anyone else (a member or a stranger), since a non-owner learns nothing from it. `domain/launch.can_access` goes.
- `LaunchService.list_for_actor` lists every live launch (archived ones only when asked for). `BoardService.summaries` answers for every requested launch.
- `AhaImportService`: `_Env` loses `mine` and `can_use`; `REASON_NOT_YOURS`, the `member` flag on `LaunchGroup` and the "not a member" branches go. A near match gets `needs_choice: true` and the default target **skip**; exact and alias matches default to the existing launch (any launch). Moving a solution keeps `may_move` (an owner of both launches or an admin).
- Update the OpenAPI descriptions that say "not a member" (`api/routes/aha.py`), regenerate `frontend/openapi.json` and `schema.d.ts`.
- Tests: rewrite `test_launch_access_matrix.py`; flip every "stranger gets 404" test in `test_launches*.py`, `test_aha_launch*.py`, `test_board*.py`, `test_imports*.py`, `test_activity.py`, `test_launch_domain.py` to the new rule; add the near-match `needs_choice` tests.

**Frontend**
- Home: the launch list heading reads "Launches" and the empty state no longer says "your". `LaunchPage`: "Launch not found" now means only an unknown launch.
- `MatchStep`: drop the "Matches X, which you are not in" branch and the `member` checks; a `needs_choice` group starts with no choice, shows "Choose a launch", and the wizard's Next button is disabled with a reason until every such group has one.
- Fixtures, handlers and tests follow (`member` leaves the fixtures; a test for the required choice).

**Docs**
- `backend/CLAUDE.md` and `frontend/CLAUDE.md` (the launch access paragraphs), the README if it mentions membership, `docs/plan/ROADMAP.md`, `docs/plan/PROGRESS.md`, and the S16b, S17b and S27d cards' Notes (a line that ADR-0011 changed the access rule).

## Interfaces and contracts
- `GET /api/launches`, `GET /api/launches/{id}` and every read under a launch: 200 for any signed-in person; 404 only for an unknown ID. Writes need the global permission they needed before.
- Rename, archive, team and alias changes and moving solutions: 403 for a non-owner, non-admin.
- `POST /api/aha/launch-preview`: each group has `needs_choice: bool` and no `member`. A row of a solution in another launch is no longer `blocked_reason: REASON_NOT_YOURS`.
- `POST /api/aha/launch-import`: any live launch is a valid target for `import:run` plus `context:write`.

## Acceptance criteria
- [x] As Priya, a launch Peyton created is in `GET /api/launches`, opens, and shows its board, solutions, imports and activity.
- [x] A viewer reads every launch and changes nothing; the matrix test proves it for every route that names a solution, a job, a version or a launch.
- [x] Priya sets a tier on, adds a note to and drafts a solution in Peyton's launch (each with the permission it needs).
- [x] Priya importing the same file Peyton imported matches R1.2027 by name, shows its rows as unchanged, creates no second launch and blocks no row.
- [x] Renaming, archiving, adding a member and moving a solution out as a non-owner is a 403 and changes nothing.
- [x] A near-match group has `needs_choice: true` and the default target skip; the wizard can't continue until it is set; picking "Use R1.2027" sends that launch.
- [x] An unknown launch ID is still a 404.
- [x] No "not a member" or "which you are not in" text is left in the code, the API descriptions or the UI.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api
npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```

## Out of scope
- Per-launch private access, or any new role. (If a launch ever needs to be private, ADR-0011 is the place to revisit.)
- Who may approve (S36 decides whether an approver must be on the team).

## Notes
- Found by the user at checkpoint L1 and reproduced with the real API: Priya's launch list was empty and `GET /api/launches/{id}` was a 404; her import blocked R1.2027's three rows and, following the defaults, created a launch named "R1 2027" next to Peyton's "R1.2027". A new launch with the exact name was already refused (409, "a launch with this name already exists").
- **Deviations**
  - The `actor: Actor | None = None` parameters that S16b added only for the membership check are **removed**, not left (the card said to leave them): `SolutionService.get`, `ContextService.current_facts`, `JobService.plan_for` / `latest_jobs` / `get`, `DraftService.list_assets` / `get_asset` / `get_version`, `PackService.gather`, and the `actor=actor` at each router call site. With the check gone they would have been dead arguments. Also removed as dead: `LaunchAccess.require` and `visible`, `can_access`, `LaunchRepository.list_for_user` and `member_launch_ids`.
  - `JobRunner` no longer checks the team: a person taken off the team still has their queued job run, if they hold `asset:generate` (a test pins it).
  - `BoardService.summaries` lists the launches once to drop an unknown ID (the board's query count still doesn't grow with the solutions). A `get_many` by ID would be cheaper on a big install: a follow-up.
  - The Team tab's "Remove member?" and the Move dialog's text said who could "open" a launch; both are reworded. The Move dialog now lists every launch and says moving needs an owner of both.
  - The OpenAPI 404 and 403 descriptions were reworded too (regenerated with `needs_choice`).
  - `launches.spec.ts` follows the new rule (Val, a viewer off the team, sees the launch and can't rename it; an unknown launch is the only "Launch not found"). Its import steps choose "new launch" for any group still undecided, because an API reused from `scripts/dev.ps1` can hold launches from an earlier run with look-alike names.
- **Review.** `code-reviewer` first gave BLOCKED: the access matrix had no launch route (the card's criterion says "or a launch"), and the Match step's description still said "a launch you are in". Fixed: 12 launch routes joined the matrix (read, write and manage rows; a world with an import, an alias and a person to add and remove; `{launch_id}` is in the completeness check), and the wording. Nits fixed: stale comments, the viewer's empty state, a long comment. The second review gave PASS WITH NITS (nothing blocking); fixed from it: `require_launch` takes an `Actor` again, the refused rename, archive and add-member attempts are checked to change nothing, and Next points at the line that says why it is off (`aria-describedby`). Not done: `summaries` by ID (above).
- **Follow-ups**
  - S36 decides whether an approver must be on a launch's team (ADR-0011's open question).
  - The Move dialog lists launches the person may not own: the API could flag which they manage so the UI can disable the rest.
  - `npm run e2e` reuses an API already on port 8000. With the `scripts/dev.ps1` stack up it ran against that API's real catalog and database and wrote "E2E ..." launches into it. The config could refuse a busy port, or take its ports from the environment. This step's e2e run used a copy of the config on other ports and a separate database.
- **Verification** (from `backend/` and `frontend/`)
  - `uv run pytest -q -o addopts="" -m "not bedrock"`: 2092 passed, 4 skipped, 1 deselected (2086 before this step).
  - `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` and `uv run lint-imports` (5 kept) clean.
  - `npm run test` 27 files, 365 passed (3 new match-step tests; the "which you are not in" test is gone); `npm run lint`, `npm run typecheck` and `npm run format:check` clean.
  - `npm run e2e` 15 passed, on a fresh database and spare ports (run before the last change, which only added `aria-describedby` to Next).
