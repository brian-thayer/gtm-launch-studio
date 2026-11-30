# S11: Ingest the user's tier framework and lifecycle

Status: done
Milestone: M2
Depends on: S10b (S15 recommended, so the result can be checked on the Catalog page)
Human in the loop: **yes**.
- The user provides the tier framework and lifecycle material anywhere under `gtm_catalog/sources/`. Subfolders are optional.
- **Already present:** a release-collateral proposal that defines the tiers, core / when-needed / optional collateral and GA-relative timing.
- **Still missing:** the lifecycle gates and the approver role for each gate. The user supplies a document, or answers the questions in step 2.
- The user also answers the clarifying questions and signs off.
Size budget: data and docs only. A schema gap means stopping (step 8), not changing code.

## Goal
`gtm_catalog/lifecycle.yaml`, `tiers.yaml` and `context_keys.yaml` faithfully encode the company's real gates, approver roles, launch tiers, triggered and optional collateral, and timing. Every inference is confirmed by the user.

## Why it matters
Tier-aligned generation, the product's core promise, is only as good as this mapping. It replaces the synthetic 8-gate, 3-tier demo taxonomy.

## Read first
- `docs/adr/0005-catalog-requirement-model.md`: how core, optional, triggers and timing are modelled, and why.
- `gtm_catalog/CLAUDE.md`, `.claude/agents/catalog-author.md` (including how to read PDFs here), `.claude/skills/ingest-tier-framework/SKILL.md`.
- `backend/src/gtm_studio/domain/catalog.py`: the schema.
- `fixtures/demo/catalog/lifecycle.yaml` and `tiers.yaml`: shape examples only. **Don't copy their content.**

## Procedure
1. Inventory every file under `gtm_catalog/sources/` (recursively). Say which ones are tier, lifecycle, brand, asset-list or example material. If there is no tier material, stop and ask.
2. Run `/ingest-tier-framework`. It asks structural questions with AskUserQuestion, then writes the files with `# source:` comments and `TODO(confirm)` markers. Questions this material is known to leave open:
   - What are the lifecycle gates, in order, and who approves each one? The proposal says timing "is planning context, not an approval gate". So ask whether approvals happen at GTM gates (for example "brief approved", "launch-ready") or at product milestones (Beta, GA).
   - At which gate is each core asset due? This becomes each asset's `gate` in S13; record the answers in Notes.
   - Which context fact answers each when-needed trigger? Is it a yes/no fact from Aha! or a document, or does a person always decide?
   - Is timing the same for every tier, or only for the top tier?
3. Write `lifecycle.yaml`: roles (snake_case keys, never `admin` or `viewer`), gates and `approved_gate_values`.
4. Write `tiers.yaml`:
   - `inherits_lower`;
   - for each tier: `core`, `optional`, `examples`, `criteria` and `timing`;
   - `triggers` for the when-needed modules.

   Asset keys follow the source's own names (snake_case). They won't have folders until S13; that's expected.
5. Write `context_keys.yaml`:
   - the facts the tier criteria depend on;
   - one **boolean** key per trigger that a fact can answer;
   - the **date** key the timing is anchored on (for example the target GA date).

   Each key needs a label, a description, a type and its allowed sources. More keys are added in S13.
6. If S12 hasn't run, add placeholder `brand/` files so the loader passes: one-line files marked `TODO(confirm): replaced in S12`.
7. Run `uv run gtm catalog validate` (from `backend/`). Undefined-asset warnings are expected until S13. Then go through every `TODO(confirm)` with the user. Resolve each one, or record the user's explicit "accept as is".
8. **If the framework doesn't fit the schema, stop.** For example: tiers that vary by product line, one asset due at different gates for different tiers, conditional approvers, or a trigger with "pick one of these assets" semantics. Propose a schema change as a mini step card (`S11a`) instead of force-fitting the data.
9. Align `config/dev_users.yaml`: keep the admin and the viewer, and give one dev user per real approver role, with neutral demo names. Run `uv run gtm seed dev-users` and check that its catalog warning is gone.

## Acceptance criteria
- [ ] `lifecycle.yaml`, `tiers.yaml` and `context_keys.yaml` load and validate with no errors.
- [ ] Every block carries a `# source:` comment (a file and page, or "user answer, <date>"). The user has resolved or explicitly accepted every `TODO(confirm)`.
- [ ] `gtm catalog show` output (matrix, triggers, timing) is pasted into `PROGRESS.md` with "Reviewed by the user on <date>".
- [ ] This card's Notes hold the input checklist for S13: every asset key referenced by `core`, `optional` and `triggers`, with the gate the user named for it.
- [ ] `scripts/dev.ps1` now picks `gtm_catalog` by itself (because `lifecycle.yaml` exists), and the dev users match its roles.

## Verification
```bash
cd backend && uv run gtm catalog validate && uv run gtm catalog show
uv run gtm seed dev-users
git status --short ../gtm_catalog/   # nothing under sources/ except README.md
```

## Out of scope
- Brand files (S12).
- Asset-type folders (S13).
- How the planner applies triggers and optional assets (S32).

## Notes
- **From S15:** `config/dev_users.yaml` has one dev user per *demo*-catalog role (pmm, product, cs, support, launch_owner), and `tests/service/test_demo_catalog.py::test_the_dev_users_hold_exactly_the_demo_catalogs_roles` keeps them in step. When this step defines the real roles, re-align the dev users and that test (e2e still runs on the demo catalog, so keep a user for each demo role too, or point e2e at the real catalog).

### What S11 did (2026-11-30)
Sources: `Customer First Release Collateral Proposal.pdf` (tiers, core / when-needed, timing) and `GTM Launch Studio POC Lifecycle Gates.md` (gates G0 to G6, 12 approver functions, triggers). The user answered the structural questions with AskUserQuestion and signed off on the result.

**The user's answers (2026-11-30)**
- Gate meaning: core assets get gate G1 (`solution_asset_plan`); triggered early-access modules get G4 (`early_access_readiness`). A second round settled the rest: `team_heads_up` at G1, the four commercial and broad-audience trigger assets at G4, and `support_impact_kb` at G1 at every tier (so no per-tier gate, and no `S11a`). The approver of an asset comes from its own `approver_roles` in S13, else its gate's.
- Co-approvers and claim-triggered reviewers (Legal, Security, Finance and others) are **not encoded**: the catalog says which roles may approve (any one is enough). See the follow-ups.
- Where the sources list alternatives ("quick start, onboarding guide, or implementation instructions"), a trigger lists one asset named for the job.
- Gate approvers: the "broader reviewer set" (the lines marked inferred in `lifecycle.yaml` were accepted for the POC).
- Classification (the "proposed split"): tiers are cumulative (`inherits_lower: true`); "where used" and "relevant" are notes, not conditions; battlecard at T2 and support impact / KB at T2 and T3 are tier-specific triggers; partner enablement is the any-tier partner trigger; the webinar and press / analyst content are one trigger that a person decides (no fact); the team heads-up is optional at T3.
- Trigger facts: eight yes/no (boolean) keys under `solution.*`, sources `document`, `note`, `qa` (not Aha!, whose fields aren't known). T3 timing is due `-7` with no plan start.
- Roles: support, `cs` and `professional_services` are three roles; the other keys are `product`, `engineering_lead`, `pmm`, `product_enablement`, `sales_enablement`, `legal_privacy_compliance`, `security`, `finance_pricing`, `sales_leadership_revops`, `channel_partner`, `brand_comms` (14 in all).
- Every `TODO(confirm)` in `lifecycle.yaml`, `tiers.yaml` and `context_keys.yaml` was resolved or accepted. The five left are the brand placeholders S12 replaces.

**Input checklist for S13: every asset key and the gate to give it** (the matrix on the Catalog page is empty until these exist). Keys are the sources' names; none has a folder yet.

| Asset key | Where it is named | Gate (from the user's answer) |
|---|---|---|
| `release_notes`, `changelog` | T3 core (T1 and T2 inherit) | `solution_asset_plan` (G1) |
| `enablement_snippet`, `community_hub_entry` | T2 core | G1 |
| `customer_value_positioning`, `sales_play`, `battlecard`, `se_demo`, `internal_briefing_training`, `support_impact_kb`, `cs_impact`, `pitch_deck_datasheet`, `product_page`, `customer_email` | T1 core | G1 |
| `team_heads_up` | T3 optional | G1 (user answer, 2026-11-30, second round) |
| `onboarding_guide`, `technical_guide`, `service_delivery_guide`, `partner_enablement`, `customer_notice` | triggers `workflow_change`, `technical_surface_affected`, `professional_services_in_offer`, `partner_involved`, `customers_must_discover_or_act` | `early_access_readiness` (G4) |
| `pricing_service_description`, `deal_guidance`, `press_analyst_content`, `webinar` | triggers `commercial_terms_change`, `broad_audience_justified` | G4 (user answer, 2026-11-30, second round: "optional G1, triggered G4") |
| `battlecard` (also trigger `customer_conversations_change`, T2) | T1 core | G1 |
| `support_impact_kb` (also trigger `behavior_or_support_change`, T2 and T3) | T1 core | G1 at every tier (user answer, 2026-11-30, second round). It is drafted at G1 whenever its trigger applies at T2 or T3 |

Questions S13 must settle with the user (their TODO markers were accepted as working names):
1. Are the paired items one asset each: `internal_briefing_training`, `pitch_deck_datasheet` (the product page is separate), `support_impact_kb`?
2. Is the changelog internal (T3 lists it so) or external (T2 lists it so)?
3. Is `release_notes` one type at every tier (the T3 "entry", the T2 and T1 "release notes")?
4. Is T2's "Battlecard / FAQ" the same type as T1's battlecard?
5. Is T3's "KB" the same type as "Support impact / KB"? Are "behavior changes" and "support changes" one fact?
6. Do `customer_notice` (trigger) and `customer_email` (T1 core) merge? Are `pricing_service_description` and `deal_guidance` two assets? (If an asset is merged away, its gate row above goes with it.)
7. Each "or" list in the sources (quick start / onboarding guide / implementation instructions; technical guide / security information; SOW / implementation plan / service guidance; in-app notice / email; press / analyst content / webinar): one type with formats, or several types?
8. **Foundation and tier-decider assets are missing from `tiers.yaml`.** The sources name no GTM brief and no tier-classification asset (the tier is a human decision at G1). When S13 adds them (`decides: tier`, `foundation`), list them in a tier's `core` (T3, so every tier inherits them), or the validator warns "in no tier and no trigger".
9. Confirm the gate of `battlecard`: it is core at T1 (G1) and triggered at T2, the same shape as `support_impact_kb`, which the user put at G1 at every tier. G1 is assumed by analogy; it was not asked.
10. Each asset's own `approver_roles` (the accountable approver, from the lifecycle document's "Approval roles" table), since the gate's approvers are mostly the Product Manager.

**Follow-ups (not done here)**
- **Co-approvers and claim-triggered reviewers are not modelled.** The lifecycle document requires co-approvers for mixed assets (PMM and Product Enablement both; Sales Enablement and Product Enablement for field assets) and reviewers added only where an asset makes a relevant claim (Legal, Security, Privacy, Finance / Pricing, Support, CS, PS, RevOps, Channel, Communications). The catalog has any-one-of approver lists only. The user chose to record this rather than stop. Decide at the M2 review whether it becomes a schema step or lives in the review state machine (S36), and plan the G5 "all selected assets approved" readiness check (S32 / S36).
- `approved_gate_values` is `["Approved"]`, a stand-in from the old POC. S17 and S19 map the real Aha! column and values.
- The lifecycle document lists open governance decisions that the data can't settle: the Launch Tier field name, allowed values and decision-maker; the source-of-truth approver for product claims; Legal, Privacy, Security and regional triggers and SLAs; owners for Support, CS, PS, Finance, Channel and Communications; review SLAs; whether a tier change after generation needs a full or a scoped review. Ratify these before hosting.
- Gate approvers G2, G4, G5 and G6 are inferred (accepted for the POC): ratify with the governance owners.
- `config/dev_users.yaml` now has 16 users: the admin, the viewer and one per catalog role. The demo catalog's `launch_owner` user is retired (ID `...0007` is not reused). A database seeded before S11 still has that user. Seeding next to the demo catalog now prints a warning about the roles it doesn't declare (run `uv run gtm seed dev-users` with `GTM_CATALOG_DIR=fixtures/demo/catalog` to see it), and no dev user can approve the demo catalog's `launch_owner` gate: e2e signs in only as the admin and the viewer, so nothing needs one, but a later e2e test that approves at that gate must add the user back. Counts in tests follow the file.
- `scripts/dev.ps1` picks `gtm_catalog/` by itself now (its `Test-Path gtm_catalog\lifecycle.yaml` branch). The e2e backend still pins `fixtures/demo/catalog`.
- The Catalog page was not looked at by hand with the real catalog (`tests/service/test_real_catalog.py` starts the app on it and reads `/api/catalog`). To check it: `powershell -File scripts/dev.ps1`, sign in as Avery Admin and open Catalog: the matrix shows "Not defined yet" for every asset until S13.
