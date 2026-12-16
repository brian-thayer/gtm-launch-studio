# S46a: Team launch demo story, seed and multi-user e2e (checkpoint L2)

Status: done (2026-12-16; **checkpoint L2, the user's walk-through of the seeded story, is open**, and the optional real Bedrock run is not done: see the last criterion and Notes)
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
- [x] Running the seed twice leaves the same launches, solutions and members.
- [x] `launch-team.spec.ts` passes alongside the existing specs, and `npm run e2e` is green.
- [x] The README describes only what is built.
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
- **Deviations from the card**
  - **Step 3 of the e2e uses the GTM Brief and the Capability Summary, not "Pat can't approve a battlecard, Peyton approves the internal briefing".** The e2e runs on the demo catalog, where Pat (`product`) *can* approve the battlecard, there is no internal-briefing asset, and Peyton's role is not declared. In the demo catalog the GTM Brief is `pmm` only and the Capability Summary is `product`, so the spec has Pat refused on Team two's GTM Brief ("Only Product marketing can approve this asset.") and approving its Capability Summary, and Priya approving Team one's GTM Brief. The real-catalog case (Pat can't approve a battlecard, Priya can) is `tests/service/test_review_real_catalog.py`. **Flag for the L2 walk-through.**
  - **Step 6 of the e2e is "Val sees both launches and can't draft", not "Val sees no launch".** ADR-0011 made every launch open to every signed-in person, so the card's step contradicts it. The spec checks that Val sees the launches and an approved link and that "Draft missing assets" is disabled with "You can read this board but not generate drafts." **Flag for the L2 walk-through.**
  - **The exports are built by a new `fixtures/demo/aha/make_launch_samples.py`**, not the card's "reference script" (`make_samples.reference.py` needs pandas, and the old POC's structure is not ported). It uses openpyxl, which the backend already has, and `tests/unit/test_demo_exports.py` fails when the committed `.xlsx` files differ from what it builds.
  - **v2's "removed cited column" is one emptied Competitors cell** (DEMO-102). A removed column would retire the fact on every row and make every draft major, so the story would have no minor case. The other v2 changes are as the card says: a minor edit (DEMO-101's capability text), a reference # change (DEMO-103 becomes DEMO-103A, the same Solution ID) and a move (DEMO-201 to R1.2027).
  - **The e2e imports stamped CSVs of the same shape, not the committed `.xlsx`**: `npm run e2e` adopts an API that may already hold the seeded story (memory note on port 8000), and stamped launch names and references (`E2E Alpha <stamp>`, `E2E-TEAM-<stamp>-n`) keep a re-run from colliding. The `.xlsx` files are covered by `test_demo_launch.py` (the whole story, including v2) and `test_seed_demo_launch_cli.py`.
  - **Step 2 drafts two named assets per solution** (GTM Brief and Capability Summary: 4 drafts), not every missing asset, so the spec stays under a minute.
  - **The tier setter is chosen from the story**, not named in it: the first of the importer and the members who passes `can_set_tier` (Priya on the demo catalog, Pat on the real one, where only `product` sets a tier). The same story file therefore works on both catalogs. If nobody can, the seed stops **before it writes anything** (`NO_TIER_SETTER`).
  - **Near-match groups are left out** with a warning, because a near match has no default target (ADR-0011) and a seed must not guess. A launch someone else made can't be given the team (only an owner can add members), and the error says so.
  - **`docs/production-readiness.md`: the card says to mark the per-solution ownership row done. It is reworded, not struck.** Under ADR-0011 launches are open, so "who may touch a solution" is now an unscheduled decision for hosted use and is still a blocker. Approval, tier-setting and freshness are struck as done.
  - **The wizard helpers moved into `e2e/helpers.ts`** (`startImport`, `createUndecidedGroups`, `nextStep`, `finishImport`) as new exports, because two specs now need them. `freshness.spec.ts` still has its own copies.
- **How the acceptance criteria were tested**
  - Seed twice leaves the same launches, solutions and members: `test_demo_launch.py` (launches, teams and `Solution` equality unchanged and no new audit events on the second run; `--draft` queues the plannable assets once and 0 the second time) and `test_seed_demo_launch_cli.py` (the same through the command and its exact output). It was also run by hand three times on throwaway databases, on the demo and the real catalog.
  - `launch-team.spec.ts` passes with the other 17 specs: `npm run e2e` 18 passed (ports 8000 and 5173 were free first, so it ran on its own database).
  - README: the status paragraph, capability table, quick start and "Planned" table were edited against what is built (Launches, Review, Freshness and the seed are built; nothing in the Planned table is built).
- **Follow-ups**
  - **Checkpoint L2 (open, needs the user):** walk through the seeded story (`uv run gtm seed demo-launch --draft`, then `gtm worker`, then sign in as Priya, Pat and Val) and say what changes. Decide whether to run one small real Bedrock drafting run (invariant 8). `--draft` queues 25 jobs on the demo catalog and 22 on the real one, **not the card's "three solutions, about 22 calls" cap**: it goes through `enqueue_generation` per solution, so the launch-wide cap of 25 does not apply. Tokens and the user's review belong here once the run is done.
  - ~~Seeding again after v2 was imported rolls DEMO-103A back to DEMO-103 and skips DEMO-201's move.~~ Superseded by the follow-up below: the seed now confirms the move, so a re-seed puts the whole demo back as v1 has it.
  - `freshness.spec.ts` can use the shared wizard helpers (it keeps its own copies).
  - The seed's `--draft` does not check the cap; a story with more tiered solutions would queue more than 25 jobs.
- Reviewer (`code-reviewer`): first run **BLOCKED**, docs only (this card's Notes, `ROADMAP.md` and `PROGRESS.md` were not written yet, and it asked for the deviations above, items 1 and 2 flagged for L2); no code finding was blocking. Its non-blocking points are fixed: the tier setter is checked before any write, a non-owner's `add_member` failure says why, and four tests cover those and the near match. The second run was **PASS WITH NITS**, nothing blocking. Fixed: a row the app blocks (a repeated or missing Aha! ID) is never sent to the import, so the seed now says so in a warning (`test_a_row_the_app_blocks_is_left_out_and_named_in_a_warning`). Left: the seed is not one transaction (the import commits before the team and the tiers, so a failure there is finished by running the seed again), and `--draft` bypasses the launch cap.
- **Follow-up after the first run on the user's dev database (2026-12-16)**
  - **What went wrong.** The demo named its first launch `R1.2027`, and the user's dev database already had a real `R1.2027` (79 solutions, owned by Peyton). The import matched it by name, put DEMO-101 to DEMO-103 in it, and then adding the team failed because Priya doesn't own it, after the import had committed. `R2.2027` and `WF-R-5 2027 R!` were created as demo launches (Priya owns them, no team, no tiers). The e2e could not catch it: it uses stamped names on its own database.
  - **Fix.** The demo launches are now `R1.2099`, `R2.2099` and `Demo pilot 2099`, so a real launch never has their name. `DemoLaunchSeeder` also refuses, before it writes any launch or solution, a launch that is not the demo's own (`_refuse_launches_that_are_not_the_demos`): one the importer can't manage, or one that holds solutions that are not in the export, whether the group goes to it or an export solution sits in it. The rows are imported with `confirm_move`, which the check makes safe, so a demo solution in no launch or in another demo launch goes where the export puts it. Tests: five in `test_demo_launch.py` (a launch someone else made, a real launch with a demo name, a demo solution inside a real launch, a demo launch holding other work, and a re-seed after v2).
  - **The user's database was repaired by hand, with their approval.** A backup was taken first (`storage/gtm_studio.before-seed-repair.db`). Avery Admin moved DEMO-101 to DEMO-103 out of the real `R1.2027` (it is back to its 76 solutions and Peyton as its only owner; the seed can't do this, because Priya doesn't own it), the fixed seed built the demo in the new launches (3 created, 6 solutions moved in, 9 members, 3 tiers), and Priya archived the two empty launches from the first run (`R2.2027`, `WF-R-5 2027 R!`). A second run changed nothing. It did not use `--draft`: queuing jobs on a database whose worker may use Bedrock is the user's call (invariant 8), so `uv run gtm seed demo-launch --draft` is still to run.
