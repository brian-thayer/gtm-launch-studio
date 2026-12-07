# S40e: Battlecard HTML and PDF

Status: todo
Milestone: MV (added 2026-12-07, from S40's follow-ups)
Depends on: S40
Human in the loop: **yes**. The user reviews a rendered battlecard in HTML and PDF.
Size budget: about 250–450 changed lines, one session.

## Goal
A battlecard downloads as an on-brand HTML page and as a PDF, matching the pitch deck and the generic documents.

## Why it matters
The battlecard is a sales-facing asset that is read on screen and printed. It has PPTX and Markdown today, and the registry lists `battlecard: ["html"]` as not yet supported.

## Read first
- `backend/src/gtm_studio/render/registry.py` and `tests/unit/test_render.py` (`NOT_YET`)
- `render/html.py` (the generic and deck renderers, the shared theme and callout styles) and `render/blocks.py` (`_battlecard`, the section headings)
- `gtm_catalog/asset_types/battlecard/spec.yaml` (`formats`, `primary_format`)
- `docs/ux-content-rules.md` for the "Draft, not reviewed" label

## Create / modify
- `render_battlecard_html`: sections in the Markdown's order, one block per competitor, "Where we differ" and "Where they may win" as two columns on a wide page and one on a narrow one, objections as question and answer, sources listed at the end. Every claim keeps its `fact_ids` as footnote anchors, as in the other HTML renderers.
- Register `(battlecard, html)` and `(battlecard, pdf)` (PDF reuses `html_to_pdf`). Remove `battlecard` from `NOT_YET`.
- Add `html` and `pdf` to the battlecard spec's `formats` where missing. Print CSS: never split an objection across pages.
- Hostile text stays text (escape everything, as in S39).

## Acceptance criteria
- [ ] `(battlecard, html)` and `(battlecard, pdf)` are registered, and the parametrized registry test in `test_render_office.py` opens each file.
- [ ] The HTML has the "Draft, not reviewed" banner, every section that has content, and a fact anchor for each cited ID. An empty section is left out.
- [ ] A script tag in a claim is shown as text.
- [ ] The viewer's Download menu offers HTML and PDF for a battlecard.
- [ ] The user opens one rendered HTML and one PDF and signs off the look.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd ../frontend && npm run test && npm run typecheck
```
Manual: render a sample from `storage/samples/make_s40.py`, open the HTML in Edge and the PDF in a viewer.

## Out of scope
- A new battlecard layout or content. PDF concurrency (S40d). Video.

## Notes
<Filled in by the implementer.>
