# S34b: Writer schemas for the battlecard and deck families

Status: done (2026-12-04; the user's review of the structures and of the two real drafts is open, see Notes)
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
- [x] Both families draft with `MockLLM` and store a draft the viewer (S38) can show.
- [x] A claim with a fact ID missing from the snapshot fails the check.
- [x] Schemas contain no company or product names and no brand terms.
- [x] The draft viewer shows a deck or battlecard draft as readable structured text (full visual rendering is S40).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd backend && uv run gtm solution generate <id> --asset pitch_deck --print
```

## Out of scope
- PPTX output (S40). Chart and diagram rendering (S39b). Judges (S35).

## Notes
- **Built (2026-12-04).**
  - `domain/drafting.py`: `BattlecardDraft` (overview, competitor blocks, `where_we_win` / `where_we_lose` as `Comparison` naming the competitor, objections with an answer or a `check_with` role, proof points, talk track, missing inputs) and `DeckDraft` (slides with a message `title: Claim`, `layout` from the closed set, body, nullable `chart` / `diagram` as structured data with `fact_ids` on every value, node and edge, speaker notes).
  - `iter_cited` generalises the grounding walk to every part with `fact_ids`. `domain/checks.py` `check_structure` (`slide_without_message`, `comparison_without_competitor_fact`) is stored as `checks["structure"]` for these two families only, counted in the audit as `structure_findings`, printed by the CLI, and shown as a "Structure" badge and list in the draft viewer (`lib/checks.ts`, `DraftViewer.tsx`; no API change).
- **Real Bedrock runs**, approved by the user in this session: 2 calls on a migrated copy of the S34 checkpoint database (`storage/s34b.db`; `checkpoint2.db` untouched). Solution "AI Proactive Outreach", T1, 91 facts (57 of them from the competitor profile).
  - `pitch_deck` (Sonnet 5.5): input 2,205, output 5,168, cache write 28,436, cache read 0 tokens.
    - Grounding, brand and structure OK, 16 facts cited.
    - 9 slides (title, three message, four bullets, closing), with no chart or diagram: the facts hold no numbers.
    - Dates, EU availability and WhatsApp stay provisional; pricing, legal and consent are routed to missing inputs. Slide titles are in title case, which `brand/voice.md` asks for in headlines.
  - `battlecard`: input 2,522, output 3,794, cache write 27,760, cache read 0 tokens.
    - Grounding, brand and structure OK, 18 facts cited.
    - **The model took its competitors from the solution's own source, not from the 57 profile facts.** The synthetic demo PRD names three invented competitors as "most often met in deals" (`F:aha.competitors`).
    - So "where we differ" and "where they may win" are empty, and the gaps are asked as missing inputs. That is correct for this input. The comparison sections need a real solution before they can be judged (S43).
  - For the user's review: `storage/s34b-pitch_deck.md` and `storage/s34b-battlecard.md`, re-rendered with the fixed renderer, plus the CLI printouts `storage/s34b-*.txt`.
- **Deviations.**
  - The battlecard fields follow the S13b prompt's sections as well as this card's list. Proof points and the talk track are kept; "questions to ask the customer" is the talk track, and "what we cannot say yet" is `missing_inputs`.
  - Slides have no "visual note" field. The chart and diagram slots replace it, because this card allows only `layout` as a presentational field.
  - The comparison rule applies only to the battlecard's `Comparison` parts. A deck `comparison` slide is a before-and-after, because the pitch-deck prompt leaves competitor comparisons to the battlecard.
  - A `title` slide is exempt from the message rule: the prompt lets it hold just the solution's name. This came from the review.
  - The viewer change in `frontend/` was outside the file list. It was added so the new check is visible.
  - Fixed after the real run: inside a line (compared on, tests, slide titles, speaker notes) a claim's leading `- ` is dropped, and several answer claims render as a list.
- **For the user's review.**
  - The two structures above.
  - Drop the "visual note" line from `pitch_deck/prompt.md`, or add the field?
  - Is `MIN_MESSAGE_WORDS = 3` the right test for "a title that is a label"?
- **Follow-ups.**
  - No cache read across families. The output schema is part of the cached prefix (the two prefixes differ in size), so only assets of the same family share it. Measure it at S43.
  - S39b should reconcile the chart and diagram kinds (`bar|line|pie` and `flow|hierarchy|cycle` here; the S39b card names others) instead of adding parallel models. It should also check that an edge's `source` and `target` are node IDs, and that `layout` matches the `chart` and `diagram` slots.
  - The competitor-fact set is too broad. It is any fact filed under a context key the profile can feed, and those include `solution.differentiators` and `solution.objections`, so a solution's own differentiator fact satisfies the comparison rule. If the review shows that is too loose, narrow it to profile keypaths and `solution.competitors`.
