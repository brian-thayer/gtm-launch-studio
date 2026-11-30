# S13: Define the user's asset types

Status: done
Milestone: M2
Depends on: S11 (for gates, tiers, triggers and the asset checklist in its Notes), S12 recommended
Human in the loop: **yes**. The user provides asset descriptions or templates anywhere under `gtm_catalog/sources/` (the release-collateral proposal already names the core and when-needed collateral per tier), chooses the MVP subset, and reviews each spec, prompt and rubric.
Size budget: data only. A new schema family needs code; stop and propose it instead.

## Goal
Each asset type the user's framework requires has a folder under `gtm_catalog/asset_types/<key>/` with `spec.yaml`, `prompt.md` and `rubric.md`. The MVP set is the foundation assets (a GTM brief or equivalent, and the tier classification) plus about 6 core types the user picks. The rest are recorded as follow-ups.

## Why it matters
These files define what the system can produce and how each output is judged.

## Read first
- `gtm_catalog/CLAUDE.md`, `.claude/skills/add-asset-type/SKILL.md`, `.claude/agents/catalog-author.md`
- `gtm_catalog/lifecycle.yaml`, `tiers.yaml`, `context_keys.yaml`, `brand/`
- `backend/src/gtm_studio/catalog/families.py`: the supported families
- The S11 Notes: every asset key referenced by `core`, `optional` and `triggers`, with the gate the user named for each
- `docs/adr/0005-catalog-requirement-model.md`: the gate lives in `spec.yaml`, not in `tiers.yaml`

## Procedure
1. List every asset key referenced in `tiers.yaml` (`core`, `optional`, `triggers`). The source asks for "one clear asset where possible" (talk track, objections and sales guidance combined into one play), so confirm with the user where several named items become one asset type. Use AskUserQuestion to have the user pick the MVP set: foundation assets plus about 6, ideally covering at least two gates, both audiences, and one launch-video type if videos are wanted at release.
2. Agree with the user on which asset **decides the tier** (`decides: tier`) and which assets are `foundation`, meaning they must be approved before anything downstream generates.
3. Run `/add-asset-type <key>` for each MVP asset. Add any new context keys to `context_keys.yaml`.
4. If an asset needs an output structure no family supports, stop. Write a proposal in Notes (fields, rendering needs) for the M2 review to turn into a code step.
5. Run `uv run gtm catalog validate`. The only warnings left should be non-MVP assets not defined yet and missing gold examples (S14).
6. Review with the user: a table of each spec's key fields, and each rubric's criteria.

## Acceptance criteria
- [ ] The MVP asset types exist and validate, and `uv run gtm catalog show` lists none of them as undefined. Exactly one has `decides: tier`, and the foundation assets are agreed.
- [ ] Every `required_context` key exists in `context_keys.yaml`, with a label and description.
- [ ] Every external-audience rubric includes grounding, brand/terminology and compliance criteria.
- [ ] Non-MVP assets are listed in `ROADMAP.md` → Backlog as "define asset type <key>".
- [ ] The user has signed off (recorded in PROGRESS).

## Verification
```bash
cd backend && uv run gtm catalog validate && uv run gtm catalog show
```

## Out of scope
- Gold examples (S14).
- Output schemas and renderers per family (S34, S39).

## Notes

### What S13 did (2026-11-30)
Nine asset types, from the proposal, the lifecycle document and the user's published release notes. The user answered with AskUserQuestion in three rounds and signed off on the result.

**The user's answers (2026-11-30)**
- **Foundation:** `tier_classification` (family `classification`) is foundation and the one asset with `decides: tier`. `customer_value_positioning` (the T1 "Customer value + positioning") is the other foundation asset: it stands in for a GTM brief, so no asset the sources don't name was added for that. Foundation applies at T1 only for the positioning; every tier gets `tier_classification`, because it sits in T3's core and the tiers inherit.
- **MVP set:** "Complete T3 and T2": `release_notes`, `changelog`, `enablement_snippet`, `community_hub_entry`, plus `support_impact_kb` (G1) and `onboarding_guide` (G4, trigger `workflow_change`). With the two foundation assets and the video below, that is nine types, covering G1 and G4, both audiences and three families (`classification`, `generic_doc`, `launch_video`; `battlecard` and `email_set` wait for the T1 field assets).
- **Merges (all accepted):** T2's "Battlecard / FAQ" is the T1 `battlecard`; T3's "KB" is `support_impact_kb`, and "behavior changes" and "support changes" stay one fact; `release_notes` is one type at every tier (shorter at T3); `customer_notice` (G4, any tier) stays separate from T1's `customer_email` (G1). The other paired items and the "or" lists stay single keys until they are defined.
- **Audiences:** `changelog` is **internal**; `support_impact_kb` is **external** (customer-readable KB guidance at every tier).
- **Video:** `internal_launch_video` (internal, family `launch_video`, G1, `depends_on: [customer_value_positioning]`) is **optional at T1**. It is the user's addition; the sources name no video.
- **Approvers:** the Product Manager alone approves `tier_classification` (the G1 default). The user accepted every inferred approver (`customer_value_positioning` and `community_hub_entry`: pmm; `enablement_snippet` and `internal_launch_video`: product_enablement; `support_impact_kb`: support; `release_notes` and `changelog`: the gate's, product).
- **`onboarding_guide`:** Enablement creates it and the whole group of teams that use it must sign it off. **The catalog can't express "all of": see the gap below.**

**Review.** `code-reviewer`: PASS WITH NITS, no blockers. Applied: the trigger list removed from the `tier_classification` prompt (it copied `tiers.yaml`), the heading rule written into `gtm_catalog/CLAUDE.md` and `backend/CLAUDE.md`, the `battlecard` gate question added to the backlog, the narrower header comment in `tiers.yaml`.

**Files.** `gtm_catalog/asset_types/<key>/{spec.yaml,prompt.md,rubric.md}` for the nine keys; nine new keys in `context_keys.yaml` (`solution.problem_statement`, `customer_value`, `what_changes`, `capabilities`, `customer_actions`, `prerequisites`, `availability_status`, `support_impact`, `demo_flow`); `tiers.yaml` (`tier_classification` in T3 core, `internal_launch_video` as T1 optional, and the "S13 decides" comments replaced by the answers); two tests in `backend/tests/service/test_real_catalog.py`; the 17 left-out assets in the ROADMAP backlog.

**Deviations**
- The card says "data only". I also added two small, taxonomy-free tests to `test_real_catalog.py`: one asset decides the tier and every tier plans it, and every rubric has a grounding criterion (an external one also has brand and terminology, and compliance). They pin two decisions that a later edit could break silently.
- `tiers.yaml` and `context_keys.yaml` changed as well as `asset_types/`. The card's procedure and S11's Notes (item 8) call for both.
- No `route` is set in any spec (the default `writer` applies): `config/models.yaml` doesn't exist yet. Effort: `high` for the two foundation types, `low` for the changelog, `medium` for the rest. These are starting points for S45's evals.

**GAP (needs a decision at the M2 review)**
- **`onboarding_guide` is weaker than the user's rule.** The user wants the entire group to sign it off. The catalog only has any-one-of approver lists, so `approver_roles` is unset and any one of product, support or cs can approve it alone. It is the first concrete case for the co-approver item in the ROADMAP backlog (S11 follow-up). Which Enablement team creates it (Product or Sales) is also unrecorded, because the spec has no owner field.

**Open `TODO(confirm)` (11 new markers, all in the files)**
1. `support_impact_kb`: now external, so the internal "how Support handles it" half has no asset. Is a separate internal support brief needed?
2. Lengths: `changelog` ("concise"), `enablement_snippet` ("short") and `internal_launch_video` have no word limit or duration, because the sources give none.
3. Structures inferred, with no template in the sources: `customer_value_positioning`, `community_hub_entry`, `support_impact_kb`, `onboarding_guide`, `internal_launch_video`, and the compact T3 depth of `release_notes`.
4. `context_keys.yaml`: the nine keys' names, types and descriptions are mine.

**Follow-ups**
- Define the 17 left-out assets (ROADMAP → Backlog). Every T1 asset sets `depends_on: [customer_value_positioning]`.
- S14 gold examples: `sources/26SEP_APPs_Release_Notes_2026_3_R2.pdf` fits `release_notes` (its per-feature entries are the model for the structure). `sources/26.3 Release Blog.pdf` is a published announcement and matches none of the nine, so it fits `customer_email`, `press_analyst_content` or `pitch_deck_datasheet` once those exist.
- Prompt assembly (S34 and S35) must strip HTML comments from `prompt.md` and `rubric.md`, or the `TODO(confirm)` and `source:` comments go to the model. The demo catalog's prompts already carry them.
- The "Depth by tier" sections in `release_notes/prompt.md` and `support_impact_kb/prompt.md` only work if prompt assembly passes the solution's confirmed tier to the model.
- `battlecard`'s gate (G1) was assumed in S11 and never asked (S11 question 9). The ROADMAP backlog line for it says to confirm.
- The `add-asset-type` skill still says only "brand/terminology and compliance" for external rubrics. The exact headings are now in `gtm_catalog/CLAUDE.md` (authoring rule 7); the skill file is harness config and was not edited.
- The gate-by-gate dev users are unchanged: S13 added no role.
