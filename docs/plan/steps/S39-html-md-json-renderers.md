# S39: HTML, Markdown and JSON renderers with the brand theme (MV, trimmed)

Status: todo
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
- [ ] The HTML for a release_notes draft uses catalog colors and fonts, shows the logo with clearspace, and lists sources by fact ID.
- [ ] Markdown and JSON download from the viewer.
- [ ] A format outside the spec's `formats` is refused with a typed error.
- [ ] HTML-escaping test passes with hostile input in a claim.
- [ ] Contract test passes with the regenerated client.
- [ ] The user approved and reviewed one real `release_notes` run, rendered as HTML, and its token totals, check results and verdict are in Notes. No other Bedrock call was made.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check
```
Manual: open a rendered HTML sample beside the brand guide.

## Out of scope
- DOCX, PPTX, PDF (S40). Charts, diagrams and icons (S39b). Pack index and publishing (S43, later).

## Notes
