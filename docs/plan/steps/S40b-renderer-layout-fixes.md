# S40b: Renderer layout fixes

Status: done (2026-12-08; the user's sign-off of the rebuilt deck is open)
Milestone: MV (added 2026-12-07, from S40's follow-ups)
Depends on: S40
Human in the loop: **yes**. The user decides what `max_slides` does when a draft is too long, and looks at one rebuilt deck.
Size budget: about 300–500 changed lines, one session.

## Goal
A PPTX or DOCX slide shows everything the draft put on it, nothing overlaps, and text that does not fit is caught by measuring, not guessing.

## Why it matters
Checkpoint 3 (S43) is the first review of real AI copy in its final formats. A lost diagram, an overlapped column or a doubled chart title would be read as bad copy.

## Read first
- `docs/plan/steps/S40-docx-pptx-pdf.md` Notes and Follow-ups: where each problem was found
- `backend/src/gtm_studio/render/powerpoint.py`: `_picture`, `_title`, `_estimate`, `_fit`, the comparison layout
- `backend/src/gtm_studio/render/blocks.py` and `render/svg.py`: the chart's own title
- `gtm_catalog/asset_types/internal_briefing_training/spec.yaml`: `length: {max_words, max_slides}`; and the open `TODO(confirm)` on deck length in `pitch_deck/spec.yaml` and `battlecard/spec.yaml`

## Create / modify
- **Every visual is drawn.** A slide with a chart and a diagram shows both (side by side, or stacked by the picture's aspect). Today only `visuals[:1]` is drawn in PPTX.
- **Comparison layout with a visual.** The visual never overlaps the two columns: shrink the columns above or beside it, or give the visual its own continuation slide. Pick one rule and test it.
- **No double chart title.** The slide title is the message, so the SVG's own title is dropped on a chart slide. Keep it in DOCX, where there is no slide title. Use a flag on the SVG renderer, not a second drawing path.
- **Measured text fit.** Replace the glyph-count estimate with a measurement from the font files (Pillow `ImageFont`, catalog fonts), falling back to the estimate when a font file is missing. See Interfaces for where the fonts come from.
- **`max_slides`.** Continuation slides can push a draft past `length.max_slides` (S13e). Add a deterministic check that reports the rendered slide count against the limit. A renderer never cuts content silently.

## Interfaces and contracts
- `render/` gets `measure_text(text, font, size_pt, width_pt) -> int` (lines needed), pure and tested without Office.
- **Decide with the user before building:** for `max_slides`, does the writer check fail the draft (so the AI is asked to shorten it), or only warn? Default: a warning in the draft's checks and the PPTX notes, never a hard failure.
- **Decide with the user:** where the measured fonts come from. Options: the brand fonts already installed on this machine, or a small `gtm_catalog/brand/fonts/` folder. The licence must allow redistribution.

## Acceptance criteria
- [ ] A deck slide with a chart and a diagram renders both pictures, and the test opens the PPTX and counts two.
- [ ] A comparison slide with a visual has no shape whose box overlaps another (the test walks every shape's bounds).
- [ ] A chart slide has the title once: the slide's. The DOCX still shows the chart's title.
- [ ] A text box that the old estimate called "fits" but the measurement says does not now shrinks or continues.
- [ ] A deck over `max_slides` is reported in the draft's checks with the count and the limit. Nothing is dropped.
- [ ] The user opens the rebuilt sample deck in PowerPoint and signs it off.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
```
Manual: rebuild with `storage/samples/make_s40.py`, export slides to PNG over COM as in S40, and look at the chart, diagram and comparison slides.

## Out of scope
- Battlecard HTML and PDF (S40e). Catalog load-time checks and caching (S40c). A new slide layout in the corporate template.

## Notes
**Decisions (user, 2026-12-08)**
- `max_slides`: **warn only**. The draft's checks (`checks["length"]`: `ok`, `slides`, `max_slides`) and the PPTX's first slide's notes say "N slides, over the limit of M". Nothing is cut, redrafted or failed.
- Measured fonts: **a committed folder**, `gtm_catalog/brand/fonts/` (Montserrat Medium and Roboto Light, with `LICENSES.md`, `OFL-Montserrat.txt` and `Apache-2.0.txt`). The licences were read from each file's own name table: Montserrat Medium is OFL 1.1, and the installed Roboto Light is Apache 2.0. The OFL text is Fontsource's copy of the Montserrat licence (already in `node_modules`), and the Apache text is botocore's `LICENSE.txt`. **Roboto Mono was left out**: nothing measures with it (a code span is measured in the body face, narrower by roughly a fifth, which the 5% width margin does not fully cover). `LICENSES.md` says how to add it.
- Approved `uv add pillow` (already installed through python-pptx; now declared).

**Built**
- `render/measure.py`: `FontFace.load`, `measure_text` (greedy word wrap, estimate without a file). `render/theme.py`: `office_theme(catalog)` (the route and the counter share it) and `slide_counter(catalog)`.
- Catalog: `office.font_files` in `visual.yaml` (schema, validator, `check_catalog` missing-file error, `OfficeBranding.font_files`, OpenAPI client regenerated, one frontend fixture updated).
- `powerpoint.py`: measured fitting and chunking, every visual drawn (`_cells`), the comparison rule, `slide_count`, the `max_slides` note. `svg.py`: `heading=False` on `chart_svg` and `diagram_svg`; `Visual.slide_svg` in `blocks.py`.
- `domain/checks.py` `check_slides`; `GenerationService(slide_counter=)`; the worker and `gtm solution generate` wire it. `RenderableVersion.max_slides` feeds the route.

**Deviations**
- **The slide-count check needed a port.** The card says the check reports "the rendered slide count" in "the draft's checks", but checks are made when the draft is written and only the PPTX renderer knows the count (a long section continues). So `GenerationService` takes a `SlideCounter` built in `render/`. The count is advisory: a count that raises is logged and the check left out.
- **The diagram's own title is dropped on a slide too** (the card names only the chart): the same doubling, the same flag.
- **Text boxes and comparison columns take only the height their measured text needs** (capped at 30% and 45% of the content box), so a chart on a comparison slide is not left a thin strip. Found while looking at the rebuilt deck; not in the card.
- A body that does not fit at 12 pt still overflows its slide (a deck is one slide per draft slide). It is measured now, but not reported. See the follow-ups.
- **"The old estimate" (criterion 4).** The fallback without a font file is now a word-wrapping estimate with insets and a 5% margin, stricter than the old character count, so the shrink and continue tests compare the measurement with that fallback, not with the removed `_estimate`. The old rule called the same texts fitting, only more often.
- Size: about 450 changed source lines, 330 of tests, plus the fonts. Over the card's 300 to 500 once tests and the catalog wiring are counted.

**Look checked** (PowerPoint over COM, slides exported to PNG, `storage/samples/png_s40b_*`): the chart slide shows its title once; a slide with a chart and a diagram draws both, stacked, with no overlap; a comparison slide with a chart has the chart below the columns; section slides break where the measurement said, and PowerPoint wraps each item in the same number of lines. `make_s40.py` now passes the font files, has the two new slides and gives the pitch deck a `max_slides` of 6, so slide 1's notes show the warning. **The user's sign-off on the rebuilt deck is open.**

**Review.** `code-reviewer` BLOCKED the first pass on one point: a comparison slide with a visual set both columns to the height the *shorter* column needs (`min` where `max` was meant), so a column with more text ran into the chart. The test could not see it because it walks shape boxes and the box had shrunk to fit. Fixed, and a test now measures each column's own text from the file and checks its box holds it (it fails with the old `min`). The same pass found `_need` truncating to whole EMU, so a box could be one EMU short of its text (now rounded up), and the slide counter building its theme outside the `try` (moved in). The reviewer also noted that no API test passes `max_slides` through the route: a service test pins `RenderableVersion.max_slides`, and the route passes it straight on.

**Follow-ups**
- **`internal_briefing_training`'s `max_slides: 10` is now met by the prompt's "at most 10 sections" only on paper.** A `generic_doc` PPTX is a title slide, one slide per section (more when one is long) and a "Missing inputs" slide, so ten sections render to twelve or more. The check will warn. The `TODO(confirm)` in that spec asked for exactly this check when S40 built the mapping. The user decides: say "at most 8 sections" in the prompt, or raise `max_slides`. Catalog content, so not changed here.
- Show `checks.length` in the draft viewer (`lib/checks.ts`, `DraftViewer`). Today it is in the stored checks only.
- A deck body that overflows at 12 pt is not reported, and a comparison column that overflows its 45% share even at 12 pt runs into the visual below it. A `deck` check (`text_overflow`) could name the slide.
- Bold text (a lead-in, a sub-heading) is measured in the Light face. Bold Roboto is 8 to 10% wider, more than the 5% margin, so a bold line can wrap one line later than measured. Measure bold runs with their own face if real drafts show it.
- Measure code spans in a mono face if drafts use many (needs `RobotoMono-Regular.ttf`, Apache 2.0, in `brand/fonts/`).
- The route still reads the 1.8 MB template and now two font files on every render (S40c caches them per loaded catalog).
