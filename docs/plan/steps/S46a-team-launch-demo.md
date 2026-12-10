# S46a: Team launch demo story, seed and multi-user e2e (checkpoint L2)

Status: todo (revisit after checkpoint L1)
Milestone: ML
Depends on: S38c
Human in the loop: yes (**checkpoint L2**: review the demo story; approve or decline an optional small real Bedrock run, invariant 8)
Size budget: about 400–600 changed lines plus tests, one session.

## Goal
One command seeds a believable team launch. One Playwright spec proves the whole ML story with several users. The docs describe the app as it now is.

## Why it matters
This is the POC's demonstration of the vision: a team taking a launch from an Aha! export to approved assets, and through a change in Aha!.

## Read first
- `docs/plan/STRATEGY.md`, the demo storyline (search for "storyline").
- `frontend/e2e/backend.mjs`, `helpers.ts` (`logInAs`) and `solution-flow.spec.ts`.
- `backend/src/gtm_studio/cli.py`: `seed dev-users` (it refuses production; copy that guard).
- `fixtures/demo/aha/make_samples.reference.py`.

## Create / modify
- **Demo exports:**
  - `fixtures/demo/aha/aha_launch_v1.xlsx`, with two conforming launches, one `WF-R-5 2027 R!` group, a `Parking lot` group, 8 solutions, and both ID columns.
  - `aha_launch_v2.xlsx`, with one minor edit, one major change (a removed cited column), one reference # change and one solution that moves launch.
  - Both are built by the reference script.
- **`gtm seed demo-launch`** (it refuses `GTM_ENV=production`, and it is idempotent): imports v1 as Priya, maps the groups, adds Pat, Peyton and Sasha as members, and sets tiers T3, T2 and T1 on three solutions. It drafts nothing by default. `--draft` queues the missing assets (MockLLM unless the provider is set).
- **`frontend/e2e/launch-team.spec.ts`:**
  1. Priya imports v1 and maps the groups.
  2. She drafts the missing assets for two solutions.
  3. Pat can't approve a battlecard. Priya approves it, and Peyton approves the internal briefing.
  4. Priya imports v2.
  5. The Imports tab shows the impact. Priya keeps the minor asset and updates the major one.
  6. Val, who isn't a member, sees no launch.
  7. The spec fails on any request to a host other than localhost.
- **Docs:**
  - `README.md` (capability status, quick start with `gtm seed demo-launch`);
  - `docs/architecture.md` (launches, reviews and freshness);
  - `docs/production-readiness.md` (mark the per-solution ownership, approval, tier-setting and freshness rows done for launch solutions);
  - the root `CLAUDE.md` Commands section.

## Interfaces and contracts
- `uv run gtm seed demo-launch [--draft]`.

## Acceptance criteria
- [ ] Running the seed twice leaves the same launches, solutions and members.
- [ ] `launch-team.spec.ts` passes alongside the existing specs, and `npm run e2e` is green.
- [ ] The README describes only what is built.
- [ ] **Checkpoint L2:** the user walks through the seeded story. If they approve it, run one small real Bedrock drafting run (three solutions, T3 to T1, about 22 calls as in checkpoint 3) and record the tokens and their review in Notes.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports && uv run gtm seed demo-launch
cd frontend && npm run test && npm run e2e
```

## Out of scope
- Launch roll-up assets (S41).
- Video (S42).
- Metrics (S44).

## Notes
