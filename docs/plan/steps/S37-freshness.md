# S37: Freshness: impact and severity, Keep current draft, Defer, and Update with what changed

Status: todo (revisit after checkpoint L1)
Milestone: ML
Depends on: S36, S17c
Human in the loop: yes (set the severity rules and thresholds in `config/freshness.yaml`; the defaults below are a starting point)
Size budget: about 700–900 changed lines plus tests, one session. If it runs over, split Update with what changed into S37b.

## Goal
For every asset version, the app knows exactly how out of date it is:
- which cited facts changed or were retired;
- old to new, and by how much;
- who changed them, through which import, and when;
- whether required context was added, or the tier changed;
- a severity from config.

Team members can keep, defer or update each stale asset, selectively, at solution or launch scope.

## Why it matters
- A team must not regenerate a whole launch every time Aha! moves. The user asked for clarity on which pieces changed, and the freedom to wait for more complete information.
- It implements ADR-0003's freshness rule, which the whole-snapshot `context_changed` hint only approximates.

## Read first
- `docs/adr/0003-facts-and-snapshots.md` ("Freshness") and `docs/adr/0010-launches.md` ("Measured freshness").
- `backend/src/gtm_studio/services/drafts.py` (about line 143) and `services/packs.py` (about line 96): the `context_changed` comparisons this replaces.
- `backend/src/gtm_studio/db/models/asset.py`: `manifest` and `snapshot_id`. `db/models/solution.py`: `snapshot_facts` and `fact_versions`.
- `backend/src/gtm_studio/domain/changes.py` (S17c): `FactChange` and `change_ratio`.
- `backend/src/gtm_studio/domain/review.py` (S36).
- **Old POC reference:** `../GTM Operating System/gtm_os/workflow/gates.py` `mark_stale`, and `writer.md.j2`'s stale-diff section (the idea only; the old POC compared field names).

## Create / modify
- **`config/freshness.yaml`** (thresholds only, invariant 7):
  ```yaml
  major_if: [tier_changed, cited_fact_removed, required_context_added]
  moderate_if: { cited_facts_changed_at_least: 3, any_change_ratio_at_least: 0.4 }
  # otherwise minor
  ```
  Add a loader and validation under `adapters/`.
- **`domain/freshness.py`** (pure):
  - `freshness(manifest, required_context, baseline_keypaths, baseline_values, current_facts, version_tier, current_tier, rules) -> Freshness`.
  - `Freshness` holds `stale`, `changed[FactChange + changed_by, import_id, at]`, `removed[...]`, `added_required[keypath, label]`, `tier_changed`, `cited_total`, `stale_since`, `severity` and `fingerprint` (sha256 of the sorted changed fact-version IDs).
- **`domain/review.py`:** adds `keep_current`. It is allowed from any state, and it doesn't change the review state; it moves the baseline.
- **Migration `0016_freshness_actions.py`:**
  - `asset_reviews.baseline_snapshot_id` (nullable; set on `keep_current`);
  - `asset_deferrals` (`id`, `asset_version_id`, `fingerprint`, `reason`, `deferred_by_user_id`, `at`), append-only.
- **`services/freshness.py`:**
  - `FreshnessService.for_version(version_id)`, `for_solutions(solution_ids)` (a batch read, so the board stays query-bounded), `keep_current(actor, version_id, reason)` and `defer(actor, version_id, reason)`.
  - `impact(actor, launch_id, import_id)`: per solution, the assets each of that import's changes affects, with severity.
- **`domain/readiness.py`:**
  - adds `needs_update` and `approved_needs_update`;
  - each cell carries `severity`, `deferred`, `stale_since` and `last_change_by`;
  - `done` is approved and not stale (kept counts as not stale).
- **Replace `context_changed`** in `services/drafts.py`, `services/packs.py` and the API responses with a `freshness` summary `{stale, severity, changed_count, cited_total, deferred}`. Keep `context_changed` as a derived alias for one step if the frontend still reads it, and remove it in S38c.
- **`services/reviews.py`:** approving a stale version that hasn't been kept is a 409 ("Update or keep the draft before you approve it").
- **`services/board.py`:** `generate` gains `scope: "needs_update"` with `min_severity?`, `include_deferred` (default false), `solution_ids?` and `asset_keys?`. It regenerates through `JobService.enqueue_generation(regenerate=True)`.
- **`services/generation.py` and `domain/prompting.py`:** a regenerate of a stale version adds a "What changed since the last version" section to the asset-specific layer: the label, old value and new value of each changed or removed cited fact, fenced as data, after the last cache breakpoint.
- **Routes and schemas:** `api/routes/freshness.py` and `api/schemas/freshness.py`. Regenerate the client.

## Interfaces and contracts
- **`GET /api/asset-versions/{id}/freshness`** (membership): the full `Freshness`, plus the history of keeps and defers.
- **`POST /api/asset-versions/{id}/keep`** `{reason}`: needs the asset's approver role and membership.
  - It is a `keep_current` review, with the baseline set to the current snapshot (built if needed).
  - Any approval survives.
  - Audit action: `asset.kept_current`.
- **`POST /api/asset-versions/{id}/defer`** `{reason}`: any member with `asset:generate`.
  - It records the current `fingerprint`, and the asset counts as `deferred` while the fingerprint is unchanged.
  - Audit action: `asset.update_deferred`.
- **`GET /api/launches/{id}/imports/{import_id}/impact`:** `[{solution_id, assets: [{asset_key, severity, changed_facts[keypath], review_state}]}]`.
- **`POST /api/launches/{id}/generate`** `{scope: "needs_update", min_severity?, include_deferred?, solution_ids?, asset_keys?, dry_run}`: the same cap and response as S32c.
- **Invariant 2:** nothing here queues a job except the explicit generate call.

## Acceptance criteria
- [ ] Editing one cited fact's text by about 10% gives `minor`. Four cited facts gives `moderate`. Removing a cited fact, adding a `required_context` fact or changing the tier gives `major`. The cases are table-driven in `tests/unit/test_freshness.py`, against the config defaults.
- [ ] A change to a fact the version didn't cite, and that isn't in its `required_context`, leaves it fresh. This is the improvement over the whole-snapshot hint.
- [ ] Each changed fact names the importing user, the import and the time.
- [ ] **Safety-rule test:** re-importing a changed `multi_sheet.xlsx` marks the affected assets stale and queues zero jobs.
- [ ] Keep current draft: Pat can't keep a PMM battlecard (403). Priya can. After keeping, the version is fresh and still approved, and a later change makes it stale again, measured from the new baseline.
- [ ] Defer: the cell is `deferred` until a new change alters the fingerprint, then it isn't.
- [ ] Approving a stale version that hasn't been kept is a 409.
- [ ] `needs_update` with `min_severity: "moderate"` in dry run counts only moderate and major, non-deferred assets.
- [ ] The regenerate prompt contains the old and new values of the changed cited facts, and the cache-stable prefix is unchanged.
- [ ] The board's query count stays constant with the number of solutions (the S32c test still passes).

## Verification
```bash
cd backend && uv run gtm db upgrade && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api && npm run typecheck && npm run test
```

## Out of scope
- The UI (S38c).
- A gate or stage advance adding assets (S18).
- Roll-up assets going stale over their member solutions (S41).
- A redline between versions (S38c, frontend over `rendered_md`).

## Notes
