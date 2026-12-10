# S16b: Launches, membership, access and naming rules

Status: todo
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
