# S40c: Load-time layout check and per-catalog caching

Status: todo
Milestone: Hosting readiness (added 2026-12-07, from S40's and S39b's follow-ups)
Depends on: S40
Human in the loop: no
Size budget: about 200–350 changed lines, one session.

## Goal
A wrong `office.layouts` name is caught when the catalog loads, not as a 422 when someone downloads a deck. The template and icons are read once per loaded catalog.

## Why it matters
A catalog edit that breaks a download should fail the reload with a clear message, as every other catalog error does. Reading a 1.8 MB template on every request, even for Markdown, wastes time and memory in a hosted app.

## Read first
- `backend/src/gtm_studio/domain/catalog_rules.py` (`_check_office`) and `catalog/source.py` (the missing-template issue)
- `backend/src/gtm_studio/services/catalog.py` (`office_branding`) and `api/routes/drafts.py`
- `writer_icons()` from S39b, which reads every icon file per render
- `docs/adr/` for any decision on catalog reload

## Create / modify
- At load, open the deck template once (python-pptx, in `catalog/`, which may read document formats) and check each `office.layouts` value against the template's layout names. A miss is a catalog **error** at `brand/visual.yaml: office.layouts.<key>` that lists the layout names the template has.
- Cache per loaded catalog: the template bytes, and the icon bytes `writer_icons()` reads. The cache lives on the catalog object, so a reload replaces it. No module global and no `lru_cache` on a path.
- The route reads the template only for the formats that need it (pptx and docx), not md, html or json.

## Acceptance criteria
- [ ] A catalog whose layout name is not in the template fails to load, with the template's names in the message. `gtm catalog validate` shows it too.
- [ ] A reload with a corrected name succeeds, and the cached bytes are the new ones.
- [ ] Rendering Markdown reads no template (test with a read counter on the port).
- [ ] Two downloads of one deck read the template file once.
- [ ] `lint-imports` still passes: the python-pptx read stays in `catalog/`, not `domain/`.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
uv run gtm catalog validate
```

## Out of scope
- A catalog hot-reload without restarting the worker (the worker already needs a restart). Caching rendered output.

## Notes
<Filled in by the implementer.>
