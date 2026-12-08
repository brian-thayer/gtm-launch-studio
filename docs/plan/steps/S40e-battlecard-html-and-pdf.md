# S40e: Battlecard HTML and PDF

Status: done (2026-12-08; the user's sign-off of the rendered HTML and PDF is open)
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
- [x] `(battlecard, html)` and `(battlecard, pdf)` are registered, and the parametrized registry test in `test_render_office.py` opens each file.
- [x] The HTML has the "Draft, not reviewed" banner, every section that has content, and a fact anchor for each cited ID. An empty section is left out.
- [x] A script tag in a claim is shown as text.
- [x] The viewer's Download menu offers HTML and PDF for a battlecard (through `renderable_formats`; pinned on the real catalog).
- [ ] The user opens one rendered HTML and one PDF and signs off the look. **Open:** `storage/samples/battlecard-v1.html` and `battlecard-v1.pdf`.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd ../frontend && npm run test && npm run typecheck
```
Manual: render a sample from `storage/samples/make_s40.py`, open the HTML in Edge and the PDF in a viewer.

## Out of scope
- A new battlecard layout or content. PDF concurrency (S40d). Video.

## Notes
- **Built:** `_battlecard_body` in `render/html.py` (the same section headings and order as `render_markdown`, an empty section left out, "Where we differ" and "Where they may win" in one `.compare` grid), registered `(battlecard, html)` and `(battlecard, pdf)`, added `pdf` to the battlecard spec's `formats` (`html` was already there), and removed `battlecard` from `NOT_YET`.
- **No frontend change.** The viewer's Download menu lists the API's `renderable_formats` and already labels HTML and PDF, so the menu follows the spec and the registry. `test_the_real_battlecard_offers_html_and_pdf_for_download` pins that on the real catalog.
- **Shared stylesheet grew by seven lines** (battlecard blocks and the print `break-inside` rule), so the golden `release_notes_demo.html` was regenerated. Its diff is those seven lines only.
- **Deviations:** `_claims` gained an `items=` option (the competitor profile and proof points are lists whatever the model wrote, as in the Markdown). `test_render.py`'s "no HTML renderer" case now uses the `launch_video` family, because a battlecard now has one.
- **Review:** `code-reviewer` gave PASS WITH NITS and no blocking items. Fixed: an empty competitor block no longer draws a grey box, and an objection or talk-track row with a blank question keeps its cited content (the Markdown keeps both), each with a test.
- **The catalog version hash changed** (adding `pdf` to the spec), so a job queued before this change fails until the worker is restarted. That is the existing rule.
- **Open:** the user opens `storage/samples/battlecard-v1.html` and `battlecard-v1.pdf` (made by `storage/samples/make_s40e.py`, git-ignored) and signs off the look. Follow-up for that review: a bold lead-in ("Against Rival A:", "Compared on:") barely stands out, because the page's body weight is 300 and `strong` only steps to 400. The same holds on every HTML page, so a fix belongs in the shared stylesheet, decided with the user.
