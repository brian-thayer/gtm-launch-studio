# S40b: Renderer layout fixes

Status: todo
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
<Filled in by the implementer.>
