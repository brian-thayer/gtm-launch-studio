# S21: Document upload, text extraction and heading chunks (trimmed for the generate-first slice)

Status: done
Milestone: MV (see ADR-0007)
Depends on: S16
Human in the loop: yes (approve `uv add python-multipart python-docx pypdf`)
Size budget: about 500 lines of source and tests, one session

## Goal
A user uploads a md, txt, docx or pdf file to a solution. It is stored behind a `BlobStore`, its text is extracted and split on headings, and every chunk becomes a citable fact (`doc.<seq>.<slug>`).

## Why it matters
Documents are the main "drop context in" path besides the Aha! row. Chunk-level facts mean drafts can cite a document without any LLM extraction step (ADR-0007).

## Read first
- `docs/adr/0007-generate-first-slice.md`, `docs/adr/0003-facts-and-snapshots.md`.
- `backend/src/gtm_studio/services/context.py` and `domain/solution.py` (S16): how a source and its fact versions are written.
- `backend/src/gtm_studio/settings.py` (repo-root-relative paths; add `storage_dir`, `max_upload_bytes`), `api/routes/catalog.py` (router style).
- Old POC reference (read-only): `../GTM Operating System/gtm_os/ingest/docs.py` (96 lines, no internal imports: loaders for md, txt, docx, pdf and pptx, then heading chunks split at 2,500 characters). The old POC has no test file for it (its tests are `test_ingest_events`, `test_ingest_pdf` and others), so write the chunking and extraction tests fresh from its behaviour. Leave pptx out in this step.

## Create / modify
- `services/ports.py`: `BlobStore` Protocol (`put(data: bytes, *, suffix: str) -> BlobRef(key, sha256, size)`, `get(key) -> bytes`, `exists(key) -> bool`) and a `DocumentExtractor` Protocol (`extract(filename, data) -> ExtractedDocument(title, chunks: list[Chunk(heading, text)])`).
- `adapters/storage/local.py`: `LocalBlobStore(root)`. Content-addressed keys (the sha256), a two-level folder fan-out, and a path check that refuses anything outside `root`. Never uses the uploaded file name on disk. `storage/` stays git-ignored.
- `adapters/docs/extract.py` and `adapters/docs/chunk.py`: extractors per extension (`.md`, `.txt`, `.docx` with `python-docx`, `.pdf` with `pypdf`) and the heading chunker. Slugs come from the heading (`slugify`), with a numeric suffix for repeats (`intro`, `intro-2`), and slugs depend only on the document's content, never on upload order.
- Untrusted-input guards, as settings with defaults: `max_upload_bytes` (10 MB), the allowed extensions (the content is sniffed, the client's MIME type is ignored), an extracted-text cap, a chunk-count cap, a ZIP expansion cap for docx (read the member sizes before extracting), and refusal of encrypted or image-only PDFs with a plain message ("no extractable text"). Extraction runs with a timeout and never executes anything in the file.
- `services/context.py`: `add_document(actor, solution_id, filename, data)`: stores the blob, makes one `document` source (label = file name, `meta` = sha256, size, chunk count), and one fact version per chunk with keypath `doc.<seq>.<slug>` and label = the heading (or "Document start" for text before the first heading). Uploading the same bytes again to the same solution returns the existing source (no duplicate facts). Audit `context.document_added` with the source id, sha256, size and chunk count, never the text.
- `api/routes/solutions.py` (or a sibling `documents.py`): `POST /api/solutions/{id}/documents` (`context:write`), multipart, one file per request -> 201 with the source and its fact count. Oversized or unsupported files return 413 or 422 with a clear `detail` and no echo of the content.
- `pyproject.toml`: `uv add python-multipart python-docx pypdf` (after approval). Add the libraries to `audit/logging.py` `QUIET_LIBRARIES` if they log content.
- `fixtures/demo/prds/ai-proactive-outreach.md` is an existing sample; add small docx and pdf samples under `backend/tests/fixtures/documents/` (made by a script in the test, not binary blobs committed by hand, where practical).
- Regenerate `frontend/openapi.json` and `schema.d.ts`.

## Interfaces and contracts
`DocumentExtractor.extract` raises `InvalidInputError` for anything it cannot read. Chunk text keeps its Markdown. A document with no headings becomes chunks split at the size limit, labelled by position in the heading only (`part-1`, `part-2`), which are stable for the same content.

## Acceptance criteria
- [ ] `tests/unit/test_chunking.py` (new, from the old behaviour): heading levels, text before the first heading, long sections split at the limit, repeated headings get suffixes, empty files are rejected.
- [ ] `tests/unit/test_extractors.py`: md, txt, docx and pdf samples extract; a docx whose ZIP expands past the cap and an encrypted PDF are refused.
- [ ] `tests/service/test_documents.py`: facts exist for every chunk with `doc.<seq>.<slug>` keys; the same bytes uploaded twice add nothing; removing the source (S16) hides its facts; the audit event holds no text.
- [ ] `tests/api/test_documents_api.py`: a viewer gets 403; an oversized file is 413; a `.exe` renamed `.md` is refused or extracted as text only (decide and test one behaviour); the stored file name on disk is the hash.
- [ ] `LocalBlobStore` tests: path traversal in a key is refused; round trip bytes; `storage/` is in `.gitignore`.
- [ ] Layering holds: services see only the ports; `python-docx` and `pypdf` are imported only under `adapters/`.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi | diff - ../frontend/openapi.json && echo "client in sync"
```
Manual check (optional): start the API, sign in through `/api/docs` as a dev user, create a solution, upload `fixtures/demo/prds/ai-proactive-outreach.md`, and read `GET /api/solutions/{id}/facts`.

## Out of scope
- pptx, images and OCR.
- Replacing a document with a new revision (a later step), retention and virus scanning (hosting items).
- LLM extraction and the confirm screen (S22).
- The upload UI (S27).

## Notes

**Deviations from the card**
- `Chunk` has a third field, `slug`: the chunker owns the unique-slug rule (its tests are in the card), so it hands the service the finished slug. Repeats get `_2`, `_3` (not `-2`) because `slugify`'s alphabet is `[a-z0-9_]`; a heading that slugs to `intro_2` can't collide with the second `intro` (the loop skips used slugs).
- **413** needed a new domain error, `PayloadTooLargeError` (`domain/errors.py`, mapped in `api/errors.py`), because routers must not raise `HTTPException`. Unsupported, unreadable, empty and over-the-text-cap files are 422.
- A file added twice answers **200** with `already_present: true` (201 for a new source). The dedupe key is the stored file's key (hash plus extension), through a new `ContextRepository.find_live_source_by_blob`; a removed source doesn't count.
- The `.exe` renamed `.md` is **refused** (422 "the file is not a text file": a NUL byte in a text file). The decision is pinned by a service, an extractor and an API test.
- Chunker changes against the old POC: headings `#` to `######`, `#` lines inside a code fence are body text, and a paragraph longer than the limit is cut at a space. A split section is labelled `Heading (part 2 of 3)`. docx and pdf readers return structured sections instead of Markdown text, so a paragraph starting with `# ` is never a heading. Image-only and encrypted PDFs have separate messages ("no extractable text", "encrypted").
- **`.gitignore` fixed:** `storage/` also ignored the new package `backend/src/gtm_studio/adapters/storage/` (the card's own path), so it is now `/storage/`. `test_blob_store.py` pins both halves.
- Settings: `max_upload_bytes`, `upload_extensions` and seven `doc_*` limits (README table updated). `DocumentLimits` in `domain/documents.py` carries the same defaults; a test keeps them equal. `ContextService` takes `blobs`, `extractor` and `limits` as optional keyword arguments, so the services that don't upload (a job building a snapshot) are unchanged.
- A fifth import-linter contract keeps `docx` and `pypdf` under `adapters/` (probed with a deliberate violation). `pypdf` joined `QUIET_LIBRARIES`.

**For the reviewer**
- The time limit is a worker thread with `future.result(timeout)` plus a deadline the readers check between pages and paragraphs. A thread can't be killed, so one call that never returns still occupies it until it ends. Process isolation is the hosting answer (follow-up below).
- Starlette spools the whole multipart body to a temporary file before the handler runs, so `max_upload_bytes` is checked after the spool; the handler reads at most one byte over the limit into memory. The README says to set a body limit at the proxy.
- Order of work in `add_document`: size and solution check, extract (no transaction), store the blob, then one unit of work (dedupe, source, facts, audit). A failed commit leaves an unreferenced blob, which is harmless (named by content) and tested.

**Follow-ups**
- Hosting: run extraction in a subprocess (kill on timeout), enforce a body-size limit at the proxy, and decide retention and virus scanning for `storage/blobs/` (already in the roadmap backlog).
- Size: this step ran about 730 lines of source and 1,200 of tests against a budget of 500 for both. The budget was low for four adapters, a service method, a route and the guards; the tests carry the untrusted-input cases. Cards in this series should budget source and tests separately.
- S27 (UI): show `already_present`, and the fact count, after an upload.
- **Review (`code-reviewer`): PASS WITH NITS, no blockers.** Fixed after it: a file name over 200 characters lost its extension (the name is now shortened before the extension); a binary starting with a UTF-16 byte-order mark skipped the NUL check (UTF-16 is now decoded strictly and a NUL in the result is refused); `GTM_UPLOAD_EXTENSIONS=""` was accepted and would refuse every upload (now a start-up error). Each has a test.
- Left as follow-ups: the same bytes uploaded as `a.md` and as `a.txt` are two sources (the dedupe key is the stored key, hash plus extension; matching on the hash alone is a one-line change if wanted); two identical uploads at the same instant can both pass the duplicate check (no unique constraint, the single-writer assumption of ADR-0006 until S33); `LocalBlobStore`'s key regex doesn't check that the two folders repeat the hash's first characters (harmless, the path must still resolve under the root).
