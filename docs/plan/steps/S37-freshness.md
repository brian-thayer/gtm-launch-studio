# S37: Freshness: impact and severity, Keep current draft, Defer, and Update with what changed

Status: done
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

- **Thresholds.** `config/freshness.yaml` holds the card's defaults unchanged (`major_if: [tier_changed, cited_fact_removed, required_context_added]`; moderate at 3 changed cited facts or a text change ratio of 0.4). The step was built on them so it could finish, and they are still **the team's to tune**: they are read on every request, so an edit applies at once. Nothing in code depends on the numbers (the unit tests read the shipped file).
- **Deviations from the card**
  - **`asset_reviews.baseline_tier_key`** was added beside `baseline_snapshot_id`: a keep must also accept a tier change, or a draft kept after one would be stale again at once. A keep of an asset that decides the tier ignores the tier, as the measure does.
  - **`asset_deferrals.seq`** (unique per version) was added for ordering, because the Windows clock ties. A deferral's reason is optional; a keep's is required.
  - **"Membership"** is dropped everywhere the card says it (ADR-0011, S16c): reading is open, deferring needs `asset:generate`, keeping needs the asset's approver role.
  - **A keep of an up-to-date draft is a 409** (and so is a defer): there is nothing to accept. The card didn't say.
  - **`ReviewService` takes its freshness check as an optional `StaleCheck`** (wired in `api.deps`), so older call sites and tests that build it alone still work. `DraftService` and `PackService` lost their `ContextService` parameter and take a `FreshnessService` instead.
  - **`ReviewRequest.decision` is a `Literal` of the three real decisions**: `keep_current` has its own route and answers a 422 from the review route. The generated client's `ReviewDecision` still has it (history entries), so `api/types.ts` gained `ReviewAction`.
  - **The "what changed" values are cut at 2,000 characters** each (`WHAT_CHANGED_VALUE_CHARS`) and the facts are named by label, never by `F:` ID, so the section can't be mistaken for a source of citations.
  - **A tier change alone adds no `<what_changed>` section** (the tier is in the asset layer already). A redraft from a kept version is told about what changed since the keep only.
  - **`changes_requested` plus stale keeps its status** (it is already waiting on the next draft), and a job in flight still shows `drafting`.
  - **An import's impact matches by the import that wrote each change**, not by keypath, so an earlier import that first added a fact is not blamed when a later one changes it.
  - **A schema-name guard** (`test_no_two_response_models_share_a_name`) was added after this step's `FactChangeResponse` collided with the imports API's and made FastAPI rename both: the new model is `FreshnessFactChangeResponse`.
- **How the acceptance criteria were tested**
  - The `multi_sheet.xlsx` criterion is `test_re_importing_a_changed_multi_sheet_workbook_marks_the_citing_drafts_stale_and_queues_nothing` (`tests/service/test_freshness_service.py`): the drafts that cite the edited cells are stale, the others are fresh and no job is queued.
  - "Pat can't keep a PMM battlecard" is tested on `catalog_min`'s `brief` (a Product-role user gets a 403, the PMM keeps it), not on the real catalog's battlecard. `test_review_real_catalog.py` covers who approves on the real catalog, but not keeping.
  - The severity cases are separate test functions in `tests/unit/test_freshness.py`, not one parametrized table.
  - `keep_current` and `defer` check the newest version (and, for a keep, no job in flight) twice: once before measuring and once inside the write unit of work, so a redraft that arrives in between is a 409 and not a keep on an old version.
- **A broken or missing `freshness.yaml` is a 422** on every route whose service depends on `get_freshness_service`: the board, the drafts list, review and pack routes, not only the freshness routes. The message names the file and the field.
- **Frontend (the minimum the generated types forced).** `needs_update` and `approved_needs_update` have an icon and bar colour in `lib/board.ts`; `useDraftMissing` sends `include_deferred: false`; `ReviewAction`; test fixtures. The board draws the two statuses and filters on their chips. The viewer, severity words, keep, defer and the launch-wide update are **S38c**.
- **Follow-ups**
  - S38c: the whole UI (severity on the board, import impact, keep, defer, selective update) and the removal of the `context_changed` alias on drafts, the pack manifest and the API.
  - The board has no `can_keep` per cell; the viewer reads it from `GET .../freshness`.
  - The board's batch read loads the **full text** of the baseline and current facts of each solution to measure it. A launch of hundreds of solutions with large documents wants a hash-first read (compare `value_hash`, load text only for what changed).
  - A launch-wide **retry of a `draft_failed` cell** is still not part of `needs_update` (S32c's note stands).
  - **From the second review (non-blocking, narrow races and one hint):**
    - A keep measures, builds today's snapshot, then writes. A change that lands in between joins the kept baseline while the audit event holds the earlier fingerprint. Fix: re-measure once the snapshot is built and answer 409 when the fingerprint moved. The approve check in `ReviewService` (`is_stale`, read apart from the write) has the same gap.
    - `BoardService._fresh_for` keys freshness by (solution, asset), not by version. A redraft that lands between that read and the cells could show the new version the old version's staleness (and `generate` with `needs_update` could queue a draft that was just redrafted). Fix: carry `version_id` in `Measured` and ignore an entry whose version isn't the cell's.
    - A broken `freshness.yaml` makes `GET /api/launches` (the dashboard) a 422, because the board service now depends on the freshness service. The dashboard could fall back to the summaries without freshness.
    - `VersionFreshness.can_keep` ignores a job in flight, so it can say true while the keep answers 409. S38c should add the check when it uses the flag.
    - The step ran well over its size budget (about 2,100 lines of source against 700 to 900). The card allowed splitting "Update with what changed" into S37b; everything built is in scope.
  - The access matrix has to remove the note the classify draft cited before it can test a keep; if the matrix gains a way to edit a fact over HTTP, use it.
