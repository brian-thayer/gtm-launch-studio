# S13b: Primary formats, PPTX, battlecard and pitch deck

Status: done (2026-12-04; the user signed off on the specs the same day, recorded in PROGRESS under S13e)
Milestone: MV (added 2026-12-04)
Depends on: S13, S38
Human in the loop: **yes**. The user reviews the two new specs, prompts and rubrics, and the primary-format table.
Size budget: about 300 changed lines. A small model change plus catalog data.

## Goal
Every asset type says which output format is its primary deliverable, three existing types also offer PPTX, and the catalog defines `battlecard` and `pitch_deck`, both with PPTX as primary.

## Why it matters
Renderers (S39, S40, S42) and the draft viewer need to know what each asset is meant to be. Today `formats` is an unordered menu. The user wants polished Word, PowerPoint, web and video deliverables.

## Read first
- `gtm_catalog/CLAUDE.md`, `.claude/skills/add-asset-type/SKILL.md`, `.claude/agents/catalog-author.md`
- `backend/src/gtm_studio/domain/catalog.py` (`AssetTypeSpec`) and `backend/src/gtm_studio/catalog/families.py` (`battlecard` and `deck` are already known families)
- `gtm_catalog/tiers.yaml`: `battlecard` is already T1 core, and the `customer_conversations_change` trigger plans it at T2. `pitch_deck_datasheet` is a T1 core key with no folder.
- ROADMAP → Backlog, the `battlecard` and `pitch_deck_datasheet` lines this card replaces

## Decisions already made (user, 2026-12-04)
- Primary format per type:

| Asset type | Primary | Formats after this step |
|---|---|---|
| release_notes | html | html, md, json, docx, pdf |
| community_hub_entry | html | html, md, json |
| support_impact_kb | html | html, md, json, docx, **pptx** |
| onboarding_guide | docx | docx, pdf, html, md, json, **pptx** |
| customer_value_positioning | docx | docx, html, md, json, **pptx** |
| enablement_snippet | html | html, md, json, docx |
| changelog | md | md, html, json |
| tier_classification | html | html, md, json, docx |
| internal_launch_video | mp4 | mp4, srt, pptx, html, md, json |
| **battlecard** (new) | pptx | pptx, html, md, json |
| **pitch_deck** (new) | pptx | pptx, html, md, json |

- `battlecard`: internal (sellers), family `battlecard`, gate `solution_asset_plan`, approver `pmm`. T1 core, plus the existing T2 `customer_conversations_change` trigger (T2 is **not** core). **No `depends_on`.**
- `pitch_deck`: internal (seller-facing), family `deck`, gate `solution_asset_plan`, approver `pmm`. T1 core only. **No `depends_on`.** It replaces the `pitch_deck_datasheet` key. The datasheet is a separate future type (backlog).
- Both new types override the backlog note "every T1 asset sets `depends_on: [customer_value_positioning]`". Reason: positioning is core at T1 only, and a T2 battlecard must not depend on it.
- The battlecard draws competitor facts from new context keys (below). S13c and S13d fill them.

## Procedure
1. Add `primary_format: str` to `AssetTypeSpec`. Validator rules: it is in `formats`; every format is one the backend knows (`html`, `md`, `json`, `docx`, `pptx`, `pdf`, `mp4`, `srt`; a code constant like `KNOWN_FAMILIES`, not taxonomy); an error otherwise. Show it in `gtm catalog show` and the catalog API/page if the spec is already surfaced there (regenerate the OpenAPI client if so).
2. Set `primary_format` and the formats above on the nine existing specs.
3. Rename `pitch_deck_datasheet` to `pitch_deck` in `tiers.yaml`. Update the comment blocks that mention the pairing.
4. Add context keys to `context_keys.yaml`: `solution.competitors` (list), `solution.differentiators` (list), `solution.objections` (list). Sources `[document, note, qa]` for now. S13c adds the shared profile as a source.
5. Run `/add-asset-type battlecard` and `/add-asset-type pitch_deck` with the decisions above. `required_context` for the battlecard: `solution.description`, `solution.customer_value`, `solution.competitors`, `solution.differentiators` (objections optional). For the deck: `solution.description`, `solution.customer_value`, `solution.capabilities`, `solution.target_audience`. Mark both as `TODO(confirm)` in the spec where inferred: slide structure, length, required context.
6. Rubrics: internal types need grounding and brand/terminology criteria. Battlecard rubric: competitor claims must cite facts and carry no unsourced comparison. Deck rubric: one message per slide, speaker notes, no claim without a fact.
7. Update ROADMAP Backlog: remove or rewrite the `battlecard` and `pitch_deck_datasheet` lines (done by this card), and add "define asset type `datasheet`: T1, external, family `generic_doc`, PDF primary".
8. `uv run gtm catalog validate`. Warnings left should be only the not-yet-defined types and missing gold examples.

## Acceptance criteria
- [x] Every spec has a `primary_format` that is in its `formats`. The validator rejects one that isn't, and an unknown format.
- [x] The three PPTX additions are present, and the table above matches the specs.
- [x] `battlecard` and `pitch_deck` exist, validate, and match the decisions. The planner (S32) plans `battlecard` at T1 and, with the trigger fact set, at T2, and plans `pitch_deck` at T1 only. **Met as far as S32 goes** (both are in the T1 plan, the T2 battlecard is offered by its trigger, the deck is T1 only); drafting them waits for S34b and planning the T2 battlecard from its fact for S32b. See Notes.
- [x] No `pitch_deck_datasheet` key remains in `tiers.yaml` or the backlog.
- [x] The three competitor context keys exist with labels and descriptions.
- [x] Tests: the validator rule, and a real-catalog test that every spec's primary format is in its formats.
- [ ] The user has signed off (PROGRESS).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd backend && uv run gtm catalog validate && uv run gtm catalog show
```

## Out of scope
- Rendering any format (S39, S40, S42). Drafting the new families (S34b).
- The competitor profile and research (S13c, S13d). The datasheet type.

## Notes
- **Planner criterion, as far as S32 goes.** S32 plans core assets only; a triggered asset is listed as `available_later`. So the card's "with the trigger fact set, at T2" is covered only as far as the T2 battlecard being offered by its trigger (`When needed: Customer conversations change.`). Planning it once the fact is set is S32b. At T1 both new types are listed as `family_not_supported` until S34b adds their writer schemas (`test_planner.py::test_the_battlecard_is_core_at_t1_...`). An older planner test assumed every defined real asset was plannable; it now says "plannable only when the family has a schema".
- **`primary_format` is required**, so the 5 `catalog_min` specs and the 11 demo-catalog specs got one too (md for `catalog_min`; html for the demo, mp4 for its two video types). `validate()` now needs `formats=` as a keyword (no default, so a caller can't skip the check silently); `KNOWN_FORMATS` sits in `catalog/families.py` beside `KNOWN_FAMILIES`.
- **Surfaced in the catalog API and page only.** `gtm catalog show` prints no specs, so it shows nothing new. The asset-type sheet shows "Primary format" and "Other formats". `openapi.json` and `schema.d.ts` are regenerated.
- **For the user's review (all `TODO(confirm)`):** the structure of the battlecard and of the deck (the sources give no template; the two pitch decks in `sources/` could show the real one), the required-context lists, and lengths. **One conflict to decide:** the lifecycle document's role table lists battlecards under Sales Enablement (co-review with Product Enablement), while the card's decision is `pmm`. The spec follows the card and records the question. The three competitor context keys and their descriptions are also mine.
- Old `pitch_deck_datasheet` mentions remain only in history (PROGRESS, the S11 and S13 cards). The ROADMAP backlog already carried the `datasheet` line from the 2026-12-04 re-plan.
- The first full `npm run test` run had 1 failing test I did not capture; two re-runs were 196/196 and `CatalogPage.test.tsx` passed 4 of 4 alone. Treated as a flake, not attributed.
