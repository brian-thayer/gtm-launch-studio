# S32c: Launch board read model, launch activity and selective launch-wide drafting

Status: done
Milestone: ML
Depends on: S17c
Human in the loop: yes (pick the per-request job cap; the card's default was 40, the user set 25 on 2026-12-14)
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
- **Config:** a per-request job cap (`GTM_LAUNCH_GENERATE_MAX_JOBS`, default 25: the card said 40, see Notes) in `settings.py` and the README table.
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

- **The cap is 25 (set by the user on 2026-12-14; the card's default was 40).** It is `GTM_LAUNCH_GENERATE_MAX_JOBS`, in the README table. A plain T1 solution is 14 drafts today, so a request covers one T1 solution with room for a smaller one; a launch of 11 solutions at mixed tiers is 23 drafts, which fits.
- **`capped`** means "the total is over the cap": a dry run returns 200 with `capped: true` and the real total (so a screen can ask the person to narrow it without parsing an error), and a real request over the cap is the card's 422, whose body also carries `cap` and `total` (`DomainError.extra`, not yet a typed OpenAPI model, as for S17b's 422).
- **Added after checkpoint L1 planning (user decision, 2026-12-14): `cap`, `launch_missing` and `review_first`.** `cap` puts the limit in every answer, so the dry run's screen can name it before a 422. `launch_missing` is every `to_draft` cell in the whole launch (not the selection), read before the request queues anything, and `review_first` is `launch_missing > GTM_LAUNCH_GENERATE_REVIEW_ABOVE` (default 100). It is **advice only**: the cap of 25 already forces a separate request per batch, and above 100 the confirmation dialog tells the person to review this batch before drafting the next. Nothing is blocked or held back. The rule is here, not in the UI, so the frontend only words it.
- **Added to the response, beyond the card: `skipped: [{solution_id, reason}]`.** Without it one solution with no context (a hand-made one) would turn the whole request into a 409, or silently queue nothing for it. A solution `JobService` refuses mid-request lands there too, and the other solutions' drafts are kept.
- **A failed asset is not retried by a launch-wide request.** `JobService` returns the failed job for an unchanged snapshot (that is its idempotency rule), so a "missing" request that included `draft_failed` cells would count jobs it did not queue. Follow-up for S27f or S38b: a "retry failed" scope that passes `regenerate` for those cells only, once the user decides whether a retry should ever be automatic (a refusal repeats, a throttling error does not).
- **Audit, deviation from "same transaction".** The per-job and per-solution events commit with their jobs (in `JobService`'s own units of work, as before). `generation.requested_for_launch` is written after them in its own unit of work and only when something was queued: one transaction around the whole request would mean a refusal for solution 7 discards the paid-for-nothing jobs of 1 to 6 and their events, or needs `JobService.enqueue_generation` split into an `_in(uow)` helper (like `create_launch_in`). The reviewer accepted it. The cost: if writing the launch event fails, the client gets a 500 although the jobs were queued and audited per solution.
- **Launch activity hides `ip` and `user_agent` unless the reader has `audit:read`** (the card says "the same shape as `/api/activity`": the shape is the same, two fields are null). A member of a launch shouldn't see other people's addresses. It shows a solution's whole history (events from before it joined too) while the solution is in the launch.
- `GET /api/launches` returns `LaunchListItemResponse` (a `LaunchResponse` plus `readiness`), and the board's column, row and cell models are named `Board...Response`: a second `ColumnResponse` made the OpenAPI generator rename both and broke `frontend/src/api/types.ts` (caught by `npm run typecheck`).
- **Old test touched:** `tests/service/test_audit.py` types its `AuditFilters(**filters)` helper as `Any` (the new `any_of` field is not a `str`); `tests/unit/test_audit_domain.py` pins the new action name.
- **Not done, left for later steps:** the UI (S27f), approved and changes-requested statuses (S36), stale statuses (S37), per-solution cost estimates (S29b). `has_context` is a query per solution in `generate` only (the board's reads are the bounded ones).
- **Review: `code-reviewer` gave PASS WITH NITS** (every criterion has a test, no invariant broken, all commands pass). Fixed: `backend/CLAUDE.md` gave exact statement counts (11 and 6) that no test pins; it now says the count does not grow with the solutions. Left as follow-ups:
  - **Re-used jobs count as new.** `JobService.enqueue_generation` returns a job it re-used through the idempotency key beside new ones, and `BoardService.generate` counts all as queued. A `to_draft` cell has no job to re-use, so it needs two overlapping launch-wide requests: the second one's `total`, `counts_by_solution` and the event's `jobs` can include jobs it did not create, and it writes the launch event even when it created nothing. No extra model call results. Fix with a new-or-re-used flag on the job service's result.
  - **`AuditFilters.any_of` is not chunked.** A launch's activity sends every solution ID in one `IN (...)` (safe up to SQLite's 32,766 variables; the batch reads use 400 per chunk). Keyset paging across several queries is not possible with one cursor, so the fix is a temporary table or a join, once a launch can hold thousands of solutions.
  - **A `draft_failed` cell stays out of a launch-wide request** even after its facts or tier change (when a new job would be created). The retry scope above would cover it.
