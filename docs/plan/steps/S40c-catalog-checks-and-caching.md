# S40c: Load-time layout check and per-catalog caching

Status: done (2026-12-09)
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
- **The python-pptx read is in `render/template.py`, not `catalog/`.** The card says `catalog/` "may read document formats", but the import-linter contract "Only adapters read document formats" lists `gtm_studio.catalog` as a forbidden source for `pptx`. Instead of loosening it, `catalog/source.py` calls `render.template.layout_names` (infrastructure packages may import each other, and `render/` is where `pptx` is allowed). `lint-imports` is unchanged and passes. If the user would rather have `catalog/` allowed to import `pptx`, it is a one-line contract change plus moving that function.
- **Only `pptx` loads the template and fonts, not `docx`.** The card says "pptx and docx", but `word.py` reads only `office.fonts` (family names), and nothing outside `powerpoint.py` reads `deck_template` or `font_files`. `render.theme.TEMPLATE_FORMATS = {"pptx"}` says so in one place. A pack works out its formats first (`PackContents.formats_needed`), so a pack of primary formats reads no template either.
- **The fonts are cached too**, with the template and the icons (the card named two): `office_branding()` read both on every call, so caching one and not the other would be half a fix. This changes one S40b behaviour on purpose: a font file that goes missing *after* loading is now still served from the cache until the next reload (`test_office_fonts.py` says so; the "missing when first read is left out" case stays).
- The cache is `CatalogFiles` on `LoadedCatalog`, filled on first use under a lock (a test with 8 threads gets one read). Loading reads none of it, so `check_catalog`'s one template open is the only read when nothing renders.
- Review (`code-reviewer`): PASS WITH NITS, nothing blocking. Fixed: the S40b `font_files` sentence in `backend/CLAUDE.md` that my edit had split from its bullet, and an `OSError` while reading the template is now one catalog error (`test_a_template_that_cannot_be_read_is_one_error_not_a_crash`). Left: the logo is still read on every request in `brand_theme` (`logo_file()`); it is one small file, the same pattern would cache it.
- Follow-up, not done: when a catalog sets a template but maps only some `office.layouts` keys, an unmapped key falls back to python-pptx's default layout name (`powerpoint._DEFAULT_LAYOUTS`, e.g. `Title Slide`), which a corporate template will not have, so that key would still be a 422 at download. The load-time check covers only the names the catalog writes. The real catalog maps all eight keys. A fix is to check the fallback names too, or to make an unmapped key an error when a template is set.
