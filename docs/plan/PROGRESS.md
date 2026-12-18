# Progress log

Newest entries go at the bottom. Each step appends one entry: what was built, any deviations, follow-ups, and verification evidence.

## S00 + S01: Repo and Claude Code harness (2026-11-24, Opus)
- Built:
  - git repo, `.gitignore`, README;
  - root CLAUDE.md, plus nested ones for `backend/`, `frontend/` and `gtm_catalog/`;
  - `.claude/settings.json` (permissions, plus PreToolUse, PostToolUse and Stop hooks);
  - 4 subagents and 8 skills;
  - ADRs 0001–0004, `docs/architecture.md`, ROADMAP, and full step cards S02–S15.
- Hooks are Python scripts in `.claude/hooks/`. They skip quietly until `uv` and the scaffolds exist.
- `guard_bash.py` was checked against sample commands. It denies `rm -rf` and `cat .env`; it asks before Bedrock-enabling commands, destructive DB commands and writes to the old POC; it allows ordinary commands.
- Follow-ups:
  - The user drops their brand, tier, lifecycle, asset-list and example material into `gtm_catalog/sources/` before S11.
  - Run `/fewer-permission-prompts` after M1.

## S02 Backend scaffold (2026-11-24, Sonnet)
- Built:
  - `backend/` uv project with FastAPI app factory (`create_app`), `GET /api/health`, `Settings` (`GTM_*`, repo-root-relative paths) and the `gtm` Typer CLI (`version`, `openapi`, `worker [--once]`);
  - empty layer packages (`domain`, `services`, `adapters`, `db`, `auth`, `audit`, `catalog`, `worker`);
  - import-linter contracts: layers `cli > api | worker > infrastructure > services > domain`, a pure-domain contract and a services-take-ports contract;
  - extras: `api/deps.py`, `api/openapi.py` (single OpenAPI serializer), `api/introspection.py` (`list_routes`), `Settings.defaults()`;
  - README backend quick start, plus `backend/CLAUDE.md` and `docs/architecture.md` updates.
- Deviations (full detail in the card's Notes):
  - layer 3 uses non-independent siblings (`:`), so `audit` may import `db` and `auth` may import `audit`;
  - stricter forbidden-module rules than the card;
  - dev dependency is `httpx2`, not `httpx`;
  - `backend/.env.example` not created (write denied; the README documents the variables);
  - no `step/S02-backend-scaffold` branch (`git switch -c` was denied), so the work is uncommitted on `main`.
- Cards S04, S05, S06, S07, S09, S10 and S15 were edited to match what the build found (ports in `services/ports.py`, `CatalogSource` port, `db/deps.py`, repo-root-relative paths).
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. The dependency floors were raised afterwards (`fastapi>=0.165`, `httpx2>=2.16`).
- Follow-ups: driver-qualified SQLite URLs (S05); stderr logging (S07); create `backend/.env.example` (before S10); put `%APPDATA%\Python\Python312\Scripts` on the Windows user PATH so the format and stop-test hooks run.
- Verification (from `backend/`): `uv sync` OK · `uv run pytest` 40 passed · `ruff check` clean · `ruff format --check` 27 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept · `gtm openapi` contains `/api/health`.

## S03 Frontend scaffold (2026-11-24, Sonnet)
- Built:
  - `frontend/` Vite 8 + React 19 + strict TypeScript app (solution-style tsconfig, `noUncheckedIndexedAccess`, `@/` alias), with ESLint 10 flat config and Prettier;
  - code-based TanStack Router route tree (root layout plus `/`) and a TanStack Query provider in `src/main.tsx`;
  - Tailwind 4 with a neutral CSS-variable theme, `cn()`, and shadcn `button`, `card` and `badge` added through the shadcn CLI;
  - `AppLayout` (skip link, header, main landmark) and `HomePage` (title plus placeholder card);
  - Vitest with jsdom and Testing Library (2 tests), and a Playwright smoke test on the installed Edge (`channel: "msedge"`, no browser download);
  - `frontend/CLAUDE.md` gained a Conventions section.
- Deviations (full detail in the card's Notes):
  - TypeScript is pinned to `~5.9.3`: `typescript-eslint` and `openapi-typescript` reject 6 and 7;
  - extra dependencies `@types/node` (dev) and `radix-ui` (added by the shadcn CLI);
  - the shadcn CLI could not resolve the `@` alias: files were written to a literal `frontend/@/` folder with `from "cn"` imports, plus a stray `cn` package. I moved and fixed the files, removed `cn`, and added `paths` to the root `tsconfig.json`;
  - no `frontend/.gitignore` (the root one covers it);
  - the react-refresh rule is off for `src/components/ui/**`, and Vitest `include` is limited to `src/**/*.test.{ts,tsx}`.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. The one real nit (the unused `cn` package) is fixed. The weak `getByText("Workspace")` assertion is left as is for a scaffold.
- Follow-ups: S04 adds the `/api` proxy and `src/api/`; S39 decides the dark palette; consider type-aware ESLint once there is feature code.
- Verification (from `frontend/`): `npm install` OK, 0 vulnerabilities · `npm run lint` clean · `npm run typecheck` clean · `npm run test` 2 passed · `npm run build` produced `dist/` · `npm run e2e` 1 passed (msedge) · `npx prettier --check .` clean. Everything was re-run after removing `cn`.

## S04 Dev runner, Vite proxy, OpenAPI → TS client loop (2026-11-24, Sonnet)
- Built:
  - contract-first loop: `frontend/openapi.json` (from `gtm openapi`) and `src/api/schema.d.ts` (from `npm run gen:api`) are committed, and `backend/tests/api/test_openapi_contract.py` fails when they drift from `create_app(Settings.defaults())`. `.gitattributes` keeps both LF;
  - `src/api/client.ts`: the shared `api` client (`openapi-fetch`), a middleware that sends `X-Requested-With: gtm-studio` plus credentials, `ApiError`, `isApiError` and `unwrap`; `createApiClient` is exported so tests can inject a fake `fetch`;
  - `useHealth` hook and an "API: checking / ok / unreachable" badge on `HomePage`;
  - Vite proxies `/api` to `127.0.0.1:8000`; `GTM_CORS_ORIGINS` (comma-separated, no `*`) optionally adds CORS middleware without changing the OpenAPI schema;
  - `scripts/dev.ps1` (start the API, worker and web windows, wait until the proxy reaches the API, print URLs) and `-Stop`; Playwright now starts the API (from `backend/.venv`) and Vite itself, and the smoke spec asserts "API: ok".
- Deviations (full detail in the card's Notes):
  - `dev.ps1` refuses to start when 8000 or 5173 is busy, instead of only warning;
  - the contract test resolves the schema path from `REPO_ROOT`, not the working directory;
  - Playwright runs `backend/.venv`'s Python rather than `uv run`, so `uv` need not be on PATH;
  - `-Stop` also uses a pid file (`storage/dev-pids.json`), because the worker has no port.
- Found and fixed: Windows PowerShell 5.1's `ConvertFrom-Json` doesn't unroll arrays, which broke the pid-file stop path.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. It could not run `dev.ps1`; I ran start, a refused second start, and `-Stop` by hand, and the ports were free afterwards. Drift check done (a probe route made the contract test fail, then reverted).
- Follow-ups: S06 must enforce `X-Requested-With` on state-changing requests; the `gtm-*` window titles are set but I couldn't read them back under Windows Terminal; run `/fewer-permission-prompts` after M1.
- Verification: `uv run pytest` 50 passed · `ruff check` clean · `ruff format --check` 28 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept · `npm run lint` clean · `npm run typecheck` clean · `npm run test` 13 passed (2 files) · `npx prettier --check .` clean · `npm run e2e` 2 passed (Playwright started both servers) · `dev.ps1` start/`-Stop` verified by hand · `gtm openapi` output identical to `frontend/openapi.json`.

## S05 Database foundation (2026-11-24, Sonnet)
- Built:
  - `db/base.py` (naming convention, `IdMixin`, `TimestampMixin`, and the `UTCDateTime` column type), `db/engine.py` (`make_engine` with WAL, foreign keys and `busy_timeout` on SQLite, `make_session_factory`), `db/uow.py` (`SqlUnitOfWork`), `db/deps.py` (`get_session`, re-exported by `api/deps.py`);
  - `services/ports.py` with the `UnitOfWork` Protocol and `UnitOfWorkFactory` (no SQLAlchemy in it); the app lifespan builds the engine, session factory and `uow_factory` (`create_app` stays IO-free);
  - Alembic with a programmatic `Config`: `db/migrate.py` (`upgrade`, `downgrade`, `current`, `head`, `new_revision`), `migrations/env.py` (URL from `Settings`, `render_as_batch`, `compare_type`), and the `0001_baseline` migration that creates `app_meta` and its `install_id`;
  - `gtm db upgrade | current | revision -m ... [--autogenerate]`;
  - `/api/health` gained `db: ok | error` (a `SELECT 1`); `frontend/openapi.json` and `schema.d.ts` regenerated;
  - test fixtures `migrated_engine`, `db_session`, and `client` on a migrated database; 22 new tests in `tests/service/` plus health and settings tests.
- Deviations (full detail in the card's Notes):
  - `SqlUnitOfWork.__enter__` returns itself and exposes `.session`, so S06 can hang repositories on it;
  - added `UTCDateTime`: plain `DateTime(timezone=True)` returns naive datetimes on SQLite. Migrations still render `sa.DateTime(timezone=True)`, and an end-to-end autogenerate test proves it;
  - `client` always depends on `migrated_engine`; small helpers added (`migrate.head`, `migrate.new_revision`, `database_is_up`, `sqlite_file`).
- Done on the way: the S02 follow-up for driver-qualified SQLite URLs in `Settings`.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed: `gtm db current` creating an empty database file, and a guard test for portable column types. The rest are follow-ups in the card's Notes.
- Follow-ups: S06 or S33 must make SQLite write transactions `BEGIN IMMEDIATE` (pysqlite's lazy `BEGIN` can fail at once with `SQLITE_BUSY`); the first batch migration on a referenced table needs `PRAGMA foreign_keys=OFF` in `env.py`; a readiness route (S09) should check the migration revision, not just `SELECT 1`; S06's `auth` reads use `get_session`, which never commits.
- Verification: `uv run pytest` 75 passed · `ruff check` clean · `ruff format --check` 41 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept · `gtm db upgrade` then `gtm db current` printed `0001_baseline (head)` · `npm run gen:api` + `npm run typecheck` clean · `npm run test` 13 passed · `npm run lint` clean · `npm run e2e` 2 passed.

## S06 Users, roles, permissions, dev login, sessions (2026-11-24, Sonnet)
- Built:
  - `domain/identity.py` (pure): `Permission`, `permissions_for`, `Actor`, `UserRecord` and `can_approve`. Any role that isn't `admin` or `viewer` is an approver role, and `admin` does not imply approval (separation of duties);
  - `users`, `roles` and `user_roles` tables with migration `0002_identity` (it also seeds the `admin` and `viewer` roles); `IdentityRepository` port, `UnitOfWork.identity`, `SqlIdentityRepository`, and `IdentityService` (`seed_dev_users`, `get_actor`, `record_login`);
  - `config/dev_users.yaml` (five demo users with fixed UUIDs, three placeholder approver roles) and `gtm seed dev-users`, which is idempotent and refuses production or an un-migrated database;
  - `auth/`: signed httpOnly `SameSite=Lax` session cookie (`Secure` in production, 8 h), `DevAuthProvider`, `current_actor` / `optional_actor` / `require(...)`, and a pure-ASGI CSRF middleware (`X-Requested-With: gtm-studio` on state-changing `/api` requests);
  - `GET /api/auth/options`, `POST /api/auth/dev/login`, `POST /api/auth/logout`, `GET /api/auth/me`; the routes are always mounted, and dev login answers 404 when the provider isn't `dev`;
  - `Settings.session_secret` and `auth_provider`, with a validator that refuses production with the dev provider, the built-in secret, or a secret under 32 characters;
  - test fixtures `app`, `uow_factory`, `seeded` and `login_as(role_key)`; a permanent guard test that lists every route and fails when a non-allowlisted one lacks `current_actor`; `frontend/openapi.json` and `schema.d.ts` regenerated.
- Deviations (full detail in the card's Notes):
  - `current_actor` resolves the actor through `IdentityService` and a unit of work instead of `get_session`, so one code path serves login, `/me` and every protected route;
  - production validation also requires a secret of at least 32 characters; two existing settings tests that built `Settings()` under `GTM_ENV=production` now set a real provider and secret;
  - the dev-secret warning is logged from the app lifespan, not `create_app`, because structlog defaults to stdout and would corrupt `gtm openapi > file`;
  - extras: `SeedError`, `can_approve` also requires `ASSET_REVIEW`, a 36-character limit on the login `user_id`, an explicitly named composite unique constraint;
  - the size budget (about 600 lines) is exceeded: about 750 lines of source and 700 of tests. The tests stayed because the guard and production-settings tests are acceptance criteria.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed: the seed's raw `IntegrityError` on an email collision (now a `SeedError` the CLI prints without a traceback), the unbounded login `user_id`, and the misleading constraint name. The rest are recorded above.
- Follow-ups: S33 must make SQLite write transactions `BEGIN IMMEDIATE` (still open from S05); S07 replaces the two `TODO(S07): audit` markers and audits `record_login`; S08 should make `scripts/dev.ps1` seed the dev users after `gtm db upgrade`; `npx prettier --check .` flags 9 existing frontend files that this step didn't touch.
- Verification (from `backend/`): `uv run pytest` 148 passed · `ruff check` clean · `ruff format` 57 files unchanged · `pyright` 0 errors · `lint-imports` 3 contracts kept · `gtm db upgrade` then `gtm seed dev-users` twice on a fresh database printed `5 created` and then `0 created` · `gtm db current` printed `0002_identity (head)`. Frontend: `npm run typecheck` clean · `npm run lint` clean · `npm run test` 13 passed · `npm run e2e` 2 passed (Playwright started the API with the new middleware).

## S07 Audit log, request IDs, structured logging, activity API (2026-11-25, Sonnet)
- Built:
  - `domain/audit.py` and `domain/pagination.py` (pure): `AuditAction`, `canonical_hash`, `AuditEventView`, `AuditFilters`, opaque cursor encode/decode, `Page`;
  - `audit_events` table with migration `0003_audit_events` (three indexes; on SQLite, `BEFORE UPDATE` and `BEFORE DELETE` triggers make it append-only), the `AuditLog` port, `uow.audit`, and `SqlAuditLog`, which adds to the caller's session without committing so an event and its change commit or roll back together;
  - `audit/context.py`, `audit/middleware.py`: a pure-ASGI `RequestContextMiddleware` (outermost) puts `X-Request-ID` on every response, including a 500, and writes one access line (method, path without query string, status, duration, actor);
  - `audit/logging.py`: structlog JSON (console in dev), everything on stderr, uvicorn and other stdlib loggers routed through the same renderer, chatty client libraries held at WARNING; called from the `gtm` Typer callback and the app lifespan;
  - `auth.login`, `auth.logout` and `auth.login_denied` audited in `IdentityService` and the auth routes (the two `TODO(S07)` markers are gone); `ActivityService` and `GET /api/activity` (`audit:read`) and `GET /api/activity/me`, with keyset pagination and filters; `frontend/openapi.json` and `schema.d.ts` regenerated.
- Deviations (full list and reasons in the card's Notes):
  - logging is also configured from the lifespan, because uvicorn doesn't go through the CLI;
  - stderr is looked up at write time, not captured once;
  - found by tests and measurement: `httpx` logged request URLs with query strings at INFO (now `QUIET_LIBRARIES`), and this machine's clock ticks every 15.6 ms (events in one transaction would have tied; `SqlAuditLog` now stamps strictly increasing times);
  - extras: `ActivityService`, `get_activity_service`, `record_login(actor, provider)`, the "worker stopped" message moved to stderr (S02 follow-up);
  - size: about 870 lines of source and 1,100 of tests against a budget of about 500.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed: an inline import in a test. Recorded as follow-ups: unthrottled failed sign-ins fill an undeletable table (S09/S47), and the event clock is per process (S33).
- Follow-ups: a flaky S05 test (`test_timestamps_are_set_in_python_and_come_back_as_aware_utc` compares two clock reads; it failed 1 run in 12 while the clock ticked at about 1 ms) needs `TimestampMixin` to take one clock read; S09's `docs/hosting.md` needs the Postgres `REVOKE`, uvicorn `--proxy-headers`, and the two plain-text uvicorn start-up lines; every `gtm` command except `openapi` now builds `Settings()`, so a bad `GTM_*` value also fails `gtm version`.
- Verification (from `backend/`): `uv run pytest` 245 passed · `ruff check` clean · `ruff format --check` 73 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept · `gtm db upgrade` printed `database is at 0003_audit_events`. Frontend: `npm run typecheck` clean. A live `uvicorn` on a throwaway database confirmed the response header, the audit event and the access line carry the same request ID, and that a `?token=hunter2` query string appears nowhere in the logs. The frontend lint, unit and e2e commands were not re-run (the generated types are additive and nothing in `frontend/src` changed).

## S08 Frontend login, app shell, protected routes, Activity page (2026-11-25, Sonnet)
- Built:
  - `/login` (public) lists the dev users from `GET /api/auth/options` (name, role badges, "Sign in as", and the "Development login: not for production" notice) or offers "Sign in with SSO" for `oidc`. Every other route sits under `authenticatedRoute`, whose `beforeLoad` runs `ensureQueryData(meQuery)` and redirects to `/login?next=...` (same-site paths only, `safeNext`). Unknown paths are under the guard too;
  - `useMe` (a 401 maps to `null`), `can(me, permission)`, `useAuthActions` (login and logout; both drop everything cached for the previous user and store the new `me`), `useAuthOptions`, `useActivity` (infinite query on the cursor); `createQueryClient` turns any 401 into `me = null`, so an expired session ends at `/login`;
  - `AppLayout`: sidebar (Home; Activity only with `audit:read`; Catalog disabled with "coming in S15") and a top bar with role badges and a user menu (My activity, Sign out). `ActivityPage`: "All activity" (`audit:read`) and "My activity" tabs, filters (action prefix, entity type, click a name to filter by actor), local time with a relative tooltip, click-to-copy request ID, Load more. `ForbiddenPage` is shown when the server answers 403;
  - test stack: MSW 3 with typed fixtures and handlers, `renderApp` (the real router on a memory history), the shared client given an absolute base URL in `setup.ts`; 47 new unit tests; Playwright `auth.spec.ts` (redirect, deep link, admin sees `auth.login` and survives a reload, viewer has no Activity nav and only My activity, two browser profiles attributed to their own names) and `smoke.spec.ts` now signs in first;
  - e2e backend `e2e/backend.mjs`: fresh `storage/e2e.db`, `gtm db upgrade`, `gtm seed dev-users`, then uvicorn on 8000 (`GTM_ENV=test`, mock LLM). `scripts/dev.ps1` now seeds the dev users too (the S06 follow-up).
- Deviations (full list and reasons in the card's Notes):
  - the e2e backend is a Node script, not a `.ps1` or `globalSetup`, because Playwright starts `webServer` before `globalSetup`;
  - `unwrap` returns `Exclude<D, undefined>` so hooks need no casts;
  - login and logout remove the other cached queries instead of invalidating them, so the next user never sees the last user's data;
  - the shadcn CLI installed the stray `cn` package again (removed, imports fixed); `react-markdown` was not needed; MSW 3 renamed `onUnhandledRequest` to `onUnhandledFrame`;
  - size: about 800 lines of source and 780 of tests (plus 414 of generated shadcn primitives) against a budget of about 600.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed: `safeNext` control characters, a rejected clipboard write, a failed sign-out. Left as follow-ups: a friendly error page when `/api/auth/me` fails with a 5xx, and redirecting signed-in users away from `/login`.
- Follow-ups: the actor filter becomes a select once an endpoint lists users; an API already on port 8000 is reused by e2e with its own database; `npx prettier --check .` still flags the older frontend files this step didn't touch.
- Verification (from `frontend/`): `npm run lint` clean · `npm run typecheck` clean · `npm run test` 60 passed (11 files) · `npm run e2e` 7 passed. No backend source changed, so the backend suite was not re-run.

## S09 OIDC provider skeleton, hosting notes, M1 security review (2026-11-25, Sonnet)
- Built:
  - `auth/oidc.py`: `OidcAuthProvider` (authlib authorization-code flow with PKCE; state, nonce and the verifier live in the session cookie), `safe_next` (same-site paths only), and `load_role_map` for `config/oidc_roles.yaml` (read when the API starts; a bad file stops the start). `GET /api/auth/oidc/login` and `/callback` are mounted always and answer 404 unless the provider is `oidc`;
  - sign-in: people are identified by `(oidc, sub)` and never linked by email; first sign-in provisions the user, the groups claim maps to roles (union, else `default_roles`), and a deactivated user is refused before any role change. `IdentityService.upsert_oidc_user` and `sync_roles` replace only the grants whose source is `oidc`; a role nothing declares yet is created inactive and logged, so it grants nothing;
  - audit: `user.provisioned`, `user.updated`, `user.roles_synced`, `auth.login` (with `roles_synced`) and `auth.login_denied` (with a `reason`) in the same unit of work as their change. Failures before the IdP vouched for anyone are logged, not audited (the endpoint is open and audit rows can't be deleted);
  - `Settings`: the `GTM_OIDC_*` values and `GTM_FRONTEND_BASE_URL`, with a validator that names whatever is missing when the provider is `oidc` and requires https for every URL in production;
  - `docs/hosting.md` (Entra ID and Okta registration, the overage caveat, environment variables, role map, cookies and secret rotation, the Postgres `REVOKE` for `audit_events`, proxy settings, S47 placeholders), `config/oidc_roles.example.yaml`, an ADR-0002 addendum, and the OpenAPI schema and TypeScript client regenerated;
  - tests (about 90 new): `FakeIdp` signs a real ID token, so authlib's own state, PKCE, nonce, signature, `iss`, `aud` and `exp` checks run with no network.
- Deviations (full list and reasons in the card's Notes):
  - `httpx2` is a runtime dependency (authlib prefers it), plain `httpx` was not added; `joserfc` is declared directly; authlib and the HTTP clients are forbidden in `services/` and `domain/` by import-linter;
  - `handle_callback` returns `OidcSignIn` rather than an `Actor`; an inactive user is refused before the role sync; failed sign-ins redirect to `/login?error=denied|failed`;
  - three new audit actions beyond the two the card names; the two OIDC routes join `OPEN_ROUTES` and the response-model guard exempts 302 (both for the same reason as dev login);
  - the tests replace only authlib's two network methods, not `authorize_access_token`; `config/oidc_roles.yaml` is git-ignored;
  - size: about 650 lines of source and 1,100 of tests against a budget of about 450.
- Security review (all of M1, S02 to S09): **no high or medium findings**, nothing to fix or record as a blocker. Confirmed state, nonce and PKCE enforcement, pinned signing algorithms, subject-only user matching, source-scoped role sync, the redirect guard, session guard coverage on every route but the five open ones, no anonymous audit writes in OIDC mode, parameterized SQL and `yaml.safe_load`. Considered and left alone (reasons in the card's Notes): logout doesn't invalidate a stolen cookie, dev login and DNS rebinding (dev only), email pre-registration locks a colleague out (a denial, not a takeover), the `viewer` default role for any IdP user (set *Assignment required* in Entra).
- Review: `code-reviewer` first pass **BLOCKED** on two items, both fixed: the security review wasn't recorded (this entry and the card Notes), and `authlib` was missing from `QUIET_LIBRARIES` (it logs the PKCE verifier at DEBUG; test added). Non-blocking items taken: the role-map path follows `GTM_CONFIG_DIR`, an inactive user is always refused as `inactive`, a confusing sentence in `docs/hosting.md`, and `config/oidc_roles.yaml` git-ignored. Second pass: **PASS WITH NITS**, nothing blocking. Fixed: `joserfc` is now forbidden outside `auth/` by import-linter, and a whitespace-only client ID or secret counts as missing. Recorded: the wider concurrent-sign-in race (S33) and that denials with no user record store the IdP subject as `entity_id` (ADR addendum).
- Follow-ups: the frontend's SSO link should pass `next` and the login page should show `?error=denied|failed` (S08 files); S15's catalog role sync must activate roles that OIDC created inactive (note added to that card); two simultaneous first sign-ins for one `sub` can 500 (S33); rate limits, TLS and the Postgres `REVOKE` need applying and testing in the hosted deployment (S47); the flow hasn't been run against a real IdP.
- Verification (from `backend/`): `uv run pytest` 337 passed · `ruff check` clean · `ruff format --check` 77 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept · `gtm openapi` matches the committed `frontend/openapi.json`. Frontend (regenerated client only): `npm run typecheck` clean · `npm run lint` clean · `npm run test` 60 passed. A real `uvicorn` in OIDC mode on a throwaway database: `/api/auth/options` answered `oidc`, `/oidc/login` answered 502 for an unreachable IdP, a callback with no flow started redirected to `/login?error=failed`, and dev login answered 404.

## M1 milestone review (2026-11-25, Opus)
- **Verdict: M1 done.**
  - S02–S09 are all `done`, and the full suite passes from a clean state.
  - `code-reviewer` (whole-milestone diff `0ad572a..cdff2d4`): **PASS WITH NITS**, nothing blocking. No invariant breaches: every state change is authenticated, permission-checked and audited in its own unit of work; `can_approve` keeps separation of duties; no taxonomy in code; no Bedrock in tests.
- Live walk-through (uvicorn on a throwaway database, curl, two cookie jars):
  - anonymous requests get 401, and a POST without the CSRF header gets 403;
  - the viewer and an approver (`pmm`) get 403 on `GET /api/activity`, and the admin gets 200;
  - logout ends the session;
  - Activity attributes each `auth.login` to Avery Admin, Val Viewer and Priya Marketing, and an unknown-ID attempt to `system`;
  - direct `UPDATE` and `DELETE` on `audit_events` are rejected by the triggers.
  - The browser side of the same flow is covered by `e2e/auth.spec.ts` (7 passed).
- Fixed during the review:
  - Prettier flagged 47 files. All of it was CRLF from `core.autocrlf=true`; `frontend/.prettierrc` now sets `endOfLine: auto`, and `npm run format:check` was added.
  - import-linter now forbids `sqlalchemy` and `alembic` in `services`, and `alembic` and `yaml` in `domain` (all contracts still kept).
- Decisions:
  - **ADR-0005, the catalog requirement model.** The user's first real source (the release-collateral proposal in `sources/`) has core, when-needed (triggered) and optional collateral, cumulative tiers, and GA-relative timing that is "planning context, not an approval gate". The S10 shape (`required_assets` by gate) couldn't express it.
  - **ADR-0006, backend conventions after M1:**
    - reads go through services, with one exception handler and one `get_uow_factory`;
    - a pure clock and role-key check, and file loaders out of `services/`;
    - anonymous dev-login failures are logged rather than audited, and seeding is audited;
    - a composite audit index and template test databases.
- Plan changes:
  - M2 is re-cut into S10a (conventions) → S10 (models, loader) → S10b (validator, demo) → S15 (backend) → S15b (UI), all free of user input.
  - The human-gated S11–S14 follow when the user is ready. S12's brand material is already present. S11 still needs the lifecycle gates and approvers, which no source names.
  - S15 now also covers a "no catalog" state (so the code steps don't wait for S11), hermetic test settings (`catalog_min`), the e2e backend and `dev.ps1` on the demo catalog, a `put_role` port method, and `Me.role_info`.
  - S11–S14 were updated for the new schema, sources at the top level of `sources/`, and PDF reading.
  - M3–M5 outline rows note triggers and opt-ins (S24, S27, S32), plus `BEGIN IMMEDIATE` and the worker's catalog reload (S33).
  - The Backlog gained the cross-process catalog reload, a real-IdP test, the actor-filter select and type-aware ESLint.
- Harness:
  - root `CLAUDE.md`: invariant 9 now points at the README (`.env*` is blocked by user-level rules), plus the catalog commands, `format:check`, `pdftotext` and the CRLF note;
  - `backend/CLAUDE.md`: reads through services, loaders in infrastructure, the error-handling pointer, the stricter contracts;
  - the `catalog-author` agent reads PDFs with `pdftotext` (the Read tool has no poppler here) and inventories `sources/` recursively;
  - the three catalog skills and `gtm_catalog/CLAUDE.md` follow ADR-0005;
  - `step-implementer` stops at about 1.5× the size budget instead of overrunning.
- Not done: the proposed `.claude/settings.json` allow rules were refused by the permission classifier, so they're left to the user (see the review report).
- Verification (clean state, `review/M1` branch):
  - backend: `uv run pytest -q` 337 passed in 30 s · `ruff check` clean · `ruff format --check` 77 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept (before and after tightening);
  - frontend: `npm run lint` clean · `npm run typecheck` clean · `npm run test` 60 passed (11 files) · `npm run e2e` 7 passed · `npm run format:check` clean after the fix.

## S10a Backend conventions from the M1 review (2026-11-25, Opus)
- Built:
  - one exception handler: `domain/errors.py` (`DomainError` and `NotFoundError` / `ConflictError` / `InvalidInputError` / `NotPermittedError`) and `api/errors.py` (404/409/422/403, `{"detail": ...}`), registered in `create_app`. `InvalidCursorError` and `UserConflictError` subclass them, and the activity router lost its inline `try/except` blocks;
  - pure helpers: `domain/clock.utcnow` (re-exported by `db.base`), with `TimestampMixin` stamping `created_at` and `updated_at` from one read in a `before_insert` event; `domain/identity.check_role_key`, now the only `ROLE_KEY.fullmatch`; and `db/deps.get_uow_factory`, which both service dependencies are built on;
  - the dev-user loader moved to `auth/dev_users.py` and `DevUserSeed` to `domain/identity.py`, so `seed_dev_users` takes parsed seeds and import-linter forbids `yaml` in `services/`;
  - audited seeding: `user.seeded`, `user.roles_set` and (on a re-seed that changes a profile) `user.updated`, with no actor, in the seed's unit of work, and nothing on an unchanged re-seed. Dev login with an ID that names nobody is logged (`dev sign-in denied`) and not audited, decided with `IdentityService.user_exists`; an inactive user's attempt is still audited, with `reason: inactive`;
  - migration `0004_audit_pagination_index`, which replaces `ix_audit_events_occurred_at` with `(occurred_at, id)`. A test upgrades a populated 0003 database and checks the triggers still reject UPDATE and DELETE;
  - test databases are file copies of a session-scoped `_migrated_template`. `test_migrations.py` overrides `migrated_engine` and keeps running Alembic.
- Deviations (reasons in the card's Notes):
  - the extra `user.updated` event on a re-seed (invariant 3);
  - `set_roles` returns `(added, removed)`;
  - `UserConflictError`'s detail no longer contains the email;
  - `dev_login`'s docstring (the OpenAPI description) is unchanged, to keep the schema byte-identical;
  - tests that counted every event now leave out the seed's own events;
  - size: about 800 changed lines against about 350, half of them tests.
- Review: `code-reviewer` **PASS WITH NITS**, nothing blocking. Fixed a comment and two tests that called `record_login_denied` with an ID that names nobody.
- Follow-ups:
  - correct `dev_login`'s OpenAPI description when the contract is next regenerated (S15b);
  - consider an `IdentityService.deny_dev_login` so the audit-or-log rule lives in the service (M2 review);
  - template-copied databases share one install ID;
  - the next test-speed saving would be a seeded template.
- Verification (from `backend/`):
  - `uv run pytest` 361 passed · `ruff check` clean · `ruff format --check` 83 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept (with `yaml` now forbidden in services) · `gtm openapi | diff - ../frontend/openapi.json` no diff · `tests/service/test_db_base.py` 50 of 50 runs passed.
  - Suite time, before (S09, 337 tests): 16.98 s by pytest's count.
  - After (361 tests): a paired A/B on the same tests over four rounds, migrating per test against copying the template, gave medians of 23.5 s and 15.3 s, **35% faster** (26–43% per round). Plain runs took 11.87–16.7 s on a noisy machine.

## S10 Catalog models, loader, version hash, `gtm catalog show` (2026-11-25, Sonnet)
- Built:
  - `domain/catalog.py`: frozen, `extra="forbid"` Pydantic models for the lifecycle (roles, gates, readiness categories), tiers (core, optional, timing, criteria), triggers, typed context keys, the brand and asset types (spec, prompt, rubric, gold examples), and the `Catalog` lookups: `gate`, `tier`, `asset_type` (`NotFoundError` when unknown), `approver_roles_for`, `core_assets` (with `inherits_lower`), `optional_assets`, `triggers_for`, `tier_decider`, `matrix` and `undefined_asset_keys`;
  - `catalog/frontmatter.py` (`split_frontmatter`, `rubric_criteria`), `catalog/loader.py` (`load_catalog`, `catalog_present`, `loaded_files`, and `CatalogLoadError`, which names the file and flattens Pydantic's error locations) and `catalog/hashing.py` (`catalog_version_hash`: 12 hex characters over the loaded files, with `\r\n` read as `\n`);
  - `gtm catalog show [--path P]`: the hash, gates with approver roles, tiers with timing and optional assets, the tier × gate matrix, triggers and asset keys with no folder. It exits 1 with `no catalog at <path>` or the failing file and message;
  - `tests/fixtures/catalog_min/` (neutral names: 2 roles, 2 gates, 2 tiers, 1 trigger, 4 context keys, 5 asset types, each with a redacted gold example) and the `catalog_min_dir`, `catalog_min` and `catalog_min_copy` fixtures;
  - README (`GTM_CATALOG_DIR` is repo-root-relative, `--path` is working-directory-relative) and `backend/CLAUDE.md` (layout, the `show` command, the fixtures).
- Deviations (reasons in the card's Notes):
  - duplicate context keys are a load error (a dict can't hold them), so S10b must test that rule, and the same for asset types, through the loader and not through `model_copy`;
  - a function-level import in `load_catalog` breaks the `hashing` ↔ `loader` cycle;
  - size: about 1,400 lines against about 500, mostly error-path and hashing tests.
- Review: `code-reviewer` **PASS WITH NITS**, nothing blocking. Fixed: `_table([])` crashed on a catalog with no gates or tiers (now prints `none`, with a test); the examples glob is case-sensitive on every platform; the CRLF hash test now sets the line ends itself, since a Windows checkout already has CRLF.
- Follow-ups:
  - S15: `NotFoundError` messages repeat the key they were given, so map them or make them generic before an endpoint looks one up by path parameter;
  - S10b: `count_todos` should use `loaded_files`; test the duplicate-key rule for context keys and asset types through the loader;
  - possible: move `loaded_files` to its own module to drop the local import; refuse a `slug:` or `body_md:` key in a gold example's frontmatter.
- Verification (from `backend/`):
  - `uv run pytest` 436 passed (361 before, 75 new) in about 21 s · `ruff check` clean · `ruff format --check` 109 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept;
  - `uv run gtm catalog show --path tests/fixtures/catalog_min` exits 0 with the hash `4c76dcff74e9` and the 2 × 2 matrix (`tier_big`: `gate_one` [brief, classify], `gate_two` [deep_dive]; `tier_small`: `gate_one` [brief, classify], `gate_two` []);
  - `grep -rn -i -E "gate_one|tier_big|brief|battlecard|vonage" src/gtm_studio` finds nothing.


## S10b Catalog validator, `gtm catalog validate`, demo catalog (2026-11-25, Sonnet)
- Built:
  - `domain/catalog_rules.py`: pure `validate(catalog, families=, strict=)`. It returns every problem at once, ordered by `where` then message, and covers each error rule on the card (duplicate keys, gate order and tier rank, role shape and system roles, approver roles, gates with no approvers, unknown gate or family, unknown dependency, cycle or later-gate dependency, context keys and their types, trigger tiers, core and optional overlap, tier deciders, rubric and gold-example checks, `approved_gate_values`, blank brand files). `admin` or `viewer` as an approver role is an error. The five warnings become errors with `strict`. `Issue` and `IssueSummary` are in `domain/catalog.py`;
  - `catalog/families.py` (`KNOWN_FAMILIES`), `catalog/todos.py` (`count_todos`, over `loaded_files`) and `catalog/source.py` (`check_catalog`: a load failure is one error naming the file, otherwise the validator's issues plus one `TODO(confirm)` warning per file, never an error);
  - `gtm catalog validate [--path P] [--strict]`: an issues table, `N errors, M warnings, K TODO(confirm)` and the hash. It exits 1 on any error or when there is no catalog;
  - the demo catalog, `fixtures/demo/catalog/`: the 8 old gates with role-key approvers, 3 tiers (`inherits_lower`), 24 `aha.*` context keys plus `demo.needs_setup`, the brand files and 11 asset types (spec, prompt and a 4-criterion rubric each). Every file starts with the `DEMO ONLY` marker;
  - tests (71 new): 48 rule and warning cases (42 functions, some parametrized), 10 `check_catalog` and `count_todos` tests (including the duplicate-context-key and key-versus-folder cases through the loader), 6 demo-catalog tests and 7 `validate` CLI tests. `backend/CLAUDE.md` and `fixtures/demo/README.md` are updated.
- Deviations (reasons in the card's Notes):
  - Markdown files carry the marker as an HTML comment, not a `#` heading;
  - "a tier with no core assets" uses the effective core, so with `inherits_lower` an inheriting tier is not warned;
  - one extra rule: an empty `approver_roles: []` override is an error;
  - three demo specs have `required_context` the old POC lacked, and the demo also carries `release_cutoff_values` and `readiness_categories`;
  - `check_catalog` takes an optional `todos=` so the CLI counts markers once;
  - size: about 940 lines of source and tests against about 450, mostly the one-test-per-rule requirement.
- Review: `code-reviewer` **PASS WITH NITS**, nothing blocking. Fixed: the double `count_todos` read in the CLI, a missing wrong-shape-role test for gate and spec approver lists. Recorded in Notes: the marker choice, the extra `required_context`, the demo trigger.
- Follow-ups:
  - S32 and e2e need a demo trigger on an asset that is not already core, to show a trigger adding an asset;
  - the validator does not yet check `readiness_categories[].gates`, a trigger with `tiers: []`, timing offset signs or repeats within one tier list;
  - S11 should ask whether a gate ever needs all of its roles to sign off (the model is any-of);
  - S15 wraps `check_catalog` in `FileCatalogSource`.
- Verification (from `backend/`):
  - `uv run pytest` 507 passed (436 before, 71 new) in about 32 s · `ruff check` clean · `ruff format --check` 116 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept;
  - `uv run gtm catalog validate --path tests/fixtures/catalog_min --strict` exits 0 (`0 errors, 0 warnings, 0 TODO(confirm)`, version `4c76dcff74e9`);
  - `uv run gtm catalog validate --path ../fixtures/demo/catalog` exits 0 (`0 errors, 11 warnings`, all "no gold examples"; version `5b4cfbe1aeac`), and `gtm catalog show` on it exits 0 with the 3 × 8 matrix;
  - `grep -rn -i -E "gtm_brief|battlecard|tier_1|opportunity_approved|vonage" src/gtm_studio` finds only the `KNOWN_FAMILIES` line.


## S15 Catalog in the app: service, role sync, read API, admin reload (2026-11-25, Sonnet)
- Built:
  - `services/catalog.py` `CatalogService`: `load_initial` (no catalog is the state `missing`; a catalog with errors raises `CatalogStartupError`), `reload(actor)` (validates outside the lock, audits `catalog.reloaded` or `catalog.reload_rejected`, swaps one frozen `LoadedCatalog`), `sync_roles` (creates, activates, takes over `dev_seed`/`oidc` rows, deactivates dropped catalog roles and keeps their grants; audited only on a change) and the `matrix_view`, `asset_type_view`, `brand_view` values;
  - `CatalogSource` port and `FileCatalogSource`; `IdentityRepository.list_roles` / `put_role`; `RoleRecord`, `role_kind`; `IdentityService.describe_roles`; three `catalog.*` audit actions;
  - `GET /api/catalog`, `/matrix`, `/asset-types/{key}`, `/brand` (`catalog:read`) and `POST /api/catalog/reload` (`catalog:admin`, 409 with the same body when rejected); `Me.role_info`; `catalog` and `catalog_version` on `/api/health`; the lifespan builds the service after the engine;
  - environments: `config/dev_users.yaml` has one user per demo-catalog role (7 users), `seed dev-users` warns about roles the catalog doesn't declare, the test `settings` use `catalog_min` (plus `no_catalog_settings`), e2e runs on `fixtures/demo/catalog`, `scripts/dev.ps1 -Catalog` prints the catalog it chose;
  - regenerated `openapi.json` and `schema.d.ts`; frontend fixtures carry `role_info` and the new health fields (no UI change).
- Deviations (reasons in the card's Notes): `CatalogSource.todo_count()` added; a reload commits the audit event and the role sync before the swap, and reloads are serialised by a second lock; `describe_roles` added for `role_info`; `relabelled` also holds a source takeover; the asset-type 404 is generic and its path parameter is limited to 100 characters; seven dev users instead of five (counts in three existing tests); size about 1,700 lines against 550, plus about 2,000 generated.
- Review: `code-reviewer` **BLOCKED** on one item: the asset-type 404 repeated the key from the URL (the S10 follow-up assigned to S15). Fixed, with a test that checks the generic message and the length limit. Also fixed from its notes: reloads are serialised, a fake clock replaces the comparison of two clock reads, the issue counts come from the service (`LoadedCatalog.summary`), health reads the hash once, and a test covers a reload after the catalog folder was deleted. Second review: **PASS WITH NITS**, nothing blocking. Fixed: the seed CLI tests now pin `GTM_CATALOG_DIR` to `catalog_min` (they would have read the real `gtm_catalog/` once S11 adds one), and `backend/CLAUDE.md` says an unmigrated database stops start-up. Recorded: two processes syncing a new role key at once can hit an `IntegrityError` (Backlog, with reload across processes); the dev-users test in `test_demo_catalog.py` must follow when S11 re-aligns the roles (flagged on the S11 card).
- Follow-ups:
  - the API fails with a raw `no such table: roles` when the database isn't migrated and a catalog is present (catch it in the lifespan);
  - `roles.label` is 100 characters but the validator doesn't check a catalog role's label length (matters on Postgres);
  - `check()` and `todo_count()` read the files twice;
  - the worker and other API processes keep their catalog until restart (S33; Backlog item for several API processes).
- Verification:
  - from `backend/`: `uv run pytest` 557 passed (507 before, 50 new) in about 45 s · `ruff check` clean · `ruff format --check` 121 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept · `gtm openapi | diff - ../frontend/openapi.json` prints "client in sync";
  - from `frontend/`: `typecheck`, `lint` and `format:check` clean · `npm run test` 60 passed · `npm run e2e` 7 passed (on the demo catalog);
  - manual, with `scripts/dev.ps1`: it printed the demo catalog; `POST /api/catalog/reload` gave 200; with a broken `tiers.yaml` in a scratch copy passed by `-Catalog` the reload gave 409 and the old hash `5b4cfbe1aeac` was still served; Activity showed `catalog.reloaded`, `catalog.reload_rejected` and `catalog.roles_synced` with the admin's name; the viewer and an approver got 403; `Sam Support` signed in with `role_info` label "Support".


## S15b Catalog page, and the M1 login follow-ups (2026-11-25, Sonnet)
- Built:
  - `/catalog` under `authenticatedRoute`, with `useCatalog`, `useCatalogMatrix`, `useAssetType`, `useBrand` and `useReloadCatalog` (a 409 resolves with `ok: false` and its issues; either result invalidates the catalog queries and `activity`). The header shows the hash (monospace), load time, error and warning counts, a TODO badge and a collapsible issues list; admins (`catalog:admin`) get Reload, with the result inline. With no catalog (404) it explains `GTM_CATALOG_DIR` and `fixtures/demo/catalog`, and Reload stays for admins;
  - five tabs: Matrix (renders `rows` and `cells` as the backend sent them, foundation star from `asset_types[].foundation`, optional and trigger rows, "Not defined yet"), Lifecycle, Tiers (timing as "Plan 56 days before · core due 14 days before"), Asset types (gate and audience filters, side sheet with spec, approvers, Markdown prompt, rubric and examples) and Brand (Markdown guidance, terminology tables, swatches). Chips, tabs, the sheet's Close and Reload are keyboard-reachable and labelled;
  - `components/Markdown.tsx` is the one place Markdown renders: `react-markdown` defaults (no raw HTML, shown as text) plus no images. `ui/sheet.tsx` from shadcn. The Catalog nav item is live and the "coming in S15" text is gone;
  - `RoleBadge` takes `me.role_info` (label and kind) and the local system-role list is deleted;
  - login and shell follow-ups: the SSO link carries `next` (encoded, through `safeNext`); `?error=denied` and `?error=failed` show their messages and other values are ignored; a signed-in user on `/login` is redirected to `next` or `/`; a 5xx or network error from `/me` shows "Can't reach the server" with Retry instead of the login page; `safeNext` matches the backend `safe_next` (backslash anywhere, control characters, 512 characters);
  - tests (35 new unit, 3 new e2e): `CatalogPage.test.tsx` (matrix order with optional and trigger chips, Reload for admin and viewer, 409 issues, reload failure, empty state for admin and viewer, 403, each tab, filters, sheet content and close, `<script>` and a remote image not rendered), `LoginPage.test.tsx`, `routes.test.tsx` (500 and network error, Retry recovers), `navigation.test.ts`, `AppLayout.test.tsx`, and `e2e/catalog.spec.ts`.
- Deviations (reasons in the card's Notes): login cards show role keys; images are dropped from Markdown; the server-error page is on `authenticatedRoute` only; `/login` redirects in `beforeLoad`; the reload expectation in e2e waits 20 s; extra tests; size about 1,000 lines of source and 700 of tests against about 600.
- Review: `code-reviewer` **PASS WITH NITS**, nothing blocking. Fixed: the error page no longer wraps every route (it said "can't reach the server" for any `TypeError` and nested a second `<main>`), the sheet no longer blanks while it closes, remote images are dropped, the audience options come from the data, four unused type aliases and a brittle `slice(1)` in a test are gone, and `frontend/CLAUDE.md` and `backend/CLAUDE.md` describe the new conventions. Recorded: the size overrun and the follow-ups in the card.
- Follow-ups:
  - `dev_login`'s OpenAPI description still says "Both outcomes are audited" (S15b has no backend change);
  - a reload took about 3.8 s under parallel load (S15 already notes the double file read);
  - the demo trigger adds an asset that is already core, so no trigger shows a new asset yet.
- Verification (from `frontend/`):
  - `npm run lint`, `npm run typecheck` and `npm run format:check` clean · `npm run test` 95 passed (60 before, 35 new) · `npm run e2e` 10 passed (7 before, 3 new, on the demo catalog, in headless Edge);
  - `grep -rn -E "inherits|rank|core_assets|tier_" src --include=*.tsx --include=*.ts` matches only `src/api/schema.d.ts` and `src/test/fixtures.ts`; `grep -rn -E "dangerouslySetInnerHTML|rehype-raw" src package.json e2e` is empty;
  - the card's manual check was run as e2e rather than by hand (Avery Admin: Catalog, the battlecard sheet, Reload, `catalog.reloaded` in Activity; Val Viewer: Catalog without Reload). To click it yourself: `powershell -File scripts/dev.ps1`, sign in as Avery Admin, open Catalog, open the `battlecard` asset type, press Reload and check Activity; then sign in as Val Viewer and check there is no Reload button.


## S11 Ingest the tier framework and lifecycle (2026-11-30, Sonnet)
- Built:
  - `gtm_catalog/lifecycle.yaml`: 14 approver roles, 7 gates (G0 to G6 from the lifecycle document, anchored on Aha! statuses) with their approver roles, `approved_gate_values` as a stand-in;
  - `gtm_catalog/tiers.yaml`: T1, T2 and T3 (cumulative), each with the proposal's example, three criteria, core assets and timing (T1 plan -56d / due -14d, T2 -28d / -7d, T3 due -7d); T3 has one optional asset; nine triggers (seven at every tier, `customer_conversations_change` at T2, `behavior_or_support_change` at T2 and T3);
  - `gtm_catalog/context_keys.yaml`: the description, audience and launch-tier facts, the `aha.target_ga_date` timing anchor and one boolean per trigger a fact can answer (8; the press / analyst / webinar trigger is decided by a person); `gtm_catalog/brand/`: five one-line placeholders that S12 replaces;
  - `config/dev_users.yaml` has 16 users (admin, viewer, one per catalog role; the demo catalog's `launch_owner` user is retired). The tests that counted users and roles now read the file, and `tests/service/test_real_catalog.py` (4 tests) checks that the real catalog has no errors, that the app starts on it and serves it, and that the dev users hold exactly its roles;
  - every block has a `# source:` comment and every `TODO(confirm)` was resolved or accepted; the card's Notes hold the S13 checklist (every asset key, with its gate).
- Deviations:
  - the card's order is review, then record. The Notes and this entry were written before the reviewer ran, because its acceptance criteria include them;
  - Notes and PROGRESS were written with the user's decisions, not the card's wording, where they differ: gates give the generation gate (core at G1, early-access modules at G4), co-approvers are recorded as a follow-up rather than a stop at `S11a`, and role keys reuse `pmm`, `product`, `cs` and `support`;
  - labels use `G1: ...` instead of an em dash, which the Windows console prints as `?`;
  - the S15 note said to keep a dev user for each demo role or point e2e at the real catalog. Neither was done: the demo catalog's `launch_owner` user is retired and e2e still runs on the demo catalog, signing in only as the admin and the viewer, so no dev user can approve the demo's `launch_owner` gate. A later e2e test that approves there must add the user back.
- Review: `code-reviewer` **BLOCKED** on one item: six asset keys had no gate the user named (`team_heads_up`, the four commercial and broad-audience trigger assets, and `support_impact_kb`, which is core at T1 and triggered at T2 and T3). The user answered a second round (optional at G1, triggered at G4, the KB at G1 at every tier, so no per-tier gate and no `S11a`), and the checklist was updated. Also fixed from its notes: `# source:` prefixes on two blocks, the dev-users comment, stale "only test that reads `gtm_catalog/`" docstrings, and a ROADMAP backlog line for the co-approver gap. Left: the app test sits in `tests/service/` rather than `tests/api/`.
- Follow-ups (details in the card's Notes):
  - co-approvers and claim-triggered reviewers can't be expressed (decide at the M2 review: schema step or the S36 review state machine);
  - S13 settles ten questions (the ninth, the gate of `battlecard`, was assumed to be G1 by analogy with `support_impact_kb` and not asked): paired and "or" assets, the changelog's audience, whether `customer_notice` and `customer_email` merge, the missing foundation and tier-decider assets, and each asset's approvers. Every asset key already has the gate the user named (core, `team_heads_up` and `support_impact_kb` at G1; the nine triggered assets at G4);
  - `approved_gate_values` is a placeholder until S17 and S19; the lifecycle document's governance decisions (Launch Tier field and decision-maker, claim owners, SLAs) still need ratifying.
- Verification:
  - from `backend/`: `uv run pytest` 560 passed (557 before; `test_real_catalog.py` has 4 tests, one of them moved from `test_demo_catalog.py`) · `ruff check` clean · `ruff format --check` 122 files formatted · `pyright` 0 errors · `lint-imports` 3 contracts kept;
  - `uv run gtm catalog validate`: 0 errors, 32 warnings (26 for the 24 asset keys with no folder yet, "no asset type decides the tier", 5 brand placeholders), 5 TODO(confirm), version `340bf600b560`;
  - `uv run gtm seed dev-users`: `dev users: 10 created, 0 updated, 6 unchanged; roles: 10 created`, no catalog warning;
  - `git status --short gtm_catalog/`: only `brand/`, `context_keys.yaml`, `lifecycle.yaml` and `tiers.yaml`, nothing under `sources/`;
  - from `frontend/`: `npm run e2e` 10 passed (on the demo catalog).
- `gtm catalog show` (reviewed by the user on 2026-11-30; the matrix is empty because no asset type exists until S13):

```
version 340bf600b560

gates, in order
  1  opportunity_hypothesis  G0: Opportunity hypothesis                approvers: product
  2  solution_asset_plan     G1: Solution asset plan and first drafts  approvers: product
  3  validated_direction     G2: Validated direction                   approvers: product, pmm, product_enablement
  4  engineering_handoff     G3: Engineering handoff                   approvers: engineering_lead, product
  5  early_access_readiness  G4: Early access readiness                approvers: product, support, cs
  6  ga_content_readiness    G5: GA content readiness                  approvers: product, pmm, product_enablement
  7  post_launch_review      G6: Post-launch review                    approvers: product

tiers, by rank (each also gets the core assets of the tiers below it)
  1  t1  T1: Strategic launch        timing: anchor aha.target_ga_date, plan start -56d, core due -14d
  2  t2  T2: Notable release         timing: anchor aha.target_ga_date, plan start -28d, core due -7d
  3  t3  T3: Continuous improvement  timing: anchor aha.target_ga_date, core due -7d; optional: team_heads_up

core assets by tier and gate
      opportunity_hypothesis  solution_asset_plan  validated_direction  engineering_handoff  early_access_readiness  ga_content_readiness  post_launch_review
  t1  -                       -                    -                    -                    -                       -                     -
  t2  -                       -                    -                    -                    -                       -                     -
  t3  -                       -                    -                    -                    -                       -                     -

triggers
  workflow_change                 solution.needs_workflow_change           -> onboarding_guide                            every tier
  technical_surface_affected      solution.affects_technical_surface       -> technical_guide                             every tier
  commercial_terms_change         solution.changes_commercial_terms        -> pricing_service_description, deal_guidance  every tier
  professional_services_in_offer  solution.includes_professional_services  -> service_delivery_guide                      every tier
  partner_involved                solution.partner_involved                -> partner_enablement                          every tier
  customers_must_discover_or_act  solution.customers_must_discover_or_act  -> customer_notice                             every tier
  broad_audience_justified        (a person decides)                       -> press_analyst_content, webinar              every tier
  customer_conversations_change   solution.changes_customer_conversations  -> battlecard                                  tiers: t2
  behavior_or_support_change      solution.changes_behavior_or_support     -> support_impact_kb                           tiers: t2, t3

asset keys with no asset type folder
  battlecard, changelog, community_hub_entry, cs_impact, customer_email, customer_notice, customer_value_positioning, deal_guidance, enablement_snippet, internal_briefing_training, onboarding_guide, partner_enablement, pitch_deck_datasheet, press_analyst_content, pricing_service_description, product_page, release_notes, sales_play, se_demo, service_delivery_guide, support_impact_kb, team_heads_up, technical_guide, webinar
```

The same catalog as bundles (effective core after inheritance, from `Catalog.core_assets`):

| Tier | Core assets | Optional | Triggers that apply |
|---|---|---|---|
| T1 | 14: customer_value_positioning, sales_play, battlecard, se_demo, internal_briefing_training, support_impact_kb, cs_impact, pitch_deck_datasheet, product_page, customer_email, enablement_snippet, community_hub_entry, release_notes, changelog | none | 7 (the every-tier ones) |
| T2 | 4: enablement_snippet, community_hub_entry, release_notes, changelog | none | 9 (7, plus `customer_conversations_change` and `behavior_or_support_change`) |
| T3 | 2: release_notes, changelog | team_heads_up | 8 (7, plus `behavior_or_support_change`) |

## S12 Ingest the user's brand guidelines (2026-11-30, Sonnet)
- Built:
  - `gtm_catalog/brand/voice.md` (about 620 words without comments): the three voice pillars and positioning from the brand guide, headline / subhead / CTA case rules, AP-style commas and dates (user decision), plain-language rules and a 7-row do/don't table from the UX guide;
  - `claims.md` (about 275 words): proof rules from the lifecycle document (ground every claim, flag conflicts, keep dates conditional, no early outcome data as a public claim, flag specialist claims) and the release notes' four entitlement categories;
  - `legal.md` (about 350 words): availability labels as the 2026.3 release notes write them, conditional-date and commitment rules, review triggers (Legal, Security, Finance), and a standing rule not to write legal text of our own;
  - `terminology.yaml`: 10 product names, 16 preferred terms, `banned_external` empty;
  - `visual.yaml`: 15 colours (14 palette values, all seven semantic roles), 3 font stacks, the primary logo, and the V symbol under `slide.logomark`. `brand/assets/` holds the two logo SVGs the user approved committing. `gtm_catalog/CLAUDE.md` now lists `assets/`.
- Deviations (details in the card's Notes):
  - the sources are thinner than the card assumes: the brand guide has no claims, legal or terminology content, the UX guide is UI microcopy, and product names and availability labels come from the 26.3 blog and release notes (with the user's agreement);
  - 17 `TODO(confirm)` remain, by agreement, because they need Legal, a product-naming owner or the missing "VCC Terminology Guidelines" (grouped by owner in the card);
  - the role-to-colour mapping is inferred, as the guide defines no roles, and `success` is Cyan by the user's decision;
  - the user decisions the card asked for: brand guide wins, logos may be committed, Agent Workspace is separate from Intelligent Workspace, the UX "log in" rule dropped.
- Sign-off: the user signed off `terminology.yaml` and `legal.md` as drafted on 2026-11-30 (open TODOs accepted as follow-ups). After sign-off, two small reviewer-driven edits touched them (a comment in `terminology.yaml`, and an unsupported "(a release number, not a calendar date)" removed from `legal.md`); the user is told in the report.
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. It re-checked the content against the PDFs with `pdftotext`: all palette values, the brand guide pages cited, the UX guide sections and the release-note wording hold. Fixed: the headline example that broke its own rule, the acronym exceptions, the "space is tight" scope of Latin abbreviations, the inferred release-number remark. Left as follow-ups in the card: brand Markdown comments reach the Catalog page and the prompt prefix unless stripped; the logo files aren't in the version hash and the validator doesn't check hex or logo paths; Cyan and Orange fail WCAG contrast as text; S35 should settle the soft-flag behaviour.
- Follow-ups (details in the card's Notes): Legal's text for `legal.md`; the "VCC Terminology Guidelines"; a white logo and the logo fill (`#231F20`); S39 to take the icons folder, gradients and the font files; consider extending `Visual` (logomark, white logo) and scoping a term to asset types.
- Verification:
  - `uv run gtm catalog validate` (from `backend/`): 0 errors, 32 warnings (27 are the S13 asset-type gaps, 5 are the brand TODO counts), 17 TODO(confirm), version `c411391a9e07`; `--strict` fails only on the S13 gaps;
  - `uv run pytest` 560 passed (no code changed, run again after the review fixes); the reviewer also ran `ruff check .` and `lint-imports` clean (3 contracts kept);
  - hex check of `visual.yaml`: 15 of 15 valid, all seven semantic roles present; the palette hex values match the RGB values printed in the guide, 14 of 14; both logo paths resolve;
  - word budget: `voice.md` + `claims.md` + `legal.md` about 1,820 words with comments (card limit 2,500);
  - `git status --short gtm_catalog/`: the five brand files, `brand/assets/` and `CLAUDE.md`; nothing under `sources/`.

## S13 Define the user's asset types (2026-11-30, Sonnet)
- Built:
  - nine asset types in `gtm_catalog/asset_types/<key>/` (`spec.yaml`, `prompt.md`, `rubric.md` each): the foundation pair `tier_classification` (decides the tier, foundation) and `customer_value_positioning` (foundation, the brief equivalent); T3 and T2 core `release_notes`, `changelog` (internal), `enablement_snippet`, `community_hub_entry`; `support_impact_kb` (external, G1); `onboarding_guide` (G4, trigger `workflow_change`); `internal_launch_video` (T1 optional). Rubrics have 5 or 6 criteria each, with 5, 3 and 1 anchors, and the four external types (`release_notes`, `community_hub_entry`, `support_impact_kb`, `onboarding_guide`) carry Grounding, Brand and terminology, and Compliance;
  - nine new context keys in `context_keys.yaml` (problem statement, customer value, what changes, capabilities, customer actions, prerequisites, availability status, support impact, demo flow), each tied to a question in the proposal or a section of the release notes;
  - `tiers.yaml`: `tier_classification` added to T3 core (so every tier plans it), `internal_launch_video` as T1 optional, and the "S13 decides" comments replaced by the user's answers;
  - the 17 left-out assets as one line each in the ROADMAP backlog;
  - two taxonomy-free tests in `test_real_catalog.py` (one tier decider that every tier plans; every rubric has grounding, external ones also brand and terminology, and compliance), with the heading rule written into `gtm_catalog/CLAUDE.md` and `backend/CLAUDE.md`.
- Deviations (details in the card's Notes):
  - the card says "data only"; I added the two tests, and changed `tiers.yaml` and `context_keys.yaml` as the procedure and S11's Notes call for;
  - no spec sets a `route` (the default `writer` applies), because `config/models.yaml` doesn't exist yet;
  - the sources name no tier-classification asset, no brief and no video: those three are the user's additions, and the structures of five types are inferred (no template in the sources).
- Sign-off: the user signed off the nine types on 2026-11-30 and accepted every inferred approver. For `onboarding_guide` they said Enablement creates it and the whole group of teams that use it must sign off. **The catalog can't express "all of", so any one of product, support or cs can approve it alone: a known gap, first concrete case for the co-approver backlog item.**
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. Applied: the trigger list dropped from the `tier_classification` prompt, the heading rule documented, the `battlecard` gate question (S11 Q9, never asked) added to the backlog, a narrower header comment. Left as follow-ups: pass the confirmed tier into prompt assembly (S34/S35) for the "Depth by tier" sections, and strip HTML comments there.
- Follow-ups (details in the card's Notes): define the 17 left-out assets (every T1 asset gets `depends_on: [customer_value_positioning]`); an internal support brief now that `support_impact_kb` is external; word limits for `changelog`, `enablement_snippet` and the video; S14 gold examples (the 2026.3 release notes fit `release_notes`); the co-approver decision at the M2 review.
- Verification:
  - `uv run gtm catalog validate` (from `backend/`): 0 errors, 43 warnings, 28 `TODO(confirm)`, version `0bc01e3f97ca`. The warnings are the 9 missing gold examples (S14), the 18 undefined-key warnings for the 17 left-out assets, and 16 per-file TODO counts (11 new markers from S13, 17 from S12); `--strict` fails only on the first two kinds;
  - `uv run gtm catalog show`: none of the nine types is listed as undefined; the 17 undefined keys match the backlog line for line; the matrix shows the T3 core at G1 for every tier;
  - `uv run pytest` 562 passed (560 before, plus the two new tests); `ruff check .` and `ruff format --check .` clean; `pyright` 0 errors; `lint-imports` 3 contracts kept;
  - `git status --short`: only `gtm_catalog/` (asset types, `tiers.yaml`, `context_keys.yaml`, `CLAUDE.md`), `backend/` (one test, one CLAUDE.md) and `docs/plan/`; nothing under `sources/`.

## Re-plan: generate-first vertical slice (2026-11-30, Sonnet, planning only)
- Why: S14 (gold examples) waits on the user's colleagues, and the roadmap held M3 behind `/review-milestone M2`. The user asked for the quickest path to a UI where product context goes in and tier-appropriate, brand-conformant drafts come out, with every other step resequenced behind that proof.
- Findings (read-only research):
  - S14 blocks nothing in code (a missing example is a validator warning; prompts and specs don't reference examples). The real blocker for M3+ was the process (cards written at the M2 review).
  - The catalog can already drive generation: 9 asset types, the brand layer, 3 tiers. With today's catalog T3 plans 3 assets, T2 plans 5 and T1 plans 7 (the other 7 T1 core types are undefined).
  - Nothing exists on the generation side: no solutions, facts, jobs, assets or `llm_calls`, no `LLMClient`, and neither `anthropic` nor `boto3` is a dependency.
  - Aha! exports differ between samples (different column names, several sheets), so the importer has to work with any column set.
- Decisions (the user's answers): notes and documents first, and Aha! CSV/XLSX in the slice too (amended during planning); chunks, notes and Aha! columns are the facts, with no LLM extraction yet; Sonnet 5.5 for drafting while the flow is tuned; one Aha! row is one solution; columns are read by labelled pass-through plus editable aliases plus a preview, with no LLM column interpretation. The user says AWS access is ready. That is not an approval of any Bedrock call; S30 and the checkpoints each need one.
- Built (documents only, no code, catalog or config change):
  - `docs/adr/0007-generate-first-slice.md`;
  - the MV milestone in `ROADMAP.md`, with S14 and the M2 review set to `blocked`, and every moved or deferred M3 to M5 step annotated;
  - ten step cards: S28, S29, S30, S16, S21, S17, S31, S34, S32 (with S33) and S27 (with S38);
  - three backlog items from the slice.
- Deviations from the original plan: S33 and S38 are folded into the S32 and S27 cards, so `/implement-step` finds one card per ID; the deferred remainder of a trimmed step gets a `b` suffix when it is carded; the `bedrock-smoke` skill needs a small update in S30 (three calls, tokens instead of dollars).
- Follow-ups: run `/implement-step S28` (or `next`); the user shares 2 to 3 real Aha! exports before S17; confirm the AWS region and the model ID or ARN before S29.
- Verification: `git status --short` shows only `docs/` changes plus the plan file under `.claude/plans/`; `uv run gtm catalog validate` still reports 0 errors, 43 warnings, 28 `TODO(confirm)` and version `0bc01e3f97ca`, the same as after S13.

## S28 LLM port, MockLLM and the llm_calls log (2026-12-01, Sonnet)
- Built:
  - `domain/llm.py`: `PromptBlock`, `GenerationRequest`, `Usage`, `LLMResult`, the typed errors (`LLMError`, `LLMRefusalError`, `LLMTruncatedError`, `LLMProviderError`), `FACT_ID_PATTERN`, `LlmCallRecord` and `prompt_hash`;
  - `services/ports.py`: the `LLMClient` and `LlmCallRepository` ports, with `uow.llm_calls`; `services/llm.py`: `LlmService.generate`, which calls the client outside any transaction and records every outcome (`ok`, `refusal`, `truncated`, `error`) in its own unit of work, re-raising a failure;
  - `adapters/llm/mock.py`: `MockLLM`, whose default answer is the smallest valid instance of the `output_model` built from its JSON schema (one item per list, `fact_ids` cites up to two `F:` IDs from the request), with custom responders, canned lists, `MockLLM.raising(error)` and `.calls`; `adapters/llm/__init__.py`: `build_llm_client` (`bedrock` raises `NotImplementedError("S29")`);
  - `llm_calls`: model, repository, migration `0005_llm_calls` (index on `created_at`; token counts and `prompt_hash`, no text column); `api.deps.get_llm_service`, which builds the client on first use. No endpoint.
- Deviations (details in the card Notes): one `LlmCallRecord` instead of fourteen `record` arguments; `LLMError` carries `usage`, `model` and `request_id`; a failed row write is swallowed on the success path too; `purpose` and `route` bounded to the column sizes; the client is built lazily, not in the lifespan; lists get one item in the mock; the migration tests now name 0005 as head.
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. Applied: `max_length` on `purpose` and `route` (with a test), and the `type: ignore` lines removed from the service test. Left as follow-ups: a lock or a lifespan build for the client, and a backstop for non-typed exceptions (both S29); the mock's `fact_ids` limits (S34).
- Follow-ups: S29 (Bedrock adapter; needs `uv add anthropic boto3` approved, and the AWS region and model ID or ARN confirmed), then S30 (**the user approves the run**). The context track (S16, S21, S17) is independent and can go first.
- Verification (from `backend/`):
  - `uv run pytest` 596 passed (562 before, plus 34 new);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 132 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 3 contracts kept;
  - `test_models_and_migrations_agree` passes with `0005_llm_calls`; no Bedrock call anywhere (there is no adapter).

## S29 Bedrock adapter and `config/models.yaml` (2026-12-01, Sonnet)
- Built:
  - `adapters/llm/bedrock.py`: `BedrockLLM(routes, settings, sdk_client=None)` implements `LLMClient`. One call is a streamed `messages.stream` with the schema in `output_config.format`, `output_config.effort` always set and `cache_control` on the blocks the request marks; `stop_reason` is checked first (`refusal` is `LLMRefusalError`, `max_tokens` and `model_context_window_exceeded` are `LLMTruncatedError`), then the text is validated. Every SDK, botocore and schema failure is an `LLMProviderError` carrying `usage`, `model` and `request_id` where known. The SDK client (`AnthropicBedrockMantle`, or `AnthropicBedrock` for `client: legacy`) is built lazily on the first call, under a lock, and only when `allow_bedrock` is set;
  - `adapters/llm/routes.py` and `config/models.yaml`: `ModelRoutes` (client, optional region, routes of `model` + `max_tokens`) with `load_model_routes` and `require(name)`; every fault is a `ModelRoutesError` naming the file and field. Committed values: region `us-east-1`, `writer` is `anthropic.claude-sonnet-5-5` (16000), `smoke` is `anthropic.claude-haiku-5-5` (1024);
  - `build_llm_client`: `bedrock` is refused without `GTM_ALLOW_BEDROCK`, loads the routes file, builds no SDK client, and imports the Bedrock module only on that path (a subprocess test proves `mock` never loads `anthropic`, `boto3` or `botocore`);
  - `Settings.models_path` / `models_file`; the README table (`GTM_MODELS_PATH` and the three Bedrock rows); a fourth import-linter contract keeping the SDKs inside `adapters/`; `uv add anthropic boto3` (anthropic 2.15.0, boto3 1.44.16).
- Deviations (details in the card Notes):
  - the schema goes in `output_config.format` on a stream, not `messages.parse` or `output_format=`: the SDK parses at the end of the text block, before `stop_reason` arrives, which would have turned a truncation into a validation error;
  - `models_path` is `Path | None` plus `models_file` (the OIDC role-map shape, under `GTM_CONFIG_DIR`);
  - a request over its route's `max_tokens` is refused, not clamped; a blank system block is dropped and its breakpoint moves back;
  - S28's `test_bedrock_is_not_built_yet` became "bedrock is not built unless allowed";
  - about 870 lines against the 400 budget; the excess is tests.
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. Applied: `model=route.model` on status, connection and other SDK failures; a status-error test that can fail (only a 400 repeats the provider's reason); the Haiku and `legacy` parameter question added to the S30 list. Not applied: the `.claude/plans/` folder stays untracked and out of the commit.
- Follow-ups:
  - S30 (**the user approves the run**) confirms: Mantle with the ARN form or `legacy`; the request-ID header name; Haiku 5.5 enabled; `effort` and `format` accepted by the smoke model and by `legacy`; the 400 reason text being enough to diagnose; real cache write and read counts;
  - a `LlmService` backstop for non-typed exceptions, and a lock or lifespan build for the client in `get_llm_service`: both decided as not needed for now (card Notes);
  - `Effort` in the port is `low | medium | high`, so `xhigh` and `max` can't be requested;
  - refusal-fallback middleware, the budget guard and pricing stay deferred (S29b).
- Verification (from `backend/`):
  - `uv run pytest` 641 passed (596 before, plus 45 new in `test_bedrock_adapter.py` and `test_model_routes.py`; one S28 test in `test_llm_deps.py` was rewritten);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 136 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 4 contracts kept;
  - no AWS call anywhere: every test uses a fake SDK, and the `bedrock` marker stays deselected.

## S30 Bedrock smoke run, checkpoint 1 (2026-12-01, Sonnet)
- Built:
  - `scripts/smoke_bedrock.py`: three calls on the `smoke` route through `build_llm_client` (provider forced to `bedrock`) and `LlmService`, with a made-up schema and a 4,700-token static system block; four checks (structured output at `effort=low`, cache read on the repeat, an instruction inside a `<document>` wrapper not followed, three rows in `llm_calls`). It refuses without `GTM_ALLOW_BEDROCK=1` (exit 2), checks for the `llm_calls` table before sending, stops at the first typed error with a likely cause and AWS's own denial text (account IDs hidden), and prints counts, never the prompt or credentials;
  - `backend/tests/bedrock/test_smoke.py`: the same `run_checks` as one assertion, marked `bedrock` and skipped without `GTM_ALLOW_BEDROCK=1`; it reads `GTM_MODELS_PATH` at import;
  - `bedrock-smoke` skill updated to the three calls, token counts and the permission-based error mapping; `backend/CLAUDE.md` gained "Which AWS permission a route needs"; `config/models.yaml` has a comment (values unchanged).
- Outcome (the **working combination**): `client: legacy` (`AnthropicBedrock`), region `us-east-1`, and `model` = the account's **application inference profile ARN**, which wraps Claude Sonnet 5.5. `effort=low`, structured output through `output_config.format` and `cache_control` are all accepted there. Cache: 4,717 tokens written, 4,717 read on each of calls 2 and 3. The injected instruction was not followed. Latency about 4 s for the call that writes the cache, 1 s after.
- Findings on the way (three refused calls, each a 403, nothing billed): `mantle` needs `bedrock-mantle:CreateInference` on `project/default`, which the SSO role lacks; `legacy` with the generic `us.anthropic.claude-haiku-5-5` profile needs `bedrock:InvokeModelWithResponseStream`, which it also lacks. The role is allowed on one resource only, the application profile that Claude Code runs on. Credentials were never the problem. The ARN has the account ID, so it lives in git-ignored `storage/models.local.yaml`, selected with `GTM_MODELS_PATH`; the committed `models.yaml` still says `mantle` and the Haiku and Sonnet model IDs.
- Deviations: the `smoke` route runs on Sonnet 5.5 here, not Haiku (the only model the role may call), so a run costs about 1.6 cents instead of about half a cent. A shared `run_checks` in the script is loaded by the test instead of repeating the checks. A fourth check (rows in `llm_calls`) and the 4,700-token prefix with a per-run ID were added so the cache check cannot pass on an old entry.
- Follow-ups: `request_id` is empty under `legacy`, so `llm_calls.provider_request_id` is NULL; S34 reads the `writer` route from the same local file; Mantle needs an admin allow only if the project wants it later; a cheaper Haiku application profile would cut the smoke cost.
- Verification (from `backend/`):
  - `uv run pytest -q` 641 passed, 1 deselected (the bedrock test); `uv run ruff check . ../scripts` clean; `uv run ruff format --check` 138 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 4 contracts kept;
  - real calls, each approved in the session: the script run (PASS on all four checks) and `GTM_ALLOW_BEDROCK=1 uv run pytest -q -m bedrock` (1 passed). Token totals for those two runs (6 calls): input 332, output 412, cache write 9,433, cache read 18,866, about 3 cents at list prices. Earlier, three refused calls recorded 0 tokens.

## S16 Solutions, context sources, facts and snapshots (2026-12-01, Sonnet)
- Built:
  - `domain/solution.py`: `Solution`, `ContextSource`, `Fact`, `FactVersion`, `FactView`, `Snapshot`, `SnapshotView`, `fact_display_id` (`F:<keypath>`), `value_hash` (sha256 after NFC, strip and whitespace collapse; case counts), `slugify` (`[a-z0-9_]`, never `.`), `snapshot_hash` (sha256 over the sorted `(keypath, value_hash)` pairs) and the size limits; five new `AuditAction`s (`solution.created`, `solution.tier_set`, `context.note_added`, `context.source_removed`, `context.snapshot_built`);
  - `SolutionRepository` and `ContextRepository` ports (`uow.solutions`, `uow.context`), their SQL versions in `db/repositories/solution.py`, six ORM tables in `db/models/solution.py` and migration `0006_solutions_context`; a fact's current version is the highest `version` whose source is live, and nothing is deleted;
  - `SolutionService` (`create`, `get`, `list_for_actor`, `set_tier`, checked against the loaded catalog) and `ContextService` (`add_note`, `remove_source`, `current_facts`, `build_snapshot` idempotent by content hash, `current_snapshot_hash`), each change audited in its own unit of work with the solution as the audit entity, and no note text or title in any `details`;
  - seven routes under `/api/solutions` (reads `solution:read`, writes `context:write`), the regenerated `frontend/openapi.json` and `schema.d.ts`; the `audit_fails` test fixture; `backend/CLAUDE.md` and ADR-0007 updated.
- Deviations (details in the card Notes): `SnapshotFact` is only an ORM row (snapshot members come back as `FactView`); `solution.created` keeps the name in `details`; setting an unchanged tier and removing an already removed source are no-ops with no event; the note's label defaults to `Note`; the migration was hand-tidied from the autogenerated file.
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. Left as follow-ups: a second source supplying an unchanged value is not recorded as a source, so removing the first would hide the fact (S17/S23); concurrent writers can hit a unique constraint (S32/S33); `context_sources` has no `updated_at` (the card's column list). The `.claude/plans/` folder stays untracked and out of the commit.
- Follow-ups: S21 (documents) and S17 (Aha! import) build on the keypath and version rules here; S31 reads `current_facts` and `build_snapshot`; S36 narrows who may set the tier.
- Verification (from `backend/` and `frontend/`):
  - `uv run pytest -q` 739 passed, 1 deselected (641 before, plus 98 new in `test_solution_domain.py`, `test_context_service.py`, `test_solution_service.py`, `test_solutions_api.py` and `test_migrations.py`);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 149 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 4 contracts kept; `uv run gtm openapi | diff - ../frontend/openapi.json` in sync;
  - `npm run typecheck` clean; `npm run test` 95 passed (12 files); `npm run lint` and `npm run format:check` clean;
  - no Bedrock call: nothing in this step uses an LLM.

## S21 Document upload, text extraction and heading chunks (2026-12-01, Sonnet)
- Built:
  - `POST /api/solutions/{id}/documents` (multipart, one file, `context:write`): 201 for a new source, 200 with `already_present` when the same bytes were added before, 413 over the limit, 422 for anything unreadable. `ContextService.add_document` checks size and solution, extracts **outside any transaction**, stores the blob, then writes source, facts and the `context.document_added` event in one unit of work (details: IDs, sha256, size, chunk count; never text or file name);
  - `BlobStore` and `DocumentExtractor` ports; `adapters/storage/local.py` (`LocalBlobStore`: key `ab/cd/<sha256><.ext>`, key shape and root checks, temp file + `os.replace`); `adapters/docs/chunk.py` (heading chunks, stable unique slugs, long sections cut on paragraphs then at a space) and `adapters/docs/extract.py` (md, txt, docx, pdf readers returning structured sections, content sniffing, ZIP size read before extraction, page, text and chunk caps, a worker-thread time limit plus a deadline the readers check);
  - `domain/documents.py` (`DocumentLimits`, `BlobRef`, `Chunk`, `ExtractedDocument`, `DocumentAdded`, `display_file_name`, `file_suffix`), `PayloadTooLargeError` (413), `ContextRepository.find_live_source_by_blob`, nine settings (`GTM_MAX_UPLOAD_BYTES`, `GTM_UPLOAD_EXTENSIONS`, `GTM_DOC_*`, in the README table), a fifth import-linter contract (`docx` and `pypdf` only under `adapters/`), `pypdf` in `QUIET_LIBRARIES`, the regenerated OpenAPI client, `make_docx` and `make_pdf` fixtures (no binary samples committed).
- Deviations (details in the card Notes): `Chunk` has a `slug`; repeat suffixes are `_2` (the slug alphabet has no `-`); 200 vs 201 for a repeated file; a binary renamed `.md` is refused (not indexed as text); the chunker also reads `#` to `######`, ignores `#` lines in code fences and cuts an over-long paragraph; **`.gitignore` `storage/` became `/storage/`** because it also ignored the new `adapters/storage/` package.
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. Fixed: long file names keeping their extension, the UTF-16 byte-order-mark bypass of the binary check, an empty `GTM_UPLOAD_EXTENSIONS`. Left as follow-ups: same bytes under two extensions are two sources; concurrent identical uploads (single-writer until S33); a blob key tidiness check.
- Follow-ups: hosting needs subprocess isolation for extraction, a proxy body-size limit (Starlette spools the whole upload before the handler can refuse it) and a retention and scanning decision for `storage/blobs/`; S27 shows `already_present` and the fact count. The step ran about 730 lines of source and 1,200 of tests against a budget of 500 for both: budget source and tests separately on later cards.
- Verification (from `backend/` and `frontend/`):
  - `uv run pytest` 881 passed, 1 deselected (739 before, plus 142 new in `test_chunking.py`, `test_extractors.py`, `test_blob_store.py`, `test_documents.py` (service and API), and additions to `test_settings.py`, `test_errors.py` and `test_audit_domain.py`);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 160 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 5 contracts kept; `uv run gtm openapi | diff - ../frontend/openapi.json` in sync;
  - `npm run typecheck`, `npm run lint` and `npm run format:check` clean; `npm run test` 95 passed (12 files);
  - manual: a real uvicorn server on a temporary database and storage folder took the demo PRD (201, 12 facts), the same file again (200), and a binary renamed `.md` (422); one hash-named file on disk;
  - no Bedrock call: nothing in this step uses an LLM.

## S17 Aha! CSV/XLSX import that survives any column set (2026-12-02, Sonnet)
- Built:
  - `POST /api/aha/preview` (multipart, `import:run`) stores the upload and shows every sheet with its row labels (the first 200) and, for one sheet and row, how each column is read (`recognised`, `passed_through` or `ignored`, with whether it has a value, a 200-character sample and a `tier_hint`); `POST /api/aha/import` (`import:run` and `context:write`) turns one row into facts in a new or an existing solution. An import never sets the tier and starts nothing.
  - **Every non-empty cell is a fact**, keypath `aha.<slug>` with the header as its label (`.1`, `.2` for a cell over the chunk limit, cut by the S21 chunker); `config/aha_columns.yaml` only tags a column with a catalog context key (aliases, record-type prefixes, the tier concept, the noise-column regexes), and a concept whose key the loaded catalog lacks is skipped with a warning. The same row again writes nothing; a changed value is version n+1; a column a later file lacks keeps its facts; the audit event (`import.aha_row_imported`) holds counts and no cell text.
  - `domain/aha.py` (pure: header normalisation ported from the old POC, `classify_columns`, `plan_row`, `row_label`, `tier_hint`), `adapters/aha/` (`LocalAhaTableReader`: CSV with BOM/cp1252/delimiter detection, XLSX read-only with cached values only, HTML cells to text, caps; the YAML loader), `services/aha.py` (`AhaImportService`), `api/routes/aha.py`.
  - `aha_uploads` table (migration `0007_aha_uploads`, port and repository): only the uploader can import from an upload, anyone else's key is a 404. Six `GTM_AHA_*` settings (in the README table), `openpyxl` (approved), added to the import-linter contract that keeps document-format libraries inside `adapters/`.
- Deviations (details in the card Notes): `plan_row` and `row_label` take the table, not a sheet name or a row; two config keys beyond the card (`record_prefixes`, `tier_context_key`, so no Aha! record type or catalog key is in code); the `aha_uploads` table for ownership; extra preview fields; an unchanged import writes no source and no event; the committed fixtures are **synthetic stand-ins** for the two real exports (the user's choice), and the real files are exercised only by a test that skips when they are absent.
- Real exports (headers and counts only): epics list 14 columns and 308 rows (2 recognised, 12 passed through, a description cell of 3,588 characters in 2 pieces, 27 rows with no solution name named by the opportunity); features list 6 columns and 77 rows (1 recognised, 1 ignored comments column). Neither has a tier or a GA date column. Every row of both plans with no non-empty cell dropped.
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. Fixed: the stale test rule in `backend/CLAUDE.md`, a length limit on the column names in the import body, the loose `tier_hint` match (`3 months`) and its docstring, unknown closing tags. **Then, on the user's decision (2026-12-02), the first upload of a file is audited** (`import.aha_uploaded`: blob key and size, once per person and file, in the same unit of work as the `aha_uploads` row), which supersedes the card's "not audited". Left as follow-ups: stale facts when a cell crosses the chunk limit (ROADMAP backlog, before S32 reads snapshots), a double-submit race on `aha_uploads` (single writer until S33), 200 vs 201 on an import that creates a solution.
- Follow-ups: S27 needs row search or paging (the picker lists 200 rows; the epics export has 308) and probably a `GET` preview by `blob_key`; hosting needs a time limit on reading a workbook, a proxy body-size limit and an upload retention decision; S31 reads the `aha.*` facts and their labels.
- Verification (from `backend/` and `frontend/`):
  - `uv run pytest` 1056 passed, 1 deselected (881 before, plus 175 new in `test_aha_domain.py`, `test_aha_reader.py`, `test_aha_config.py`, `test_aha_import.py`, `test_aha_api.py` and `test_aha_real_exports.py`, and edits to `test_migrations.py` and `test_audit_domain.py`);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 176 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 5 contracts kept; `uv run gtm openapi | diff - ../frontend/openapi.json` in sync;
  - `npm run typecheck`, `npm run lint` and `npm run format:check` clean; `npm run test` 95 passed (12 files);
  - no Bedrock call: nothing in this step uses an LLM.

## S31 Layered, cache-stable prompt assembly (2026-12-02, Sonnet)
- Built:
  - `domain/prompting.py` (pure): `assemble(catalog, asset_key, tier_key, facts, policy_text, *, max_context_chars)` returns `Assembled(system_blocks, user, context_chars)`. Block 1 is the policy, `<brand_guidelines>` and `<tier_framework>` (`cache=True`), block 2 the facts in a `<context>` fence (`cache=True`), and the user message the asset layer plus a task sentence. `strip_comments`, `render_brand`, `render_tiers`, `render_facts`, `render_asset`, `FactForPrompt` (with `from_view`) and `ContextTooLargeError` (a `ConflictError`) sit beside it.
  - `config/prompts/writer_policy.md` (generic, no names, no example fact IDs) and `adapters/llm/prompts.py` (`load_writer_policy`, `PromptFileError`); `Settings.prompts_dir` and `Settings.max_context_chars` (120,000), in the README table.
  - The tier appears only in the user message, so blocks 1 and 2 are identical for every asset of one set of facts, whatever its tier. The tier-deciding asset assembles with `tier_key=None`; any other asset without a tier is an `InvalidInputError`.
  - Facts are untrusted: they appear only inside the fence, and a `<context>` or `</context>` tag in a value, label or source label is written as `&lt;context`. Facts sort by `(source seq, keypath)` with digit runs read as numbers, and no value is ever cut: over budget is refused, naming both sizes.
  - Real catalog: all 21 asset/tier pairs render with no `<!--` and no `TODO(confirm)`; the cached prefix is 13,973 characters (about 3,500 tokens), the asset layer 4,512 to 7,114 characters.
- Deviations (details in the card Notes): the tiers layer also lists the when-needed conditions (the `tier_classification` prompt expects them); a policy-loader adapter and `FactForPrompt.from_view` beyond the card; fence defanging; two system blocks, not three; `spec.length` is not rendered (undefined meaning, unused).
- Review: `code-reviewer` **PASS WITH NITS**, no blockers. Fixed: natural ordering of numbered pieces, a README claim about a 409 route that doesn't exist yet. Left as follow-ups: a document's sections read in heading-slug order, not document order (carry a chunk position on `FactForPrompt`); spoofed `== Source ==` or `[F:...]` lines inside a value aren't escaped (grounding still holds).
- Follow-ups: at checkpoint 2 check `cache_read_tokens > 0` (the prefix may be under a model's minimum cacheable length, leaving only the second breakpoint to cache); S34 loads the policy once, converts the snapshot with `FactForPrompt.from_view` and handles `ContextTooLargeError`; gold examples (S14) need no code (an example in `examples/` appears in `<examples>`).
- Verification (from `backend/`):
  - `uv run pytest` 1079 passed, 1 deselected (1056 before, plus 23 new in `test_prompting.py` and the settings defaults);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 179 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 5 contracts kept;
  - no Bedrock call: nothing in this step uses an LLM.

## S34 Writer, grounding and brand checks, stored drafts, generate CLI, checkpoint 2 (2026-12-02, Opus)
- Built:
  - `domain/drafting.py`: the `GenericDraft` and `TierRecommendation` output schemas. Every statement is a `Claim` with at least one fact ID. It also holds `FAMILIES`, `iter_claims`, `iter_texts` and `render_markdown`, which shows no fact IDs and names tiers by their labels.
  - `domain/checks.py`: `check_grounding`, which normalises IDs to `F:` and reports unknown IDs and uncited claims with their path; `lint_brand` and `lint_draft`, which read the catalog's terminology (a `banned_external` phrase is hard in an external asset; avoid-terms and `never` spellings are soft; whole-word matching).
  - `services/generation.py`: `GenerationService.generate_asset`. It checks the type, family, effort, route and tier, assembles the prompt (S31), calls the model outside any transaction, runs both checks, and writes the version, its manifest and the `asset.draft_generated` event in one unit of work. A tier recommendation's tier and conditions are checked against the catalog and never applied. `AssetService` reads the drafts.
  - Tables `assets` and `asset_versions` (migration `0008_assets`): append-only drafts with snapshot, catalog hash, tier, content, Markdown, manifest, checks, missing inputs and `llm_call_id`. `LlmService.generate_recorded` returns the call's row ID.
  - `gtm solution show` and `gtm solution generate --asset K [--print]`. They write as the system, and refuse production and Bedrock without the allow flag.
- Checkpoint 2, approved by the user: four real calls on the Sonnet 5.5 writer route, from the demo "AI Proactive Outreach" Aha! row and PRD (34 facts), with the tier `t1` set through the API.
  - v1, both REVISE: `release_notes` 3.2 of 5 (it quoted the pricing model a fact forbids, and showed internal go-to-market detail); `tier_classification` 3.8 of 5 (too long, circular training questions, and T2/T3 conditions caused by an S31 prompt bug).
  - The edits went into `writer_policy.md`, both asset prompts and both rubrics (catalog `7f02b5951ee5`). The bug was fixed in `prompting.py`.
  - v2 fixed the main findings. **The user decided GO** for S32, adding a one-line policy fix for drafts that mention "the rules".
  - Tokens and findings are in the card Notes.
- Deviations: `generate_asset` returns `GenerationResult`; `GenerationSettings` instead of `Settings`; `GenerationFailedError` (409) for a refusal or truncation; efforts `xhigh` and `max` refused; the S31 condition-scope fix and the tier schema's `ConditionSuggestion` and claim-typed `confidence_reason`. Size is about 1,900 lines against about 700 (about 760 of them tests).
- Review: `code-reviewer` found no code defects. It held the step for the docs and checkpoint 2. Fixed: the parsed answer is checked against the requested family, a test covers a failed audit (no version stored), and the CLI's role sync is documented.
- Follow-ups:
  - no cache reads in any call: check same-family assets back to back in S32;
  - tier v2 output was 5,069 tokens; check whether that is thinking at `effort: high`;
  - prose voice rules are left to the S35 judges;
  - product names and the pilot label are missing from the brand files;
  - concurrent version numbering in S33;
  - a refused asset in the CLI still builds a snapshot;
  - review flags should point at their claim.
- Verification (from `backend/`):
  - `uv run pytest` 1138 passed, 1 deselected (1079 before, plus 59 new);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 190 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 5 contracts kept;
  - `uv run gtm catalog validate` 0 errors, 43 warnings, 28 TODO(confirm), version `7f02b5951ee5`;
  - Bedrock: four approved `gtm solution generate` runs, all exit 0 (an earlier attempt failed on an expired SSO token before reaching AWS).

## S32 Planner, job queue, worker and the generation API (2026-12-03)
- Built:
  - `domain/planner.py`: `plan(catalog, tier_key | None)`. The tier's core assets with inheritance, foundation first, the rest in catalog order; each item is `plannable`, `not_defined` or `family_not_supported`. With no tier only the asset that decides the tier is planned. Optional and triggered assets are listed as `available_later`, never planned.
  - `domain/jobs.py`, `db/models/job.py`, `db/repositories/job.py`, migration `0009_jobs` (the `jobs` table, and the foreign key from `llm_calls.job_id`). `claim_next` is one conditional `UPDATE ... RETURNING` (`BEGIN IMMEDIATE` on SQLite, `FOR UPDATE SKIP LOCKED` compiled for Postgres). `env.py` now runs SQLite migrations with foreign keys off and checks them after.
  - `services/jobs.py` `JobService.enqueue_generation`: the one place generation starts (invariant 2). `asset:generate` is checked in the service; one job per plannable asset in plan order; idempotency key `gen:<solution>:<asset>:<snapshot hash>:<catalog hash>:<tier>`; `regenerate=True` appends `:r<n>`; `job.enqueued` per new job and one `generation.requested`, IDs and hashes only.
  - `services/job_runner.py` and `worker/runner.py`: `run_worker` replaces the idle placeholder. It fails jobs a dead worker left running, claims one job at a time, drafts as the requesting user and records a plain message on a failure without stopping the loop. A job queued under another catalog or tier, or by someone no longer allowed, is refused before any model call. `gtm worker [--once]`.
  - `services/drafts.py` and `api/routes/generation.py`: `GET plan`, `POST generate` (202), `GET jobs`, `GET /jobs/{id}`, `GET assets`, `GET assets/{key}` (latest draft in full, claims with fact IDs, manifest, checks, older versions). `context_changed` is a hint and starts nothing. OpenAPI and `schema.d.ts` regenerated.
- Deviations: not split (about 2,700 lines against 700, about 1,300 of them tests; see the card Notes). A draft made without a job is not reused by the idempotency check (only jobs are). A refused "no context" request writes nothing. The worker's extra refusals (catalog, tier, requester) are beyond the card.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed: a refused no-context request no longer writes a snapshot; the conflict message no longer claims a duplicate for every integrity error; `summarize_checks` tolerates a version with no checks; `GET plan` documents its 409. Left as follow-ups: the size, drafts without a job, tracebacks in the crash log, the FK check running after commit.
- Follow-ups:
  - `FOR UPDATE SKIP LOCKED` is untested on Postgres; `list_for_solution` scans the JSON payload (add a `solution_id` column);
  - no `job.failed` audit event (the job row holds the error);
  - `gtm solution generate` and the worker wire the writer separately: share one builder;
  - S33b (leases, backoff, catalog reload in the worker) and S32b (applied triggers, opted-in optional assets, catch-up, foundation gating).
- Verification (from `backend/` unless noted):
  - `uv run pytest` 1215 passed, 1 deselected (1138 before, plus 77 new: planner 28, jobs 20, worker 9, generation API 16, and the migration, CLI and domain tests);
  - `uv run ruff check .` clean; `uv run ruff format --check .` 205 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 5 contracts kept;
  - `uv run gtm openapi | diff - ../frontend/openapi.json` in sync; frontend `npm run typecheck`, `npm run format:check` clean and `npm run test` 95 passed;
  - manual: a real `uvicorn` and a real `gtm worker` on a temp database with `MockLLM` (demo catalog, `tier_3`): 409 with no tier, 202 with 7 queued jobs, all `succeeded`, same request returned the same jobs;
  - no Bedrock call: every test and the manual run used `MockLLM`.

## S27a Brand theme from the catalog, app shell and UX copy (2026-12-03)
- Re-plan first: the user added the company's brand palette, its UX content style guide, logos and pictograms to S27. The S27 card was already at its size budget, so ADR-0008 splits it into S27a (theme, shell, copy), S27 (workspace), S27c (Aha! import preview) and S38 (draft viewer, end-to-end spec, checkpoint 3). All four cards are written and the roadmap is updated. `docs/ux-content-rules.md` condenses the UX guide, which is git-ignored, for every later UI step.
- Built:
  - Catalog: `Visual.ui` (`gradient`, `icons`) and `_check_visual`, which checks hex colours, font stacks without CSS syntax, gradient names, slot keys, and relative `.svg`/`.png` paths. `check_catalog` reports missing files. In the real catalog, `visual.yaml` gains a `ui` block and 13 curated pictograms are committed under `brand/assets/icons/`, with the user's agreement.
  - Backend: the `CatalogSource.read_asset` port (confined to the folder) and `CatalogService.branding_view`, `logo_file` and `icon_file`. Three open, read-only routes, `GET /api/branding`, `/logo` and `/icons/{slot}`. Files are served by slot only, with `nosniff`, a sandboxing CSP and a `?v=<hash>` cache buster. OpenAPI and `schema.d.ts` regenerated.
  - Frontend theme: `src/theme/branding.ts` maps palette roles to the CSS tokens, with light-theme contrast guards and black or white text on fills, and `ThemeSync` runs in the root route. Fonts are self-hosted with `@fontsource` (Montserrat, Roboto, Roboto Mono). `index.css` gains success, warning and brand tokens, the heading and eyebrow styles, and `.brand-stripe`.
  - Components: `components/brand.tsx` (`BrandLogo`, `BrandIcon` with a lucide fallback, `PageHeader`, `EmptyState`). The shell is a sidebar with the logo, the product name, nav icons and the user menu.
  - Copy: the login, home, catalog, activity, not-found, forbidden and server-error pages now follow the copy rules ("Log in", "Could not ... Try again.", `formatDateTime` "12 Feb 2026, 14:30", "Show more", "Reload catalog").
- Deviations:
  - Body text is Roboto Regular, not the guide's Light, for readability.
  - The test server's defaults are now the empty theme and a healthy `/api/health`, because `renderApp` prepending health hid failing handlers.
  - `HomePage.test` moved to MSW.
  - `signInAs` and `signOut` in `e2e/helpers.ts` became `logInAs` and `logOut`.
  - The card's `catalog validate --strict` check was changed to non-strict: strict already fails on existing warnings.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed: `logo: ""` counts as no logo; the backend fixture now uses an invented colour; a test covers the `onError` fallback; the test setup resets the theme after each test; the `h1` rule in `frontend/CLAUDE.md` is clarified. Left as follow-ups: a symlink-escape test for `resolve_asset`, and `ForbiddenPage`'s `h1` inside a page's tab.
- Follow-ups:
  - backend `detail` strings shown to users should follow the copy rules;
  - the `relativeTime` tooltips should read "5m ago";
  - swapping the `welcome` pictogram is a one-line catalog change if the user prefers another;
  - existing `npm audit` advisories;
  - the catalog matrix scrolls sideways at 1440 px;
  - no white logo, so there is no dark shell and no favicon yet (needs brand-team approval).
- Verification:
  - backend: `uv run pytest` 1251 passed, 1 deselected (1215 before). `ruff check` is clean, `pyright` has 0 errors, `lint-imports` keeps 5 contracts. `gtm catalog validate` gives 0 errors on the real catalog (43 warnings, 28 TODOs; `visual.yaml` has only its TODO markers) and 0 errors on the demo catalog.
  - frontend: `npm run lint`, `typecheck` and `format:check` are clean. `npm run test` 115 passed (95 before). `npm run e2e` 11 passed on Edge (demo catalog, neutral theme, no broken images).
  - manual: Playwright screenshots against the API on the real catalog (login, home, catalog, 404) show the logo, palette, fonts, stripe and pictograms, with no broken image and no request leaving the machine. No Bedrock call was made.

## S27 Solution workspace UI (2026-12-03)
- Built:
  - Routes `/solutions` and `/solutions/$solutionId?tab=context|plan|drafts`, a "Solutions" nav item and a Solutions card on Home. The list shows each solution's tier label and last updated time, with a Create solution dialog. The page has three tabs, a tier badge, and the 403 and 404 states.
  - Context tab: facts grouped by source with their stable IDs, Add note, Upload document (a hint for the file types; the server checks them), and Remove with a confirmation dialog that returns focus and says "Document removed".
  - Plan tab: tier select and "Set tier", "Recommend a tier" with a "Use T2" button, the planned assets with status chips (icon and text), per-job status with "Retry draft", Generate drafts, and a progress line ("Generating drafts... 1/2 ready").
  - Drafts tab: each draft's version, "Draft, not reviewed", "Context changed since this draft" and last updated time. S38 replaces it with the viewer.
  - Hooks and helpers: `useSolutions`, `useGeneration` (jobs poll on the page only while one is queued or running), `useTiers`, `lib/errors.ts` ("Could not [action]. [Reason]."), `lib/polling.ts`; `dialog`, `textarea` and native `select` components.
  - The UI computes nothing: the plan, statuses, recommendation and `context_changed` are what the API sent. There is no approval UI: a test reads each tab for "approve".
- Deviations:
  - About 2.3 times the card's size budget (1,500 lines of source, 900 of tests). Nothing was left open, so it was not split.
  - Dialog, textarea and select were written by hand from the installed `radix-ui` (no new dependency); the tier list is a native `<select>`.
  - "Use T2" sets the tier directly. Generate is blocked in the UI only for a missing permission or tier; any other refusal shows the backend's own reason.
  - Details are in the card's Notes.
- Review: `code-reviewer` BLOCKED on the first pass (raw backend `detail` text shown to users). Fixed with `lib/errors.ts` and its tests, and the drafts now refresh when the jobs' draft versions change. The second pass was PASS WITH NITS. Fixed: Recommend a tier after an earlier job, the tier pick after Set tier, an unused prop, a 403 on the list, a "removed" message and a comment in `dialog.tsx`.
- Follow-ups:
  - the upload's accepted file types are hard-coded (no endpoint exposes the server's limits);
  - a source with no current fact cannot be listed or removed (no sources endpoint);
  - the first test in a page file renders the router cold, so its wait is 5 s;
  - the e2e spec for this flow belongs to S38.
- Verification:
  - frontend: `npm run lint`, `typecheck` and `format:check` are clean. `npm run test` 160 passed (115 before), run twice in a row after the last change. `npm run e2e` 11 passed on Edge.
  - backend: no change. `uv run pytest -q` 1251 passed, 1 deselected (last run during this step).
  - manual: API, worker (`MockLLM`) and Vite on a throwaway database and the real catalog, in headless Edge: create a solution, add a note, upload a document, set T3, Generate drafts, "3/3 drafts ready" with 3 drafts listed. As the viewer, every control was disabled with an explanation.
  - no Bedrock call was made.

## S27c Aha! import preview dialog (2026-12-03)
- Built:
  - `components/AhaImportDialog.tsx`: three steps in one dialog. Select a file (drag and drop or the picker, "Uploading file..."), then review the row: sheet tabs, a row picker (label and row number), a column table with a role chip (text and icon: Recognised, Passed through, Ignored), the 200-character sample, the catalog key a recognised column was tagged with and an "Include column" switch per column (ignored columns start off), the "File says ..." tier chip, and the target (Create solution, or Add to existing solution with "Select a solution"). Then the summary: "Imported row 'X': 12 added, 2 changed, 3 unchanged", or "Nothing new in this row", and an "Open solution" link.
  - `hooks/useAha.ts` (`useAhaPreview`, `useAhaImport`; the import refreshes the solutions' queries and the activity feed). `lib/upload.ts` holds the multipart serializer that `useAddDocument` and the preview share. `ui/switch.tsx` written by hand from the installed `radix-ui`.
  - Entry points: "Import from Aha!" in the Solutions header and empty state, and on the Context tab. It is disabled, with a reason, without `import:run` and `context:write`.
  - Test support: `ahaPreview` and `ahaImported` fixtures and `ahaHandlers` in `src/test/`; `frontend/CLAUDE.md` updated.
  - Importing sets no tier and starts nothing: a test checks that the only requests sent are the preview and the import.
- Deviations:
  - About 2x the card's size budget (the card said about 450 lines). The overrun is the card's own scope, not extras; agreed with the user mid-step.
  - The dialog is split into a root that wraps the page (`AhaImportDialog`) and a trigger (`AhaImportButton`). A self-contained component put it inside the empty state, and importing the first solution unmounted it before the summary showed. Found only by running against the real backend; a regression test covers it.
  - The tier chip shows the catalog's label ("File says T1: Strategic launch"); `include_ignored` and `exclude` are header text, the backend's contract.
  - No e2e spec committed (see follow-ups).
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed the sheet-with-no-rows message, a stale import error after switching row, and the `frontend/CLAUDE.md` gaps.
- Follow-ups:
  - add the import to S38's end-to-end spec (a throwaway spec passed alone in 6.8 s), together with a fix for `npm run e2e` at the default worker count: with 7 workers the shared API saturates and specs reach 20 to 30 s of their 30 s limit. All 11 pass with `--workers=3`. Pin `workers` or raise `timeout` in `playwright.config.ts`;
  - `ActivityPage.test.tsx` failed once under parallel load (default 1 s first-render wait); give it a 5 s wait like the solution tests;
  - the row picker lists at most 200 rows (`PICKER_ROWS`), so a later row of a bigger file is out of reach (a row-number input or paging, with S17b and S19);
  - step 2 has no "Select another file".
- Verification:
  - frontend: `npm run lint`, `typecheck` and `format:check` clean. `npm run test` 183 passed (160 before; 23 new), 18 files.
  - `npm run e2e`: the 11 existing specs pass on Edge (47 s with `--workers=3`; the first run of the step, at 7 workers, also passed 11, and later runs at 7 workers timed out one or two specs near their 30 s limit with and without the new spec).
  - manual: headless Edge against the API, demo catalog and `fixtures/demo/aha/aha_export_v1.xlsx`: row 1 became a new solution (no tier, no drafts), then row 2 was added to it with changed and unchanged counts. A preview of row 1 on the real catalog gave `tier_hint: t1`, 4 recognised and 18 passed-through columns.
  - backend: no change, not run. No Bedrock call was made.

## S38 Draft viewer, end-to-end flow and checkpoint 3 (2026-12-03; code done, checkpoint 3 open)
- Built:
  - Drafts tab: vertical inner tabs, one per asset, each showing its latest version in `components/drafts/DraftViewer.tsx`. The viewer has:
    - the persistent "Draft, not reviewed" banner;
    - the Markdown, through `Markdown` only;
    - tier, version, "Last updated" and the "Context changed since this draft" badge;
    - Grounding and Brand badges, with each finding;
    - missing inputs;
    - citations resolved to the fact's label and value, with unknown IDs shown as a warning.
  - Actions: Regenerate draft (`regenerate: true` for that asset; needs `asset:generate`; "Regenerating draft..." while its job runs; a failed job's reason), Copy ("Copied to clipboard", or a "Could not" alert, including when there is no clipboard API), and Download .md (`<asset>-v<n>.md`).
  - `TierRecommendationPanel`: the decider's recommendation, confidence, criteria, why not the neighbouring tiers, conditions to confirm, and "Use [tier]" (needs `context:write`). `usableTier` (`lib/tiers.ts`) is shared with the Plan tab.
  - `useAsset`, `lib/checks.ts` (types for the untyped `checks` JSON; it computes nothing), and the `draftDetail` fixture with a `details` map in `solutionWorld`.
  - e2e: `backend.mjs` also runs `gtm worker`. `solution-flow.spec.ts` logs in, imports an Aha! CSV row, adds a note, uploads the demo PRD, sets Tier 3, generates, and checks every draft's banner and `F:` citation. It fails if any request leaves localhost.
- Deviations:
  - About 1,060 lines against the card's 550, mostly tests and the recommendation's reasoning.
  - "Grounding: not checked" and "Brand: not checked" when a draft has no stored result for a check.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking in the code. Fixed:
  - the "0 problems" wording;
  - the brand badge now uses the backend's `ok`;
  - separate status lines, and "Copied" clears after a moment;
  - the missing-clipboard guard;
  - `useId` for the panel's ids;
  - the "never approve" test now waits for the viewer;
  - a new test that Version 2 appears after a regenerate.
- Follow-ups:
  - type `checks` in the API schema;
  - mark a cited fact whose value changed since the draft (the manifest's `value_hash`, with S37);
  - show older versions (S38b or S43);
  - **checkpoint 3** (the user's Bedrock run and judgement).
- Verification:
  - frontend: `npm run lint`, `typecheck` and `format:check` clean. `npm run test` 196 passed (183 before), 19 files.
  - `npm run e2e`: 12 passed on Edge at the default worker count (about 55 s), including the new flow spec, in which the worker drafted 7 Tier 3 assets on the mock.
  - backend: no code change. `uv run pytest -q` 1,251 passed.
  - No Bedrock call was made.

## Re-plan: checkpoint 3 moved from S38 to S43 (2026-12-04)
- The user decided that reviewing AI-generated copy only makes sense once it can be read in the final formats (HTML, DOCX, PPTX, PDF).
- S38 is closed as done (code, tests and e2e of 2026-12-03). Checkpoint 3 and its recording list (token totals for T3, T2 and T1, good and bad drafts, check hit rates, cache reads) now live in S43's card, with the real run covering the full packs.
- The earlier "checkpoint 4" in S43 is renamed checkpoint 3, so there is only one. S13b no longer waits on it.

## S13b Primary formats, PPTX, battlecard and pitch deck (2026-12-04; the user signed off on the specs the same day, see S13e)
- Built:
  - `AssetTypeSpec.primary_format` (required). `validate()` takes `formats=` (`KNOWN_FORMATS` in `catalog/families.py`) and refuses an unknown format, a format listed twice, and a primary format that is not in the spec's `formats`.
  - The user's format table applied to the nine real specs, including PPTX on `support_impact_kb`, `onboarding_guide` and `customer_value_positioning`. The five `catalog_min` specs and the eleven demo specs got a `primary_format` too.
  - New asset types `battlecard` (family `battlecard`) and `pitch_deck` (family `deck`): internal, G1, PMM approves, PPTX primary, no `depends_on`, each with a prompt and a rubric. `tiers.yaml` renames the combined deck-and-datasheet key to `pitch_deck`.
  - Context keys `solution.competitors`, `solution.differentiators` and `solution.objections` (lists; document, note, qa).
  - The catalog API carries `primary_format` (`openapi.json` and `schema.d.ts` regenerated), and the asset-type sheet shows "Primary format" and "Other formats". The ROADMAP backlog was already updated by the re-plan; its two lines were reworded.
- Deviations:
  - The planner criterion is met only as far as S32 goes. S32 lists a triggered asset as `available_later`, so the T2 battlecard is offered by its trigger but not planned from the fact (S32b). At T1 both new types are `family_not_supported` until S34b adds their writer schemas. An older planner test that assumed every defined real asset was plannable now says "plannable when its family has a schema".
  - The "format listed twice" error was not in the card. It is small and tested.
  - `gtm catalog show` prints no specs, so it shows nothing new.
- Open for the user (`TODO(confirm)`, listed in the card's Notes): the structure of both types (the sources give no template; the two pitch decks in `sources/` may show the real one), their required context and lengths, the three competitor keys, and **the battlecard's approver** (the lifecycle document's role table lists battlecards under Sales Enablement with Product Enablement, the card's decision is PMM; the spec follows the card).
- Follow-ups: S34b (schemas for the `battlecard` and `deck` families), S32b (applied triggers), S13c (competitor profile as a context source). `datasheet` stays in the backlog.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Fixed: the planner checkbox is qualified, the `validate` signature in `backend/CLAUDE.md`, and a first-person comment.
- Verification:
  - backend: `uv run pytest -q` 1,260 passed (1 Bedrock test deselected); `ruff check`, `ruff format --check`, `pyright` and `lint-imports` (5 contracts) clean.
  - `uv run gtm catalog validate`: 0 errors, 46 warnings (undefined types, no gold examples, TODO markers), 36 `TODO(confirm)`, version 31850ae781cb. `uv run gtm catalog show` lists `battlecard` and `pitch_deck` in T1.
  - frontend: `npm run lint`, `typecheck` and `format:check` clean; `npm run test` 196 passed in 19 files. The first full run had one failure I did not capture; two re-runs passed and `CatalogPage.test.tsx` passed 4 of 4 alone, so it is treated as a flake, not attributed.
  - `npm run e2e` was not run (no UI flow changed). No Bedrock call was made.

## S13e Define five more T1 core asset types (2026-12-04)
- Built:
  - `gtm_catalog/asset_types/{sales_play,product_page,se_demo,internal_briefing_training,cs_impact}/`, each with `spec.yaml`, `prompt.md` and `rubric.md`. All are family `generic_doc`, gate G1, core at T1 only, with `depends_on: [customer_value_positioning]`.
  - Approvers and formats (the user's answers): `sales_play` Sales Enablement, DOCX; `product_page` (the one external type) PMM, HTML plus a DOCX copy deck; `se_demo` Product Enablement, DOCX, a demo script from `solution.demo_flow`; `internal_briefing_training` Product Enablement, PPTX; `cs_impact` Customer Success, DOCX.
  - Limits (`length`): 1,200, 500, 1,000, 1,500 and 800 words, and at most 10 slides for `internal_briefing_training`. `internal_briefing_training` stays one type, not split; the decision is a comment in `tiers.yaml`.
  - Two real-catalog tests: no asset depends on one that a tier it can appear in doesn't plan (the validator doesn't check this), and the five types are defined, T1-only and depend on the positioning brief. The planner test that used `sales_play` as its undefined example now uses `customer_email`.
  - The five backlog lines removed from the ROADMAP; no new context keys.
- Deviations: the card says "data only, plus tests"; I also edited `tiers.yaml` comments and `backend/CLAUDE.md` (the list of what `test_real_catalog.py` covers). The user's uncommitted ROADMAP edit (S13b "done") was carried into this commit at their choice.
- Sign-off: **the user signed off on all five types (spec, prompt and rubric) on 2026-12-04.** The user also confirmed the S13b sign-off (battlecard, pitch_deck and the primary-format table), so S13b's card and heading no longer say it is open.
- Open for the user (`TODO(confirm)`, 13 new markers, listed in the card's Notes): Sales Enablement alone approving `sales_play` (the role table wants a Product Enablement co-review), whether "SE demo" is a script, whether Support needs a separate internal brief, the one-slide-per-section assumption behind the 10-slide limit, and the inferred structures and required context.
- Follow-ups: `spec.length` is read by no code (the prompts repeat each limit until prompt assembly prints it); S40 must honour `max_slides`; ask whether the 10-slide target also fits `pitch_deck` and `battlecard`; `customer_email` is the one T1 core type left undefined (family `email_set`, outside the MV).
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Applied: the `cs_impact` TODO moved above `approver_roles`, the card Notes and statuses, the S13b sign-off record.
- Verification (from `backend/`):
  - `uv run gtm catalog validate`: 0 errors, 56 warnings (undefined non-MV types, no gold examples, TODO markers), 49 `TODO(confirm)` (36 before), version 8106c892df3d. `uv run gtm catalog show` lists all five in T1 at G1; `customer_email` is the only undefined T1 core key.
  - `uv run pytest -q`: 1,267 passed, 1 Bedrock test deselected. `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - No frontend or API change, so the frontend checks and `npm run e2e` were not run. No Bedrock call was made.


## S13c Shared competitor profile as context (2026-12-04)
- Built:
  - `gtm_catalog/competitors.yaml` (optional, loaded and hashed with the catalog): its own `fields` (key, label and the context key each one feeds) and `competitors` with a required `source` and `date`. The real file has the field set the user agreed and **no competitors yet**; `fixtures/demo/catalog/competitors.yaml` has two invented ones. `domain/competitors.py` has the models and `CompetitorProfile.facts()`: one fact per non-empty value, keypath `competitor.<key>.<field>`, the value ending with `Source: ... (date)`, a list as bullet lines in one fact.
  - Validator rules (`catalog_rules._check_competitors`) and `profile` as a source of `solution.competitors`, `solution.differentiators` and `solution.objections` (and the demo's `aha.competitors`).
  - `planner.profile_applies`: a solution gets the profile when a defined asset in its tier's plan lists a context key the profile feeds in `required_context` (data decides, no asset name in code). `ContextService` shows the profile's facts on a read without writing, and `build_snapshot` stores them in a `profile` source first (audited `context.profile_synced`; a dropped competitor leaves because the old source is removed). Both views hash the same pairs, so editing the profile shows as `context_changed` and starts nothing.
  - `has_context` ignores the profile (a tier with no notes is still refused); the profile source can't be removed by a person; `context_sources.created_by_user_id` is nullable (migration `0010_profile_source`) because `gtm solution generate` builds snapshots with no actor.
  - API and UI: `SourceResponse.kind` has `profile` (`openapi.json`, `schema.d.ts`); the Context tab shows "Competitor profile" with a "Catalog" badge and no remove button. ADR-0009 records the design; the two CLAUDE.md files, `gtm_catalog/CLAUDE.md` and the card's Notes are updated.
- Decisions confirmed with the user first: a catalog file, only when the plan needs it, the proposed field set, build now with the material to follow.
- Deviations: "when a battlecard is planned" became the data rule above. Fields are data, not code. Acceptance criterion 4 is proven with a `generic_doc` stand-in asset on a copy of `catalog_min`, because the real battlecard family has no schema until S34b.
- Open for the user: **the competitors and their facts** (each needs a source and a date), and the inferred field to context-key mapping (`TODO(confirm)`, 2 markers in `competitors.yaml`).
- Follow-ups: S34b must prove a real battlecard cites `F:competitor.*`; every asset of a solution sees the profile (watch `GTM_MAX_CONTEXT_CHARS` once it is real); each profile edit adds fact versions per solution; two simultaneous generates after an edit are an unmapped `IntegrityError` (single-writer assumption); restart the worker after editing the file (S33b); `gtm solution show` now loads the catalog, so it runs the idempotent role sync.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Applied: the criterion 4 wording and an S34b follow-up, the ordering wording in a comment and a docstring, the long catalog comment, this entry and the roadmap status.
- Verification:
  - backend (from `backend/`): `uv run pytest -q` 1,310 passed, 1 Bedrock test deselected; `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean. 43 of them are new: 15 in `test_competitors.py`, 11 in `test_competitors_catalog.py`, 14 in `test_competitor_profile.py`, 2 in `test_competitor_profile_api.py` and the 0010 migration test.
  - `uv run gtm catalog validate`: `gtm_catalog/` 0 errors, 57 warnings, 51 `TODO(confirm)` (2 new, in `competitors.yaml`), version 0fff4f529956; `fixtures/demo/catalog` 0 errors, 11 warnings.
  - frontend: `npm run typecheck`, `lint` and `format:check` clean; `npm run test` 196 of 197 on the full run (`ActivityPage.test.tsx` timed out once under load and passed alone, 8 of 8; `SolutionPage.test.tsx` 25 of 25); `npm run e2e` 12 passed. No Bedrock call was made.

## S32b Applied triggers and opted-in optional assets (2026-12-04)
- Built:
  - `domain/planner.py`: `plan(catalog, tier_key, choices)` adds the assets an applied trigger names (its `context_key` has a confirmed fact that says yes, and the tier is one the trigger names) and the optional assets a person opted into, after the core with the foundation first. Each `PlanItem` has `origin` (`core`, `trigger`, `opt_in`) and `reason` ("Planned because: <trigger label>"); `available_later` entries say whether they are `optional`. A core asset is never repeated.
  - `solution_optional_assets` (migration `0011`, one row per solution and asset, flipped in place) and `SolutionService.set_optional_asset`: `context:write`, a tier, an asset the tier lists as optional, audited as `solution.optional_asset_set` in the same unit of work. `PUT /api/solutions/{id}/optional-assets/{asset_key}`.
  - `ContextService.plan_choices` feeds `JobService.plan_for`, and the same choices feed `profile_applies`, so a triggered battlecard brings the competitor profile into the snapshot.
  - Plan tab: the reason under each triggered or opted-in asset, and an "Include <name>" switch per optional asset. Client regenerated (`openapi.json`, `schema.d.ts`).
  - Safety rule (invariant 2): a test changes facts, opt-ins, the tier and sources and finds no job row and no `job.enqueued` or `generation.requested` event.
- Deviations: `profile_applies` and the context service were outside the card's file list, added because a triggered asset would otherwise be drafted without the competitor profile. `available_later` gained `optional` (the S32 card had no flag). Source is about 515 changed lines against the 300 to 500 budget.
- Open for the user: `Generate drafts` with no asset list queues triggered (mostly G4) and opted-in assets too, because nothing is gated by lifecycle gate in this slice; say if G4 assets should wait. **No screen sets a trigger's boolean fact yet** (only an Aha! alias in `config/aha_columns.yaml`, and none is defined), so a T2 battlecard cannot be switched on in the app until person-switched triggers (S27b) or fact confirmation (S22) land. A trigger with `context_key: null` never applies.
- Follow-ups: refuse or hide an opt-in for an asset that is optional and also core or triggered at a tier (no real catalog has one); the worker does not re-check that a queued asset is still in the plan.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking. Applied: two racing first opt-ins are a 409, not a 500. Left: the overlap above, in the card's Notes.
- Verification:
  - backend (from `backend/`): `uv run pytest` 1,376 passed, 1 Bedrock test deselected; `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean; `uv run gtm openapi | diff - ../frontend/openapi.json` in sync.
  - frontend: `npm run test` 200 passed in 19 files; `lint`, `typecheck` and `format:check` clean. `npm run e2e` was not run (the e2e spec does not touch the plan's optional assets). No Bedrock call was made.

## S34b Writer schemas for the battlecard and deck families (2026-12-04)
- Built:
  - `domain/drafting.py`: `BattlecardDraft` and `DeckDraft` join `FAMILIES`, so `battlecard` and `pitch_deck` are plannable and get drafted.
    - A comparison is a `Comparison(text, competitor, fact_ids)`.
    - A slide has a message title, a `layout` from a closed set, a body, speaker notes, and nullable structured `chart` and `diagram` slots (S39b draws them). Every chart value and every diagram node and edge carries `fact_ids`.
  - `iter_cited`: grounding now walks every part that has `fact_ids`, not only `Claim`s.
  - `check_structure` flags two things: a slide title that is a label (under three words, title slide exempt), and a comparison that cites no competitor fact.
    - Competitor facts are `competitor.` keypaths and facts under a profile-fed context key (catalog data).
    - The result is stored as `checks["structure"]`, audited as a count and printed by `gtm solution generate`.
  - `render_markdown` covers both families, and the draft viewer shows a "Structure" badge and list (no API change).
- Deviations:
  - The battlecard fields follow the S13b prompt as well as the card.
  - Slides have no "visual note"; the chart and diagram slots replace it.
  - The comparison rule covers the battlecard only.
  - The viewer change was outside the card's file list.
  - Details are in the card's Notes.
- Real Bedrock runs, approved by the user in this session: 2 calls, Sonnet 5.5, on a migrated copy of the S34 checkpoint database.
  - `pitch_deck`: input 2,205, output 5,168, cache write 28,436 tokens.
  - `battlecard`: input 2,522, output 3,794, cache write 27,760 tokens.
  - Neither call got a cache read. Both passed grounding, brand and structure (16 and 18 facts cited).
  - The battlecard used the demo PRD's invented competitors instead of the profile, so its comparison sections are empty and asked as gaps.
  - The run exposed a rendering fault: a claim's leading `- ` showed inside a line. It is fixed, with a test.
- Open for the user:
  - Review the two structures and the drafts (`storage/s34b-pitch_deck.md`, `storage/s34b-battlecard.md`).
  - The prompt's "visual note".
  - The three-word message rule.
- Follow-ups:
  - The output schema stops prompt-cache sharing across families.
  - S39b reconciles the chart and diagram kinds, and checks edge references and that layout matches the slots.
  - The competitor-fact set may be too loose: it includes `solution.differentiators` and `solution.objections`.
- Review: `code-reviewer` PASS WITH NITS, nothing blocking.
  - Applied: the backend and frontend CLAUDE.md updates and the title-slide exemption.
  - Left: the rest, in the card's Notes.
- Verification:
  - backend (from `backend/`): `uv run pytest -q` 1,396 passed, 1 Bedrock test deselected. `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - `uv run gtm solution generate <id> --asset pitch_deck --print` on MockLLM: exit 0, grounding and structure OK.
  - frontend: `npm run test` 202 passed in 19 files; `lint`, `typecheck` and `format:check` clean; `npm run e2e` 12 passed.


## S39 HTML, Markdown and JSON renderers with the brand theme (2026-12-04)
- Built:
  - `render/` package: a `(family, format)` registry, an HTML renderer for `generic_doc` and `classification` (self-contained page, catalog colours, fonts and logo, numbered citations with a Sources list by fact ID, a "Draft, not reviewed" box, print CSS), a Markdown renderer (the stored text) and a JSON renderer (draft, manifest, checks) for every family.
  - `GET /api/drafts/{version_id}/render?format=`: `solution:read`, no audit row, a typed 422 for a format the spec lacks or no renderer makes yet, `Content-Disposition`, `nosniff` and a sandboxing CSP.
  - The asset summary gained `formats`, `primary_format` and `renderable_formats`. The viewer's Download menu lists them, primary first, as plain links.
  - Tests: renderer unit tests including hostile input, a golden file on the demo catalog, a `NOT_YET` list of formats still to render (S40 edits it), API tests, and the viewer menu.
- Deviations: f-strings instead of template files; the router assembles the theme; the `catalog_min` `brief` offers `html`; the logo and callout layout changed after the user's review. Details are in the card's Notes.
- Real Bedrock run, approved by the user: 1 call, Sonnet 5.5, `release_notes` on the synthetic demo PRD at tier t3. Input 2,786, output 1,065, cache read 0, cache write 7,996 tokens. Grounding OK, brand 0 hard and 0 soft, 5 facts cited. The user read the HTML: good overall, with a larger logo and a top-right draft box asked for and done. No more Bedrock calls.
- Follow-ups: unknown fact IDs in the Sources list, a router check that belongs in the service, error files from failed downloads, brand constants in the CSS (invariant 7), and a flaky ActivityPage test under load. Listed in the card.
- Review: `code-reviewer` BLOCKED the first pass on a missing download file name, a vacuous "not yet" test, no golden-file test and the open Bedrock criterion. All fixed. The second pass found no code defect and was blocked only on the unwritten record, which this entry closes.
- Verification:
  - backend (from `backend/`): `uv run pytest -q` all passed (exit 0), `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - frontend: `npm run test` 203 passed in 19 files; `lint`, `typecheck` and `format:check` clean.


## S39b Charts, diagrams and icons for rendered assets (2026-12-07)
- Built:
  - `render/svg.py`: bar, line and pie (donut) charts and flow, hierarchy and cycle diagrams as deterministic SVG from the theme's colours only, no gradients, with a title and description that state the data.
  - Icon library: `gtm_catalog/brand/icons.yaml` and 45 new SVGs in `brand/icons/` (57 keys in all, a curated subset chosen with the user). `Brand.icons`, the loader (hashed), catalog rules for keys and paths, and `CatalogService.writer_icons()`.
  - `Slide.icon` and `DiagramNode.icon`, an `<icons>` list in the deck prompt only, and `check_visuals` (unknown icon, chart value without a fact, duplicate node, edge to an unknown node), stored as `checks["visuals"]`.
  - A deck HTML renderer that embeds the same SVG, and `render/style.py`.
- Deviations: chart and diagram kinds stay S34b's, not the card's list; about 1,050 changed lines against a 400 to 600 budget. Details are in the card's Notes.
- Follow-ups: slide layout versus slots check, contrast of cyan and orange series colours, icon caching, the user's brand review of the sample.
- Review: `code-reviewer` BLOCKED once on a crash for a hierarchy diagram with no nodes. Fixed with tests.
- Verification:
  - backend (from `backend/`): `uv run pytest -q` exit 0 (the earlier full run; after the last fixes `tests/unit` and `tests/service/test_generation.py` pass again), `ruff check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - frontend: `npm run test` 203 passed in 19 files; `lint`, `typecheck` and `format:check` clean. The e2e suite was not run.

## S40 DOCX, PPTX and PDF renderers (2026-12-07)
- Built:
  - `render/blocks.py` is one walk over a draft (generic, classification, battlecard, deck) that both Office renderers read. It strips XML-invalid characters first.
  - DOCX (`render/word.py`) has brand styles from `office.fonts` and the colour roles, the logo in the header, superscript citations with a Sources table, and page numbers. Charts and diagrams are PNGs made by resvg.
  - PPTX (`render/powerpoint.py`) builds on the corporate master in `gtm_catalog/brand/templates/deck.pptx`, which is scrubbed of slides, history and authors by `scripts/make_deck_template.py`. Each layout hint maps to a layout, and the theme colours and fonts are rewritten from the catalog. A deck is one slide per draft slide with speaker notes and fact IDs. A battlecard or document is one slide per section. Empty placeholders are removed.
  - PDF (`render/pdf.py`): headless Edge prints the HTML page. A missing or failing Edge is a typed `UnavailableError` (503).
  - `Visual.office` in the catalog, with its rules and `CatalogService.office_branding()`. The registry has the new pairs, the OpenAPI client is regenerated, and the viewer's menu labels Word, PowerPoint and PDF.
- User decisions: approved `uv add python-pptx resvg-py`; resvg for SVG to PNG; build on the Operator Connect deck's master; the battlecard as one slide per section.
- Deviations:
  - The template's theme colours are replaced at render time.
  - `closing` uses the title-page layout.
  - A deck's missing inputs go in the first slide's notes.
  - The battlecard's HTML is still deferred.
  - About 1,300 new and 500 changed lines against 500 to 700; not split, because every criterion landed in one pass.
- Follow-ups: `max_slides` for `internal_briefing_training`, a load-time check of layout names, caching the template, a cap on concurrent PDF prints, and the chart title showing twice. All are in the card.
- User sign-off: the user opened every sample in Word and PowerPoint, and the visual design is approved. They noticed UK spellings in the positioning files. Those came from the synthetic sample text, which is now fixed; the renderers' own labels are US English. Follow-up: the brand lint misses UK plurals and common UK spellings ("contact centres", "colour"), so `terminology.yaml` needs more avoid-terms (user review).
- Review: `code-reviewer` BLOCKED the first pass on stale `backend/CLAUDE.md` lines and the unrecorded decisions and sign-off. All fixed. Its non-blocking points are fixed too. The second pass BLOCKED on test coverage (no tier recommendation rendered to DOCX or PDF). Fixed: a test renders every registered pair and opens each file, plus a tier-recommendation DOCX test. Two nits are follow-ups: PPTX draws only a slide's first visual, and a visual on the comparison layout overlaps the columns.
- Verification:
  - backend (from `backend/`): `uv run pytest -q` 1475 passed (1 deselected, the Bedrock test), the real Edge print included; `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - frontend: `npm run test` 203 passed in 19 files; `lint`, `typecheck` and `format:check` clean.
  - Manual: PowerPoint and Word exported the samples to PNG, and they were checked by eye before the user's review.

## S40b Renderer layout fixes (2026-12-08)
- Built:
  - `render/measure.py`: `FontFace` (Pillow, basic layout engine) and `measure_text` (greedy word wrap; an estimate from character counts without a font file). The PPTX renderer measures with them to pick a body size, a title size and where a section continues. `render/theme.py` holds `office_theme` and `slide_counter`.
  - Every visual of a slide is drawn (`_cells`: side by side or stacked, whichever leaves the pictures larger). A comparison slide's columns take what their text needs (at most 45%) and the visuals go below; a text box over wide visuals takes what it needs (at most 30%). A slide's chart and diagram are drawn without their own title (`heading=False`, `Visual.slide_svg`); the DOCX keeps it.
  - `max_slides`: `check_slides` in `domain/checks.py`, stored as `checks["length"]` (`ok`, `slides`, `max_slides`) and `length_ok` in the audit details, plus a note on the PPTX's first slide. `GenerationService` takes a `SlideCounter` port; `render.theme.slide_counter` builds it and the worker and `gtm solution generate` wire it.
  - Catalog: `office.font_files` (schema, validator, missing-file error, `office_branding().font_files`), `gtm_catalog/brand/fonts/` with Montserrat Medium (OFL 1.1) and Roboto Light (Apache 2.0) and their licence texts. OpenAPI client regenerated.
- User decisions (2026-12-08): `max_slides` only warns; the measured fonts are a committed folder (not the machine's installed fonts); approved `uv add pillow`.
- Deviations:
  - The slide-count check needed a port, because only the PPTX renderer knows the count.
  - The diagram's own title is dropped on a slide too, not just the chart's.
  - Text boxes and columns are sized to their measured text, which the card did not ask for.
  - Roboto Mono was left out of the fonts folder: nothing measures with it.
  - About 450 changed source lines and 330 of tests, over the 300 to 500 budget once tests and catalog wiring count.
- Follow-ups (all in the card):
  - `internal_briefing_training`: "at most 10 sections" renders to 12 or more slides (title slide, continuations, missing inputs), so its check will warn. The user decides: shorten the prompt's limit or raise `max_slides`.
  - Show `checks.length` in the draft viewer; report a deck body that overflows at 12 pt; measure bold text in its own face; add Roboto Mono if drafts use code spans; cache the template and fonts (S40c).
  - **The user opens the rebuilt `storage/samples/pitch_deck-v1.pptx` in PowerPoint and signs it off.** Slides 5, 7 and 8 show the fixes; slide 1's notes show the `max_slides` warning.
- Review: `code-reviewer` BLOCKED the first pass on one defect: a comparison slide with a visual sized both columns to the shorter column's text, so a taller column ran into the chart (`min` where `max` was meant; the old test could not see it). Fixed, with a test that fails on the old code. It also found `_need` truncating to whole EMU (now rounded up) and the slide counter building its theme outside its `try` (moved in). The second pass: PASS WITH NITS; the `min`/`max` on the visual's top (`below`) and a licence note are fixed, and the rest are follow-ups.
- Verification:
  - backend (from `backend/`): `uv run pytest` 1507 passed (1 deselected, the Bedrock test); `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean; `uv run gtm openapi` matches `frontend/openapi.json`.
  - frontend: `npm run test` 203 passed in 19 files; `lint`, `typecheck` and `format:check` clean. (One `ActivityPage` test failed once in the reviewer's run under load and passes alone; this diff does not touch it.)
  - Manual: PowerPoint exported the rebuilt deck to PNG and the chart, diagram and comparison slides were checked by eye, before and after the review fix.

## S40e Battlecard HTML and PDF (2026-12-08)
- Built:
  - `_battlecard_body` in `render/html.py`: the Markdown's headings in the Markdown's order (a test compares them), an empty section left out, one `article.competitor` per competitor, "Where we differ" and "Where they may win" in one `.compare` grid (two columns on a wide page, one on a narrow page or when only one has content), each objection an `article.objection` (question, then answer, or "Check with <role>."), and every claim's fact IDs as footnote anchors with the usual "Sources" list.
  - Registered `(battlecard, html)` and `(battlecard, pdf)` (PDF reuses `html_to_pdf`), added `pdf` to the battlecard spec's `formats`, and removed `battlecard` from `NOT_YET`.
  - Print CSS: `.objection, .competitor { break-inside: avoid; }`. An Edge test prints 24 long objections and checks that each question and the last words of its answer land on one page.
  - The viewer's Download menu needed no change: it lists the API's `renderable_formats`, which now include HTML and PDF for the battlecard (pinned on the real catalog).
  - `backend/CLAUDE.md` renderer notes updated.
- Deviations:
  - `_claims` gained an `items=` option, because the competitor profile and proof points are lists whatever the model wrote (as in the Markdown).
  - The shared stylesheet grew by seven lines, so `release_notes_demo.html` (the golden file) was regenerated. Its diff is those seven lines only.
  - The "no HTML renderer" test case now uses the `launch_video` family, because a battlecard has one now.
  - Adding `pdf` changed the catalog version hash: a job queued before this change fails until the worker restarts (the existing rule).
- Follow-ups:
  - **The user opens `storage/samples/battlecard-v1.html` and `battlecard-v1.pdf` (made by `storage/samples/make_s40e.py`) and signs off the look.** Open.
  - A bold lead-in ("Against Rival A:", "Compared on:") barely stands out: the page's body weight is 300 and `strong` steps only to 400. The same holds on every HTML page, so a fix belongs in the shared stylesheet, decided with the user.
- Review: `code-reviewer` gave PASS WITH NITS, no blocking items. Both nits are fixed with a test: an empty competitor block no longer draws a grey box, and an objection or talk-track row with a blank question keeps its cited content.
- Verification:
  - backend (from `backend/`): `uv run pytest` 1520 passed (1 deselected, the Bedrock test), the real Edge prints included; `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - frontend: `npm run test` 203 passed in 19 files; `typecheck` clean.
  - Manual: the sample's HTML was screenshotted in Edge at 1100 px and 520 px (two columns, then one), and the PDF's text layout was read with `pdftotext -layout`. The PDF was not viewed as an image.

## S40f US spelling check in the brand lint (2026-12-08)
- Built:
  - `gtm_catalog/brand/spelling.yaml` (optional): 66 UK/US stem pairs in seven groups (-our/-or, -re/-er, -ce/-se, 26 -ise verbs, -ogue, doubled l, a few others). The header explains how a stem matches and lists what is left out on purpose (`analyse`, `emphasise`, `utilise`, `cancelled`, `whilst`).
  - `SpellingPair` and `Brand.spelling`, loaded by `catalog/loader.py` and listed in `loaded_files`, so the file is hashed and its markers counted.
  - `catalog_rules._check_spelling`: a blank US form, a repeated UK stem, a stem that is not 2 to 40 lower-case letters, a pair that changes nothing and a US stem that is also a UK stem are errors. A pair with no `us` key fails to load and names `spelling.N.us`.
  - `checks.lint_brand` and `lint_draft` take `spelling=`: a UK stem, alone or with one of `SPELLING_ENDINGS`, is a soft finding (`rule: "spelling"`) that suggests the US stem with the same ending and the written case. It skips product names, fact IDs, double-quoted text and `>` block quotes, and a word an `avoid` or `never` finding already covers. `GenerationService` passes the catalog's list.
  - The API contract (`frontend/openapi.json`, `src/api/schema.d.ts`) gained `spelling` on `Brand`, and the `catalogBrand` test fixture got `spelling: []`.
  - `backend/CLAUDE.md` and `gtm_catalog/CLAUDE.md` updated.
- Deviations:
  - The card's `catalog validate --strict` check was changed to non-strict. Strict fails on 26 errors that this step did not add (16 "no gold examples", 10 "asset has no asset type folder yet"); S27a made the same change. Non-strict gives 0 errors, and `spelling.yaml` adds no warning.
  - The endings are a code constant (English word endings, not taxonomy), longer than the card's four, because the `-ise` verbs need `e`, `er` and `ational`. The US stem takes the same ending, so a word whose stem plus an ending is also a US word (`analyse`, `emphasise`) is left out.
  - The regenerated API contract and the fixture line are outside the card's file list; `Brand` is the response of `GET /api/catalog/brand`, so `test_openapi_contract.py` needs them.
  - Size: 281 added lines of source and catalog (97 of them the spelling list) and 354 of tests, so inside the card's 150 to 300 lines for code and list, with tests on top.
- Follow-ups (all in the card):
  - Add `spelling: "US spelling"` to `BRAND_RULE` in `DraftViewer.tsx` (a finding has no label of its own now).
  - The writer's prompt does not carry the list, so a model that copies a UK spelling from a fact is caught only afterwards. Decide separately: it changes the cache-stable prefix.
  - Two UK spellings remain in the catalog's own text: `modelled` (`asset_types/onboarding_guide/spec.yaml`) and `labelled` (`asset_types/tier_classification/rubric.md`).
  - A bare stem that is a real word ("de minimis" gives "minimiz"); the Brand tab does not show the list.
- Review: `code-reviewer` gave PASS WITH NITS, no blocking items. Fixed: a stale test docstring, and the block-quote rule (a claim starting "> 50% of organisations" skipped its check; now a `>` before a number, or after four spaces of indent, is not a quote), with a test. The user reviewed the list and kept it as drafted.
- Verification:
  - backend (from `backend/`): `uv run pytest` 1577 passed (1 deselected, the Bedrock test), exit status 0; `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean; `uv run gtm catalog validate` 0 errors.
  - frontend: `npm run test` 203 passed in 19 files; `typecheck`, `lint` and `format:check` clean.
  - The first full run failed once, on `test_committed_openapi_matches_the_backend`: a docstring that is also the schema description was re-wrapped after the contract was regenerated. Regenerated again, then the full suite passed.
  - Sample drafts: all six drafts built by `storage/samples/make.py`, `make_s40.py` and `make_s40e.py` have no spelling findings.

## S43 Asset pack download (2026-12-09, checkpoint 3 run done, the user's review open)
- Built:
  - `GET /api/solutions/{id}/pack?formats=primary|all` streams one zip: `<solution>/<audience>/<asset-key>.<format>` for the latest draft of every asset, plus `<solution>/manifest.json` (asset key, name, audience, gate, tier, status, primary format, files, draft ID, version, snapshot ID and hash, catalog hash, generated time, model, prompt hash, context-changed hint, checks, and the planned assets that have no draft with the reason). `GET .../pack/summary` gives the counts by status and what is missing.
  - `PackService.gather` (reads only), `render/pack.py` `build_pack` (a format that cannot be made, such as a PDF with no Edge, is listed in `not_rendered` and the rest is kept; equal contents give equal bytes), `LlmCallRepository.describe` (model and prompt hash from `llm_calls`, no new table), `render/theme.py` `brand_theme` and `RenderInput.from_version` (shared with the draft route).
  - The Drafts tab has an "Asset pack" panel: the draft count, "Draft, not approved: n", what is not in the pack and two download links.
  - **The draft label is now "Draft, not approved" everywhere** (renderers, CLI, viewer, golden file, ADR-0007), one constant in `domain/asset.py`.
- Deviations (all in the card's Notes):
  - The label rename was the user's decision (asked first: the card said "not approved", the app said "not reviewed").
  - A summary endpoint was added so the UI counts nothing itself; file names use the asset key, not its display name; the Plan tab's helper sentence was reworded because a test bans the word "approved" outside the label.
  - The real-catalog pack test takes about a minute.
- **Checkpoint 3, the real run (2026-12-09, user-approved, then re-approved when the measured call count changed).** One solution (the Aha! row "VCC Feature preview - Salesforce integration (Cases)", a release-notes excerpt and two related epics rows as notes: 12 facts), tier raised T3, T2, T1, a full set drafted at each tier, Sonnet 5.5. **22 calls, 510 s of model time. Tokens:** 49,252 uncached input, 55,544 output, 104,519 cache write, 195,558 cache read (349,329 input in all). T3: 3 calls, 6,780 / 6,991 / 17,497 / 8,332. T2: 5 calls, 10,245 / 10,154 / 17,497 / 24,996. T1: 14 calls, 32,227 / 38,399 / 69,525 / 162,230.
  - **The pre-run estimate was low:** the `MockLLM` count (chars / 4, no output schema) was 217,644 against 349,329 real (about 1.6 times). The run ended 29% over the top of the approved 210 to 270k input, 56% of it cache reads.
  - **Cached prefix: reads within a family** (ten of eleven generic drafts at T1), none across families (classification, battlecard and deck each wrote their own).
  - **Checks:** grounding 21 of 22 (the battlecard cited a fact ID that does not exist), no hard brand finding, three soft US-spelling findings in two drafts, structure 2 of 2, one slide-length warning (11 slides against 10). Every pack file opens; the T1 pack with all formats took 20.7 s.
  - **Competitor profile trimmed for the run** at the user's choice (Gartner, matrix and AFCC-deck items out; the Agentforce Contact Center entry is gone, so the battlecard has no Salesforce competitor); the committed `competitors.yaml` is unchanged. No excluded text in any draft.
  - Defects ranked in the card's Notes: made-up fact ID in the battlecard, ten empty competitor blocks, UK spelling in the writer's copy, the product page's bare call to action, no Salesforce competitor, the estimate factor.
- Open: **the user's review and scores of the T3, T2 and T1 packs** (`storage/checkpoint3/packs/`, git-ignored) and their decision on which defects become cards. The card's third criterion stays unchecked until then. (`gtm_catalog/competitors.yaml` is not empty: it has had 11 competitors since 2026-12-04.)
- Follow-ups: `formats=all` prints each PDF through Edge in turn (S40d caps it); the pack is built in memory; `e2e/auth.spec.ts` timed out twice in one busy full run and passed on a rerun.
- Review: `code-reviewer` gave PASS WITH NITS, no blocking items. Fixed: the account ID of an ARN is masked in the manifest's `model`, a file name is cleaned like the folder, and the panel wording no longer promises one file per draft.
- Verification:
  - backend (from `backend/`): `uv run pytest` 1623 passed before the review fixes (1 deselected, the Bedrock test; the real Edge prints included), then the pack tests again (43 in `test_pack`, `test_packs` and `test_pack_api`); `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept).
  - frontend: `npm run test` 207 passed in 19 files; `lint`, `typecheck` and `format:check` clean; `npm run e2e` 12 passed (an earlier full run had two `auth.spec.ts` timeouts under load; they pass alone and on rerun).


## S43b Checkpoint 3 fixes: US spelling default and net-new generation (2026-12-09)
- The user picked items 3 and 6 of checkpoint 3's ranked defects.
- Built:
  - **US spelling:** a "Spelling" section in `config/prompts/writer_policy.md`: US English by default (the brand guidelines win if they name another rule), with the product name and quotation exceptions. `voice.md` already said so, but the writer still wrote "acknowledgement" three times.
  - **Net-new generation:** a request with no `asset_keys` and no `regenerate` now drafts only the planned assets that have no draft (`AssetRepository.drafted_asset_keys`). With none left it returns `[]` (API: 202 with no jobs) before building a snapshot and writes nothing. Naming assets or `regenerate` drafts them again, after a tier change too. The first real run had re-drafted 8 of its 22 assets (about 18,000 output tokens and their input).
  - The Plan tab says when nothing was queued ("Every asset in this plan that can be drafted already has a draft..."), tied to the plan as the API sent it so a new tier, an included optional asset or a retry clears it.
- Decision: "net new" is "no draft exists", not "no draft from the current facts": the competitor profile's facts join the snapshot at T1, so every earlier draft would count as stale and a tier change would redraft everything again. The cost is that a bare Generate no longer redrafts after the facts change; the Drafts tab already marks a stale draft and has a per-asset Regenerate. A "Regenerate all stale drafts" action is left out; ask for it if needed.
- Review: `code-reviewer` blocked once on the stale "nothing new" line (fixed, with tests); nits taken (see the card).
- Verification: backend 1,691 passed, ruff, pyright and lint-imports clean; frontend 214 tests, lint, typecheck, format and e2e (12) clean.
- **Real draft (user-approved, one Bedrock call):** `enablement_snippet` regenerated at T1 as version 3 on the checkpoint 3 solution. 1,602 uncached input, 2,900 output, 16,329 cache write, 0 cache read tokens (the new Spelling section adds 106 tokens to the prefix). Grounding passed, no brand finding, no spelling finding, no UK stem in the text. **Weak evidence:** one sample, and this draft never uses the noun "acknowledgement" (only the verb), so it shows no regression, not that the policy line changed that word. `sales_play` (the asset with two flags) would be the stronger test; not run.
- The checkpoint 3 database (`storage/checkpoint3/c3.db`) now holds 23 real Bedrock calls: the 22 of the run and this one. Not committed.

## S40c Load-time layout check and per-catalog caching (2026-12-09)
- Built:
  - `check_catalog` opens the deck template once while the catalog loads. A template python-pptx cannot open or read is one error at `brand/visual.yaml: office.deck_template`, and an `office.layouts` value the template lacks is an error at `office.layouts.<key>` that lists the layouts it has. So a wrong name now fails start-up, a reload and `gtm catalog validate`, not a download with a 422.
  - `CatalogFiles` on each `LoadedCatalog` reads the writer's icons, the deck template and the measuring fonts through `read_asset` on first use, once per loaded catalog, under a lock. A reload replaces it with the catalog (the version hash does not cover these files, so it can't be the key). No module global, no `lru_cache`.
  - `brand_theme(catalog, formats)` and `office_branding(with_files=)`: only `pptx` (`TEMPLATE_FORMATS`) loads the template and fonts. The draft route passes its one format and the pack route `PackContents.formats_needed(mode)`, so a Markdown, HTML or DOCX download reads no template.
  - `render/template.py` `layout_names` is the only new python-pptx read.
- Deviations (all in the card's Notes):
  - The python-pptx read is in `render/`, not `catalog/`: the import contract lists `catalog` as forbidden from `pptx`, so it was left unchanged and `catalog/source.py` calls the `render/` function.
  - DOCX loads neither file (the card said "pptx and docx"); the fonts are cached too (the card named the template and icons). One S40b behaviour changed on purpose: a font file that goes missing after loading is still served until the next reload.
- Follow-ups: an unmapped `office.layouts` key falls back to python-pptx's default layout name and can still be a 422 (ROADMAP backlog); the logo is still read on every request.
- Review: `code-reviewer` gave PASS WITH NITS, no blocking items. Fixed: a CLAUDE.md sentence my edit had split from its bullet, and an `OSError` reading the template is now one catalog error.
- Verification (from `backend/`):
  - `uv run pytest` 1660 passed, 1 deselected (the Bedrock test); 35 of them are new: 34 in `test_deck_template_check.py`, `test_catalog_files.py` and `test_render_files_api.py`, and one more in `test_office_fonts.py`, where the font test was rewritten for the new cache and split in two.
  - `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` (0 errors) and `uv run lint-imports` (5 contracts kept) clean; `uv run gtm catalog validate` 0 errors.
  - A mutation check (the draft route asking for every format) failed the Markdown test, so the read counter does bite.


## S40d Cap concurrent PDF prints (2026-12-09)
- Built:
  - `PrintGate` in `render/pdf.py`: at most `GTM_PDF_MAX_CONCURRENT` (2) prints at once per API process. A request that finds them all taken waits `GTM_PDF_WAIT_SECONDS` (5), then gets `BusyError` (503 with `Retry-After`, mapped in `api/errors.py`). The place is given back on a failure, a timeout and a cancellation. Both settings are in the README table, and the API's lifespan sets the gate from them.
  - `run_print` replaces `subprocess.run`: `Popen` with no pipes and `kill_tree` (`taskkill /F /T` on Windows, `killpg` on POSIX), so a timed-out or interrupted print leaves no Edge process behind. The old code waited for pipes that Edge's children held.
  - No database session is open while a request waits or prints (a test reads the pool's checked-out count during both).
  - The viewer fetches a PDF first (`useDownloadDraft`, `lib/download.ts`) and shows "Could not download PDF. Try again." instead of the browser's failed download. Other formats stay plain links. The OpenAPI contract and client were regenerated (the 503 now documents `Retry-After`).
  - A busy PDF in an asset pack is left out and listed in the manifest's `not_rendered`; the rest of the pack is still made.
- Decisions (the user, this session): cap 2, wait 5 s, fetch-first for PDF, PDFs run in the API process (a separate worker only if demand grows).
- Deviations: the gate is process state set at start-up, not passed through `RenderInput` (renderers take no settings; module defaults equal the settings, a test checks). `Retry-After` is the wait rounded up.
- Follow-ups (all in the card's Notes): the POSIX kill branch is untested here; the cap is per API process; a waiter holds one request thread for up to the wait; a client that disconnects does not stop its print; nothing measures a pack's total time.
- Review: `code-reviewer` gave PASS WITH NITS, no blocking items. Fixed: a wrapped comment. Not taken: killing the tree after Edge exited on its own (its PID could belong to another process by then).
- Verification:
  - backend (from `backend/`): `uv run pytest` 1686 passed, 1 deselected (the Bedrock test; the real Edge prints included, none skipped), 26 of them new (21 in `test_pdf_gate.py`, 5 in `test_pdf_busy_api.py`); `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - frontend: `npm run test` 211 passed in 20 files (3 new); `lint`, `typecheck` and `format:check` clean.
  - A mutation check (`taskkill` without `/T`) failed both process-tree tests and left the child running, so they bite.


## Docs: README to current state, production readiness (2026-12-10)
- Reviewed the code against the README, which described the target product (judges, approvals, stale redlines, video, Aha! PDF import) as built.
- `README.md`: a "What it does today" section, a "Planned, not built yet" table with step IDs, a capability status table, an architecture summary, and `config/` and `scripts/` in the layout. Quick start adds the worker and `gtm catalog validate`. The configuration table is unchanged (it matches `settings.py`).
- New `docs/production-readiness.md`: the gaps for hosted use, grouped by governance, security, infrastructure, cost and operations, correctness debt and content, each with a step or "unscheduled" and the blockers marked.
- Found while reviewing: no CI pipeline, no Dockerfile, no Postgres driver, `docs/security.md` is still missing (linked from `architecture.md`), and `gtm catalog validate` reports 10 undefined asset types and 56 `TODO(confirm)` markers. ROADMAP still says 17 undefined types.


## Plan: milestone ML, launches and team review (2026-12-10)
- **Why:** the POC worked one solution at a time. The product's vision works by launch: a team imports one Aha! export that names a launch on every row, and drafts, reviews and approves each solution's tier assets together, seeing what each import changed.
- **Decided with the user:**
  - Assets stay per solution; launch roll-up assets wait for S41.
  - One row is one solution, matched by the required Aha! `Solution ID` and `Solution reference #`.
  - S36 and S37 are pulled forward.
  - Access is by owner and members.
  - Import is file-first, grouped by launch name.
  - Naming is warn-only, with a config pattern and saved aliases.
  - Approvers may keep a draft current, and members may defer an update.
  - Attribution is on every piece.
- **Written:**
  - `docs/adr/0010-launches.md`.
  - A new ML milestone in `ROADMAP.md`. The "After MV" order is re-sequenced, the M3, M5 and M6 rows are updated, and two backlog items are scheduled.
  - 12 step cards: S16b, S27b, S17b, S17c, S27d, S32c, S27f (checkpoint L1), S36, S38b, S37, S38c and S46a (checkpoint L2). S36 to S46a are marked "revisit after checkpoint L1".
- **Found:**
  - The real Aha! samples follow `R<n>.<yyyy>` launch names, apart from `Parking lot` (123 of 308 epic rows), `WF-R-5 2027 R!` and `2026.3`.
  - Neither sample has `Solution ID` or `Solution reference #`. **The user must re-export them before S17b's real-export tests.**
- No code changed.

## S16b Launches, membership, access and naming rules (2026-12-11)
- Built:
  - **Model and migration `0012_launches`:** `launches`, `launch_members` (owner or member) and `launch_aliases` (unique on the normalised value), and a nullable `solutions.launch_id`. A solution in no launch stays open exactly as before.
  - **Access in the service layer** (`LaunchAccess` in `services/launches.py`): a non-member gets the same 404 as for a missing solution, a viewer member only reads, an admin always passes. It is checked in `SolutionService`, `ContextService`, `JobService`, `DraftService`, `PackService` and the Aha! import, and the worker's `JobRunner` refuses a job whose requester has left the launch. `tests/api/test_launch_access_matrix.py` runs every route that names a solution as five actors and fails when a route has no row.
  - **`LaunchService` and routes** (`/api/launches`, `PUT /api/solutions/{id}/launch`): create, list, get, rename, archive, members (the last owner can't leave), Aha! aliases, create a solution in a launch and move one. Every change writes one audit event in its own unit of work (eight new `AuditAction`s).
  - **Naming** (`domain/launch_naming.py`, `config/launch_naming.yaml`, `adapters/launches/`): `normalize`, `match` (`non_launch`, `exact`, `alias`, `near`, `none`) and warn-only `name_warnings`. The pattern, example, non-launch values and ratio are config, read on every launches request.
  - `GET /api/users` (`services/directory.py`): names and role labels for anyone signed in, emails and email search only for `user:admin`.
  - OpenAPI and the TypeScript client regenerated; the frontend changed by one line (`launch_id: null` in the test fixture).
- Deviations: a name that follows the pattern is never a near match (at ratio 0.85, `R3.2027` scored 0.857 against `R1.2027`); `LaunchAccess.require` takes the unit of work first; `target_date` is an ISO `String(10)`; a launch name that equals another live launch's name or alias is a 409 (beyond the card); `actor=None` skips the check for internal callers. Size: about 1,700 changed source lines against 600 to 800, left as one step because access had to land with the column. All in the card's Notes.
- **Needs the user:** confirm `config/launch_naming.yaml` (pattern `^R[1-9]\.\d{4}$`, `Parking lot` as the only non-launch value, ratio 0.85, and the "a conforming name is never a near match" rule). It still carries `TODO(confirm)`.
- Follow-ups (all in the card's Notes): decide what an archived launch accepts (new solutions, moves, held aliases) before S17b; `PATCH` edits the name only; no pagination on the list; on Postgres the unique live name and the last-owner check would race (ADR-0006's single-writer assumption covers SQLite).
- Review: `code-reviewer` gave PASS WITH NITS, no blocking items. Fixed: launch names in two code comments, the alias length check after normalising (with a test), `updated_at` on `launch_members`. Its first full run caught the pinned audit-action list, which I had already updated.
- Verification:
  - backend (from `backend/`): `uv run gtm db upgrade` (0011 to 0012, then `gtm db current` at head); `uv run pytest -q` 1818 passed, 1 deselected (the Bedrock test), 127 of them new (126 in five new test files, one in `test_migrations.py`); `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 contracts kept) clean.
  - `uv run gtm openapi` equals `frontend/openapi.json`; `npm run gen:api` and `npm run typecheck` clean; `npm run test` 214 passed, `lint` and `format:check` clean.
  - A mutation check (removing the access check in `DraftService.get_version`) failed the stranger case of the access matrix, so it bites.

## S27b Launches dashboard and launch page shell (2026-12-11)

- Built (frontend only; the S16b endpoints through the generated client):
  - **Home is the launches dashboard** (`pages/HomePage.tsx`): "Your launches" cards (name link, target date, solution count, a "Naming warning" badge with the API's text), a "Not in a launch" card that links to `/solutions`, an empty state with Create launch, and the Catalog and Activity cards made smaller. `AppLayout` marks Home current on `/launches/...`.
  - **Launch page** at `/launches/$launchId?tab=solutions|team` (`pages/LaunchPage.tsx`): breadcrumb, target date, Rename and Archive launch (owner-only), the API's naming warning, and "Launch not found" for a 404 (what a non-member gets).
  - **Solutions tab:** this launch's solutions with a tier select and Set tier button (the Plan tab's call; `TierSelect` extracted from `PlanTab` and shared), an Aha! reference column that reads "(None)" until S17b, Create solution in the launch, and Move to launch (a controlled dialog over the user's other launches).
  - **Team tab:** members with an Owner badge and role labels, Add member (an ARIA combobox over `GET /api/users`, plus an owner or member choice), Remove member (confirmation; the API's reason shows when the last owner is refused), and the Aha! launch names with Remove.
  - Owner-only controls are disabled for a member and point at one `PermissionNote`. `canManageLaunch` (owner of the launch, or `user:admin`) decides, and it is presentation only.
  - `hooks/useLaunches.ts`, test fixtures and `launchHandlers`/`launchWorld`, `e2e/launches.spec.ts` (Priya creates a launch and adds Pat, Pat sees it, Val doesn't and gets "Launch not found"), and the conventions in `frontend/CLAUDE.md` and `docs/ux-content-rules.md`.
- Deviations (full list in the card's Notes):
  - the name hint is generic and the warnings show only after creation, because no endpoint checks a name or exposes the example;
  - hook names differ (`useRenameLaunch`, `useAddMember`, `useRemoveMember`, `useRemoveAlias`);
  - Rename and Archive have a UI the card didn't spell out (the API can't unarchive);
  - the dashboard makes one detail request per launch and counts solutions client-side;
  - `src/test/setup.ts` raises Testing Library's `asyncUtilTimeout` to 5 s for every test, because the first test of a file flaked at the 1 s default under parallel load;
  - about 1,300 lines of production code against 500 to 700.
- The e2e caught a bug the unit tests missed: a dialog inside the empty state vanished when the first created launch replaced it (the trap `frontend/CLAUDE.md` already records for the Aha! import). Fixed with a dialog root and `CreateLaunchButton`s, and pinned with tests that start from an empty world.
- **Needs the user:** review the dashboard and launch page structure (screenshots were checked against the e2e backend; the manual `scripts/dev.ps1` run is theirs).
- Follow-ups (all in the card's Notes):
  - one small backend step before S27f: `name_warnings`, `solution_count` and `can_manage` in the answers, a launch's solutions, a naming-rules read, unarchive;
  - a solution in no launch can't be moved into one from the UI yet;
  - the member picker has no debounce or paging;
  - `auth.spec.ts` "an admin sees other users' actions" flaked once in a parallel run.
- Review: `code-reviewer` gave PASS WITH NITS, nothing blocking; the nits are the deviations and follow-ups above.
- Verification (from `frontend/`):
  - `npm run test`: 22 files, 267 passed (three full runs in a row after the timeout change). It was 214 before the step.
  - `npm run lint`, `npm run typecheck` and `npm run format:check`: clean.
  - `npm run e2e`: 13 passed, including `launches.spec.ts`.
  - The backend and the generated client are unchanged, so the OpenAPI contract test is unaffected (the reviewer ran it: passed).

## S17b File-first Aha! import grouped by launch, with required Solution IDs (2026-12-11)

- Built (backend; the client was regenerated, the frontend changed only in test fixtures):
  - **Required identifiers.** `config/aha_columns.yaml` gained `row_fields` (`solution_id`, `solution_reference`, both required, and `launch_name` with the precedence `Product launch name`, `Roll-up product launch name`, `Release`). A sheet without them is a 422 (`MissingColumnsError`: `missing_required` and `expected_headers` in the body) from both previews and both imports, before anything is stored. Migration `0013` adds unique, nullable `solutions.aha_solution_id` and `aha_reference`, and nullable copies on `asset_versions` (set at generation, carried into the pack manifest).
  - **Matching by Aha! Solution ID** (`domain/aha.py` `match_row`, `file_duplicates`): `new`, `update`, `unchanged`, `reference_changed`, `conflict`, `missing_id`. Names never match. A solution made by hand is linked only by an explicit, audited choice (`solution.aha_linked`). The single-row `import_row` follows the same rule.
  - **`POST /api/aha/launch-preview`** groups rows by normalised launch name (exact, alias, near as a suggestion only, backlog value, none), gives each group a default target (a member's launch, a new launch, or Skip), pages the rows (up to 200) and filters by launch or group.
  - **`POST /api/aha/launch-import`** runs in one transaction (`*_in(uow, ...)` helpers in `services/launches.py` and `services/solutions.py`): launches, aliases, solutions, facts, moves (`confirm_move`) and tiers (`apply_tier`). It re-matches every row, skips what can't be imported with a reason, and aborts everything on a structural problem. It queues no job and calls no model. Audit: `import.launch_rows` (counts only) beside the existing per-solution events.
  - `GTM_AHA_MAX_IMPORT_ROWS` (500), `DomainError.extra`, the demo and test fixtures with invented IDs (`launch_groups.csv`, `missing_ids.csv`), and `domain/aha_launch.py` (the pure vocabulary).
- Deviations (full list in the card's Notes): `row_fields` instead of `concepts`; a typed 422 body is not in the OpenAPI schema; a near or unknown launch defaults to a new launch, never a merge; the change is far over the size budget (`services/aha.py` is about 1,080 lines).
- Real export: the user's fresh `aha_list_features_261211181651.xlsx` (75 rows, 75 distinct IDs, one launch `R1.2027`) runs through `test_aha_real_exports.py`; the two older CSVs have no IDs and skip with that reason.
- **Needs the user:** confirm the aliases in `config/aha_columns.yaml` `row_fields`. Nothing else is open.
- Follow-ups (all in the card's Notes):
  - a typed 422 model for the missing-columns body (S27d);
  - expose `aha_solution_id` and `aha_reference` in `SolutionResponse` (the Solutions tab still shows "(None)");
  - an ID cell stored as a spreadsheet number loses precision;
  - a launch is created for a `create` group even when all its rows are then skipped;
  - `file_duplicates` also counts unticked rows;
  - split `services/aha.py`.
- Review: `code-reviewer` gave BLOCKED for one line over the length limit in `test_launch_access_matrix.py` (an edit I had made minutes earlier), fixed. Its non-blocking point that a preview for a launch you are not in still stored the upload is fixed with a test; the rest are the follow-ups above.
- Verification:
  - from `backend/`: `uv run gtm db upgrade` (at `0013_solution_aha_ids`); `uv run pytest` 1928 passed, 4 skipped (the two old exports, two tests each), 1 deselected (the Bedrock test). New tests: 61 in `test_aha_launch_import.py`, 14 in `test_aha_launch_api.py` and 21 in `test_aha_identity.py`, plus additions to `test_aha_config.py`, `test_packs.py`, `test_pack.py` and `test_migrations.py`;
  - `uv run ruff check .` and `uv run ruff format --check .` clean (277 files); `uv run pyright` 0 errors; `uv run lint-imports` 5 contracts kept;
  - `uv run gtm openapi` equals `frontend/openapi.json`; `npm run gen:api`, `npm run typecheck`, `npm run lint` and `npm run format:check` clean; `npm run test` 22 files, 267 passed; `npm run e2e` 13 tests, 12 passed on the first run and the other, `auth.spec.ts` "a deep link is remembered across the login" (it expected the login page and stayed on /activity), passed when `auth.spec.ts` was run again alone (5 passed), the same kind of flake the S27b entry records; `solution-flow.spec.ts` (the Aha! import) passed.

## S17c Import records, per-import change report and fact retirement (2026-12-11)

- Built (backend; the client was regenerated, the frontend changed only in test fixtures):
  - **Import records.** Migration `0014` adds `aha_imports` and `aha_import_solutions` (one row per solution an import handled: outcome, launch, where it came from, moved, facts added, changed and retired), `context_sources.import_id`, `fact_versions.retired` and `fact_versions.replaces_version`. The record is made in the same unit of work as the facts, the first time anything is written, so an import that changes nothing leaves no record (S17b's behaviour). Every fact version an import wrote traces to its record and the importing user.
  - **Fact retirement.** A re-imported row retires the `aha.*` facts from `aha_file` sources that it no longer plans, with a tombstone version (`retired=True`, empty value, history kept). That covers a column the new export lacks, an emptied cell, and a cell that grows or shrinks (`aha.x` to `aha.x.1` to `.3` and back). Notes, documents and the competitor profile are never retired; a column left out on purpose (`exclude`, or ignored and not included) is protected. `current_facts`, `current_snapshot_hash` and new snapshots leave tombstoned facts out. Preview counts them too.
  - **The change report** (`domain/changes.py`, pure): `FactChange` of kind added, changed (old to new) or retired, with `change_ratio`. It is derived from fact versions, not copied, so the counts and the report use one rule.
  - **`ImportService` and two routes** (`GET /api/launches/{id}/imports`, `.../imports/{import_id}/changes`, members only; a non-member, an unknown import and an import that never touched the launch are all a 404). A launch sees a solution that moved as `moved_in` or `moved_out`, and a solution that left shows no facts. `SolutionResponse` gained `aha_solution_id`, `aha_reference`, `last_import_id`, `last_import_at` and `changed_in_last_import`.
- Deviations (full list in the card's Notes): `change_ratio` turns `autojunk` off (on, a one-word edit to a 348-character text scored 0.86); the `aha_import_solutions` table and `replaces_version` column are not in the card; `retired_keypaths` takes a third `protected` argument; the tombstone filter is in the repository, not the domain; the old "a missing column keeps its fact" behaviour is reversed on purpose (the criteria require it).
- Follow-ups: `change_ratio` cost on very long texts (S37 may store it); a typed 422 model for the missing-columns body and the UI for the report (S27d); the single-row import retires columns too when a different export shape is imported; a source written before `0014` belongs to no import; an import that changes nothing leaves no history line.
- Review: `code-reviewer` gave PASS WITH NITS (all six criteria met, no invariant broken). One real defect: after `DELETE /sources` the report took `version - 1` as the previous version and could show "changed" with old equal to new. Fixed with `replaces_version`, plus tests for both source-removal cases. The other nits (equal-timestamp ordering, company names in test code, wording) are fixed or in the follow-ups.
- Verification:
  - from `backend/`: `uv run gtm db upgrade` (at `0014_aha_imports`); `uv run pytest -p no:cacheprovider` 1978 passed, 4 skipped, 1 deselected (the Bedrock test). New test functions: 18 in `test_changes.py`, 16 in `test_aha_import_records.py`, 9 in `test_imports_api.py`, plus `test_migrations.py` (0013 to 0014, with `replaces_version` NULL and nothing retired) and updates to `test_aha_import.py` and `test_aha_launch_import.py`;
  - `uv run ruff check .` clean, `uv run ruff format --check .` 285 files formatted, `uv run pyright` 0 errors, `uv run lint-imports` 5 contracts kept, 0 broken;
  - `uv run gtm openapi` equals `frontend/openapi.json`; `npm run gen:api`, `npm run typecheck`, `npm run lint` and `npm run format:check` clean; `npm run test` 22 files, 267 passed. `npm run e2e` was not run: no UI changed.

## S27d Aha! import wizard and import history (2026-12-14)

- Built (frontend only; no backend or OpenAPI change):
  - **A five-step wizard** (`components/imports/`): choose a file and sheet, match each Aha! launch name to a launch, a new launch or Skip (a near match is a one-click "Use {launch}"; "Save as an Aha! launch name" for an owner), review the solutions per group (paged 25, searched on screen, a move and a tier only when ticked, a blocked row unticked with the API's reason), confirm (what will import, tiers, names to save, unconfirmed moves, facts the file no longer carries), then the API's totals, skipped rows and each launch's change report. `ImportWizard` is a controlled sibling dialog opened through a context, so Home's Create launch dialog keeps its own trigger.
  - **The Imports tab** on the launch page (`ImportsTab`, `ChangeReport`, `FactChangeList`, `useImports`): the launch's imports newest first, each opening to its solutions and their added, changed and retired facts with the API's `change_ratio` as "{n}% of the text changed". `?tab=imports` is a launch tab; the Solutions tab's "Aha! reference" column shows `aha_reference`.
  - `lib/imports.ts` (presentation state only: group targets, `resolveRow`, `rowMoves`, `missingColumnsMessage`), the hooks `useLaunchImportPreview` and `useLaunchImport`, and the single-row dialog now gives the missing-columns 422 the same message.
  - Nothing sets a tier, moves a solution or starts a draft unless the person ticked it; a test pins it.
- Deviations (full list in the card's Notes):
  - the preview sends the file again once per page of 200 rows because `launch-preview` has no `blob_key` mode (up to 25 uploads for a 5,000-row sheet);
  - step 4 is a confirm screen, not only a button;
  - `rowMoves` re-derives a move for a target that is not the group's default;
  - the naming-warning sentence is fixed text;
  - the change is about 1,550 lines outside tests, over the 600-800 budget.
- Follow-ups (all in the card's Notes):
  - a `blob_key` option on the preview (priority);
  - a typed 422 model;
  - a preview that takes the chosen targets;
  - the group's naming text and a can-save-alias flag from the API;
  - a hand-written preview fixture that nothing checks against the backend;
  - small wording and state nits (a near match the person isn't in, "Import 0 solutions", the owner note while the launch loads).
- Review: `code-reviewer` ran three times. BLOCKED, then BLOCKED, then PASS WITH NITS.
  - First: a file that failed after a good one left the old preview importable, and IDs built from group names had spaces (ARIA).
  - Second: `save_alias` carried over to a launch the person doesn't own, so the box looked unticked while the import asked for it and the API would have failed the whole import.
  - Third nits fixed: "Nothing changed" wording when rows were skipped, a drop while a file is being read, a failed import's error after Back, the row-cap wording, the fixture's docstring.
  - Every fix has a test that fails without it.
- Manual check from the card: `aha_launch_mix.xlsx` into two launches, then `aha_export_v2.xlsx`, then the Imports tab (screenshots read; the throwaway spec is deleted). The new e2e test covers two new launches, an unchanged re-import and a changed fact.
- Verification (from `frontend/`):
  - `npm run test` 25 files, 325 passed (new: 36 in `ImportWizard.test.tsx`, 7 in `ImportsTab.test.tsx`, the helpers in `lib/imports.test.ts`, one in `AhaImportDialog.test.tsx`);
  - `npm run lint` clean; `npm run typecheck` clean; `npm run format:check` clean;
  - `npm run e2e` 14 passed. One earlier full run had one failure I could not attribute (probably an Activity-row assertion in `auth.spec.ts`); the next two full runs and six parallel runs of the new test passed.
  - Backend commands were not run: no backend file changed.

## S32c Launch board read model, launch activity and selective launch-wide drafting (2026-12-14)

- Built (backend only; the UI is S27f):
  - **The board read model** (`domain/readiness.py`, `services/board.py`): solutions x planned assets, one cell each, with a status derived from the plan, the newest draft and the newest job (`not_available`, `to_draft`, `drafting`, `draft_failed`, `ready_for_review`). Columns are in catalog order with the foundation first. It writes nothing. `GET /api/launches/{id}/board` also gives the summary counts and approver coverage: for each asset, whether any launch member holds one of its approver roles (an admin covers nothing).
  - **Batch reads with a fixed query count**: five new repository methods and `IdentityRepository.get_users`, one query per chunk of 400 IDs. `board()` and `summaries()` do not grow with the number of solutions (a test fails on a per-solution loop, and a mutation of it did fail). A test compares the board's plan with `JobService.plan_for` for every kind of fact.
  - **Readiness on the dashboard**: `GET /api/launches` returns each launch with its counts and `percent_done` (a whole percent of the plannable cells; `done` is empty until S36).
  - **Selective launch-wide drafting** (`POST /api/launches/{id}/generate`): scope `missing`, optional solutions and assets, `dry_run` (200, the same total, nothing written), a per-request cap (`GTM_LAUNCH_GENERATE_MAX_JOBS`, default 40; over it is a 422 with `cap` and `total`), a `skipped` list, jobs queued through `JobService` only, and one `generation.requested_for_launch` event.
  - **Launch activity** (`GET /api/launches/{id}/activity`): the launch's events and its solutions' (`AuditFilters.any_of`), paged, with `ip` and `user_agent` blanked unless the reader holds `audit:read`.
- Deviations (full list in the card's Notes):
  - the per-request cap is the card's default of 40 and is **not yet confirmed by the user**;
  - `skipped` is not in the card (without it one solution with no context would fail the whole request);
  - `generation.requested_for_launch` is written after the jobs in its own unit of work, not in their transaction (the reviewer accepted it);
  - a `draft_failed` cell is not retried by a launch-wide request;
  - launch activity hides the address fields from a reader without `audit:read`.
- Follow-ups: a job re-used through the idempotency key is counted as new when two launch-wide requests overlap (needs a flag from `JobService`); `any_of` sends one `IN (...)` with every solution ID; a "retry failed" scope (S27f or S38b); a typed OpenAPI model for the cap's 422 body.
- Review: `code-reviewer` gave PASS WITH NITS: every criterion has a test, no invariant broken. One nit fixed (exact statement counts in `backend/CLAUDE.md` that no test pins); the rest are follow-ups above.
- Verification (from `backend/` unless noted):
  - `uv run pytest -o addopts="" -m "not bedrock" -q`: 2079 passed, 4 skipped, 1 deselected. New: 31 tests in `test_readiness.py`, about 46 in `test_board.py`, the API tests in `test_board_api.py` (101 passed across the three files);
  - `uv run ruff check .` clean, `uv run ruff format --check .` 291 files formatted, `uv run pyright` 0 errors, `uv run lint-imports` 5 contracts kept, 0 broken;
  - `uv run gtm openapi > ../frontend/openapi.json`, then from `frontend/`: `npm run gen:api` and `npm run typecheck` clean. The reviewer also ran `npm run lint` (clean) and `npm run test` (325 passed). `npm run e2e` was not run: no UI changed.

## S27f Launch board UI and dashboard readiness (2026-12-14)

- Built (frontend only; no backend or OpenAPI change):
  - **The Board tab** (the launch page's new default): the solutions x assets grid exactly as `GET .../board` sends it, with columns grouped by audience, a status label with an icon in every cell ("(None)" outside a plan), and the drafter and time in each cell's tooltip and accessible name. Status chips carry the API's counts, a search finds a solution by name or Aha! reference, and a cell opens that asset's draft (or the Plan tab when it has none).
  - **Draft missing assets**: tick solutions (and, in a disclosure, assets), get the dry-run count, confirm in a dialog ("Draft 7 assets for 1 solution?"), then the board polls only while a cell is drafting and refreshes the dashboard when the last one finishes. Skipped solutions are listed with the API's reason; a count over the limit can't be confirmed.
  - **Readiness on Home**: each launch card has "0/16 assets done", an 8 px segmented bar and a legend with an icon and a count per status (text carries every number; the bar is decoration).
  - **Team tab approver coverage** (who can approve each asset, "No member can approve {asset}" with an Add member shortcut), **a launch Activity tab** (the feed without filters), `?asset=` on the solution route, and `StatusLabel` extracted from `PlanTab`.
- Deviations (full list in the card's Notes):
  - a cell with no draft opens the Plan tab, not the Drafts tab;
  - the checkboxes are always shown, and assets are chosen in a disclosure, not in column headers;
  - **the over-cap notice doesn't name the cap**, because the dry run has no `cap` (the 422 that does is shown only if the real request is refused); a decision for checkpoint L1;
  - `refetchOnMount: "always"` on the board and the launches list; no filters on the launch Activity feed; a native table, not an arrow-key grid.
- Follow-ups: `cap` in the dry run; a "retry failed" scope; arrow keys in the grid if Tab is too slow; the dashboard doesn't poll; `CELL_STATUS` needs a line for each status S36 and S37 add.
- Review: `code-reviewer` gave PASS WITH NITS (no blocking item). Fixed: a ticked solution a filter hides is still drafted (now said in the helper text), the add-member field id is shared, three long comments.
- Checked by eye: a throwaway Playwright spec (deleted) took screenshots of the confirmation, the board, the Team tab, the Activity tab and the Home card on the demo catalog; all rendered as intended.
- **Checkpoint L1 is open**: the user walks through the launch flow on MockLLM (the steps are in the card) and records feedback in the card's Notes before S36 starts.
- Verification (from `frontend/`; the backend commands were not run, no backend file changed):
  - `npm run test` 27 files, 356 passed (new: 20 in `BoardTab.test.tsx`, 1 in `BoardPolling.test.tsx`, 2 readiness tests in `HomePage.test.tsx`, 4 coverage and 2 Activity tests in `LaunchPage.test.tsx`, 2 in `SolutionPage.test.tsx`; the old launch tests now open `?tab=solutions`);
  - `npm run lint` clean; `npm run typecheck` clean; `npm run format:check` clean;
  - `npm run e2e` 15 passed (the new board test in `launches.spec.ts` is one of them);
  - dataviz `validate_palette.js` on the four segment colours: separation and contrast pass (see the card for the two checks that don't apply).


## S27f follow-up: cap 25 and manual batching (2026-12-14)

Done on the user's request after the S27f commit (a second commit on `step/S27f-launch-board-ui`). It supersedes two things written above: S32c's "default 40" cap, and S27f's "the dry run has no `cap`".

- Built:
  - **The cap is 25** (`GTM_LAUNCH_GENERATE_MAX_JOBS`, was 40). A plain T1 solution is 14 drafts; a T1 with every trigger and the opt-in is 23 planned and 15 draftable, so 25 fits about one big solution and a small one per request.
  - **Manual batching, advice only** (the user chose it over a hard hold). New `GTM_LAUNCH_GENERATE_REVIEW_ABOVE` (default 100). Every launch-wide generate answer, dry run or real, now carries `cap`, `launch_missing` (every to-draft cell in the whole launch, read before the request queues anything) and `review_first` (`launch_missing` above the threshold; exactly the threshold is not above it). The rule is backend code, so the UI only words it.
  - **Frontend:** the capped notice names the limit ("The limit is 25.") and, for a big launch, says to draft in batches and review each; above the threshold the confirmation dialog shows a `role="note"` with the launch total and this batch; the page's status line adds "When these drafts are ready, review them before you ask for the next batch..." after "Queued N drafts...". The confirm button is never disabled by the advice.
  - OpenAPI and the typed client regenerated; README, both CLAUDE.md files, the S27f and S32c cards, the ROADMAP rows and `docs/ux-content-rules.md` (the launch tab list had no Board or Activity) updated.
- Deviations: none from the user's request. Not built, on purpose: a hard hold on the next batch, a record that a batch was reviewed, and a per-day spend limit (S29b's job).
- Follow-ups: a launch's first dry run with nothing ticked is over the cap for any launch of more than about two big solutions, so the person narrows the selection before seeing the review note; the capped notice carries a batching line for that case. If the walk-through at checkpoint L1 shows people want a drafting-in-batches helper (for example "Draft the next 25"), that is a new step, not a change to the rule.
- Review: `code-reviewer` gave PASS WITH NITS, nothing blocking, no invariant broken. Fixed: the stale cap wording in the ROADMAP and the S32c card, a stale `cap: 40` in test data, the capped notice's missing batching line, and the post-queue wording (the drafts are still being written when it shows). Left: "we" instead of "the app" in the voice (style, not a rule).
- Verification:
  - from `backend/`: `uv run pytest -q -o addopts="" -m "not bedrock"` 2086 passed, 4 skipped, 1 deselected (7 new: 5 in `test_board.py`, 2 in `test_board_api.py`); `uv run ruff check .` clean, `uv run ruff format --check .` 291 files formatted, `uv run pyright` 0 errors, `uv run lint-imports` 5 kept, 0 broken;
  - from `frontend/`: `npm run test` 27 files, 363 passed (7 new in `BoardTab.test.tsx`); `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run e2e` 15 passed. `npm run format` (the writing form) also rewrote `break-words` to `wrap-break-word` in two imports components that this change doesn't touch; those two files were put back and the check passes.

## S16c Open launches (2026-12-15)

Built from the checkpoint L1 feedback (Priya couldn't see the launch Peyton created, and her import of the same file made a second, look-alike launch). The user chose: owners and admins keep managing a launch, and a near-match launch name needs an explicit choice. ADR-0011 records it and amends ADR-0010's access rule.

- Built:
  - **Launches are open.** Every signed-in person sees every launch and its solutions and works on them within their global role. `LaunchAccess` keeps two checks: `require_launch` (an unknown launch is the only 404) and `require_manage` (rename, archive, team, Aha! names, moving a solution out: owner or admin, else 403). The membership checks, `can_access`, `visible`, the `list_for_user` and `member_launch_ids` queries and the `actor` parameters that existed only for them are gone.
  - **The Aha! import** no longer blocks a row for "a launch you are not a member of" (`REASON_NOT_YOURS` and `LaunchGroup.member` removed). An exact or alias match goes to that launch, so the same file imported by a second person matches the first person's launch with its rows unchanged. A near match has `needs_choice` and the default target Skip.
  - **The wizard** shows "Choose a launch" for a near match and keeps Next off, with a status line naming the groups, until each is set to a launch, a new launch or Skip. Home reads "Launches"; "Launch not found" now means only an unknown launch.
  - **The access matrix** now covers 12 launch routes beside the solution routes, for six kinds of person (owner, member, viewer on the team, admin, a writer off the team, a viewer off the team).
  - OpenAPI regenerated (`member` out, `needs_choice` in, descriptions reworded); both CLAUDE.md files, ADR-0010 (amended-by line), the S16b, S17b, S27d and S27f cards and the ROADMAP updated.
- Deviations: the `actor: Actor | None = None` parameters were removed, not left as the card said; `JobRunner` no longer checks the team; `summaries` lists launches once to drop an unknown ID (see the card's Notes).
- Follow-ups: S36 decides whether an approver must be on the team; the Move dialog lists launches the person may not own (the API could flag which they manage); `summaries` by ID; `npm run e2e` reuses an API already on port 8000 (it wrote test launches into the `scripts/dev.ps1` database before this step's run moved to spare ports).
- Review: `code-reviewer` first gave BLOCKED (no launch route in the access matrix, one line of membership text in the wizard). Both fixed, and a second review gave PASS WITH NITS (nothing blocking, all eight criteria met). Fixed from it: `require_launch` takes an `Actor` again (its `None` was never passed), the refused manage attempts are checked to change nothing, and the wizard's Next points at the line that says why it is off (`aria-describedby`).
- Verification:
  - from `backend/`: `uv run pytest -q -o addopts="" -m "not bedrock"` 2092 passed, 4 skipped, 1 deselected (2086 before this step); `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` clean; `uv run lint-imports` 5 kept, 0 broken;
  - from `frontend/`: `npm run test` 27 files, 365 passed; `npm run lint`, `npm run typecheck`, `npm run format:check` clean; `npm run e2e` 15 passed (fresh database, spare ports; run before the last, attribute-only change to the Next button).

## S36 Review state machine and approvals by the approver role (2026-12-15)

Built after four decisions by the user, all the recommended option (recorded in the card's Notes and in ADR-0007, ADR-0010 and ADR-0011): `main` was fast-forwarded to the S16c commit first; any holder of the asset's approver role may approve, with no launch-team requirement; only the tier decider's approver roles set a tier; the transition rules as written.

- Built:
  - **Review state machine** (`domain/review.py`, pure): `ready_for_review`, `approved` and `changes_requested`; the decisions `approve`, `request_changes` and `reopen`; a table of three legal moves, and anything else is a 409. A comment is required for `request_changes` and `reopen`. A new version always starts `ready_for_review`, and an approval never carries over to it.
  - **`ReviewService.decide`** and `asset_reviews` (migration `0015`, append-only like `audit_events`, a `seq` per version): the checks run in the order 404, catalog 409, **403 for a person who lacks the approver role (the message names the roles by label)**, 422, not-latest 409, job-in-flight 409, illegal move 409. It writes the row and one `asset.approved`, `asset.changes_requested` or `asset.reopened` event in one unit of work, and starts no job. An administrator with no approver role never approves (invariant 4).
  - **Setting a tier needs the tier decider's approver roles** (`set_tier` and the import's `apply_tier`). In the real catalog only `product` can. The import still imports the row and lists a refused tier in `tiers_not_applied`.
  - **State shown everywhere:** the board has `approved` and `changes_requested` cells with `can_review`, `reviewed_by` and `reviewed_at`, and `done` counts approved cells; `Readiness.ready_for_my_review`; assets and versions carry `review_state`; `GET .../assets/{key}/reviews` gives the history. Packs and every renderer say "Approved by {name}, {d Mon yyyy}", "Changes requested" or "Draft, not approved" for each file, and the pack itself is `approved` only when every file is and nothing is missing.
  - **Reviewer feedback in the next draft:** after `request_changes` the next draft's asset layer gets a `<reviewer_feedback>` section (role label, never the name; the comment fenced and defanged). The cached prefix stays byte-identical.
  - OpenAPI and the typed client regenerated; `backend/CLAUDE.md` has a new Review section; `frontend/CLAUDE.md`, the README, `docs/production-readiness.md` and the three ADRs updated.
- Deviations (all in the card's Notes):
  - `asset_reviews.seq`, unique with the version (the Windows clock ties; it is also the race guard), and no separate index.
  - The card's "non-member approver gets 404" is dropped by the user's decision.
  - `ReviewResultResponse.label` and `LaunchImportResponse.tiers_not_applied` were added.
  - `catalog_min` declares the roles `pmm` and `product` and its `classify` asset is approved by both, so the ~60 tests that set a tier sign in as Priya or Pat; the real-catalog tests set the tier as Pat.
  - The frontend got only what the new API types forced (icons and colours for the two new statuses, `ready_for_review` given its own colour so it no longer looks like an approval, fixtures); the screens are S38b.
- Follow-ups:
  - **S38b** builds the approve, request changes and reopen UI. Until then the draft viewer's banner and the pack panel still say "Draft, not approved" for an approved draft. S38b must also run the dataviz validator on the seven board colours (S36 changed two and did not re-check).
  - The import wizard shows no reason when a tier is refused (`tiers_not_applied`).
  - The job-in-flight check can race a worker that queues a job a moment later; only the unique key guards concurrent decisions (single-writer assumption).
  - **Before Postgres:** `decide` reads the latest decision and `add` then asks for `max(seq)` again. On SQLite the write lock turns a clash into a 409. On Postgres (read committed) a second reviewer could land between the two reads and store an illegal history. The fix is small: pass the expected `seq` (the latest's plus one, or 1) into `add`, so the unique key is a real optimistic lock.
  - The Solution page and the launch's Solutions tab still show "Set tier" to everyone with `context:write`; an administrator now gets a 403 there. S38b should hide or explain it.
  - `conflict_on_contention` words every `IntegrityError` as "someone else decided"; a foreign-key failure would read the same (it can't happen in practice).
  - Co-approvers and per-asset assignment stay in the backlog.
- Review: `code-reviewer` first gave BLOCKED: `e2e/solution-flow.spec.ts` set a tier as the administrator, who now gets a 403. It signs in as Priya now (`launches.spec.ts` already did). Fixed from its non-blocking list: SQLite busy or locked on a decision is a 409 like a unique-key clash (a shared `db/repositories/contention.py`, with a test); the approver's name in the DOCX and PPTX status line is stripped of control characters (a test fails without it); `frontend/CLAUDE.md` and three stale "every draft is not approved" docstrings corrected. The second pass gave PASS WITH NITS: nothing blocking, every acceptance criterion has a test. Left as follow-ups (below): the Postgres race on `seq`, a foreign-key failure reading as "someone else decided", and the "Set tier" button still shown to administrators.
- Verification:
  - from `backend/`: `uv run gtm db upgrade` (head `0015_asset_reviews`); `uv run pytest -q` 2224 passed, 4 skipped, 0 failed (2092 before this step; 132 new tests in `test_review_domain`, `test_reviews`, `test_review_real_catalog`, `test_reviews_api`, the access matrix, the pack, import, prompting, readiness and render tests); `uv run ruff check .` clean; `uv run ruff format --check .` 303 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 5 kept, 0 broken;
  - `uv run gtm openapi > ../frontend/openapi.json` then `npm run gen:api` (committed; `test_openapi_contract` passes);
  - from `frontend/`: `npm run test` 27 files, 365 passed; `npm run typecheck`, `npm run lint` and `npm run format:check` clean; `npm run e2e` 15 passed (ports 8000 and 5173 were free, so it ran on its own `storage/e2e.db` and left the dev database alone).

## S38b Review in the app: approve, request changes, reopen, and "Ready for my review" (2026-12-15)

- Built:
  - **Review panel in the draft viewer** (`ReviewPanel.tsx`, `useReviews.ts`, `lib/review.ts`): a state badge (icon and text), "Approve draft" (one click), "Request changes" and "Reopen approval" (each a dialog with a required comment), and the review history, oldest first. A control that is off says why in a `PermissionNote` ("Only Product marketing can approve this asset."); a refusal from the API shows in the dialog. After a decision a status line says what happened and focus moves to the Review heading.
  - **The viewer's banner follows the state**: "Draft, not approved", "Approved by {name}, {date}. This version only..." or "Changes requested by {name}...". Nothing in the UI says "approved" for a version that isn't.
  - **Board:** a "Ready for my review: {n}" filter (the API's count and `can_review`), combined with the status filter; cell tooltips name the reviewer and the time for approved and changes-requested cells.
  - **Home:** each launch card says "Waiting for your review: {n}" when the API's `ready_for_my_review` is above 0.
  - **Backend, additive:** `AssetSummary` has `approver_roles` and `can_review`, and the asset routes pass the actor (see Deviations). OpenAPI and the typed client regenerated.
  - Docs: `frontend/CLAUDE.md` (the "No approval controls yet" rule replaced by "Review in the draft viewer", the board filter and the validator result), `backend/CLAUDE.md`, `docs/ux-content-rules.md` (review copy).
- Deviations (all in the card's Notes):
  - The card says the UI reads `can_review` and the approver roles from the API, but the viewer's asset answer had neither (only the board cell did), so they were added to the asset summary.
  - The e2e can't read the reviewer feedback in the prompt (the worker has its own mock); the backend tests cover it, and the e2e shows the redraft (Version 2) and the approval.
  - The e2e uses the GTM Brief and Release Digest, because in the demo catalog the battlecard has three approver roles and nobody can be refused on it.
  - The dataviz validator was run on the board's six drawn statuses, for the neutral theme and the real catalog. Adjacent CVD separation and the normal-vision floor pass in both; the lightness and chroma checks fail only for neutral greys and the catalog's cyan, and the contrast warning is covered by the legend's labels and counts. Nothing was recoloured.
- Follow-ups:
  - "Set tier" is still shown to an administrator, who gets a 403 (the API has no field for who may set a tier).
  - The import wizard doesn't show `tiers_not_applied`.
  - `PackPanel` and `DraftsTab` docstrings still say "not approved" / "nothing here approves".
  - The viewer's date is local time and the pack banner's is UTC, so they can differ by a day near midnight.
  - Per-asset assignment, co-approvers, and an optional "since my last visit" cue.
  - `tests/service/test_jobs.py::test_finishing_a_job_only_works_on_a_running_one` failed once in a full run under load and passed alone, on a clean tree, and in the final full run (a clock tie on Windows, not from this step).
  - If the reviewer feedback should be seen end to end, the worker would need a test-only artifact (a prompt log in `GTM_ENV=test`) that Playwright can read.
- Review: `code-reviewer` gave PASS WITH NITS on the first pass (nothing blocking; all five acceptance criteria met, with the e2e prompt check as a documented gap). Fixed from its nits: the docs said the review history shows a day and the code shows the day and time (the docs now match the code, because one asset can have several decisions in a day), and the comment field's id came from `useId` instead of a fixed string. Left as they are: the card's example "Product Marketing (PMM)" is the role label from the API, so the screen shows the catalog's own label.
- Verification:
  - from `backend/`: `uv run gtm db upgrade` (head `0015_asset_reviews`, no new migration); `uv run pytest -o addopts="" -m "not bedrock" -q` 2226 passed, 4 skipped, 1 deselected (2224 before this step; 2 new in `test_reviews_api.py`); `uv run ruff check .` clean; `uv run ruff format --check .` 303 files formatted; `uv run pyright` 0 errors; `uv run lint-imports` 5 kept, 0 broken;
  - `uv run gtm openapi > ../frontend/openapi.json` then `npm run gen:api` (committed; `test_openapi_contract` passes);
  - from `frontend/`: `npm run test` 28 files, 387 passed (365 before; 15 in the new `ReviewPanel.test.tsx`, 5 in `BoardTab.test.tsx`, 2 in `HomePage.test.tsx`); `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run e2e` 16 passed (ports 8000 and 5173 were free, so it ran on its own `storage/e2e.db`; the new `review.spec.ts` passed on its first run).

## S37 Freshness: impact and severity, Keep current draft, Defer, and Update with what changed (2026-12-15)

- Built:
  - **Measured freshness** (`domain/freshness.py`, pure): a draft is stale when a fact it cited changed or left, a fact its asset asks for (`required_context`) arrived, or the tier changed. A change to any other fact leaves it fresh (the old whole-snapshot hint called it stale). Each change names the person, the import and the time. The baseline is the draft's snapshot, or the snapshot and tier a keep recorded. A fingerprint over the changes lets a deferral lapse when another change arrives.
  - **Severity from `config/freshness.yaml`** (`minor`, `moderate`, `major`; the card's defaults, read on every request, advice only). A loader in `adapters/freshness/` names the file and field on a fault.
  - **Keep and defer** (`services/freshness.py`, migration `0016`): a keep belongs to the asset's approver role, needs a reason, moves the baseline and leaves an approval standing; a defer is for anyone who can generate. Both are audited, append-only and start no job. Approving a stale, unkept draft is a 409.
  - **The board and lists**: `needs_update` and `approved_needs_update` cells with severity, deferred, since when and who; `freshness` on every draft summary and in the pack manifest (`context_changed` stays one step as an alias); all read in a fixed number of queries.
  - **Launch-wide update**: `generate` scope `needs_update` with `min_severity` and `include_deferred`, same cap and dry run. A redraft reads a `<what_changed>` section (old and new value by label) after the cache breakpoints, so the cached prefix is unchanged.
  - **Routes**: `GET /api/asset-versions/{id}/freshness`, `POST .../keep`, `POST .../defer`, `GET /api/launches/{id}/imports/{import_id}/impact`. OpenAPI and the client regenerated; the frontend got only what the new types forced (the board's two statuses and the `include_deferred` field). The UI is S38c.
  - Docs: a **Freshness** section in `backend/CLAUDE.md`, `frontend/CLAUDE.md`, the README config table (`GTM_FRESHNESS_PATH`), the card's Notes.
- Deviations (all in the card's Notes): `baseline_tier_key` and `asset_deferrals.seq` added; "membership" dropped per ADR-0011; keeping or deferring an up-to-date draft is a 409; `keep_current` has its own route and `ReviewRequest.decision` is a `Literal`; the "what changed" values are cut at 2,000 characters and named by label; an import's impact matches the import that wrote each change; `ReviewService` takes its stale check as an optional `StaleCheck`.
- Follow-ups:
  - **The severity thresholds are the card's defaults. Your sign-off is open: tune `config/freshness.yaml`.**
  - S38c: the UI (severity on the board, import impact, keep, defer, selective update) and removing the `context_changed` alias.
  - The board has no `can_keep` per cell.
  - The board's batch read loads the full text of the baseline and current facts; a launch of hundreds of solutions with large documents wants a hash-first read.
  - A launch-wide retry of a `draft_failed` cell is still not covered.
  - From the second review (details in the card's Notes): a keep and the approve check read, then write, so a change in the gap can slip in; the board's freshness is keyed by (solution, asset), not by version; a broken `freshness.yaml` makes the dashboard a 422; `can_keep` ignores a job in flight.
  - `FactChangeResponse` collided with the imports API's model and made FastAPI rename both; fixed by naming ours `FreshnessFactChangeResponse` and adding `test_no_two_response_models_share_a_name`.
- Reviewer (`code-reviewer`): the first pass was BLOCKED only because `ruff format --check` failed on `tests/api/test_openapi_contract.py` (fixed); the second pass is **PASS WITH NITS**, nothing blocking. The nits are in the follow-ups above.
- Verification:
  - from `backend/`: `uv run gtm db upgrade` (head `0016_freshness_actions`, on the dev database too); `uv run pytest -q` 2333 passed, 4 skipped, 0 failed (2226 before this step; 107 new across `test_freshness` (unit, service, repositories, API), `test_prompting`, `test_openapi_contract` and updated tests); `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept, 0 broken) clean;
  - `uv run gtm openapi > ../frontend/openapi.json` then `npm run gen:api` (committed; `test_openapi_contract` passes);
  - from `frontend/`: `npm run test` 28 files, 390 passed (387 before; 3 new in `BoardTab.test.tsx`); `npm run typecheck`, `npm run lint` and `npm run format:check` clean; `npm run e2e` 16 passed (ports 8000 and 5173 were free, so it ran on its own database and left the dev one alone).

## S38c Freshness in the app: severity on the board, import impact, keep, defer, selective update (2026-12-16)
- Built (frontend, plus removing the backend alias):
  - **Board**: a stale cell reads "Needs update · Minor", "Approved, needs update · Major" or "Deferred · Minor" (pause icon), with the full account in its title. A "Filter by severity" group and a "Deferred" chip; a stale status or a severity alone leaves deferred cells out and a note says so (`cellFilter`, `leavesOutDeferred`). "Update drafts" (the `needs_update` scope) counts first, then confirms ("Update 7 drafts for 3 solutions?"), starting on "Moderate and major" with deferred drafts off.
  - **Draft viewer**: `FreshnessPanel` ("What changed since this draft": each changed or removed fact old to new, `{n}% of the text changed`, who, which import by file name, when; new required facts; a tier change) with **Keep current draft** (dialog, required reason, needs the API's `can_keep` and no job in flight, leaves an approval alone), **Defer update**, **Update draft**, and the history of keeps and deferrals. `CompareVersions` redlines a version against the newest (`lib/diff.ts`, `+`/`-` markers plus a spoken word).
  - **Imports tab**: each import's solutions show "· N drafts to update" and an "Impact on drafts" list (`ImpactList`: link, severity, review state, Deferred, the facts that import changed).
  - **`context_changed` removed** from `VersionSummary`, `VersionSummaryResponse`, `PackAsset` and the pack manifest; the client was regenerated and seven backend tests read `freshness.stale`.
  - Docs: an S38c section in `frontend/CLAUDE.md`; the alias lines in `backend/CLAUDE.md` updated.
- Deviations (all in the card's Notes): "Update drafts" options are defaults, not ticked rows; a deferred cell keeps its severity word; the Deferred chip has no count (the API gives none); keep's reason is required in the UI and Keep is off while a job runs; impact is on the Imports tab only; compare reads the older Markdown from the existing render route (needs `md`); `e2e/review.spec.ts` got one exact locator because the new label matched it.
- Follow-ups: the board has no per-cell `can_keep`; a `deferred` count in the API would remove the chip mismatch; a severity with a non-stale status shows nothing; the wizard's result step could show the impact; a frontend test that a deferral lapses after a further change (the rule is the API's and S37 tests it). Size was about 1,500 changed source lines against 500 to 700.
- Reviewer (`code-reviewer`): **PASS WITH NITS**, nothing blocking. The cheap nit (the duplicated deferred rule) is fixed; the rest are the follow-ups above.
- Verification:
  - from `frontend/`: `npm run test` 32 files, 451 passed (390 before); `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run e2e` 17 passed (16 before, plus `freshness.spec.ts`). One earlier full run had `auth.spec.ts` time out on its first `page.goto` (30 s) while the dev server started cold with 7 workers; it passed on the next full run, and `freshness` and `review` passed again after the last code change. Ports 8000 and 5173 were free each time, so e2e ran on its own database and left the dev one alone;
  - from `backend/`: `uv run pytest -q tests/api/test_openapi_contract.py` passes; full `uv run pytest -q` 2333 passed, 4 skipped, 0 failed (the same as S37: only existing tests changed); `uv run ruff check .`, `uv run ruff format --check .` (315 files), `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept, 0 broken) clean.

## S46a Team launch demo story, seed and multi-user e2e (2026-12-16)
- Built:
  - **Two demo exports** (`fixtures/demo/aha/aha_launch_v1.xlsx` and `aha_launch_v2.xlsx`, made by `make_launch_samples.py`): 8 solutions in two conforming launches (R1.2027, R2.2027), one `WF-R-5 2027 R!` group and a `Parking lot` group, with both ID columns as 19-digit text. v2 has a minor edit (DEMO-101), a removed cited cell (DEMO-102's Competitors), a reference # change with the same Solution ID (DEMO-103 to DEMO-103A) and a move (DEMO-201 to R1.2027). `tests/unit/test_demo_exports.py` fails if the files drift from the script.
  - **`gtm seed demo-launch [--draft] [--file P]`** (`DemoLaunchSeeder`, `domain/demo.py`, `adapters/demo/`, `config/demo_launch.yaml`): calls the real services as real dev users (one launch import with every group on its default target, the team added to each launch, tiers set by the catalog's tier rank through the first person who may set one). It is idempotent, refuses production, needs a migrated database and the dev users, and with `--draft` only queues jobs (no model call).
  - **`e2e/launch-team.spec.ts`**: three people play the whole story on the demo catalog: Priya imports, tiers, drafts and approves; Pat is refused and approves what his role covers; Val reads and can't draft; then v2 comes back, the Imports tab shows each solution's impact (minor, major, none, none), Priya keeps one approval and updates the major drafts, which return to Ready for review with no carried-over approval. It fails on any request to a host other than localhost. The wizard steps moved into shared helpers in `e2e/helpers.ts`.
  - **Docs:** README (status, capability table, quick start, Planned table), `docs/architecture.md` (launches, review and freshness), `docs/production-readiness.md`, `docs/running-the-app.md`, and the root, backend and frontend CLAUDE.md files.
- Deviations (all in the card's Notes, two flagged for the L2 walk-through):
  - **The e2e approval step uses the GTM Brief and Capability Summary**, not the battlecard and internal briefing (the demo catalog differs: Pat may approve its battlecard, it has no internal briefing, and Peyton's role isn't declared). The battlecard case is `test_review_real_catalog.py`.
  - **Val sees the launches and can't draft**, not "sees no launch" (ADR-0011: launches are open).
  - The exports have their own builder (not the pandas reference script); v2's removed cited column is one emptied cell; the e2e imports stamped CSVs of the same shape so it can share an adopted API; the tier setter is found from the story, so one file serves both catalogs; the production-readiness ownership row is reworded as an open decision, not struck.
- Follow-ups:
  - **Checkpoint L2 is open and needs the user:** walk through the seeded story, and say whether to run one small real Bedrock drafting run (invariant 8; `--draft` queues 25 jobs on the demo catalog and 22 on the real one, because it bypasses the launch-wide cap). Nothing was sent to Bedrock.
  - Seeding again after v2 was imported rolls the reference # back and skips the move (documented). `freshness.spec.ts` can use the shared helpers.
- Reviewer (`code-reviewer`): first run **BLOCKED**, docs only (the records above were not written yet); no blocking code finding. Its non-blocking points are fixed (the tier setter is checked before any write, a non-owner's add-member failure says why, four tests added). Second run: **PASS WITH NITS**, nothing blocking (it ran every Verification command itself: pytest, ruff, pyright, lint-imports, the seed three times on a throwaway database, `npm run test`, lint, typecheck, format and `npm run e2e` 18 passed). Fixed: rows the app blocks (a repeated or missing Aha! ID) were dropped without a word, so the seed now warns, naming each row's reference and reason, and the `rows_skipped` comment is corrected (one test added). Left as they are: the seed is not one transaction (the import commits first, so a failed team step leaves launches without their team until a re-run, as the docstring says), and `--draft` queues 25 jobs on the demo catalog.
- Verification:
  - from `backend/`: `uv run pytest -q` 2358 passed, 4 skipped, 0 failed (2353 before the five tests added after the two reviews); `uv run ruff check .`, `uv run ruff format --check .` (323 files), `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept, 0 broken) clean. The S46a tests alone are 25 (`test_demo_launch.py`, `test_seed_demo_launch_cli.py`, `test_demo_exports.py`).
  - `uv run gtm seed demo-launch` on throwaway databases (a fresh `GTM_STORAGE_DIR` each, never the dev one), on the demo catalog: first run 3 launches created, 6 solutions in 3 launches, 2 rows skipped, 9 team members added, 3 tiers set; a second run with `--draft` created nothing and queued 25 drafts; a third run queued 0. On the real `gtm_catalog` (tiers set by Pat): the same first run, 22 drafts queued, then 0.
  - from `frontend/`: `npm run test` 32 files, 451 passed (unchanged: this step added no component); `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run e2e` 18 passed (17 before, plus `launch-team.spec.ts`, 39 s). Ports 8000 and 5173 were free, so e2e ran on its own database and left the dev one alone.

## S46a follow-up: the demo seed must not touch a launch that is not its own (2026-12-16)
- Found by the user's first `gtm seed demo-launch --draft` on their dev database: it failed with "Priya Marketing can't add the team to R1.2027", after the import had already committed. The database had a real `R1.2027` (Peyton's, 79 solutions); the demo's `R1.2027` matched it by name and three demo solutions went into it.
- Built: the demo launches are renamed to names no real launch has (`R1.2099`, `R2.2099`, `Demo pilot 2099`; `make_launch_samples.py`, both `.xlsx` rebuilt); `DemoLaunchSeeder` checks every launch it would use before it writes (the importer can manage it, and it holds only the export's solutions) and refuses with a message naming each launch, why, and the export rows in it; rows now import with `confirm_move`, so a re-seed after v2 puts the demo back as v1 has it (it used to skip the move).
- Deviation from the S46a card: its demo launch names (`WF-R-5 2027 R!`) are replaced; the pattern-breaking case is now `Demo pilot 2099`.
- The user's dev database was repaired with their approval (backup first, `storage/gtm_studio.before-seed-repair.db`): Avery Admin moved DEMO-101 to DEMO-103 out of the real `R1.2027` (76 solutions again, Peyton still its only owner), the fixed seed made the demo in `R1.2099`, `R2.2099` and `Demo pilot 2099` (3 launches, 6 solutions moved in, 9 members, 3 tiers; a second run changed nothing), and Priya archived the two empty launches from the first run. Every change is audited under a real person. The seed ran without `--draft`: the user runs that when they want the jobs queued.
- Verification: from `backend/`: the S46a tests (`test_demo_launch.py`, `test_seed_demo_launch_cli.py`, `test_demo_exports.py`) 29 passed (25 before; one rewritten, four added); `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept) clean; full `uv run pytest -q` 2362 passed, 4 skipped, 0 failed (2358 before). The frontend was not changed (the e2e uses its own stamped names), so its suites were not rerun.

## S46a checkpoint L2: the real Bedrock run (2026-12-16)
- The user approved one small real run ("Run a small real Bedrock test"). It drafted the 22 assets the seed's `--draft` queues for DEMO-101 (T3, 3 drafts), DEMO-102 (T2, 5) and DEMO-103 (T1, 14) with `gtm solution generate`, on the `writer` route (`claude-sonnet-5-5`), as version 2 over the mock's version 1, none approved. All 22 succeeded.
- The shared `config/models.yaml` route (client `mantle`) answered 403 twice (nothing billed): the user's SSO role lacks `bedrock-mantle:CreateInference`. The run used the user's `storage/models.local.yaml` through `GTM_MODELS_PATH`, as the S30 notes describe.
- Tokens: input 49,252; output 28,123; cache read 295,006; cache write 102,285. Latency 13.3 s on average, 29.2 s at most. No dollar figure (no pricing in the repo until S29b).
- Checks on all 22: grounding ok, 0 hard and 0 soft brand findings, structure ok (battlecard, pitch deck), tier ok (three tier classifications). The prompt cache worked.
- Finding for the demo story: the battlecard has little to compare, because the export's invented competitors are not in the real catalog's shared competitor profile, which is for contact-centre products. Five drafts question the Status page's T1 tier. Each draft lists 5 to 11 missing inputs and invents no claim.
- Still open: the user's review of the drafts and of the story (checkpoint L2).

## Checkpoint L2 feedback: the plan (2026-12-16)
- The user's UI feedback became S46b (orientation: who approves what, a way back to the launch, the file type of every asset), S46c and S46d (the board's horizontal scrolling: mockups first, the user picks a layout, then the build) and S46e (real Claude mode: one switch, a preflight, and the UI says when a call costs money). The user found the downloaded .docx and .pptx well branded and the templates good, so no fidelity step was added.
- The user then said only two kinds of person use the app, Enablement and PMM. Decisions (AskUserQuestion, 2026-12-16): one Enablement role (Product Enablement and Sales Enablement together); PMM takes all of Product's work, including setting a launch's tier; Enablement also approves the support impact KB and the CS impact; the `viewer` system role is dropped. They are recorded in ADR-0012 and became S46f (catalog, dev users, tests and docs for PMM, Enablement and admin) and S46g (drop `viewer`; read its consequences first: no read-only role, a person with no role has no permissions, and the negative-control actor for about 40 tests changes). S46b waits for S46f.
- Nothing was built or changed in the catalog, the code or the dev database. The gate approver lists in ADR-0012 are derived from the mapping, so the user can correct them.

## S46f Two approver roles: PMM and Enablement (2026-12-16)
- Built:
  - **Real catalog** (`gtm_catalog/lifecycle.yaml`, the asset specs): `roles:` is `pmm` ("Product Marketing (PMM)") and `enablement`. Gate approvers follow ADR-0012: G0, G1, G3 and G6 are `[pmm]`; G2, G4 and G5 are `[pmm, enablement]`. Enablement approves the sales play, SE demo, support impact KB, CS impact, enablement snippet, internal briefing and training, and internal launch video; PMM keeps the battlecard, pitch deck, product page, community hub entry and customer value positioning, and takes the release notes, changelog and tier classification. Only PMM sets a tier. The `TODO(confirm)` count is unchanged (56).
  - **Demo catalog** (`fixtures/demo/catalog/lifecycle.yaml`): the same two roles, `launch_owner` removed; the GTM Brief stays PMM and the Capability Summary and Solution messaging are Enablement's, so the e2e story still has one asset each role may and may not approve.
  - **Dev users and the demo story**: `config/dev_users.yaml` has Avery (admin), Val (viewer), Priya (`pmm`) and Peyton (`enablement`). `gtm seed dev-users` now **deactivates** a dev-provider user the file no longer lists (`IdentityService.seed_dev_users`, audited as `user.updated` with `is_active`; roles and history stay; OIDC users are never touched) and prints a count. `config/demo_launch.yaml` has Priya as the importer and Peyton as the only member.
  - **Tests** (about 30 backend files, 8 frontend test files, 4 e2e specs): Pat, Casey, Sam and the other retired people became Priya, Peyton or a person made by the new `add_person(name, role)` fixture (conftest), and `login_as` takes `user_id=`. `test_review_real_catalog.py` was rewritten around the new claims: PMM sets tiers and approves the battlecard and pitch deck; Enablement is refused there and approves the sales play and SE demo; admin and viewer approve nothing. Seed tests cover deactivation, idempotence, reactivation and OIDC users left alone.
  - **Docs**: README, `docs/running-the-app.md`, `docs/production-readiness.md`, `docs/hosting.md`, `config/oidc_roles.example.yaml`, the root, backend, frontend and catalog CLAUDE.md files, and a line in the S36 card's Notes. No API change.
- Deviations:
  - The card's `validate --strict` criterion can't pass as written: the real catalog already had 26 strict errors (no gold examples, missing asset folders) and the demo catalog has 11. The bar was no new error and an unchanged TODO count, and the strict output is identical to the baseline apart from the version hash.
  - Added `add_person` and `login_as(user_id=)`, which the card did not list, because the dev file now has only two approvers.
  - The demo catalog keeps "Product marketing" as the label of `pmm`, so the e2e text "Only Product marketing can approve this asset." still holds. The diff is about 77 files, 880 lines added and 670 removed, over the card's 500-700 estimate.
- Follow-ups:
  - S46g drops `viewer` (and the OIDC `default_roles: [viewer]`). S46b (orientation) now depends on this step and can start.
  - The user's next `scripts/dev.ps1` run will deactivate the old approver users in their dev database (intended; their history stays).
  - No automated test runs `gtm seed demo-launch` on the real catalog; it was run by hand on throwaway databases (first run: 3 launches, 6 solutions, 3 team members, 3 tiers; second run: nothing; `--draft`: 22 jobs).
  - Three untracked scratch files for a spare-port e2e run are in `frontend/` (`vite.s46f.config.ts`, `playwright.s46f.config.ts`, `e2e/backend.s46f.mjs`): delete them, they are not part of the step.
- Reviewer (`code-reviewer`): **PASS WITH NITS**, nothing blocking. Fixed: the contradictory comment in `tier_classification/spec.yaml`, a coverage fixture that described a state the API can't produce (a battlecard approver no member holds, now a third role), an inaccurate docstring and a split tuple in `test_launch_access_matrix.py`, and the last old role label in `LaunchPage.test.tsx`.
- Verification:
  - from `backend/`: `uv run pytest -q` 2366 passed, 4 skipped, 0 failed (2358 after S46a; this step added the deactivation, real-catalog role and `APPROVER_ROLES` tests; run again in full after the review fixes); `uv run ruff check .`, `uv run ruff format --check .` (323 files), `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept, 0 broken) clean.
  - `uv run gtm catalog validate`: 0 errors, 57 warnings, 56 TODO(confirm); `--strict`: the same 26 gold-example errors as before the step, nothing new; `--path ../fixtures/demo/catalog`: 0 errors, 11 warnings, 0 TODO.
  - from `frontend/`: `npm run test` 32 files, 451 passed; `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run e2e` 18 passed (on spare ports 8001 and 5174 with its own database while the user's stack held 8000 and 5173; the reviewer ran it again on 8000 and 5173 once they were free: 18 passed; the review fixes touched only unit-test fixtures, a real-catalog comment and a test docstring, so it was not run a third time).
  - A seed on a database made from the old 16-user file: 12 dev users deactivated, then a second run changed nothing.

## S46b Orientation: who approves what, a way back to the launch, the file type of every asset (2026-12-17)
- Built:
  - **Who approves what** (`WhoApprovesWhat.tsx`, `lib/approvers.ts`): an open `<details>` at the top of the Board tab that groups the board's assets by approver role, marks the roles the signed-in person holds "You" (an administrator or a viewer holds none, so nothing is marked), and notes an asset a second role also approves. Each column header carries "Deliverable: X. Approved by Y." as its `title` and "Name, Foundation, Approved by Y" as its accessible name; the header text is unchanged.
  - **Breadcrumbs** (`Breadcrumbs.tsx`): "Launches › {launch} › {solution}" on a solution in a launch (the launch links to its Board tab), "Solutions › {solution}" otherwise, and "Launches › {launch}" on the launch page. `useLaunch` takes a nullable id.
  - **The deliverable**: the draft viewer header says "Deliverable: {label}"; the main download is "Download {label}" (PDF still fetch-first) with the other renderable formats under "More formats"; a main format with no renderer says "Not available yet" and has no button; a line above the draft says it is the working text and the file is built from this version. The Plan tab has a Deliverable column, the board's column title carries it, and the pack panel says each file is the asset's main format.
  - **Backend, additive**: `FORMAT_LABELS` and `format_label()` beside `KNOWN_FORMATS` (a test fails when a known format has no label); `Column.approver_roles` and `primary_format`, `PlanItem.primary_format`, and the labels in `BoardColumnResponse`, `PlanItemResponse` and `AssetSummaryResponse`. No endpoint, permission or audit change. `frontend/openapi.json` and `schema.d.ts` regenerated.
  - **Tests**: 8 backend test files (new `test_format_labels.py`), the four frontend files for the board, the launch page, the solution page and the draft viewer, test fixtures, and e2e assertions in `launch-team.spec.ts`.
- Deviations:
  - The format labels are added in the API schemas, because `domain` and `services` can't import `catalog/`; the domain objects carry the format key. The response shapes are the ones the card lists.
  - `AssetSummaryResponse.format_labels` (a `{format: label}` map) is not in the card. The "More formats" menu needs a label for every other format, and the UI keeps no list of formats.
  - The card gave no wording for `html`: it reads "Web page (.html)".
  - Header approvers use `title` and `aria-label` rather than a hidden span, to leave the header text alone. While the launch loads the breadcrumb says "Launch". The pack panel does not name Word or PowerPoint.
- Follow-ups:
  - `AssetTypeSheet.tsx` (catalog page) still shows the raw `primary_format` key.
  - An asset with no known `primary_format` but renderable other formats shows only "More formats" (rare).
  - Board filters in the URL, layout and scrolling stay with S46c and S46d. S46c needs the user to pick a board layout.
- Reviewer (`code-reviewer`): **PASS WITH NITS**, nothing blocking. Fixed: the breadcrumb separators were `<li aria-hidden>` placeholders inside the `<ol>`; they now sit inside each earlier item. The deviations above were the reviewer's other points, and the rest are the follow-ups.
- Verification:
  - from `backend/`: `uv run pytest -q` exit 0, 2392 tests collected (the summary line was not captured; the reviewer ran the full suite again and it passed); `uv run ruff check .`, `uv run ruff format --check .` (324 files), `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept, 0 broken) clean; `uv run gtm openapi` matches `frontend/openapi.json`.
  - from `frontend/`: `npm run test` 32 files, 470 passed; `npm run lint`, `npm run typecheck` and `npm run format:check` clean (run again after the review fix, with `SolutionPage` and `LaunchPage` tests: 76 passed).
  - `npm run e2e` 18 passed on ports 8000 and 5173 (both free beforehand, so the run used its own database).

## S46c Board layout design (2026-12-17)
- Built (no application code):
  - **The measurement** (headless Edge, the real catalog, MockLLM, a copy of the dev database): the demo launch's grid is 2,458 px wide in a 976 px content area at 1280 px, and still 2,458 px at 1920 px (the area is capped at 1,088 px). Cause: the status text in a cell does not wrap, so each of 15 columns is 146 px (a stale status is up to 271 px); asset names wrap and are not the cause. The matrix is mostly empty (22 of 45 positions in the demo, about 68% for an assumed 8 T1, 22 T2 and 46 T3 launch); the real launch R1.2027 is 7,227 px tall.
  - **Three mockups** in `docs/design/board/` (static HTML in the live theme's colours: `index.html`, `a-compact-matrix.html`, `b-review-queue.html`, `c-solution-rows.html`, `board.css`, `README.md`). Each draws the demo launch (every status at least once) and a 76-solution launch (invented, seeded), with the approver role, the file type, row ticks, filters, a verdict against the card's tests and the keyboard and screen-reader behaviour.
  - **The pick:** the user chose **option A, the compact matrix, with option B's two summary cards above each launch**. A was redrawn with the summary, and the index records the decision.
  - **S46d's card** (`docs/plan/steps/S46d-board-layout-build.md`) was written from it: part 1 the grid (no API change), part 2 the summary with `by_tier` and `by_role` on `BoardResponse` (additive), acceptance criteria, verification and what is out of scope.
- Deviations:
  - Option C groups by approver role, not gate: 15 of the 16 defined asset types are in gate G1 (`onboarding_guide`, planned only by a trigger, is G4) and every asset on the demo launch is G1, so a gate strip is one segment.
  - The choice was made on the HTML pages (the user asked for them at the pick question) and not on `AskUserQuestion` previews.
  - The S46d card existed as a stub and was filled in.
- Follow-ups:
  - S46d: A's width risk (a 16th column does not fit at 44 px a cell, and today's catalog can plan more: one trigger flag adds a column, and 10 asset keys have no folder yet; the card now asks for 40 px cells from the 16th column and the undefined types folded into one column), the shared `Table`'s `overflow-x-auto` wrapper that would break a sticky header, and B's review list as an optional later addition.
  - `storage/s46c-scratch/` (git-ignored) holds the throwaway generator; delete it when convenient.
- Reviewer (`code-reviewer`): **PASS WITH NITS**, nothing blocking. Fixed: the "every defined asset type is in G1" claim was wrong (`onboarding_guide` is G4, and 16 types are defined), so the card, the index, option C's page and this entry now say 15 of 16; S46d's card now treats more than 15 columns as a case to build (a trigger flag adds a column today, and 10 asset keys have no folder), with 40 px cells from the 16th column and the "Not defined yet" group folded; the demo-catalog wording in S46d's first criterion names the real catalog; "772 of 1,140" is now "about 770". Left as a follow-up: `docs/design/` in the root `CLAUDE.md` repo map (this step may only change `docs/`).
- Verification:
  - No code: `git status --short` shows only files under `docs/`.
  - The pages were checked in headless Edge at 1280 and 1920 px: no page scrolls sideways (widest table: A 976 and 1,088 px, with 936 px needed; B 974; C 976), no script errors, no control without an accessible name, no repeated ID, every table named, the tier and "Show assets" toggles work and A's card shows on keyboard focus. Chip contrast was computed (15 to 16:1 on the status tints, 6:1 muted, 3.3:1 dashed border, 5.7:1 outline). No automated accessibility checker is installed, so screen-reader wording was reasoned, not machine-tested. No backend or frontend tests were run (nothing in them changed).

## S46d Board layout build (2026-12-17)
- Built:
  - **The compact matrix** (`BoardMatrix.tsx`, `BoardCellButton.tsx`, `BoardCellCard.tsx`, `StatusChip.tsx`, `hooks/useCellCard.ts`, `lib/cellName.ts`): columns grouped by approver role with a "You" badge, rotated asset names over a file-type row with the foundation and external marks, 44 px icon cells (40 px from the 16th column), tier groups that fold, the "Not defined yet" columns folded behind a 24 px button, a sticky `thead` on a plain `<table>` that scrolls sideways only when the grid is wider than its container, and a hover and focus card through a portal (shows on hover and focus, hides on Esc, blur and scroll, stays open under the pointer).
  - **Filters in the address** (`?status=&severity=&mine=&q=`, `lib/boardFilters.ts`): one labelled Status select with the API's counts replaces the chip row, and a trip to a solution and back through the breadcrumb restores them.
  - **The launch summary** (`BoardSummary.tsx`): an open "Launch summary" above the toolbar with "Where the launch stands" (the readiness bar and a "Progress by tier" table) and "Who needs to act" (a role x status table and "Waiting for your review: n"). It shows the API's numbers and sums nothing.
  - **Backend, additive**: `BoardResponse.by_tier` and `by_role` (`summarize_by_tier` and `summarize_by_role` in `domain/readiness.py`, grouped in memory in `services/board.py`: no new query). `frontend/openapi.json` and `schema.d.ts` regenerated.
  - **Tests and e2e**: `BoardMatrix.test.tsx`, `BoardSummary.test.tsx`, `lib/board.test.ts` and the shared `test/boardPage.ts` are new; `BoardTab`, `BoardPolling` and the four board e2e specs were moved to the new DOM (`cellStatus` in `e2e/helpers.ts` reads a status from a cell's name); `freshness.spec.ts` also checks that a filter survives the breadcrumb. Backend: tier and role summary tests in `test_readiness.py`, `test_board.py` and `test_board_api.py`.
- Deviations (the card's Notes list them all):
  - The branch was made from the S46c tip because `main` lacks the mockups.
  - Widths are 28 / 240 / 24 px (the mockup had 32 and 244) so that 17 defined columns fit 1280 px; the table scrolls inside its container only at 17 columns with the fold open.
  - The tier is in the tier heading and not repeated on each row; cells have an `aria-label` and no `title`; the card says "Approved by A or B" where the card text said "also {role}".
  - The role table shows a status column when it is non-zero in any role row (not "zero for the whole launch"); collapsed tiers are not in the URL; the breadcrumb's filter memory is in memory and cleared on login and logout (no ADR).
  - Select-all covers only the solutions drawn (a folded tier is skipped).
- Found and fixed on the way: filters were remembered only when they changed, so a board opened from a link carried the previous board's filters back through the breadcrumb; the card was a snapshot while the board polled.
- Follow-ups: arrow-key roving focus; per-asset cell selection; a column set per tier or a fold per role past 17 defined columns; option B's review list; folded-tier wording in the select-all help; no e2e for the 76-solution launch (a unit test and the browser measurement cover it).
- Reviewer (`code-reviewer`): first pass **BLOCKED**, with no code finding: it asked for tests at 16 and 17 columns and with the fold, the browser measurements and these records. All three were added. Second pass **BLOCKED on commit hygiene only**: an uncommitted change to `.claude/settings.json` (three `uv` allow rules) that is not part of S46d. It is not this step's change; asked, the user chose to commit it with S46d (the rules let any `uv` binary path run programs with no prompt). No code, test, invariant, layering or contract finding. Fixed from its nits: the folded "Not defined yet" header is `scope="col"` (it had no columns under a `colgroup`). Left as follow-ups (card Notes): the tier heading counts the rows drawn, so under a filter it differs from the summary's count; `NO_TIER_LABEL` exists in the backend and as a frontend fallback; the breadcrumb's in-memory filter store may want an ADR. "No solutions match these filters" has no full stop on purpose (`ux-content-rules.md`: none after a single sentence).
- Verification:
  - from `backend/`: `uv run pytest -q` exit 0 (2,403 passed, 4 skipped, counted from the progress line: the summary line is quiet in this config; no FAILED or ERROR with `-rfE`); `uv run ruff check .`, `uv run ruff format --check .` (324 files), `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept, 0 broken) clean; `uv run gtm openapi` is identical to `frontend/openapi.json`.
  - from `frontend/`: `npx vitest run` 35 files, 539 passed; `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run e2e` 18 passed in one run (1.3 min; ports 8000 and 5173 free first, so it used its own database).
  - Browser (headless Edge, the real catalog, MockLLM, a scratch database): demo launch `R1.2099` table 908 px in a 976 px area at 1280 px and in 1,088 px at 1920 px, no horizontal scroll (page `scrollWidth` 1280 = `clientWidth`); 76 solutions (8 T1, 22 T2, 46 T3) grid 4,443 px tall (7,227 px before), `thead` top 0 after scrolling 1,111 px; 14, 16, 17 and 18 defined columns 908, 932 / 948, 972 / 988 and 1,012 / 1,028 px (closed / open), the page never overflows; hover shows the card, Esc closes it, and `?tab=board&status=ready_for_review&q=status` survives the breadcrumb.

## S46e Real Claude mode: one switch, a preflight, and the UI says when a call costs money (2026-12-18)
- Built:
  - **The worker reports its own mode.** `worker_heartbeats` (migration `0017`), written by `run_worker` at start and every 10 s from a daemon thread, deleted on a clean stop, no audit event; `WorkerStatus.current()` gives `mock`, `bedrock`, `none` or `mixed`; `GET /api/llm/status` (tag `llm`, any signed-in person). The mode is the **worker's** word, so it is right even when the API runs on defaults.
  - **Who wrote a draft, and how many calls.** `written_by` (`{kind, label}`, account ID masked) on `AssetSummary` and `VersionSummary` from the version's `llm_calls` row, and `PlanResponse.to_draft` (what a plain Generate would draft), so the UI computes nothing.
  - **A plain sign-in failure.** A missing or expired AWS sign-in becomes one `LLMProviderError`: "AWS sign-in is missing or has expired: run `aws sso login`, then try again".
  - **`uv run gtm bedrock check [--call]`** (`adapters/llm/preflight.py`): free by default (provider, routes, client, region, an STS identity check printing the role name only), exit 1 naming the setting to change; `--call` makes one tiny real call on the `writer` route.
  - **`scripts/dev.ps1 -Llm bedrock [-Models <path>]`** runs the check first and stops if it fails, sets the provider and allow switch for the API and worker, prints the REAL MODE banner and names the worker window `gtm-worker (REAL)`; the default sets mock explicitly. README, `docs/running-the-app.md` and the three CLAUDE.md files say so.
  - **The UI.** An always-visible shell line (`DraftingStatus`: icon and words, refreshed every 15 s and on window focus); every generate action (Plan tab Generate, Recommend a tier, Retry, viewer Regenerate and Update draft) names the calls and, in real mode, asks first; the launch dialogs add the note and "with Claude" on their button; the viewer says "Written by {model}" or "Mock draft: placeholder text, not written by a model".
- Deviations (the card's Notes list them all): `to_draft` added to the plan answer; the SDK's bare `RuntimeError` for no credentials is matched by its message start (pinned by a test that runs the SDK's own code); a 401 is unchanged and the preflight assumes AWS credentials, not an API key; a daemon thread beats the heartbeat; `aria-live` on the shell line instead of `role="status"`; `LLM_STATUS_POLL_MS` lives in the hook file, because moving it to `lib/polling.ts` broke 102 tests that mock that module; the `--call` check is not recorded in `llm_calls`.
- Found and fixed on the way:
  - The five `test_migrations.py` tests pin the head revision (now `0017_worker_heartbeats`).
  - A heartbeat-thread test counted beats after a fixed sleep and was flaky under load: it now waits for the condition.
  - The e2e `solution-flow.spec.ts` race (its "N/M drafts ready" check matched "0/22", then `count()` did not wait) now waits for "N/N" and `toHaveCount`.
  - A first full backend run left a log in the repo root and its processes running: stopped by process ID and deleted; later runs log to the temp folder.
- Reviewer (`code-reviewer`): **PASS WITH NITS**, nothing blocking. Fixed: a generate action now asks first when the mode is not known (loading or unreadable), the preflight hides an assumed role's session name (an SSO session is often an email), `dev.ps1` warns when `-Models` is given without `-Llm bedrock`, a job-level test for the sign-in message, and a comment that named a missing test file. Left as follow-ups (card Notes): one hints table for `smoke_bedrock.py` and the preflight; a stale `to_draft` of 0 (up to 30 s old) skips the question; the plan route calls two service methods.
- **The by-hand real check was done by the user (2026-12-18).** No tool of mine called AWS or Bedrock, and I parsed and read `dev.ps1 -Llm bedrock` without running it. The user's first start stopped at `FAIL credentials` and started nothing, as designed. They then set up SSO (`aws configure sso`, `aws sso login`), started the stack in real mode and generated a few real drafts in the app, reporting that it works. I did not see the banner, window title or shell line, and the tiny `gtm bedrock check --call` was not run (the user said it wasn't needed). Finding: "run `aws sso login`" does not help on a first set-up, because with no SSO profile that command fails too (`docs/running-the-app.md` now says to run `aws configure sso` or set `AWS_PROFILE` first; the message itself is a follow-up).
- Verification:
  - from `backend/`: `uv run pytest -q` exit 0 (2,482 passed, 4 skipped, counted from the progress line: the summary line is quiet in this config; no FAILED or ERROR); `uv run ruff check .`, `uv run ruff format --check .` (337 files), `uv run pyright` (0 errors) and `uv run lint-imports` (5 kept, 0 broken) clean; `uv run gtm openapi` is identical to `frontend/openapi.json`. (The first full run had 2,473 passed and 6 failed: the five head-revision tests and the flaky heartbeat test, both fixed above.)
  - from `frontend/`: `npx vitest run` 36 files, 566 passed (new: `src/pages/RealMode.test.tsx`, 27 tests); `npm run lint`, `npm run typecheck` and `npm run format:check` clean; `npm run e2e` 18 passed in 1.4 min (ports 8000 and 5173 free first, so it used its own database); `solution-flow.spec.ts` alone passed three times in a row, each on a fresh database.
