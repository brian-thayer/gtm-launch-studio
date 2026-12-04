# S13e: Define five more T1 core asset types

Status: done
Milestone: MV (added 2026-12-04)
Depends on: S13b (`primary_format` exists)
Human in the loop: **yes**. The user answers the per-type questions and reviews each spec, prompt and rubric.
Size budget: data only, plus tests. Five types is a full session. If a type needs a new family, stop and propose it (see S13's rule).

## Goal
`sales_play`, `product_page`, `se_demo`, `internal_briefing_training` and `cs_impact` each have a folder under `gtm_catalog/asset_types/<key>/`, so a T1 launch has all its core types defined except `customer_email` (not in the MV).

## Why it matters
Without these, a T1 pack is about 7 of 12 core assets and looks sparse. The MV goal is an array of GTM assets by tier.

## Read first
- `gtm_catalog/CLAUDE.md`, `.claude/skills/add-asset-type/SKILL.md`, `.claude/agents/catalog-author.md`
- `docs/plan/steps/S13-define-asset-types.md` (the process, the decisions already made, and the gaps)
- `gtm_catalog/tiers.yaml` (each key is already T1 core) and `gtm_catalog/sources/Customer First Release Collateral Proposal.pdf`, `GTM Launch Studio POC Lifecycle Gates.md`
- ROADMAP → Backlog: the per-type notes (all T1 core, G1)

## Procedure
1. Per type, AskUserQuestion: audience, approver role, primary format, other formats, required context, length, structure. Propose from the sources and mark every inferred item `TODO(confirm)`.
2. Starting points to propose (the user decides):
   - `sales_play`: internal, one play combining talk track, objections and selling guidance (proposal slide 4). Family `generic_doc` unless the user wants slides. Approver probably Sales Enablement or `pmm`.
   - `product_page`: external, primary **HTML**, with a hero, capability blocks and a call to action. `pmm` approves.
   - `se_demo`: internal, demo script from `solution.demo_flow`. Primary DOCX or HTML. `product_enablement`.
   - `internal_briefing_training`: internal, one key for briefing plus training (S11 left it unsplit). Primary PPTX or DOCX. Decide whether to split.
   - `cs_impact`: internal, what changes for Customer Success. Approver `cs`.
3. Every T1 asset sets `depends_on: [customer_value_positioning]` (the backlog rule, still valid for these because they are T1-only). Check each against `tiers.yaml`: a type that also appears at T2 must not depend on it.
4. Run `/add-asset-type <key>` for each. Add context keys to `context_keys.yaml` as needed.
5. External rubrics need the grounding, brand/terminology and compliance headings (`gtm_catalog/CLAUDE.md`, rule 7).
6. `uv run gtm catalog validate`. Warnings left: undefined non-MV types and missing gold examples.
7. Update ROADMAP Backlog: remove the five lines.

## Acceptance criteria
- [x] Five types exist, validate and have a `primary_format`.
- [x] `uv run gtm catalog show` lists none of them as undefined, and the T1 plan (planner or `gtm solution show`) lists them.
- [x] No dependency cycles. T2-reachable types don't depend on T1-only types.
- [x] User sign-off recorded in PROGRESS.

## Verification
```bash
cd backend && uv run gtm catalog validate && uv run gtm catalog show && uv run pytest -q
```

## Out of scope
- `customer_email` (needs the `email_set` family), `team_heads_up` and all other backlog types. Gold examples (S14).

## Notes

### What S13e did (2026-12-04)
Five asset types, each with `spec.yaml`, `prompt.md` and `rubric.md`. The user answered in two rounds of AskUserQuestion and signed off on all five.

**The user's answers (2026-12-04)**
- All five: internal except `product_page` (external), family `generic_doc`, gate G1, T1 core only, `depends_on: [customer_value_positioning]`.
- `sales_play`: Sales Enablement approves, DOCX primary (HTML, MD, JSON also), 1,200 words.
- `product_page`: PMM approves, HTML primary (DOCX, MD, JSON also; the DOCX is a copy deck), 500 words.
- `se_demo`: Product Enablement approves, DOCX primary (HTML, MD, JSON also), 1,000 words. It is a demo script built from `solution.demo_flow`.
- `internal_briefing_training`: **one type, not split** (a decision recorded in `tiers.yaml`). Product Enablement approves, PPTX primary (DOCX, HTML, MD, JSON also), 1,500 words and **at most 10 slides**.
- `cs_impact`: Customer Success approves, DOCX primary (HTML, MD, JSON also), 800 words.
- Lengths: the user took the word limits proposed in the question and added the 10-slide maximum for PPTX.
- No new context keys were needed. Optional keys (`solution.objections`, `solution.prerequisites`, `solution.availability_status`, `solution.demo_flow` for the briefing) are used by the prompts when the snapshot has them and are not in `required_context`.

**Deviations**
- The card says "data only, plus tests". Besides the five folders I edited `tiers.yaml` comments (the header and the split decision) and added two taxonomy-free tests to `test_real_catalog.py`: no asset depends on one its tier doesn't plan (the validator checks cycles, unknown dependencies and gate order but not this card's second acceptance rule), and the five types are defined, T1-only and depend on the positioning brief.
- `test_planner.py::test_an_asset_with_no_folder_is_listed_not_fatal` used `sales_play` as its undefined example. It now uses `customer_email`, the one T1 core key still without a folder.
- The user's ROADMAP edit marking S13b plain "done" was carried into this step's commit (the user's choice), and the user confirmed the S13b sign-off. S13b's card and PROGRESS wording were updated to match.

**Follow-ups**
- **`spec.length` is not read by any code.** Prompt assembly (`domain/prompting.py` `render_asset`) should print it ("at most N words / slides"), and then the sentence repeating each limit in the five prompts can go. Until then the prompts carry the limit. Candidate for S34b or a small S31 follow-up.
- **S40:** the 10-slide limit assumes the PPTX renderer makes one slide per section of a `generic_doc` draft. Check that when S40 builds the mapping, and honour `length.max_slides`.
- `pitch_deck` and `battlecard` still carry a `TODO(confirm)` asking for a `max_slides`. The user's 10-slide target may apply to them. Ask at their next review.
- Co-review: `sales_play`, `se_demo` and `internal_briefing_training` should have Sales Enablement and Product Enablement review together (role table). Same gap as the co-approver item in the ROADMAP backlog.
- `cs_impact` covers only the Customer Success side. Whether Support needs an internal brief is still open (`support_impact_kb` carries the same question).
- `customer_email` (family `email_set`) is now the only T1 core key with no asset type. It stays out of the MV.
- Structures and required context are inferred (the sources give no templates): 13 new `TODO(confirm)` markers across the five folders (the catalog went from 36 to 49). Gold examples are S14.
- Real drafts (Bedrock) of these types are first reviewed at checkpoint 3 (S43). Until then they run only against `MockLLM`.

**Review.** `code-reviewer`: PASS WITH NITS, nothing blocking. Applied: the `cs_impact` TODO moved above `approver_roles`, the card's Notes and statuses filled in, the S13b sign-off recorded in PROGRESS and the ROADMAP.
