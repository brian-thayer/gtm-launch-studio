# S46f: Two approver roles: PMM and Enablement (ADR-0012)

Status: done
Milestone: ML
Depends on: S46a
Human in the loop: no (the mapping is the user's, 2026-12-16, in `docs/adr/0012-two-working-roles.md`; the gate lists are derived from it, so show them in the report)
Size budget: about 500-700 changed lines, mostly YAML and test fixtures, one session. If the tests need a second session, split at the backend and the e2e.

## Goal
The real catalog, the demo catalog, the dev users and every test use two approver roles, `pmm` and `enablement`, plus `admin`. A PMM approves what Product used to approve and sets the tier. Enablement approves the enablement, sales, support and CS assets. Nothing in code names a role (invariant 7).

## Why it matters
Checkpoint L2: only PMM and Enablement use the app. The 14-role model made the board, the review screens and the demo users confusing, and no one could say which role should review what.

## Read first
- `docs/adr/0012-two-working-roles.md` (the mapping and the gate lists).
- `gtm_catalog/lifecycle.yaml` (the `roles:` block, every gate's `approver_roles` and their comments) and every `gtm_catalog/asset_types/*/spec.yaml` that sets `approver_roles` or says it uses its gate's.
- `fixtures/demo/catalog/` (its `lifecycle.yaml` roles `pmm`, `product`, `cs`, `support`, `launch_owner`, and the asset specs).
- `config/dev_users.yaml`, `config/demo_launch.yaml`, `config/oidc_roles.example.yaml`.
- `backend/CLAUDE.md` ("Review and approval", "Identity", the test fixtures paragraph) and `gtm_catalog/CLAUDE.md`.
- Tests that name a role: `tests/service/test_real_catalog.py` (one dev user per catalog role), `test_review_real_catalog.py`, `test_demo_catalog.py`, `test_demo_launch.py`, `test_reviews*.py`, `test_board*.py`, the `catalog_min` and `dev_role_catalog_dir` fixtures in `conftest.py`, and `frontend/e2e/review.spec.ts` and `launch-team.spec.ts`.

## Create / modify
- **Real catalog.** `roles:` becomes `pmm` and `enablement` (labels "Product Marketing (PMM)" and "Enablement"). Every `approver_roles` (gate and asset) follows the ADR's table, and the comments that cite the source document say the change is the user's decision of 2026-12-16 (ADR-0012). Run `uv run gtm catalog validate --strict` (no new errors, and the `TODO(confirm)` count unchanged).
- **Demo catalog.** The same two roles. Its assets are mapped so that the e2e story still has an asset each role may approve and one it may not: the GTM Brief stays PMM, and the Capability Summary (today `product`) becomes `enablement`. `launch_owner` goes (it was the demo's stand-in for the channel owner).
- **Test catalogs.** `catalog_min` and `dev_role_catalog_dir` use `pmm` and `enablement` where they used `pmm`, `product` and `product_enablement` (the `role_a`/`role_b` roles are fixtures for catalog tests and can stay).
- **Dev users.** `config/dev_users.yaml` keeps Avery (admin), Priya (`pmm`) and Peyton (`enablement`, renamed "Peyton Enablement") and drops the other approver users. The login page and `seed dev-users` follow. A dev user that is no longer in the file is **deactivated** by `gtm seed dev-users` (audited as `user.updated`; it can't sign in, its history stays), so an existing database doesn't keep offering them. (Val Viewer stays until S46g.)
- **Demo story.** `config/demo_launch.yaml`: the team is Priya (importer) and Peyton. The tier setter is still the first person who may set one (now Priya). Update the tests and the README's description.
- **Tests.** Every test that signed in as Pat, Casey, Sam, Eli, Sasha, Parker, Logan, Sidney, Finley or Reese, or used the keys `product`, `product_enablement`, `sales_enablement`, `support`, `cs` and the other removed roles, uses `pmm` or `enablement`. The old claims become: PMM sets a tier and approves a battlecard; Enablement can't approve a battlecard, can't set a tier and approves the sales play. `test_real_catalog` keeps its "one dev user per catalog role" rule.
- **e2e.** `review.spec.ts` and `launch-team.spec.ts`: Priya (PMM) approves PMM assets; Peyton (Enablement) is refused on the GTM Brief ("Only Product marketing can approve this asset.") and approves the Capability Summary; Val still reads.
- **Docs.** README and `docs/running-the-app.md` (who to sign in as), the three CLAUDE.md files, `docs/production-readiness.md` (the role row), `config/oidc_roles.example.yaml` (the example groups), and the S36 card's Notes (a line that ADR-0012 changed the roles).

## Interfaces and contracts
No API change. The catalog's `roles` and every `approver_roles` use only `pmm` and `enablement`; `admin` and `viewer` are still system roles (S46g removes `viewer`).

## Acceptance criteria
- [ ] `gtm catalog validate --strict` on the real catalog and on `fixtures/demo/catalog` passes, and both declare exactly `pmm` and `enablement`.
- [ ] On the real catalog PMM can approve the pitch deck, release notes, changelog and tier classification and set a tier; Enablement can approve the SE demo, sales play, support impact KB and CS impact and can't set a tier or approve the pitch deck; admin can approve nothing.
- [ ] `config/dev_users.yaml` has one dev user per catalog role plus the admin and Val, and `gtm seed dev-users` deactivates a user that left the file.
- [ ] The seeded demo story still runs on both catalogs (`gtm seed demo-launch`, twice, and `--draft`).
- [ ] The e2e specs pass with PMM and Enablement.
- [ ] No removed role key is left in `src/`, tests, config, docs or the catalog, apart from the ADR and history records (PROGRESS, earlier cards' Notes).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm catalog validate --strict
uv run gtm catalog validate --path ../fixtures/demo/catalog
cd ../frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
Check the ports first (the e2e adopts an API already on 8000 and writes into its database). To see it by hand: `uv run gtm seed dev-users` and `uv run gtm seed demo-launch` on a copy of the dev database.

## Out of scope
- The `viewer` system role (S46g).
- Launch roles (owner, member), per-asset assignment and co-approvers.
- Changing which asset types exist or which tier needs which asset.
- Editing the source documents in `gtm_catalog/sources/`.

## Notes
Done 2026-12-16. The gate approvers come from ADR-0012's mapping (the user's, 2026-12-16): G0, G1, G3 and G6 are `[pmm]`; G2, G4 and G5 are `[pmm, enablement]`. Asset-level approvers on the real catalog: Enablement for `sales_play`, `se_demo`, `support_impact_kb`, `cs_impact`, `enablement_snippet`, `internal_briefing_training` and `internal_launch_video`; PMM for `battlecard`, `pitch_deck`, `product_page`, `community_hub_entry` and `customer_value_positioning`; `changelog`, `release_notes` and `tier_classification` use the gate's (PMM); `onboarding_guide` uses G4's or G5's (both roles). `tier_classification` is PMM's, so only PMM sets a tier.

Deviations:
- **`--strict` can't "pass" as the acceptance criterion words it.** The real catalog already had 26 strict errors before this step (every one "no gold examples" or a missing asset folder) and the demo catalog has 11 of the same kind. The bar used was the Create section's: no new error, and the `TODO(confirm)` count unchanged (56). The strict output is identical to the baseline apart from the version hash, and plain `validate` gives 0 errors on both catalogs.
- **Test helpers the card did not list.** The dev file now has two approvers, so a test that needs a third person (someone off a team, a second owner) could not find one. The `add_person(name, role)` fixture (conftest) makes an extra active dev-provider user, and `login_as(user_id=...)` signs in as them. `catalog_min` declares `role_a`, `role_b`, `pmm` and `enablement`. The launch access matrix makes its `role_a` and `role_b` people with `add_person`.
- **Demo catalog:** the label of `pmm` stays "Product marketing" (not the real catalog's "Product Marketing (PMM)"), so the e2e text "Only Product marketing can approve this asset." still holds. Its solution gate (the Capability Summary and Solution messaging) is Enablement's, and `ga_readiness` is `[pmm]`.
- **The frontend unit-test data was renamed** from Pat to Peyton (`patMe` is now `peytonMe`), and a coverage fixture uses a third role (`ops`, "Operations") so that "No member can approve Battlecard" is a state the API could really send.
- **`gtm seed dev-users` now deactivates** a dev user the file no longer lists (as the card says). The user's next `scripts/dev.ps1` run will deactivate the old approver users in their dev database. Roles and history stay, and an OIDC user is never touched.
- **Size:** about 77 files, 880 lines added and 670 removed, a little over the 500-700 estimate, because about 30 test files named a removed user or role.

Follow-ups:
- S46g drops `viewer`, and with it the OIDC `default_roles: [viewer]` in `config/oidc_roles.example.yaml` and `Val Viewer` in the dev file.
- No automated test runs `gtm seed demo-launch` on the **real** catalog (the demo-catalog tests do). It was run by hand on throwaway databases: 3 launches, 6 solutions, 3 team members, 3 tiers on the first run and nothing on the second; `--draft` queued 22 drafts.
- Three untracked scratch files for a spare-port e2e run were left in `frontend/` (`vite.s46f.config.ts`, `playwright.s46f.config.ts`, `e2e/backend.s46f.mjs`). They are not part of the step and were not committed. Delete them.
