# S43: Asset pack download and checkpoint 3 (MV, trimmed)

Status: in progress (2026-12-09: the pack, its API and the workspace panel are built and verified on `MockLLM`; **checkpoint 3's real run is done (22 Bedrock calls, see Notes) and the user's review of the three packs is open**, so the third criterion below stays unchecked until they score them)
Milestone: MV (promoted from M7, 2026-12-04)
Depends on: S40, S40b, S40e, S40f, S32b, S13e
Human in the loop: **yes**. **Checkpoint 3** (moved here from S38, 2026-12-04): the user approves a real Bedrock run and reviews the packs for T3, T2 and T1.
Size budget: about 300–500 changed lines.

## Goal
From a solution, a user downloads one zip with every generated asset in its primary format (and optionally every format), laid out by gate and audience, with a manifest. A real run on T3, T2 and T1 solutions produces those packs, and the user judges it against the quality bar.

## Why it matters
This is the MV's end state: an array of GTM assets, in different formats, by tier, produced from the context a user supplied.

## Read first
- `docs/plan/steps/S39-html-md-json-renderers.md`, `S40-docx-pptx-pdf.md`, `S32-planner-jobs.md`
- Old POC: `../GTM Operating System/app/pages/5_Asset_Library.py` (ideas only)

## Create / modify
- Service: build a pack for a solution's current drafts (latest draft per asset). Each file is rendered with S39/S40 in the asset's primary format. A query option adds all formats. Skip assets with no draft and list them in the manifest.
- Layout: `<solution>/<audience>/<asset-name>.<ext>` plus `manifest.json` (asset key, name, tier, gate, status, primary format, files, draft ID, catalog version hash, snapshot ID, generated at, model and prompt version). Provenance only, no new tables beyond what exists.
- `GET /api/solutions/{id}/pack?formats=primary|all` streams the zip. Read permission. Regenerate the OpenAPI client.
- Frontend: a "Download pack" button in the workspace with a summary (counts by status, anything missing). UX copy per `docs/ux-content-rules.md`.
- Pack status labels: every draft is "Draft, not approved" until S36 lands. The manifest and the file watermarks say so. No asset is called "published".
- Tests: zip contents, manifest correctness, a missing draft listed, permission, stable file names, the demo catalog end to end with `MockLLM`.

## Checkpoint 3 (Procedure)
1. The user approves a Bedrock run (invariant 8). Show the plan and an input-token estimate first.
2. Build one real solution from an Aha! row and a document (S38's original plan). Generate the T3, T2 and T1 sets (core types plus applied triggers), download each pack, open each file in its final format.
3. The user scores each asset against the quality bar (review-ready draft: structure, brand, facts cited, visuals) and lists defects. Record in this card's Notes and in PROGRESS: the token totals per run for T3, T2 and T1; the drafts judged good and bad; the checks' hit rates; whether same-family assets read the cached prefix (S32's open check, see `llm_calls`); and the next steps ranked by what hurt most. Defects become cards for prompt, rubric or renderer fixes.

## Acceptance criteria
- [x] The zip for a demo solution (MockLLM) opens and every file is valid for its format. (`tests/service/test_pack_real_catalog.py`: the real catalog at T3, T2 and T1, every file opened by python-docx, python-pptx, pypdf, an HTML parser or `json`; "demo" is the real catalog on `MockLLM`.)
- [x] The manifest lists every asset with provenance and the draft status.
- [ ] A real run for T3, T2 and T1 completes with the user's approval and the user has reviewed the pack. Cost is logged. **The run is done and its cost is logged (Notes, "Checkpoint 3 run"). Open: the user's review of the T3, T2 and T1 packs and their scores.**
- [x] Contract test passes.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```

## Out of scope
- Asset history, versioning UI and the full Asset Library page. Publishing to a website. Release packs and next-launch picks (S41). Approval workflow (S36), which changes the "Draft, not approved" label later.

## Notes

**Built (2026-12-09).** `domain/pack.py` (`PackContents`, `PackAsset`, `PackMissing`), `services/packs.py` (`PackService.gather`), `render/pack.py` (`build_pack`, `pack_folder`), `api/routes/packs.py` and `api/schemas/packs.py` (`GET /api/solutions/{id}/pack?formats=primary|all` and `.../pack/summary`), `LlmCallRepository.describe` (the call's model and prompt hash), `render/theme.py` `brand_theme` and `RenderInput.from_version` (shared with the draft route, which now uses them), the frontend `PackPanel` in the Drafts tab, `usePackSummary`, the regenerated OpenAPI client, and tests at every layer (unit, service, API, real catalog, Vitest, e2e). Detail is in `backend/CLAUDE.md` ("Asset pack") and `frontend/CLAUDE.md`.

**Decision (user, 2026-12-09).** The card said the manifest and file watermarks read "Draft, not approved", but everything built before said "Draft, not reviewed". The user chose to **rename it everywhere**: the renderers (HTML, DOCX, PPTX, JSON), the CLI, the viewer banner, the Plan tab's helper sentence (now "Check each one before you use it", because a test bans the word "approved" anywhere but the label), ADR-0007, the golden file and the tests. The label is now `DRAFT_STATUS_LABEL` in `domain/asset.py`, one place for S36 to change.

**Deviations**
- A summary endpoint (`GET .../pack/summary`) was added, so the panel shows what the zip will hold from the API and counts nothing itself (frontend rule: no business rules in the UI).
- The "demo solution" of the first criterion is the **real** catalog on `MockLLM` (the demo catalog has no DOCX or PPTX family coverage worth opening). `test_pack_real_catalog.py` takes about a minute.
- File names use the asset type's **key** (`customer-value-positioning.docx`), not its display name: keys are unique and stable, display names can change or clash.
- A Markdown file in the pack starts with `> Draft, not approved`. The Markdown download from the viewer is unchanged (it is for copy and paste).
- A format that cannot be made (no Edge for a PDF) is listed in `not_rendered` and the rest of the pack is kept, where the single-file download answers 503.
- The "model and prompt version" the card asks for is the call's `model` and `prompt_hash` (sha256 of the exact prompt sent). There is no prompt version of its own; the catalog's `version_hash` versions the prompt files.

**Before checkpoint 3 (the user's side)**
- ~~`gtm_catalog/competitors.yaml` is still empty~~ **Stale: it has held 11 competitors since 2026-12-04 (S13c).** The run used a trimmed copy (below).
- ~~Approve the Bedrock run~~ Done 2026-12-09: the user approved the plan and estimate, then re-approved when the measured call count changed (22, not 14 to 17).

**Checkpoint 3 run (2026-12-09).** One solution, tier raised T3, then T2, then T1, a full set drafted at each tier (every plannable asset again: the tier is part of the job key), Sonnet 5.5 through the route in the git-ignored `storage/models.local.yaml`. Everything is in `storage/checkpoint3/` (git-ignored): `c3.db`, `catalog/`, `c3.py` (the driver), `report.py`, `packs/{t3,t2,t1}/` and the three zips.
- **Inputs (the user's choices).** The Aha! row "VCC Feature preview - Salesforce integration (Cases)" (features export, row 44) plus a text excerpt of pages 23 to 24 of the 2026.3 release notes (the Feature Preview section: the whole 3,700-line PDF would pass the context cap), plus two notes made from the related epics rows "Share feedback capability" and "Feature preview (phase 2)" (link lines and the assignee left out). Importing those two rows as Aha! rows would have overwritten the first row's facts: both exports share the `aha.solution_name` and `aha.solution_description` keypaths. **12 facts, about 4,600 characters**: thin.
- **Competitor profile.** The user chose to drop the Gartner, comparison-matrix and AFCC-deck items, so the run used a copy of the catalog (`storage/checkpoint3/catalog/`, made by `trim_competitors.py`, validates with 0 errors) with those items removed. The Agentforce Contact Center entry went entirely (every item came from the AFCC deck or the matrix), so **the Salesforce competitor most relevant to this row is not in the battlecard**. Ten competitors remain. `gtm_catalog/competitors.yaml` is unchanged. No Gartner, matrix or AFCC text appears in any of the 22 drafts, and no external asset names a competitor.
- **Tokens (Bedrock's own counts, from `llm_calls`).**

  | Stage | Calls | Uncached input | Output | Cache write | Cache read | Total input | Model time |
  |---|---|---|---|---|---|---|---|
  | T3 | 3 | 6,780 | 6,991 | 17,497 | 8,332 | 32,609 | 65 s |
  | T2 | 5 | 10,245 | 10,154 | 17,497 | 24,996 | 52,738 | 95 s |
  | T1 | 14 | 32,227 | 38,399 | 69,525 | 162,230 | 263,982 | 350 s |
  | **All** | **22** | **49,252** | **55,544** | **104,519** | **195,558** | **349,329** | **510 s** |

- **The estimate was low.** The `MockLLM` dry run (characters / 4 over the system blocks and user text) gave 217,644 prompt tokens in all; the real total input was 349,329, **1.6 times as much** (T3 1.53, T2 1.52, T1 1.63). The mock leaves out the output schema and counts about 4 characters a token where this text runs nearer 3. Output (55.5k) was at the bottom of the 55 to 95k range. The user approved "210 to 270k input" and the re-check line was 25% over it; the run finished at 29% over the top of that range, and 56% of it was cache reads. Use a factor of about 1.6 on the mock count next time (or the SDK's token count, a Bedrock call).
- **Cached prefix (S32's open check): yes, within a family.** After the first generic-document draft of a stage, every other generic draft read its prefix (8,332 tokens at T3 and T2, 16,223 at T1: ten reads of the one prefix at T1). The classification, battlecard and deck drafts each wrote their own prefix (17,056, 17,690 and 18,556 at T1) and read nothing: **no read across families**, as S34b predicted (the output schema is in the prefix). A new stage's first draft wrote again at T2 because more than five minutes had passed since T3.
- **Check hit rates (22 drafts).**
  - Grounding passed **21 of 22**. The failure is the T1 battlecard: one of its 36 cited fact IDs does not exist, `competitor.5.placeholder_unused`, on a proof point whose content is real (the UC/CC card's AppExchange review count). The check caught it.
  - Brand: no hard finding in any draft. **Three soft US-spelling findings in two drafts** (T1 `sales_play` twice and `enablement_snippet` once, all "acknowledgement"). The three T3 and five T2 drafts had none.
  - Structure: 2 of 2 passed (T1 battlecard and pitch deck). Visuals: the deck passed; no draft had a chart or diagram (the facts hold no numbers). Length: the check ran once, on the T1 `internal_briefing_training` deck, and **warned: 11 slides against a limit of 10** (a warning by design, nothing is cut; the PPTX's first-slide notes say so, and the viewer does not show `checks.length` yet).
  - Missing inputs per draft: 2 to 10, about 6 on average at T1. Every draft routes legal, consent and timing questions to a named team.
  - The tier classifier recommended **T3** at all three stages (medium confidence): the solution is one admin-side step, so T2 and T1 here are the user's override of the recommendation.
- **The packs.** Each is a zip made with `formats=all`. T3: 3 drafts, 12 files. T2: 5 drafts, 19 files. T1: 14 drafts, 59 files plus the manifest (60 in the zip: 15 JSON, 14 HTML, 14 Markdown, 10 DOCX, 5 PPTX, 2 PDF); every file opened with python-docx, python-pptx, pypdf, an HTML parser or `json`; nothing in `not_rendered`; no draft marked "context changed". The one missing asset is `customer_email` (no asset type yet), listed in the manifest. **Timing:** the T1 pack with all formats took 20.7 s (two PDFs), which answers the follow-up below that nothing measured a pack's time.
- **My read, for the user to check (not the card's verdict).** The T3 and T2 drafts, and the T1 battlecard, pitch deck, CVP and product page I skimmed, stay inside their facts, keep dates conditional and say the Cases reporting is not built. Candidate defects, ranked by what hurt most:
  1. **A made-up fact ID in the battlecard** (above). It breaks invariant 5 for that claim. Fix in the writer prompt or the battlecard schema notes: copy IDs exactly from the facts, and cite the profile fact for a profile claim.
  2. **The battlecard lists all ten competitors** with a "Likely comparison" line for a feature none of the competitor facts is about, in a 14-slide PPTX. It says "this is a Feature Preview point, not a Salesforce Cases point", but a seller would find ten empty blocks noise. The prompt should keep only competitors that a fact ties to the solution. S34b's follow-up already flagged that the competitor-fact set is broad.
  3. **UK spelling in the writer's own copy** ("acknowledgement"). The S40f check flags it but the writer is never told to use US spelling. One line in the writer policy.
  4. **The product page's call to action** is a heading "Enable Feature Preview" with a bare "Enable Feature Preview" line under it. The user judges whether that is a defect.
  5. **No Salesforce competitor facts** at all after the trim (above), so a battlecard for a Salesforce row cannot compare with the competitor it most needs.
  6. **Cost guard.** The 1.6 factor above. Re-drafting every asset when the tier changes is by design (idempotency key), but a UI should say how many drafts a tier change will queue.
- **Still open for the user:** score each of the 22 drafts (T3, T2 and T1 packs) against the quality bar and mark which are good and bad; decide which of the six items above become cards; confirm the S13c `TODO(confirm)` items about Gartner and internal-only material, which this run avoided by trimming. Then tick the third criterion.

**Review.** `code-reviewer`: PASS WITH NITS, no blocking items. Fixed: the manifest's `model` masks the account ID of an ARN (a route on an inference profile stores it), a file name is cleaned like the folder, and the panel no longer says "one file each in its main format" (a PDF main format with no Edge has no file; the manifest lists it).

**Follow-ups**
- `formats=all` renders every PDF through Edge one after another (up to 60 s each). Cap and time it with S40d before hosting.
- The pack is built in memory. Fine for a solution's worth of files; stream or write to a temp file if a pack passes tens of megabytes.
- `e2e/auth.spec.ts` timed out twice in one full run while the machine was busy, and passed on a rerun and alone (same flake family as `ActivityPage.test.tsx`, S39's notes).
