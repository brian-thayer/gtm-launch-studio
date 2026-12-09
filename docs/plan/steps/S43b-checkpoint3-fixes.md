# S43b: Checkpoint 3 fixes: US spelling default and net-new generation

Status: done (2026-12-09; every command below passes, the `code-reviewer` blocking finding is fixed, and one user-approved real draft shows no UK spelling, though that is a single sample).
Milestone: MV
Depends on: S43
Human in the loop: no (the user chose both fixes after reviewing checkpoint 3's results; a real Bedrock draft to confirm the spelling needs their approval, invariant 8)
Size budget: about 100–200 changed lines plus tests.

## Goal
The writer spells in US English by default, and a tier change drafts only the assets the new tier adds.

## Why it matters
Checkpoint 3 (S43) found "acknowledgement" in three drafts, which the brand check flags, and re-drafted all 22 assets across three tiers when 14 were new (8 of the 22 calls, about 18,000 output tokens and their input, paid for twice). Both are the user's picks from the ranked defect list in S43's Notes (items 3 and 6).

## Read first
- `docs/plan/steps/S43-asset-pack-download.md` Notes, "Checkpoint 3 run": the defect list.
- `docs/adr/0007-generate-first-slice.md`: the generation trigger paragraph.
- `backend/src/gtm_studio/services/jobs.py` `enqueue_generation`.

## Create / modify
- `config/prompts/writer_policy.md`: a "Spelling" section: US English by default, brand guidelines win if they name another rule.
- `services/jobs.py`, `services/ports.py`, `db/repositories/asset.py`: a request with no `asset_keys` and no `regenerate` drafts only planned assets with no draft (`AssetRepository.drafted_asset_keys`). With none left it returns `[]` and writes nothing.
- `api/routes/generation.py`, `api/schemas/generation.py`: the descriptions say so; the OpenAPI contract and `schema.d.ts` are regenerated.
- `frontend/src/components/solutions/PlanTab.tsx`: when the API queues nothing, say why and where to regenerate.
- Docs: `backend/CLAUDE.md`, `frontend/CLAUDE.md`, ADR-0007.

## Interfaces and contracts
- `POST /api/solutions/{id}/generate`: no `asset_keys` means "every planned asset with no draft". `asset_keys` and `regenerate` mean what they did: those assets are drafted again, stale ones included. A request with nothing new is a 202 with `{"jobs": []}`.
- `AssetRepository.drafted_asset_keys(solution_id) -> set[str]`: the asset type keys with at least one draft, whatever the tier.

## Acceptance criteria
- [x] The writer policy tells the model to use US spelling, and names the exception for a product name or a quotation.
- [x] After a tier change, a bare Generate queues only the assets the new tier adds (service and API tests, the API one through the worker on `MockLLM`: one model call, not three).
- [x] With nothing new, a bare Generate returns no jobs and writes no job, snapshot or audit row.
- [x] Naming an asset, or `regenerate`, still drafts an existing asset again, after a tier change too.
- [x] The Plan tab says when nothing was queued, for the tier it was asked at.
- [x] A real draft of an asset that used "acknowledgement" no longer does. **Done, but weak evidence (see Notes, "Real draft"):** one sample, and the noun did not appear at all this time.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```

## Out of scope
- A "Regenerate all stale drafts" action: after this change a bare Generate leaves a stale draft alone (the viewer's per-asset Regenerate is the way). Ask for it if the 14 clicks hurt.
- Telling the person how many drafts a tier change will queue before they press the button (checkpoint 3's item 6 follow-up).
- The other checkpoint 3 defects (items 1, 2, 4 and 5 in S43's Notes).

## Notes
- **Design decision (2026-12-09).** "Net new" is "no draft exists", not "no draft from the current facts". The first reading was a draft whose snapshot hash equals the current one, but the profile's facts join the snapshot at T1 (the battlecard needs them), so every T3 and T2 draft would already count as stale at T1 and the tier change would redraft everything again. The cost: Generate no longer redrafts after the facts change. The Drafts tab already marks a stale draft "context changed" and has a per-asset Regenerate.
- **Review.** `code-reviewer` blocked once: the Plan tab's "nothing new" line was keyed on the tier alone, so it stayed on screen after "Include <asset>" added an asset with no draft, and it hid the progress text during a retry. Fixed: the line is tied to a signature of the plan as the API sent it (the tier and each item's key and status), shows only while nothing runs and only while the latest request's answer is empty, with two tests (an optional asset included, a second request that does queue a draft). Also taken from the review: the line says "that can be drafted" (a plan item with no asset type, such as `customer_email`, has no draft), the help text says to regenerate from the Drafts tab, the stale `backend/CLAUDE.md` sentence about opt-ins was updated, the nothing-new test counts snapshot rows directly, and `enqueue_generation` has a comment on the read before the write.
- **Verification (2026-12-09).** Backend: 1,691 passed (1 deselected, the Bedrock test), `ruff check`, `ruff format --check`, `pyright` (0 errors) and `lint-imports` (5 kept). Frontend: 214 tests in 20 files, `lint`, `typecheck` and `format:check` clean, `npm run e2e` 12 passed.
- **Real draft (2026-12-09, user-approved, one Bedrock call).** `enablement_snippet` regenerated at T1 on the checkpoint 3 solution (version 3; earlier versions kept), through the API's explicit Regenerate and a worker limited to one job, on the writer route Sonnet 5.5. Tokens: 1,602 uncached input, 2,900 output, 16,329 cache write, 0 cache read (the five-minute cache had expired, and the policy change had altered the prefix anyway). The cache write is 106 tokens above the earlier T1 prefix (16,223), which is the new Spelling section. Checks: grounding passed, no hard brand finding, **no spelling finding** (version 2 of the same asset had one: "acknowledgement" in a question to Legal), and no UK spelling from a scan of the draft for the common UK stems.
  - **What this proves and does not.** No regression, and no UK spelling in this draft. It does not prove the policy line is what changed the word: this draft never uses the noun, only the verb ("Your admin acknowledges that..."), and it was a different draft from version 2 (2,900 output tokens against 1,365). The asset where the word appeared twice is `sales_play` (T1); regenerating it would be a stronger test (one call, about 2,400 uncached input and 2,700 output tokens). Not run.
- The spelling check (S40f) stays soft and unchanged. Its `acknowledgement` pair is a judgement call (both spellings are in US use): the policy's example word is the pair's US form so the two agree.
