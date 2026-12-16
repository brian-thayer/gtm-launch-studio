# S46g: Drop the viewer system role

Status: todo
Milestone: ML
Depends on: S46f
Human in the loop: no (the user chose to drop it, 2026-12-16; ADR-0012). Read the consequences below before building.
Size budget: about 400-600 changed lines plus tests, one session.

## Goal
`viewer` is no longer a role. `admin` is the only system role, `pmm` and `enablement` are the working roles, and a person with no role has no permissions.

## Why it matters
The user wants only PMM, Enablement and admin. A read-only role for people who don't use the app has no place in that model.

## What this changes (the user should know)
- **There is no read-only role left.** Every approver role also writes (context, assets, review). A hosted deployment can't give a stakeholder look-only access.
- **A person with no role sees nothing** (`permissions_for` already returns no permissions for no roles). `config/oidc_roles.example.yaml` gives a person in no mapped group `default_roles: [viewer]` today: that becomes an empty list, so an unmapped person signs in and gets a 403 everywhere.
- **The app loses its negative-control actor.** About 40 backend tests sign in as a viewer to prove "a read-only person changes nothing", and the launch access matrix has viewer rows. Replace them with a person who holds no role (every route 403) and keep the pure `permissions_for` unit tests for read versus write.

## Read first
- `docs/adr/0012-two-working-roles.md` and `docs/adr/0002-*.md` (the system roles).
- `backend/src/gtm_studio/domain/identity.py` (`VIEWER_ROLE`, `SYSTEM_ROLES`, `permissions_for`, `can_approve`), the catalog validator's check that `admin` and `viewer` are not approver roles (`domain/catalog_rules.py`), `auth/dev_users.py`, `services/identity.py`.
- `backend/tests/api/test_launch_access_matrix.py`, `tests/api/test_auth.py`, every test that calls `login_as("viewer")`.
- Frontend: `lib/permissions` use, the `PermissionNote`s that say "You can read this board but not generate drafts", `frontend/e2e/launches.spec.ts` and `launch-team.spec.ts` (Val).
- `config/dev_users.yaml`, `config/oidc_roles.example.yaml`, `docs/hosting.md`.

## Create / modify
- Remove `VIEWER_ROLE` and the read-only branch of `permissions_for`. A catalog that lists `viewer` as an approver role is still an error (as it is for `admin`), and an unknown role key in a dev-user or OIDC file is handled as before (created inactive, logged).
- Migration: a data migration is **not** needed (the roles table row for `viewer` is made inactive by `sync_roles`, and its grants stay). Say in Notes what happens to a user who holds only `viewer`: no permissions, and they are told "Ask an administrator for access" on the first 403 screen.
- Dev users: Val Viewer leaves `config/dev_users.yaml` (deactivated by the seed, S46f's rule). e2e: Val's checks become "a person with no role" or are dropped where they only proved read-only behaviour.
- Tests: replace the viewer rows and sign-ins as described; keep the access matrix complete (`test_every_solution_route_is_in_the_matrix`).
- Frontend: the "You can read ... but not ..." notes become the no-permission wording for a person who holds no role; no screen offers a read-only mode.
- Docs: README, `docs/hosting.md`, `docs/production-readiness.md` (a note that look-only access is gone), the CLAUDE.md files, `config/oidc_roles.example.yaml`.

## Interfaces and contracts
No endpoint changes. `GET /api/auth/me` for a person with no role has `permissions: []`.

## Acceptance criteria
- [ ] No `viewer` role exists in code, config, the catalog or the dev users.
- [ ] A signed-in person with no role gets 403 on every route that needs a permission, and the access matrix proves it for every route that names a launch, a solution, a job or a version.
- [ ] `permissions_for` is covered for no roles, an approver role and admin.
- [ ] The e2e specs pass with no Val.
- [ ] The OIDC example no longer gives anyone a default role.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
cd ../frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
Check the ports first.

## Out of scope
- A new read-only role, guests or per-launch private access (ADR-0011 is where that would be revisited).

## Notes
