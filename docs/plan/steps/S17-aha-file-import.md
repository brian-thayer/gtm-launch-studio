# S17: Aha! CSV/XLSX import that survives any column set (trimmed for the generate-first slice)

Status: todo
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
