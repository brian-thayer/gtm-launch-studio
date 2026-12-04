# S34b: Writer schemas for the battlecard and deck families

Status: todo
Milestone: MV (added 2026-12-04)
Depends on: S34, S13b
Human in the loop: **yes**. The user reviews the slide and section structures and one real draft (approve any Bedrock run).
Size budget: about 400–600 changed lines.

## Goal
The writer can draft `battlecard` and `deck` family assets as structured, grounded output, so a `battlecard` or `pitch_deck` draft exists and every claim cites facts. Rendering to PPTX is S40.

## Why it matters
S34 built only `generic_doc` and `classification`. The two new PPTX-primary types can't be drafted without their family schemas.

## Read first
- `backend/src/gtm_studio/` writer and schemas from S34, `catalog/families.py`
- `docs/plan/steps/S34-writer-checks.md`
- Old POC: `../GTM Operating System/agents/schemas.py`, `agents/writer.py` (battlecard and deck shapes)
- The `battlecard` and `pitch_deck` prompts and rubrics from S13b

## Create / modify
- Pydantic output schemas (domain, pure):
  - `deck`: ordered slides, each with a title, a layout hint from a small closed set (`title`, `message`, `bullets`, `comparison`, `chart`, `diagram`, `closing`), body items, speaker notes. Every claim item carries `fact_ids`.
  - `battlecard`: sections for the overview, where we win, where we lose, competitor profile blocks, objections with answers, proof points and talk track. Every claim carries `fact_ids`.
  - Chart and diagram slots are structured data (kind, series or nodes, all values with `fact_ids`), not images. S39b renders them.
- Writer: select the schema by family. Same checks as S34 (fact IDs exist in the snapshot, terminology, banned claims), plus: no slide without a message, no comparison claim without a competitor fact.
- Keep layout and visual styling out of the schema. The layout hint is the only presentational field.
- `gtm solution generate <id> --asset battlecard|pitch_deck --print` works with `MockLLM`.
- Tests with `MockLLM`: schema validation, grounding failures caught, stable fact IDs.

## Acceptance criteria
- [ ] Both families draft with `MockLLM` and store a draft the viewer (S38) can show.
- [ ] A claim with a fact ID missing from the snapshot fails the check.
- [ ] Schemas contain no company or product names and no brand terms.
- [ ] The draft viewer shows a deck or battlecard draft as readable structured text (full visual rendering is S40).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd backend && uv run gtm solution generate <id> --asset pitch_deck --print
```

## Out of scope
- PPTX output (S40). Chart and diagram rendering (S39b). Judges (S35).

## Notes
