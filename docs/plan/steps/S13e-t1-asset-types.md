# S13e: Define five more T1 core asset types

Status: todo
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
- [ ] Five types exist, validate and have a `primary_format`.
- [ ] `uv run gtm catalog show` lists none of them as undefined, and the T1 plan (planner or `gtm solution show`) lists them.
- [ ] No dependency cycles. T2-reachable types don't depend on T1-only types.
- [ ] User sign-off recorded in PROGRESS.

## Verification
```bash
cd backend && uv run gtm catalog validate && uv run gtm catalog show && uv run pytest -q
```

## Out of scope
- `customer_email` (needs the `email_set` family), `team_heads_up` and all other backlog types. Gold examples (S14).

## Notes
