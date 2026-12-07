# S39b: Charts, diagrams and icons for rendered assets

Status: done (2026-12-07; the user's brand review of the rendered sample is still open)
Milestone: MV (added 2026-12-04)
Depends on: S39, S34b (S40 follows and embeds the SVGs)
Human in the loop: **yes**. The user reviews rendered samples for brand fit and approves the icon mapping.
Size budget: about 400–600 changed lines.

## Goal
Drafts can carry charts, diagrams and icons as structured data, and a code renderer turns them into on-brand SVG that every renderer (HTML, DOCX, PPTX, video) can embed. Quality bar: review-ready draft, not publish-ready (user decision, 2026-12-04).

## Why it matters
The user wants customer-facing quality with graphics and iconography. Visuals are specified by Claude and drawn by code, so facts stay grounded and the brand is applied the same way everywhere. No AI-generated imagery.

## Read first
- `gtm_catalog/brand/visual.yaml`: palette, fonts, logo, and the notes that gradients, extrusions and pictograms are renderer work (guide p.18–35). Charts use solid colors, never gradients (p.17).
- `gtm_catalog/sources/Vonage Icons/` (git-ignored, 453 PNG and SVG files) and the 13 committed pictograms
- The deck and battlecard schemas from S34b, and S39's renderers and theme
- `.claude/skills/dataviz` guidance for chart choices and accessible color use

## Create / modify
- Pure domain models for visual blocks: `chart` (bar, line, donut, comparison table), `diagram` (steps, flow, layered, comparison), `icon` (by catalog key). Every value or node carries `fact_ids`.
- A deterministic SVG renderer in `render/` using only brand colors and fonts from `visual.yaml`. Accessible: text alternatives and contrast checked in tests.
- Icon selection: the writer picks an icon **key** from a catalog-provided list (name plus tags). Code resolves the key to a file. An unknown key is a check failure, not a silent fallback. Decide with the user whether the catalog lists all 453 or a curated subset, and where the SVGs are committed (the folder is git-ignored today).
- A visuals check in the writer's deterministic checks: a chart value with no fact ID fails.
- Tests with `MockLLM` and golden SVG snapshots.

## Acceptance criteria
- [ ] A draft with one chart, one diagram and three icons renders to valid SVG with brand colors only.
- [ ] An icon key outside the catalog list fails the check.
- [ ] A chart value without a fact ID fails the check.
- [ ] The same SVG embeds in the HTML renderer. DOCX and PPTX embedding is covered in S40.
- [ ] No gradients in charts, and no colors outside `visual.yaml`.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
```
Manual: open a rendered sample next to the brand guide pages and check color, type and logo clearspace.

## Out of scope
- Image generation. Illustrated characters. PPTX and DOCX embedding (S40). Video scene visuals (S42).

## Notes
- Decisions (user, 2026-12-07): a curated icon subset (57 keys) committed under `gtm_catalog/brand/icons/`, listed in `brand/icons.yaml`. 12 of them reuse files already in `brand/assets/icons/`.
- Deviation: the chart and diagram kinds stay S34b's (`bar`/`line`/`pie` drawn as a donut; `flow`/`hierarchy`/`cycle`). No comparison-table chart and no steps, layered or comparison diagram: the writer's schema has none. Add them with a schema change if the user wants them.
- Added beyond the card: a deck HTML renderer (`pitch_deck` now offers HTML), `render/style.py` (shared colour and font checks), an `<icons>` list in the deck prompt, `checks["visuals"]` and `visuals_findings` in the audit details. About 1,050 changed lines against a 400 to 600 budget.
- Follow-up fixes (2026-12-07): the `layout_slot_mismatch` check, series colours reordered so the first four meet 3:1 on white (cyan and orange go last, values are labelled), and a test that checks the colours against the real `visual.yaml`.
- Still open: `writer_icons()` reads every icon file per render (cache per loaded catalog); the user's manual brand review (colour, type, logo clearspace) of `storage/samples/deck.html` (git-ignored; rebuild with `storage/samples/make.py`).
- Review: `code-reviewer` BLOCKED once on a hierarchy diagram with no nodes crashing the renderer. Fixed (`max(rows, default=0)`) with a test for each diagram kind. Its non-blocking nits on the audit count and the node icon text are fixed too.
