# S32c: Launch board read model, launch activity and selective launch-wide drafting

Status: todo
Milestone: ML
Depends on: S17c
Human in the loop: yes (pick the per-request job cap; the default is 40)
Size budget: about 600–800 changed lines plus tests, one session.

## Goal
One API call returns a launch's board: every solution × every planned asset, with a status cell, summary counts and approver coverage. A second call drafts the missing assets for a chosen set of solutions and assets, after a dry-run count.

## Why it matters
This is the array of GTM assets by launch that the dashboard and the board render. Drafting stays an explicit, counted user action, so a launch of many solutions can't run up Bedrock costs by surprise.

## Read first
- `backend/src/gtm_studio/domain/planner.py` (`plan`, `PlanItem`, `Plan`) and `services/jobs.py` (`_plan`, `latest_jobs`, `enqueue_generation`).
- `backend/src/gtm_studio/services/packs.py` `gather`: the existing per-solution join of plan, latest versions and missing items.
- `backend/src/gtm_studio/domain/catalog.py`: `approver_roles_for` and `Catalog.matrix()` (for the asset order).
- `backend/src/gtm_studio/services/activity.py` and the `(entity_type, entity_id)` audit index.

## Create / modify
- **`domain/readiness.py`** (pure):
  - `CellStatus` (str enum): `not_available`, `to_draft`, `drafting`, `draft_failed` and `ready_for_review`. S36 and S37 add theirs, so keep the enum and the label map open for extension.
  - `cell_status(item: PlanItem, latest: VersionInfo | None, job: JobInfo | None) -> Cell`.
  - `summarize(cells) -> Readiness(counts_by_status, plannable, done, percent_done)`. "Done" is approved and current; until S36, `done` is 0.
  - `approver_coverage(asset_keys, catalog, member_roles) -> list[Coverage(asset_key, roles, covered)]`.
- **Batch reads** in `db/repositories/asset.py`, `job.py` and `solution.py`: latest version per (solution, asset) and latest job per (solution, asset) for many solutions; solutions with their plan choices for a launch. Add the ports to `services/ports.py`.
- **`services/board.py`:** `BoardService.board(actor, launch_id)`, `summaries(actor) -> {launch_id: Readiness}` and `generate(actor, launch_id, request)`.
- **`services/activity.py`:** `for_launch(actor, launch_id, page)`, covering the launch entity plus its solutions' entities.
- **Config:** a per-request job cap (`GTM_LAUNCH_GENERATE_MAX_JOBS`, default 40) in `settings.py` and the README table.
- **Routes and schemas:** `api/routes/launches.py`, `api/schemas/board.py`. Regenerate the client.

## Interfaces and contracts
- **`GET /api/launches`** gains `readiness {counts_by_status[{status, label, count}], plannable, done, percent_done}` on each launch.
- **`GET /api/launches/{id}/board`** (membership). The response:
  - `columns`: `[{asset_key, name, audience, gate, foundation}]`, the union of planned items in catalog order.
  - `rows`: `[{solution_id, name, tier_key, tier_label, aha_solution_id, aha_reference, changed_in_last_import, last_import_at}]`.
  - `cells`: `[{solution_id, asset_key, status, label, version?, version_id?, job_status?, drafted_by?{id, display_name}, drafted_at?}]`. A column the solution's plan doesn't include has no cell; the UI shows it as "(None)".
  - `summary`: `Readiness`.
  - `coverage`: `[{asset_key, approver_roles[{key, label}], covered}]`.
- **`POST /api/launches/{id}/generate`** (`asset:generate` + membership):
  - Request: `{scope: "missing", solution_ids?, asset_keys?, dry_run: bool}`.
  - Response: `{jobs: [{solution_id, asset_key, job_id?}], counts_by_solution, total, capped: bool}`.
  - `dry_run` writes nothing.
  - A request over the cap is a 422 with the cap and the total, so the UI can ask the user to narrow it.
  - It calls `JobService.enqueue_generation` per solution, with `asset_keys` limited to plannable items that have no draft.
  - One audit event, `generation.requested_for_launch`, with counts. The per-job events are the existing ones.
- **`GET /api/launches/{id}/activity?cursor=`** (membership): the same shape as `/api/activity`.
- **Query bound:** `board()` runs a constant number of queries, whatever the number of solutions.

## Acceptance criteria
- [ ] The board for a launch of 11 imported solutions at mixed tiers has the right columns, a cell for every plan item, and the counts that `summarize` gives.
- [ ] A cell is `drafting` while its job is queued or running, `draft_failed` after a failure, and `ready_for_review` once a version exists.
- [ ] Coverage: with only Priya (PMM) and Pat (product) as members, an asset approved by `product_enablement` is `covered: false`.
- [ ] `dry_run` returns the same total as the real call and writes nothing (no job, audit or snapshot rows).
- [ ] Over the cap: a 422 that names the cap. Under it: jobs are queued and the worker drafts them on MockLLM.
- [ ] A query-count test: 3 solutions and 12 solutions issue the same number of SQL statements for `board()`.
- [ ] A non-member gets 404 for the board, generate and activity calls.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api && npm run typecheck
```

## Out of scope
- Approved and changes-requested statuses (S36).
- Stale statuses and the `needs_update` scope (S37).
- Dollar cost estimates (S29b).
- The UI (S27f).

## Notes
