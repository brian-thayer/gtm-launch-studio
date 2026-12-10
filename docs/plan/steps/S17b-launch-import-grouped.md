# S17b: File-first Aha! import grouped by launch, with required Solution IDs

Status: todo
Milestone: ML
Depends on: S16b
Human in the loop: yes:
- **Re-export the two Aha! samples** (`gtm_catalog/sources/Aha Export Samples/`) with `Solution ID` and `Solution reference #` columns.
- Confirm the column aliases for the identifiers and the launch name.

Size budget: about 700–900 changed lines plus tests, one session. Import records and the change report are S17c.

## Goal
One Aha! export, with any number of rows and launches, imports in a single reviewed step:
- rows are grouped by launch name and mapped to launches;
- every row becomes or updates the solution with the same Aha! Solution ID;
- tiers are set only where the user asks.

## Why it matters
The real exports hold up to 308 rows across six launch names. Importing them one row at a time is not workable, and without stable Aha! identifiers, assets can't be traced back to their Aha! record.

## Read first
- `docs/adr/0010-launches.md`: "Naming alignment" and "File-first import".
- `docs/plan/steps/S17-aha-file-import.md` (its Notes on the real exports and the follow-ups) and `S27c-aha-import-dialog.md`.
- `backend/src/gtm_studio/domain/aha.py`: `classify_columns`, `plan_row`, `row_label`, `tier_hint` and the limits.
- `backend/src/gtm_studio/services/aha.py`: `preview` and `import_row`.
- `backend/src/gtm_studio/adapters/aha/config.py` and `reader.py`, and `config/aha_columns.yaml`.
- `fixtures/demo/aha/make_samples.reference.py` and `backend/tests/fixtures/aha/`.

## Create / modify
- **`config/aha_columns.yaml`:**
  - concepts `solution_id` (`Solution ID`, `Solution id`) and `solution_reference` (`Solution reference #`, `Solution reference`), both `required: true`;
  - concept `launch_name`, in precedence order: `Product launch name`, `Roll-up product launch name`, `Release`. The first non-blank value wins.
  - `adapters/aha/config.py` validates the new `required` flag and the precedence order.
- **Migration `0013_solution_aha_ids.py`:** `solutions.aha_solution_id` and `solutions.aha_reference`, both unique and nullable. `asset_versions.aha_solution_id` and `asset_versions.aha_reference`, nullable, copied at generation.
- **`domain/aha.py`:**
  - `required_columns(table, config) -> missing[]`;
  - `row_ids(table, row, config) -> (solution_id, reference) | None`;
  - `launch_value(table, row, config)`;
  - `match_row(ids, by_id, by_ref) -> RowMatch`: `new`, `update`, `reference_changed`, `conflict` or `missing_id`. `unchanged` is decided in the service, after planning the facts.
- **`services/aha.py`:**
  - `launch_preview(actor, filename, data, sheet, launch_id?, page, page_size)`;
  - `launch_import(actor, request)`.
  - Reuse the stored-upload and `plan_row` paths. One transaction for the whole import. A row cap and the per-row fact cap come from config.
- **Single-row `import_row`** applies the same required-column rule, so the two paths can't diverge. A legacy solution that has no IDs is linked when imported into.
- **`services/generation.py`:** copy the solution's Aha! IDs onto each new `asset_versions` row.
- **`services/packs.py`** and the manifest: each asset's entry gains `aha_solution_id` and `aha_reference`.
- **Routes and schemas:** `api/routes/aha.py` and `api/schemas/aha.py`. Regenerate the client.
- **Fixtures:**
  - Add `Solution ID` and `Solution reference #` to the demo XLSX files (through `make_samples.reference.py`) and to `backend/tests/fixtures/aha/*`.
  - Add `missing_ids.csv` (no ID columns) and `launch_groups.csv`, which has `R1.2027`, `r1.2027 `, `R1 2027`, `WF-R-5 2027 R!`, `Parking lot` and a blank.
- **`backend/tests/service/test_aha_real_exports.py`:** expects the re-exported files. It skips with a clear reason when the old exports (no IDs) are present.

## Interfaces and contracts
- **`POST /api/aha/launch-preview`** (`import:run`): multipart `file`, query `sheet?`, `launch_id?`, `page?` and `page_size?` (≤ 200).
  - The response holds `blob_key`, `sheets[]` and `missing_required[]`. When that list is non-empty, the call is a 422 with `{missing_required: ["Solution ID", ...], expected_headers: {...}}`.
  - `groups[]`, one per launch value: `aha_value`, `normalized`, `row_count`, `conforms`, `match {kind, launch_id?, launch_name?, suggestion?}`, `default_target` (a launch, a new launch, or `skip` for `non_launch` and blank values) and `member` (whether the actor can import into the matched launch).
  - `rows[]`, paged and filtered to one group when asked: `index`, `aha_solution_id`, `aha_reference`, `label`, `group`, `match`, `solution_id?`, `current_launch_id?`, `moves` (the row's launch differs from the solution's), `tier_hint`, `blocked_reason?` and `facts {added, changed, unchanged}`.
- **`POST /api/aha/launch-import`** (`import:run` + `context:write`):
  - Request: `{blob_key, sheet, groups: [{aha_value, target: {launch_id} | {create: {name, target_date?}} | "skip", save_alias}], rows: [{index, include, apply_tier, confirm_move, link_to_solution_id?}], include_ignored?, exclude?}`.
  - Response: `{launches_created[], solutions_created[], solutions_updated[], solutions_moved[], tiers_set[], skipped[{index, reason}]}`.
  - **Rules:**
    - `conflict` and `missing_id` rows are refused even when `include` is true; they are listed as skipped.
    - A row in a `skip` group is not imported.
    - Importing into an existing launch needs membership. Creating a launch makes the actor its owner, through `LaunchService.create`.
    - `apply_tier` sets the tier from `tier_hint` through `SolutionService.set_tier` (audited). It is ignored when there is no hint.
    - A `moves` row needs `confirm_move`, otherwise it is skipped as "Moves from {launch}; not confirmed".
    - `save_alias` adds an alias through `LaunchService.add_alias`.
  - Nothing queues a job (invariant 2).
- **Audit:** one `import.launch_rows` event (counts only, no cell text), plus the existing per-solution `import.*`, `solution.created`, `solution.tier_set`, `solution.moved` and `launch.*` events.

## Acceptance criteria
- [ ] A file without `Solution ID` or `Solution reference #` is a 422 naming both headers, from both the launch preview and the single-row preview.
- [ ] Rows group by the first non-blank launch-name column. `R1.2027` and `r1.2027 ` form one normalised group. `R1 2027` is suggested as a near match. `Parking lot` and blank default to Skip.
- [ ] Re-importing the same file creates nothing new. Each row is `unchanged`.
- [ ] A row whose reference # changed under the same ID is `reference_changed`: updated, and reported.
- [ ] An ID and a reference # that point at two solutions is `conflict`, and it is refused even if included.
- [ ] A tier is set only for rows with `apply_tier`. A row's launch change needs `confirm_move`.
- [ ] Importing 11 rows across 2 launches is one transaction. A failure in row 9 leaves nothing written (a test forces it).
- [ ] New asset versions and the pack manifest carry the solution's Aha! IDs.
- [ ] No import queues a job (a test counts jobs).

## Verification
```bash
cd backend && uv run gtm db upgrade && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api && npm run typecheck
```

## Out of scope
- The import record, change report and fact retirement (S17c).
- The wizard UI (S27d).
- Status-to-stage mapping (S18 and S19).
- Saved mapping profiles.
- The Aha! API (S25).

## Notes
