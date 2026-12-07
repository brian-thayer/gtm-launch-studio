# S40: DOCX, PPTX and PDF renderers (MV, trimmed)

Status: done (2026-12-07)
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
- [x] Every format in every real spec except `mp4` and `srt` renders, or the test lists it explicitly as deferred.
- [x] A `pitch_deck` draft renders to a PPTX with one slide per draft slide and speaker notes.
- [x] A `customer_value_positioning` draft renders to DOCX with brand styles.
- [x] PDF renders through Edge in the worker or API environment, with a typed error if Edge is missing.
- [x] The user has opened one DOCX and one PPTX and signed off the look.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
```
Manual: open the files in Word and PowerPoint.

## Out of scope
- Video, MP4 and SRT (S42, after MV). Editing documents in the app. Publishing to a website.

## Notes
**Decisions (user, 2026-12-07)**
- Approved `uv add python-pptx resvg-py`. python-pptx brings in Pillow and XlsxWriter; lxml was already a dependency.
- SVG to PNG uses resvg (`resvg-py`): one prebuilt wheel with no system DLLs. Headless Edge screenshots and cairosvg were the alternatives.
- PPTX builds on the master of `Operator Connect Pitch Deck R1.pptx`. `scripts/make_deck_template.py` stripped its slides, revision history (`changesInfo`), authors, SharePoint `customXml`, label metadata and the app and custom properties (which listed the old slide titles). The result, `gtm_catalog/brand/templates/deck.pptx` (1.8 MB), is committed.
- The battlecard is one slide per section (overview, competitors, where we differ, where they may win, objections, proof points, talk track, missing inputs), not one dense card.
- Office fonts are Montserrat Medium and Roboto Light, the guide's Google-platform pairing, which the template also embeds. Spezia is installed on the user's machine but may not be on a recipient's, so `office.fonts` can switch to it if the user prefers.

**Built**
- `render/blocks.py` walks a draft once into title, parts and lines for the generic, classification, battlecard and deck families, and strips XML-invalid characters first.
- `render/word.py` (DOCX), `render/powerpoint.py` (PPTX), `render/pdf.py` (Edge prints the HTML) and `render/raster.py` (resvg).
- `Visual.office` in the catalog (`fonts`, `deck_template`, `layouts`, `theme_colors`), with `_check_office` rules, a missing-template error from `check_catalog`, and `CatalogService.office_branding()`.
- `UnavailableError` (503) for a missing Edge. The route declares the new media types and the 503, and the OpenAPI client is regenerated.
- The viewer names Word, PowerPoint and PDF in its Download menu.
- Registry: `docx` for generic, classification and deck; `pptx` for generic, battlecard and deck; `pdf` for generic, classification and deck.

**Deviations**
- The catalog now has a typed `office` block in `visual.yaml`.
- The template's theme colours (`accent1` `#CE3492` and others, from before the 2026 palette) are rewritten at render time from `office.theme_colors`, and its theme fonts from `office.fonts`. The slot-to-role mapping is inferred from each slot's old colour.
- The `closing` hint maps to the title-page layout, because the template's section-logo layout puts its title over the logo.
- A deck keeps exactly one slide per draft slide, so its missing inputs go in the first slide's speaker notes. A document or battlecard gets a "Missing inputs" slide.
- Long document and battlecard sections continue on "(continued)" slides. Deck text shrinks to fit its box (12 pt minimum), and a long title shrinks to fit one line (24 pt minimum) or pushes the body down. The fitting is estimated from character counts, not measured.
- The battlecard's `html` stays deferred: `NOT_YET` lists it, with the video asset's formats.
- The `catalog_min` `brief` offers `docx` and `pdf` too, for the API tests.
- Size: about 1,300 new lines and 500 changed, against a 500 to 700 budget. The card says to split PPTX from DOCX and PDF when it runs over. It wasn't split, because every criterion landed in one pass.

**Look checked before the user's review.** PowerPoint and Word exported pages to PNG over COM (`Slide.Export`, `Pages(i).EnhMetaFileBits`), and those images were checked by eye. Fixes that came out of it: an icon overlapping the title, a small diagram, the closing layout, Word's theme fonts overriding the brand's, the Title style's blue rule, and the header margin. The samples are in `storage/samples/` (git-ignored, synthetic text): `pitch_deck-v1.pptx`, `.docx` and `.pdf`; `customer_value_positioning-v1.docx`, `.pptx` and `.pdf`; and `battlecard-v1.pptx`. Rebuild them with `storage/samples/make_s40.py`.

**User sign-off (2026-12-07).** The user opened every sample in Word and PowerPoint: "the visual design of all of the files look good". They noticed UK spellings in the positioning files. Those came from the synthetic sample text ("contact centres" in `make_s40.py`), not from a renderer: every label the renderers write is US English. The sample was fixed and rebuilt.

**Follow-ups**
- **The brand lint misses UK spellings** (found from the user's review). `terminology.yaml` avoids only "contact centre" and "licence", and the check matches whole words, so "contact centres", "licences", "colour" and "behaviour" pass with no finding. `brand/voice.md` asks for US English. Add the plural and common UK forms to `preferred` (catalog content, for the user to review), or add a spelling-variant check. Outside S40.
- `internal_briefing_training` has `max_slides: 10` (S13e). Continuation slides can push a long draft past it, and nothing checks it yet. Decide whether the renderer cuts, warns or leaves it to the writer.
- Check `office.layouts` against the template's layout names when the catalog loads. Today a wrong name is a 422 at render time.
- The route reads the 1.8 MB template on every render, even for md and json. Cache it per loaded catalog.
- Each PDF takes a worker thread for up to 60 s. Cap concurrent prints before hosting.
- A chart's title shows twice on a chart slide (the slide title and the SVG's own title).
- Text fitting is estimated. If real drafts overflow, measure with the font files.
- Battlecard HTML and PDF.
- A PPTX slide draws only its first visual. A deck slide with both a chart and a diagram loses the diagram (the DOCX shows both).
- On the comparison layout, a chart or diagram is drawn over the two columns. Give it its own slide, or narrow the columns.
- Review: `code-reviewer` BLOCKED the first pass on stale `backend/CLAUDE.md` lines and the unrecorded user decisions and sign-off. Both are now fixed. Its non-blocking points are fixed too: the catalog fonts now reach a deck with no template, the PDF temp folder tolerates Edge children that outlive a timeout and Edge failures are logged, the PNG size is read from its header instead of through Pillow, and the docstring about the logo is corrected. The second pass BLOCKED on test coverage: no test rendered a tier recommendation to DOCX or PDF. A parametrized test now renders every registered (family, format) pair and opens the file with its reader, and a tier-recommendation DOCX test checks the content. Its other non-blocking points: `pptx` and `resvg_py` are now forbidden outside `render` and adapters, and Edge runs with background networking and sync off.
