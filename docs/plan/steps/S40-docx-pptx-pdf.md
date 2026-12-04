# S40: DOCX, PPTX and PDF renderers (MV, trimmed)

Status: todo
Milestone: MV (promoted from M6, 2026-12-04)
Depends on: S39, S39b, S34b
Human in the loop: **yes**. The user reviews sample documents and decks, and approves any `uv add`.
Size budget: about 500–700 changed lines. If it runs over, split PPTX from DOCX and PDF.

## Goal
Drafts render to DOCX, PPTX and PDF, so every non-video primary format in the catalog has a working renderer. PPTX covers `battlecard`, `pitch_deck` and the alternates on `onboarding_guide`, `support_impact_kb` and `customer_value_positioning`.

## Why it matters
Word and PowerPoint are two of the user's four target deliverable kinds. Customer-facing assets must look finished.

## Read first
- `docs/plan/steps/S39-html-md-json-renderers.md` (the registry), `S39b-visuals-charts-diagrams-icons.md`, `S34b-battlecard-deck-families.md`
- `gtm_catalog/brand/visual.yaml`, and any corporate templates the user supplied under `gtm_catalog/sources/` (`*.pptx`, `*.docx`: check them for layouts and masters)
- Old POC: `../GTM Operating System/render/docx_render.py`, `render/slides.py`

## Create / modify
- DOCX via `python-docx` (already a dependency, S21): styles from the brand (heading and body fonts, colors), logo in the header, sources as endnotes or a table, page numbers, embedded SVG visuals converted to PNG at render time (decide the converter with the user and approve any `uv add`).
- PPTX via `python-pptx` (needs the user's approval for `uv add`): one layout per `deck` layout hint (title, message, bullets, comparison, chart, diagram, closing), speaker notes from the draft, brand colors and fonts, logo on the master. If the user supplies a corporate template, build on its masters.
- Battlecard as slides or a one-page-per-section deck: decide with the user.
- PDF: headless Microsoft Edge (`channel: "msedge"` per CLAUDE.md) prints the HTML renderer's print CSS. Never download Chromium.
- Register all in S39's registry. Download menu and `GET /api/drafts/{id}/render` accept the new formats.
- Tests: open each output programmatically (python-docx, python-pptx), assert slide count equals the draft's, notes present, no empty placeholders, fonts and colors from the catalog, PDF has at least one page and text (`pdftotext`).

## Acceptance criteria
- [ ] Every format in every real spec except `mp4` and `srt` renders, or the test lists it explicitly as deferred.
- [ ] A `pitch_deck` draft renders to a PPTX with one slide per draft slide and speaker notes.
- [ ] A `customer_value_positioning` draft renders to DOCX with brand styles.
- [ ] PDF renders through Edge in the worker or API environment, with a typed error if Edge is missing.
- [ ] The user has opened one DOCX and one PPTX and signed off the look.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
```
Manual: open the files in Word and PowerPoint.

## Out of scope
- Video, MP4 and SRT (S42, after MV). Editing documents in the app. Publishing to a website.

## Notes
