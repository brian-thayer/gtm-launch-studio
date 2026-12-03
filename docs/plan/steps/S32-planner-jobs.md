# S32: Planner, job queue, worker and the generation API (S32 + S33, trimmed for the generate-first slice)

Status: done
Milestone: MV (see ADR-0007, ADR-0004, ADR-0005)
Depends on: S34
Human in the loop: no
Size budget: about 700 lines of source and tests plus the generated client files. If it runs over, split the planner and plan endpoint (S32) from the jobs, worker and generate endpoints (S33).

## Goal
For a solution with a tier, the backend plans the asset list from the catalog, and a user with `asset:generate` can start a run that the worker executes one asset at a time, with a pollable status per job. Nothing generates except on that explicit action.

## Why it matters
It turns the CLI proof (S34) into something a browser can drive without blocking, and it applies the safety rule: code decides what is planned, a person decides when to run it.

## Read first
- `docs/adr/0004-jobs-and-worker.md` (the full design; V1 builds the subset below), `docs/adr/0005-catalog-requirement-model.md`, `docs/adr/0007-generate-first-slice.md`.
- `backend/src/gtm_studio/domain/catalog.py` (`core_assets`, `tier_decider`, `asset_type`, `asset_type` raising `NotFoundError` for an undefined key), `services/generation.py` and `services/context.py` (S34, S16), `worker/runner.py` (the idle heartbeat to replace), `cli.py` (`gtm worker`), `db/engine.py` (WAL and `busy_timeout` are already set).
- Old POC reference (read-only, behaviour only): `../GTM Operating System/gtm_os/workflow/orchestrator.py` and `tests/test_workflow.py` for the planning rules. Ignore the parts V1 defers: catch-up, foundation approval gating, BLOCKED propagation, due dates.

## Create / modify
- `domain/planner.py` (pure): `plan(catalog, tier_key | None) -> Plan(tier_key, items: list[PlanItem])`.
  - Items are the tier's core assets with inheritance (`core_assets`), foundation first and the rest in catalog order. Each item has `asset_key`, `name`, `audience`, `family`, `gate`, `foundation`, `required_context` and a `status`: `plannable`, `not_defined` (the key is in `tiers.yaml` but has no asset type folder) or `family_not_supported` (the family has no schema yet, for example `launch_video`).
  - With no tier, only the asset that `decides` the tier is `plannable` and every other item is absent (no tier-based skipping or planning before a person has set the tier).
  - Optional and triggered assets are not planned in V1; `Plan` carries them in `available_later` (key, name, why) so the UI can say they exist.
- `domain/jobs.py` and `services/jobs.py`: `JobStatus = queued | running | succeeded | failed`; `JobService.enqueue_generation(actor, solution_id, asset_keys | None, *, regenerate: bool = False)` requires `asset:generate`, builds (or reuses) the snapshot through `ContextService.build_snapshot`, takes the plannable items (or the requested subset, which must be plannable), and creates **one job per asset**. The idempotency key is `gen:{solution_id}:{asset_key}:{snapshot_hash}:{catalog_version_hash}:{tier_key}`; an existing job or draft with that key is returned instead of a new one, unless `regenerate=True` (an explicit "Regenerate", which appends an attempt counter to the key). Audit `job.enqueued` per job and `generation.requested` for the run (ids, hashes, counts).
- `services/ports.py`: `JobRepository` (`uow.jobs`): `add`, `get`, `list_for_solution`, `claim_next() -> JobView | None`, `mark_succeeded`, `mark_failed`, `fail_stale_running`.
- `db/models/job.py`, `db/repositories/job.py`, migration. `jobs`: `id`, `kind` (`generate_asset`), `payload` JSON (solution, asset key, snapshot id, tier, catalog hash), `status`, `attempts`, `max_attempts` (1 in V1), `idempotency_key` UNIQUE, `progress` JSON, `error` (a plain message, never prompt text), `created_by_user_id`, `created_at`, `started_at`, `finished_at`. Add the deferred FK from `llm_calls.job_id` to `jobs.id` in the same migration.
- `claim_next`: one atomic statement, oldest queued first: `UPDATE jobs SET status='running', started_at=..., attempts=attempts+1 WHERE id = (SELECT id FROM jobs WHERE status='queued' ORDER BY created_at, id LIMIT 1) AND status='queued' RETURNING ...`, run under SQLite's `BEGIN IMMEDIATE` (a dialect-guarded helper) and with `FOR UPDATE SKIP LOCKED` on Postgres. A lost race returns None. Write contention maps `IntegrityError` and `OperationalError` ("database is locked") to a retry or a `ConflictError`, as the roadmap's S33 line says.
- `worker/runner.py`: `run_worker(...)` replaces `run_idle` (keep `--once` for tests). At start it loads the catalog (a `CatalogService` over `FileCatalogSource`; the role sync it performs is idempotent), builds the LLM client with `build_llm_client`, and calls `fail_stale_running` so a job left running by a dead worker becomes `failed: worker restarted` (one worker is assumed). Then a loop: claim, run the handler for the kind, record success or the plain error, sleep when idle. One job at a time; a job runs in its own session and unit of work, never sharing an ORM session with the API. A crash in one job never stops the loop. The worker reloads the catalog on a changed `version_hash` only when S33b lands.
- `api/routes/generation.py` (tag `generation`):
  - `GET /api/solutions/{id}/plan` (`solution:read`) -> `Plan` plus `tier_key`.
  - `POST /api/solutions/{id}/generate` (`asset:generate`) `{asset_keys?: [str], regenerate?: bool}` -> 202 `{jobs: [JobView]}`; 409 if the tier is not set (and the request is not only the tier decider), 422 for a non-plannable key.
  - `GET /api/solutions/{id}/jobs` (`solution:read`) -> the newest job per asset; `GET /api/jobs/{id}` (`solution:read`).
  - `GET /api/solutions/{id}/assets` (`solution:read`) -> per asset: key, name, audience, latest version summary (version, created, checks summary, `context_changed`, `tier_key`) and the latest `TierRecommendation` for the tier decider; `GET /api/solutions/{id}/assets/{asset_key}` -> the latest version's `rendered_md`, structured content (claims with `fact_ids`), manifest, checks, missing inputs, and its older versions' summaries.
  - `context_changed` is `asset_version.snapshot_hash != ContextService.current_snapshot_hash(solution)`. It is a hint. It never enqueues anything.
- `cli.py`: `gtm worker` runs the loop (still `--once`). `scripts/dev.ps1` already starts the worker window; confirm it passes `GTM_CATALOG_DIR`, the LLM provider and the DB path to it.
- Regenerate `frontend/openapi.json` and `schema.d.ts`.

## Interfaces and contracts
```python
def plan(catalog: Catalog, tier_key: str | None) -> Plan
class JobService:
    def enqueue_generation(self, actor: Actor, solution_id: str, asset_keys: list[str] | None, *, regenerate: bool = False) -> list[JobView]
def run_worker(..., once: bool = False) -> None
```

## Acceptance criteria
- [ ] Ported planner tests (from `tests/test_workflow.py`, only the cases V1 keeps): core inheritance for t1, t2 and t3; the foundation first; the classification asset alone with no tier; `not_defined` and `family_not_supported` items listed, not fatal. Run against `catalog_min`, the demo catalog and the real `gtm_catalog/`.
- [ ] `tests/service/test_jobs.py`: one job per plannable asset; the same request twice returns the same jobs; `regenerate=True` creates new ones; a viewer cannot enqueue; a missing tier is a `ConflictError`; `claim_next` hands one job to one of two concurrent claimers (a thread test on a file database); `fail_stale_running` fails a leftover running job; the audit events hold ids and hashes only.
- [ ] `tests/service/test_worker.py` (`MockLLM`, `run_worker(once=True)` in a loop): jobs run oldest first and end `succeeded` with an `asset_versions` row; a refusal or truncation ends `failed` with a plain message and does not stop the next job; the `llm_calls.job_id` links.
- [ ] `tests/api/test_generation_api.py`: the plan endpoint for each tier; generate returns 202 with jobs; polling shows `queued` then `succeeded` once the test runs the worker; `context_changed` flips to true after a new note and no job appears from it; every route needs `current_actor` (the route-list test passes without editing its allowlist).
- [ ] `lint-imports` and strict `pyright` pass; the OpenAPI contract test passes.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi | diff - ../frontend/openapi.json && echo "client in sync"
```
Manual check (with the mock provider): `powershell -File scripts/dev.ps1`, sign in through `/api/docs`, create a solution with a note, set the tier, `POST generate`, and watch `GET /api/solutions/{id}/jobs` go `queued` to `succeeded`.

## Out of scope
- SSE, leases and lease renewal, retry with backoff, `requires` capability tags, parallel workers (S33b).
- The worker reloading the catalog when the files change (S33b).
- Catch-up, foundation approval gating, BLOCKED propagation, due dates and timing (S32b).
- Opt-in triggers and optional assets (the next step after the slice).
- Any frontend (S27).

## Notes
- **Size: not split.** About 2,700 lines against the 700 budget (about 1,400 of source, 1,300 of tests), plus about 1,700 generated client lines. The card's own split line was the planner and plan endpoint against the jobs, worker and generate endpoints. It was built whole because the API test drives the worker end to end, and every part is in the card's scope. `code-reviewer`: PASS WITH NITS, nothing blocking.
- **Deviations and decisions**
  - `jobs` has `created_at` and `updated_at` (`TimestampMixin`: every mutable table has both), and `Plan` carries `available_later` entries as key, name and why (no `kind`).
  - `enqueue_generation` and its jobs: one request's jobs get strictly increasing `created_at` (`first_at + index` microseconds), because the Windows clock ties and the queue orders by `created_at`. Plan order (the foundation first) is therefore run order.
  - "An existing job **or draft** with that key" is read as the job: the same request returns the job whatever its status, a failed one included (the retry is `regenerate=True`, key suffix `:r<n>`, n counting earlier regenerations). A draft made by `gtm solution generate` without a job is **not** reused, so the same snapshot, catalog and tier still get a new paid job. Say so if you want drafts to count.
  - `asset_keys` None with no tier is a 409 (so is any request that is not only the tier decider). A solution with no facts is a 409, checked before any snapshot is built so a refusal writes nothing. An asset key in the request that is not in the plan gets a generic 422 (the key came from the client).
  - The worker also refuses a job (a plain `failed` message, no model call) when its catalog `version_hash` or the solution's tier differs from what the job was queued with, or when the requester is gone, inactive or no longer holds `asset:generate`. It drafts as the requester, so the draft, the `llm_calls` row and the event carry a real user and the job ID.
  - `claim_next` is one conditional `UPDATE ... RETURNING`. A test with two threads shows no job is claimed twice. **Mutation check:** the same test also passes without `BEGIN IMMEDIATE`, so the exactly-once guarantee comes from the single statement, and `BEGIN IMMEDIATE` (used when the unit of work holds no transaction yet) only takes the write lock up front.
  - `env.py` now turns `PRAGMA foreign_keys` off for the whole SQLite migration and runs `foreign_key_check` after it (the S05 follow-up). `0009_jobs` rebuilds `llm_calls`, which `asset_versions` references. `test_migrations.py` upgrades a 0008 database that holds a draft; with the pragma left on that test fails on `DROP TABLE llm_calls`.
  - `llm_calls.job_id` is now a foreign key to `jobs.id`, so `test_llm_service.py` creates a real job. The worker placeholder tests in `test_cli.py` were replaced.
  - `gtm solution generate` still wires the writer inline, as the worker's `build_job_runner` does. They could share one builder.
  - The manual check ran against a real `uvicorn` and a real `gtm worker` on a temp database with `MockLLM` (demo catalog, `tier_3`): 409 with no tier, plan with two `family_not_supported` items, 202 with 7 queued jobs, all `succeeded` through the worker process, drafts readable, same request returned the same jobs. `dev.ps1` needs no change: the worker window inherits `GTM_CATALOG_DIR`, and the API and worker share `backend/.env` and the same environment, so they share the database and provider.
- **Follow-ups**
  - `FOR UPDATE SKIP LOCKED` on Postgres is compiled from the same statement but **untested** (no Postgres here).
  - `list_for_solution` filters on the JSON payload's `solution_id` (a scan). Add a `solution_id` column and index once the table is big.
  - `PRAGMA foreign_key_check` in `env.py` runs after Alembic has committed, so a broken row raises with the database already at the new revision. Every existing row has `llm_calls.job_id` NULL, so 0009 is safe on current dev databases.
  - `log.exception("job crashed")` writes a traceback. It is error level, and `jobs.error` carries only the class name. Consider logging only the class and the frames if a traceback ever holds draft text.
  - No job audit event for a failed or recovered job (only `asset.draft_generated` on success). Add `job.failed` if the activity page should show it.
  - The same checks that S34 left: no cache reads seen yet. Check that same-family assets drafted back to back by the worker read the cached prefix (S27 checkpoint 3 will show it in `llm_calls`).
  - Next after the slice: S33b (leases, backoff, catalog reload in the worker), S32b (applied triggers, opted-in optional assets, catch-up, foundation gating).
