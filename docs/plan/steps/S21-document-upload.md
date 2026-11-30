# S21: Document upload, text extraction and heading chunks (trimmed for the generate-first slice)

Status: todo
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
