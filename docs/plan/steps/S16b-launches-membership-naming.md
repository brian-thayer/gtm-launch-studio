# S16b: Launches, membership, access and naming rules

Status: done
Milestone: ML
Depends on: S43b
Human in the loop: yes (confirm the launch-name pattern and the non-launch values in `config/launch_naming.yaml`; the defaults come from the real exports)
Size budget: about 600–800 changed lines plus tests, one session. If it runs over, split the aliases and naming into S16c.

## Goal
Launches exist as a backend entity. Each launch has an owner and members, holds solutions, and carries name warnings and Aha! name aliases. Every solution endpoint enforces launch membership in the service layer.

## Why it matters
A launch is the unit the team works in (ADR-0010). Every later ML step hangs off it. It also closes the "per-solution ownership" readiness blocker for solutions in a launch.

## Read first
- `docs/adr/0010-launches.md`: the decisions this step builds.
- `docs/adr/0002-auth-rbac-audit.md`, `backend/src/gtm_studio/domain/identity.py` (`permissions_for`, `can_approve`), `backend/src/gtm_studio/auth/deps.py`.
- `backend/src/gtm_studio/services/solutions.py`: the uow and audit pattern (`create`, lines 34–53), and `list_for_actor` (the ownership TODO).
- `backend/src/gtm_studio/services/ports.py`: the repository protocols and `UnitOfWork`.
- `backend/src/gtm_studio/db/migrations/versions/0011_optional_assets.py`: the latest migration style.

## Create / modify
- `domain/launch.py` (pure): `Launch` and `LaunchMember`, `MemberRole` (`owner` or `member`), `can_access(actor, members)` and `can_manage(actor, members)`. Admin is always allowed.
- `domain/launch_naming.py` (pure):
  - `NamingRules` (loaded from config).
  - `normalize(value)`: casefold, trim, and collapse spaces and punctuation.
  - `conforms(name, rules)`.
  - `match(value, launches, aliases, rules) -> NameMatch(kind, launch_id?, suggestion?)`, where `kind` is `exact`, `alias`, `near`, `non_launch` or `none`. Near matches use `difflib.SequenceMatcher` over the normalised forms.
- `config/launch_naming.yaml`: `pattern` (default `^R[1-9]\.\d{4}$`), `example` (`R1.2027`), `non_launch_values` (`[Parking lot]`) and `near_match_ratio` (0.85). Add a loader under `adapters/` that follows `adapters/aha/config.py`, and a setting for the path if other config files have one.
- `db/models/launch.py` and migration `0012_launches.py`:
  - `launches`, `launch_members` and `launch_aliases`;
  - `solutions.launch_id` (nullable, foreign key, indexed).
- `db/repositories/launch.py`; `LaunchRepository` in `services/ports.py`; `uow.launches`.
- `services/launches.py`: `LaunchService` and `LaunchAccess`.
- Access checks: `services/solutions.py`, `context.py`, `jobs.py`, `drafts.py`, `packs.py` and `aha.py` call `LaunchAccess.require(actor, solution)` wherever they load a solution.
- `services/identity.py` (or a new `services/directory.py`): a user search for the member picker.
- `api/routes/launches.py`, `api/schemas/launches.py`, `api/routes/users.py`. Regenerate `frontend/openapi.json` and `schema.d.ts`.
- `domain/audit.py`: the new `AuditAction` values.
- Docs: `backend/CLAUDE.md` (where access is enforced) and the README configuration table if a new setting is added.

## Interfaces and contracts
- **`LaunchService`:**
  - `create(actor, name, description, target_date) -> (Launch, warnings)`;
  - `rename(actor, id, name) -> warnings`;
  - `archive(actor, id)`;
  - `list_for_actor(actor)`: members see their launches, admins see all, and archived launches are excluded unless asked for;
  - `get(actor, id)`;
  - `add_member(actor, id, user_id, role)` and `remove_member(actor, id, user_id)`: the last owner can't be removed (`ConflictError`);
  - `add_alias(actor, id, aha_value)`: a normalised value already used by another launch is a `ConflictError`. Also `remove_alias`;
  - `create_solution_in(actor, id, name, description)`;
  - `move_solution(actor, solution_id, launch_id | None)`: needs manage rights on both launches.
- **`LaunchAccess.require(actor, solution)`:**
  - a solution with no launch: unchanged (open);
  - a non-member: `NotFoundError` (404);
  - a member: their global permissions apply as today.
- **Endpoints** (each state change writes an audit event in the same transaction):
  - `POST /api/launches` (`context:write`): body `{name, description?, target_date?}`. Returns 201 `{launch, warnings[]}`.
  - `GET /api/launches?archived=false` (`solution:read`).
  - `GET /api/launches/{id}`: the launch, members (id, display name, role labels, `owner` or `member`), aliases and `name_warnings`.
  - `PATCH /api/launches/{id}` and `POST /api/launches/{id}/archive`: owner or admin.
  - `POST /api/launches/{id}/members` `{user_id, role}` and `DELETE /api/launches/{id}/members/{user_id}`: owner or admin.
  - `POST /api/launches/{id}/aliases` `{aha_value}` and `DELETE /api/launches/{id}/aliases/{alias_id}`: owner or admin.
  - `POST /api/launches/{id}/solutions` (`context:write` plus membership): returns 201.
  - `PUT /api/solutions/{id}/launch` `{launch_id | null}`.
  - `GET /api/users?q=&limit=` (signed in): returns `[{id, display_name, role_labels}]`. Active users only. No email if the user has no `user:admin`.
- **Audit actions:** `launch.created`, `launch.renamed`, `launch.archived`, `launch.member_added`, `launch.member_removed`, `launch.alias_added`, `launch.alias_removed` and `solution.moved`.
- **`SolutionResponse`** gains `launch_id`.

## Acceptance criteria
- [ ] A member can read and act on a launch's solutions, and a non-member gets 404 on every `/api/solutions/{id}/...` endpoint of a launch solution. This is covered by one parametrised access-matrix test over all solution routes: owner, member, non-member, admin and a viewer member.
- [ ] A solution with no launch behaves exactly as before. Existing tests pass unchanged.
- [ ] The last owner can't be removed, and only an owner or admin can change membership or aliases.
- [ ] Naming: `R1.2027` conforms. `WF-R-5 2027 R!` and `2026.3` return a warning, but the launch is still created. `Parking lot` is classed `non_launch`. `r1.2027 ` matches `R1.2027` exactly after normalisation. `R1 2027` is a near match.
- [ ] An alias whose normalised form is used by another launch is refused (409).
- [ ] Every state change writes exactly one audit event in the same transaction (a rollback test).
- [ ] No company, product or launch names in code (invariant 7). The defaults are only in `config/launch_naming.yaml`.
- [ ] The OpenAPI contract test passes with the regenerated client.

## Verification
```bash
cd backend && uv run gtm db upgrade && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api && npm run typecheck
```

## Out of scope
- All UI (S27b).
- Importing into launches (S17b).
- Per-asset assignment.
- Launch-level roll-up assets (S41).
- Gate decisions (S18).

## Notes
**Still needs the user (Human in the loop).** `config/launch_naming.yaml` was built with the card's defaults and still carries `TODO(confirm)`: the pattern `^R[1-9]\.\d{4}$` (example `R1.2027`), `Parking lot` as the only non-launch value, and the near-match ratio 0.85. Edit the file; no code changes.

**Deviations**
- **Near matching skips a name that follows the pattern.** With the 0.85 ratio, `R3.2027` scores 0.857 against `R1.2027`, so every sibling launch would have been called a near duplicate. `match()` now answers `none` for a value that conforms; `near` is for a name that strays (`R1 2027`). Pinned by `test_a_well_formed_name_is_never_a_near_duplicate_of_another_well_formed_one`.
- `LaunchAccess.require(uow, actor, solution)` takes the unit of work first: it must run inside the caller's transaction.
- `SOLUTION_ENTITY` moved to `domain/solution.py` (still importable from `services.solutions`) with a shared `clean_name_and_description`.
- `target_date` is an ISO `String(10)`: the portable-types test refuses `Date` and was not weakened.
- Beyond the card: a launch name equal (normalised) to another live launch's name or alias is a `ConflictError`, so an import has one answer; the worker's `JobRunner` fails a job whose requester has left the launch; `GET /api/users` hides emails and matches names only for a non-admin.
- `actor=None` skips the launch check on the read methods that gained `actor` (internal callers). Every router passes its actor and the matrix test enforces it.
- `POST .../members` and `.../aliases` always answer 201 (a repeat is a no-op or a role change); `PATCH` returns the detail.
- Tests: three old-schema migration tests use `_solution_before_launches` (the ORM `Solution` now writes `launch_id`); the pinned audit-action list gained the eight new actions; `frontend/src/test/fixtures.ts` gained `launch_id: null` so `npm run typecheck` passes (no UI change).
- **Size.** About 1,700 changed source lines against the 600 to 800 budget. The work is one unit (access has to land with the column), so S16c was not split off; the overrun is recorded here.

**Review** (`code-reviewer`: PASS WITH NITS). Fixed: launch names in two code comments in `domain/launch_naming.py` (now neutral placeholders); the alias length check also covers the normalised form (NFKC can lengthen a value past the `String(200)` column, a Postgres `DataError`), with a test; `launch_members` has `updated_at` (`TimestampMixin`) since the role changes in place.

**Follow-ups**
- `PATCH` edits the name only: description and target date can't be edited and a launch can't be unarchived.
- Nothing stops `create_solution_in` or `move_solution` putting a solution into an **archived** launch, and an archived launch's aliases still hold their value (a live launch trying it gets a 409 naming a launch the person can't see). Decide both before S17b.
- `GenerationService.generate_asset` trusts its caller; the worker's `JobRunner` is the membership check for generation.
- No pagination on `GET /api/launches`; the user search is name-only for a non-admin.
- **Hosting (Postgres):** nothing in the database stops two live launches having one normalised name, and the last-owner check is read-then-write. SQLite serialises writes (ADR-0006's single-writer assumption); on Postgres both would race. Add a lock or a constraint then.
- `get_launch_service` reads `launch_naming.yaml` on every launches request, reads included, so a broken file makes `GET /api/launches` a 422 too (same as the Aha! columns file).
- **Changed by S16c (ADR-0011, 2026-12-15):** membership is no longer an access gate. Every signed-in person sees and works on every launch and its solutions; a non-member no longer gets a 404 (an unknown launch still does). Owners and admins still manage a launch, and anyone else now gets 403 there. The criteria above about a stranger's 404 and the `LaunchAccess.require` / `actor=None` design describe the earlier rule.
