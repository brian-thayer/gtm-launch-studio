# S32: Planner, job queue, worker and the generation API (S32 + S33, trimmed for the generate-first slice)

Status: todo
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
