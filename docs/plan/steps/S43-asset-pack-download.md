# S43: Asset pack download and checkpoint 3 (MV, trimmed)

Status: in progress (2026-12-09: the pack, its API and the workspace panel are built and verified on `MockLLM`; **checkpoint 3, the real run and the user's review, is open**, so the third and fourth criteria below are unchecked)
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
- [ ] A real run for T3, T2 and T1 completes with the user's approval and the user has reviewed the pack. Cost is logged. **Open: needs the user's approval for the run (invariant 8).**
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
- `gtm_catalog/competitors.yaml` is still empty (S13c), so a battlecard drafts with no competitor facts. Add the competitors first or expect the battlecard to say what is missing.
- Approve the Bedrock run (invariant 8) after the plan and an input-token estimate are shown. Then follow "Checkpoint 3 (Procedure)" above and record the token totals per tier, the drafts judged good and bad, the checks' hit rates and the cached-prefix read in this card and in PROGRESS.

**Review.** `code-reviewer`: PASS WITH NITS, no blocking items. Fixed: the manifest's `model` masks the account ID of an ARN (a route on an inference profile stores it), a file name is cleaned like the folder, and the panel no longer says "one file each in its main format" (a PDF main format with no Edge has no file; the manifest lists it).

**Follow-ups**
- `formats=all` renders every PDF through Edge one after another (up to 60 s each). Cap and time it with S40d before hosting.
- The pack is built in memory. Fine for a solution's worth of files; stream or write to a temp file if a pack passes tens of megabytes.
- `e2e/auth.spec.ts` timed out twice in one full run while the machine was busy, and passed on a rerun and alone (same flake family as `ActivityPage.test.tsx`, S39's notes).
