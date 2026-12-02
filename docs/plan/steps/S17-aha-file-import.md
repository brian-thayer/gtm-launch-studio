# S17: Aha! CSV/XLSX import that survives any column set (trimmed for the generate-first slice)

Status: done
Milestone: MV (see ADR-0007)
Depends on: S16, S21 (the blob store and the chunker)
Human in the loop: yes (approve `uv add openpyxl`; **the user shares 2 to 3 real Aha! exports with different columns, redacted if needed, to use as test fixtures**)
Size budget: about 650 lines of source and tests, one session. If it runs over, split the reader (S17) from the preview and import endpoints (S17a).

## Goal
A user uploads an Aha! export (CSV or XLSX), sees how every column was read, picks a sheet and a row, and creates a solution (or adds to an existing one) whose facts are that row's cells. The exports do not have a consistent structure from one solution to the next, so the importer never depends on a fixed column set: every non-empty cell becomes a fact that keeps its header as its label, and an editable alias file only tags the few columns the app understands.

## Why it matters
Aha! is the user's main source of product context. Making any export usable, with the interpretation visible in a preview, is what lets the slice start from real data instead of hand-typed notes.

## Read first
- `docs/adr/0007-generate-first-slice.md` (the Aha! rules), `docs/adr/0003-facts-and-snapshots.md`.
- `gtm_catalog/context_keys.yaml` (the keys an alias may tag: `solution.description`, `solution.target_audience`, `solution.problem_statement`, `solution.launch_tier`, `aha.target_ga_date`; the header explains why the Aha! field names are still open) and `domain/catalog.py` (`Tier.key`, `Tier.rank`).
- `backend/src/gtm_studio/services/context.py`, `adapters/docs/chunk.py`, `adapters/storage/local.py` (S16, S21).
- Samples already in the repo: `fixtures/demo/aha/aha_list_features.csv` (columns such as "Solution name", "Initiative objectives", "Strategic Positioning", one row per solution), `aha_export_v1.xlsx`, `aha_export_v2.xlsx`, `aha_export_v3.xlsx`, `aha_launch_mix.xlsx` (several sheets, "Reference #", "Workflow status", "Launch tier", "Target GA date"; `make_samples.reference.py` shows how they were built). `backend/tests/fixtures/` holds only `catalog_min`, so copy the samples the tests need into `backend/tests/fixtures/aha/` rather than reading `fixtures/demo/` from tests.
- Old POC reference (read-only): `../GTM Operating System/gtm_os/ingest/aha_file.py` (column normalisation: ignores case and punctuation, accepts a record-type prefix such as "Feature launch tier"), `../GTM Operating System/config/aha_mapping.yaml` (the alias lists and the `ignore_columns` patterns), and the mapping parts of `../GTM Operating System/tests/test_ingest_events.py`. Port the normalisation and those tests. Do not port the status-to-stage map, the gate or the mapping profiles.

## Create / modify
- `config/aha_columns.yaml` (app config, no company or product names): `row_name` aliases (used only to label rows in the picker); `concepts`, each with a `context_key` and its `aliases` (description, problem statement, audience, launch tier, target GA date); `ignore_columns` (regexes: comments, to-dos, watchers, attachments). The file's header says how to extend it. Validation at load: every `context_key` must exist in the loaded catalog's `context_keys`, otherwise the alias is skipped with a warning. Settings: `aha_columns_path`.
- `domain/aha.py` (pure): `normalise_header(text)`, `slug(header)`, `classify_columns(table, config) -> list[ColumnInfo(header, slug, role: recognised | passed_through | ignored, context_key | None)]`, `plan_row(table, sheet, row_index, config, include_ignored, exclude) -> list[FactDraft(keypath, label, value, context_key)]`, `tier_hint(value, tiers) -> tier_key | None` (matches `Tier 1`, `T1`, `1` and the label against each tier's key and rank), and `row_label(row, config)`.
- `adapters/aha/reader.py`: `read_table(filename, data) -> list[SheetTable]`.
  - CSV with the standard `csv` module: UTF-8 with BOM, then cp1252 as the fallback, and delimiter sniffing over comma, semicolon and tab. XLSX with `openpyxl` in read-only mode and `data_only=True`: cached values only, never evaluate formulas.
  - Every sheet is read. The header is the first non-empty row. Blank headers become `column_<n>`, and a duplicate is made unique (`_2`, `_3`) in header order.
  - Cell values: dates and datetimes become ISO strings, numbers keep their text form, and HTML in a cell (Aha! rich text) is turned into plain text with the stdlib `html.parser` (lists and line breaks kept, scripts and styles dropped). A cell over the chunk limit is split with the S21 chunker into `aha.<slug>.1`, `aha.<slug>.2`... Empty cells and cells that are only whitespace are skipped.
  - Hard caps (settings, with defaults): file size, sheets, rows per sheet and columns per sheet. Over any cap is a clear 413 or 422.
- `services/aha.py`: `AhaImportService`: `preview(actor, filename, data)` (stores the blob, returns `blob_key`, the sheets, their row labels with a sample of columns, and the classification of every column for a requested sheet and row) and `import_row(actor, blob_key, sheet, row_index, *, solution_id | None, include_ignored, exclude_columns)`. With no `solution_id` it creates a solution named from the row label. It writes one `aha_file` source (`meta`: sheet, row_index, row_label, column roles, never the cell text) and one fact version per fact draft, through the S16 repository, so an unchanged value adds no version and a changed value adds version n+1. Columns the new file lacks keep their earlier facts. It returns what was added, changed and unchanged, and the `tier_hint`. It never sets the tier and never enqueues anything (invariant 2).
- Audit actions: `import.aha_previewed` is not audited (read-only, but the upload is stored: log the blob key and size only); `import.aha_row_imported` (`details`: solution id, sheet, row_index, counts added, changed and unchanged, no cell text) and, when it creates one, `solution.created`.
- `api/routes/aha.py` (tag `aha`):
  - `POST /api/aha/preview` (`import:run`), multipart, optional query `sheet` and `row` -> `{blob_key, sheets: [{name, row_count, columns: [...], rows: [{index, label}] (first 200)}], selected: {sheet, row, columns: [{header, slug, role, context_key}], tier_hint}}`.
  - `POST /api/aha/import` (`import:run` and `context:write`) `{blob_key, sheet, row_index, solution_id?, include_ignored?: [header], exclude?: [header]}` -> the result above with the solution id.
  - A blob key must belong to an upload made by the caller (record the uploader in the blob's sidecar or a small table), else 404.
- `pyproject.toml`: `uv add openpyxl` (after approval). No pandas.
- Regenerate `frontend/openapi.json` and `schema.d.ts`.

## Interfaces and contracts
Fact keypath: `aha.<slug>` where the slug is the normalised header (lower case, punctuation to `_`), made unique in header order; long cells add `.<n>`. The label is the original header text. The row index is only how the user selects a row (a position inside the uploaded file); it never appears in a fact ID. A row label falls back to "Row N" for the picker only.

## Acceptance criteria
- [ ] Ported normalisation tests pass, including a record-type prefix and punctuation differences.
- [ ] `tests/unit/test_aha_reader.py`, with fixtures built in the test where practical:
  - both shipped sample shapes (the one-solution-per-row CSV and the multi-sheet XLSX) read;
  - a synthetic file with entirely unknown columns yields one fact per non-empty cell, **none dropped**;
  - semicolon and tab delimiters, a BOM and a cp1252 file read correctly;
  - an HTML cell becomes clean text with no tags;
  - blank and duplicate headers are repaired;
  - an XLSX formula cell yields its cached value;
  - a file over each cap is refused;
  - a cell starting with `=`, `+`, `-` or `@` is kept as text.
- [ ] `tests/unit/test_aha_domain.py`: ignored columns (comments, to-dos) are reported as ignored and excluded by default, and included when the user asks; aliases tag a fact without renaming or duplicating it; `tier_hint` maps `Tier 1`, `T1` and `1` to `t1` against the real catalog's tiers and returns None for unknown text.
- [ ] `tests/service/test_aha_import.py`: importing the same row twice changes nothing; the same row from a second file that has **extra and missing columns** keeps the same fact IDs, adds the new ones and keeps the old ones; a changed value adds a version; importing into an existing solution and into a new one are both explicit; the tier is never set; nothing is enqueued; the audit event has counts but no cell text.
- [ ] `tests/api/test_aha_api.py`: a viewer gets 403; another user's `blob_key` is 404; oversized and non-Aha! files get clear errors.
- [ ] The two to three real exports the user supplied are added as fixtures (redacted) and imported without error, with a note in the card on what the preview showed.
- [ ] `lint-imports` clean: `openpyxl` imported only under `adapters/`.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi | diff - ../frontend/openapi.json && echo "client in sync"
```

## Out of scope
- Combining several rows into one solution (S17b: needs a stable row key rule), mapping profiles that the user saves, the status-to-stage map, gate approval columns and the question wizard (S19), the Aha! PDF (S20), the live Aha! API (S25).
- An LLM pass that proposes what a column means (after S22).
- The upload and preview UI (S27).

## Notes
**What the real exports showed in the preview** (the user's two exports in `gtm_catalog/sources/Aha Export Samples/`, read with the shipped `config/aha_columns.yaml` on the real catalog; headers and counts only, no cell text is recorded here or committed):
- *Epics list* (14 columns, 308 rows, LF): 2 recognised (`Opportunity description` → `solution.problem_statement`, `Solution description` → `solution.description`), 12 passed through (initiative, opportunity status, reference #, name, product launch, assignee, value score, rank, solution name, objectives, hypothesis, level), 0 ignored. `Solution name` is empty in 27 rows, so those rows are named by `Opportunity name` (the second alias). `Solution description` is up to 3,588 characters with line breaks, so it comes in 2 pieces (`aha.solution_description.1`, `.2`).
- *Features list* (6 columns, 77 rows, CRLF): 1 recognised (`Solution description`), 4 passed through (status, name, product launch, roll-up product launch), 1 ignored (`Solution comments`, 3 non-empty cells).
- Neither export has a tier column or a target GA date, so no `tier_hint` shows and nothing is tagged `solution.launch_tier` or `aha.target_ga_date`. Every row of both files plans with no non-empty cell dropped (`tests/service/test_aha_real_exports.py`, which skips when the files are absent), and three rows per file import through the service.
- The committed fixtures are **synthetic stand-ins** (`shape_epics.csv`, `shape_features.csv`): the real headers and delimiters with invented rows, one of them over the chunk limit. No real content is committed (the user chose this, 2026-12-02).

**Deviations**
- `plan_row(table, row_index, config, include_ignored, exclude)` has no `sheet` argument (the table carries its name) and `row_label(table, row_index, config)` takes the table, not a row.
- Two config keys beyond the card: `record_prefixes` (the old POC hard-coded the Aha! record types; here they are config, invariant 7) and `tier_context_key` (which concept's value is the tier hint, so no catalog key is in code).
- New table `aha_uploads` (migration `0007_aha_uploads`, port `AhaUploadRepository`, `uow.aha_uploads`) records who uploaded which file: the card said "sidecar or a small table". The card said preview is not audited; the user chose to audit the first upload of a file after the review (see the decision below).
- The preview's `selected.columns` also carry `has_value` and a 200-character `sample` (the preview is only useful with them), and `POST /api/aha/import` returns `source: null` and writes **nothing** (no source, no audit event) when every value is already there.
- `adapters/docs/chunk.py` gained the public `split_text` (a wrapper of its private `_split`) for the reader; `Settings` gained six `GTM_AHA_*` values and the README table was updated.
- The ignore patterns are matched against the **normalised** header (`to ?dos?`); the old POC's `to-?dos?` could never match `To-dos` after normalising.

**Follow-ups**
- A cell that grows past the chunk limit between two imports into one solution leaves its old whole-cell fact (`aha.<slug>`) next to the new `.1`, `.2` pieces, and a cell that shrinks leaves a stale `.n`. Facts are insert-only; fixing it needs a way to retire a fact (S23, or S17b).
- The picker lists the first 200 rows of a sheet (the epics export has 308). S27 needs row search or paging; `POST /api/aha/preview` can already detail any row through `row`, but it re-sends the file each time, so S27 may want `GET` by `blob_key`.
- The `aha_uploads` insert is check-then-insert, so two simultaneous previews of the same bytes by one person (a double click) can raise `IntegrityError` (a 500). Same single-writer assumption as ADR-0006 until S33; S27 should disable the button while a preview runs.
- An import that creates a solution answers 200, while `POST /api/solutions` answers 201 (the card names no code); settle it when S27 consumes the endpoint.
- **Decided with the user (2026-12-02):** the card said preview is not audited, but it stores a file and an `aha_uploads` row, so after the review the user chose the strict reading of invariant 3. `AhaImportService.preview` now records `import.aha_uploaded` (entity `aha_upload`; blob key and size only) in the same unit of work as the row, **only the first time that person uploads those bytes** (`AhaUploadRepository.record` returns `(upload, is_new)`), so looking at another row of the same file adds no event. A card line that says "not audited" is superseded by this.

**Review** (`code-reviewer`, 2026-12-02): **PASS WITH NITS**, no blockers. Fixed after the review: the test rule in `backend/CLAUDE.md` (the Aha! tests read the real catalog), a length limit on each `include_ignored` / `exclude` name, `tier_hint` taking a bare number only when it is the whole value (`3 months` is not tier 3) with its docstring corrected, and an unknown tag's closing tag kept like its opening one. The rest is in the follow-ups above.
- An unchanged import writes no source, so the facts stay attributed to the first source and removing it hides them (the S16 follow-up, S17/S23).
- No time limit on reading a workbook (S21 has one for documents): the size, ZIP, sheet, row and column caps stand in. Add one with the hosting checklist.
- Uploads accumulate in the blob store and `aha_uploads` (retention is already in the roadmap backlog).
