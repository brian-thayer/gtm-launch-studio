# S17c: Import records, per-import change report and fact retirement

Status: done
Milestone: ML
Depends on: S17b
Human in the loop: no
Size budget: about 500–700 changed lines plus tests, one session.

## Goal
Every Aha! import is a record. For each solution it changed, the app can say which facts were added, changed (old to new) and retired, by whom and when. Facts that disappear from a re-imported row are retired, not left current.

## Why it matters
- The team needs to see what each import changed, so it can decide what is worth regenerating.
- Freshness (S37) needs retired facts to be gone from the current set. Today a cell that grows or shrinks leaves old pieces current (the ROADMAP backlog item "Facts can't be retired").

## Read first
- `docs/adr/0003-facts-and-snapshots.md` and `docs/adr/0010-launches.md` ("Imports are records").
- `backend/src/gtm_studio/services/context.py`: `current_facts`, `add_fact_version`, `build_snapshot` and `current_snapshot_hash`.
- `backend/src/gtm_studio/db/models/solution.py`: `context_sources`, `facts` and `fact_versions`.
- `docs/plan/steps/S17-aha-file-import.md` Notes: the retirement follow-up.

## Create / modify
- **Migration `0014_aha_imports.py`:**
  - `aha_imports`: `id`, `upload_id` (`aha_uploads`), `sheet`, `imported_by_user_id`, `at` and `summary` (JSON counts).
  - `context_sources.import_id`: nullable foreign key.
  - `fact_versions.retired`: bool, default false. A tombstone has `retired=True` and an empty value.
- **`domain/solution.py`:**
  - `current_facts` ignores a fact whose latest version is a tombstone.
  - `snapshot_hash` is unchanged for facts that are not retired.
- **`domain/aha.py`:** `retired_keypaths(previous_keypaths, planned_keypaths)`, scoped to `aha.*` keypaths that the same row's earlier import wrote.
- **`services/aha.py`:** `launch_import` and `import_row` create the `aha_imports` row, set `import_id` on each source, and write tombstones.
- **`domain/changes.py`** (pure): `FactChange(keypath, label, kind: added | changed | retired, old, new, change_ratio)`. `change_ratio` is `1 - difflib.SequenceMatcher(None, old, new).ratio()`, rounded to 2 places.
- **`services/imports.py`:** `ImportService.list_for_launch(actor, launch_id)`, `changes(actor, import_id, launch_id?)` and `last_import_for(solution_ids)` (a batch read).
- **Routes and schemas:** `api/routes/imports.py` and `api/schemas/imports.py`. `SolutionResponse` gains `aha_solution_id`, `aha_reference`, `last_import_id`, `last_import_at` and `changed_in_last_import`. Regenerate the client.

## Interfaces and contracts
- **`GET /api/launches/{id}/imports`** (membership): returns `[{id, at, imported_by {id, display_name}, filename, sheet, summary {solutions_created, solutions_updated, solutions_unchanged, facts_added, facts_changed, facts_retired}}]`, newest first.
- **`GET /api/launches/{id}/imports/{import_id}/changes`** (membership): returns `[{solution_id, solution_name, aha_reference, outcome: created | updated | unchanged | moved_in | moved_out, facts: [FactChange]}]`.
  - Values are fact values the users supplied. The response carries them, but audit details never do.
- **`changed_in_last_import`:** true when the latest import that touched the solution wrote at least one added, changed or retired fact for it.
- **Tombstones:** written only for keypaths that came from Aha! for that solution. Notes, documents and the competitor profile are never retired by an import.

## Acceptance criteria
- [x] A cell that grows from one piece (`aha.x`) to three (`aha.x.1` … `.3`) leaves exactly the three current. A cell that shrinks from three to one leaves exactly `aha.x`. This covers both cases from the S17 Notes.
- [x] A column that disappears from the re-exported row is retired. Its history is kept (all versions are readable), and it is gone from `current_facts` and from new snapshots.
- [x] The change report for a re-import of `multi_sheet.xlsx`, with 3 edited cells, 1 removed column and 1 new row, lists exactly those changes with old and new values.
- [x] An import that changes nothing for a solution reports it `unchanged` and writes no source and no fact version.
- [x] Every fact version written by an import can be traced to its `aha_imports` row and the importing user.
- [x] A non-member gets 404 for the launch's imports.

## Verification
```bash
cd backend && uv run gtm db upgrade && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api && npm run typecheck
```

## Out of scope
- Which assets a change affects, and their severity (S37).
- The UI (S27d).
- Retiring notes or documents (S23).

## Notes
**Done 2026-12-11.** All six acceptance criteria have a test: grow and shrink, a removed column, the `multi_sheet.xlsx` report (3 edits, 1 removed column, 1 new row), an unchanged import, tracing a version to its import and user, and a 404 for a non-member.

### Deviations
- **`change_ratio` turns `autojunk` off.** The card's formula uses the default `SequenceMatcher(None, old, new)`. With `autojunk` on, a one-word edit to a 348-character text scored 0.86 instead of about 0.01, because the common letters are treated as junk once a string passes 200 characters. A test pins the case.
- **Two columns the card did not list.** `fact_versions.replaces_version` records which version a write replaced as a reader saw it. The report joins on it instead of on `version - 1`, because after a source is removed the previous version is not always the one before (the first review found "changed" with old equal to new). Its second table is `aha_import_solutions`: one row per solution an import handled (outcome, launch, where it came from, whether it moved, the counts), which is what makes a per-launch report possible when one file spans several launches.
- **`retired_keypaths` takes a third argument, `protected`.** A column left out on purpose (a header in `exclude`, or an ignored column that is not in `include_ignored`) is not "gone from the file", so its facts stay.
- **The tombstone filter is in `SqlContextRepository.current_facts`**, not in `domain/solution.py`: the domain has no function that picks the current version.
- **An import that changes nothing writes no record**, as in S17b (no source, version or audit event). The card's "reports it `unchanged`" is true inside a record that does exist (a multi-solution import where this solution did not change); a file with no change at all is not in the history. Flip this if the team wants a "nothing changed" line.
- **`aha_imports.summary` is whole-import**; the endpoints recompute each launch's summary from its own rows so a file that spans launches never shows another launch's counts. The stored one is not exposed.
- **`aha_imports.at` is made strictly increasing** (the newest existing plus one microsecond on a tie) so the history order does not depend on the Windows clock.
- **New response fields:** `retired` and `import_id` on `ImportResponse` and `LaunchImportResponse`, and `retired` on `FactCountsResponse`. The frontend test fixtures gained them (no UI change).
- **The old "a missing column keeps its fact" behaviour is reversed**, as the criteria require. `test_aha_import.py` was updated on purpose.

### Follow-ups
- `change_ratio` compares whole texts: not free on very long ones. S37 may want to store it on the version.
- The 422 body for missing columns is still not a typed OpenAPI model (S27d).
- The single-row `import_row` path retires columns too: importing a different export shape into the same solution retires the columns the new shape lacks. That is the rule, but S27d's wizard should say so before it runs.
- A source written before `0014` belongs to no import, so a solution imported earlier has no `last_import_id` until it is imported again.
- Show `changed_in_last_import` and the report in the UI (S27d); decide whether S32c's "draft what changed" reads `changes` or the snapshot diff.
- A "nothing changed" import leaves no history line (see Deviations).
