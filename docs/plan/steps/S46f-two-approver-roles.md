# S46f: Two approver roles: PMM and Enablement (ADR-0012)

Status: todo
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
