# S39: HTML, Markdown and JSON renderers with the brand theme (MV, trimmed)

Status: done
Milestone: MV (promoted from M6, 2026-12-04)
Depends on: S34, S38
Human in the loop: **yes**. The user reviews a rendered sample against the brand guide, and **approves one small real Bedrock run** (early smoke check, see Procedure).
Size budget: about 400–600 changed lines.

## Goal
A stored draft of any `generic_doc` or `classification` asset renders to on-brand HTML, Markdown and JSON, and the draft viewer offers each as a download. HTML is the primary format for six types, and the base for PDF in S40.

## Why it matters
This is the first time a draft looks like a deliverable and not a record. It sets the renderer registry that DOCX, PPTX and PDF plug into.

## Read first
- `gtm_catalog/brand/visual.yaml`, `brand/voice.md`, and the theme code from S27a (frontend palette, fonts and logo come from the same file)
- `docs/plan/steps/S34-writer-checks.md` (the draft schema, `fact_ids`) and `S38-draft-viewer.md` (current download)
- Old POC: `../GTM Operating System/render/html.py`, `render/md.py`, `render/publish.py`, `render/templates/` (port the behaviour and tests, not the structure)

## Create / modify
- `backend/src/gtm_studio/render/`: a **family registry** (`family` and `format` → renderer function), so S40 and S39b add entries and no router changes. Pure renderers take a draft model plus the brand theme and return bytes. No IO in domain.
- HTML renderer: a self-contained page (inline CSS, brand fonts with the guide's fallbacks, logo, palette), semantic headings, citations as footnotes or a "Sources" list keyed by fact ID, and a "Draft" watermark/status line until approved. Print CSS so S40's PDF has no extra work.
- Markdown and JSON renderers: Markdown for copy-paste, JSON as the draft plus manifest.
- Templates live in the backend package (HTML templates are not GTM taxonomy). Colors, fonts and logo come only from the catalog.
- API: `GET /api/drafts/{id}/render?format=html|md|json` (permission: the one that reads drafts). Reject a format not in the asset type's `formats`. No audit row (read-only). Regenerate the OpenAPI client.
- Frontend: the viewer's Download menu lists the asset's formats, primary first, with UX copy per `docs/ux-content-rules.md`.
- Tests: golden-file HTML for the demo catalog, escaping (untrusted text never injects markup), unsupported format refused, every format in each real spec has a renderer or is flagged "not yet" (a test lists them so S40 closes the gap).

## Early real-copy smoke check (user-approved Bedrock run)
Checkpoint 3 (S43) is the first full review of AI copy, which is many steps away. This small run catches a systematic prompt or writer problem early. It is not checkpoint 3 and does not replace it.
1. Ask the user for approval before any Bedrock call (invariant 8). Show the plan: one existing type (suggest `release_notes`, the primary-HTML type with the clearest source model), one solution, and an input-token estimate. Expect a few cents.
2. Run with `GTM_LLM_PROVIDER=bedrock GTM_ALLOW_BEDROCK=1` (`uv run gtm solution generate <id> --asset release_notes --print`, or the viewer's Generate). Render the draft to HTML with this step's renderer and open it.
3. The user reads it in the rendered page. Record in Notes: tokens in and out, cache reads, the checks' result, and the user's verdict (what reads well, what is wrong: tone, structure, grounding, terminology). Systematic defects become fixes to the prompt, rubric or writer before S43. Do not tune with more real runs here.

## Acceptance criteria
- [x] The HTML for a release_notes draft uses catalog colors and fonts, shows the logo with clearspace, and lists sources by fact ID.
- [x] Markdown and JSON download from the viewer.
- [x] A format outside the spec's `formats` is refused with a typed error.
- [x] HTML-escaping test passes with hostile input in a claim.
- [x] Contract test passes with the regenerated client.
- [x] The user approved and reviewed one real `release_notes` run, rendered as HTML, and its token totals, check results and verdict are in Notes. No other Bedrock call was made.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check
```
Manual: open a rendered HTML sample beside the brand guide.

## Out of scope
- DOCX, PPTX, PDF (S40). Charts, diagrams and icons (S39b). Pack index and publishing (S43, later).

## Notes

**Built.** `backend/src/gtm_studio/render/` (`model.py`, `registry.py`, `html.py`, `markdown.py`), `api/routes/drafts.py` (`GET /api/drafts/{version_id}/render?format=`), `DraftService.get_version`, `AssetRepository.get_version`, and `formats`, `primary_format` and `renderable_formats` on the asset summary. The viewer's single "Download .md" button became a Download menu of plain links. `gtm_studio.render` joined the infrastructure layer in `pyproject.toml`.

**Deviations**
- The HTML is built with f-strings, not template files. Everything goes through `html.escape` first, so this is as safe as a template engine and adds no dependency.
- The router builds the `Theme` and `RenderInput` itself, because services may not import `render` (the layer order puts it above them).
- The `catalog_min` fixture's `brief` now offers `md` and `html` (primary stays `md`), so the API tests can download HTML. `json` is covered by unit tests only.
- The first logo CSS put the clearspace padding on the image, which shrank it to a third of its size. Fixed after the user's review: the image is `4rem` high and the clearspace is on a wrapper. The "Draft, not reviewed" box moved to the top right of the header, also at the user's request.

**Early real-copy smoke check (user-approved, one call)**
- Solution: the synthetic demo PRD (`fixtures/demo/prds/ai-proactive-outreach.md`), tier `t3`, asset `release_notes`, Sonnet 5.5 via `storage/models.local.yaml`.
- Tokens: input 2,786, output 1,065, cache read 0, cache write 7,996.
- Checks: grounding OK, brand 0 hard and 0 soft, 5 facts cited. Six missing-input questions (availability label for the pilot, Legal and Finance reviews, the customer-facing name, which users it reaches, which limits can be shared).
- The user's verdict: the HTML "was good overall". Two layout fixes were asked for and made (logo 4x larger, Draft box at the top right), and the user then confirmed the page looks good. No defect in tone, structure, grounding or terminology was reported, so no prompt, rubric or writer change came out of this run. The facts were synthetic, so this says little about copy quality on real context: checkpoint 3 (S43) is still the first real review.
- No other Bedrock call was made. The files are `storage/s39-release_notes.html`, `.md` and `.json` (git-ignored).

**Follow-ups**
- Mark a cited fact ID that the grounding check flagged as unknown in the HTML Sources list (today it looks like a real source).
- Move the "asset type no longer in the catalog" check from the router into `DraftService.get_version`.
- A 404 or 422 from a download link is saved by the browser as an error file. If that matters, fetch the file and show the error instead.
- Bold and italic marks that overlap a code span can mis-nest tags (cosmetic, not injection).
- The demo catalog uses other colour role names (`text_dark`, `muted`), so the demo golden page falls back to neutral values for some roles. Align the demo `visual.yaml` roles when the demo is next touched.
- The logo's minimum width and clearspace, and the fonts' weights and tracking, are fixed in the template CSS from the brand guide. Move them into `visual.yaml` when a second brand needs other values (invariant 7).
- `ActivityPage.test.tsx` "renders the rows" failed twice in full runs while a subagent was using the CPU, and passes alone and on a quiet run (203 passed). It is unrelated to S39: give it a longer `findAllByRole` timeout.
- S40 closes the `NOT_YET` list in `tests/unit/test_render.py` (docx, pdf, pptx and the battlecard and pitch deck HTML).
