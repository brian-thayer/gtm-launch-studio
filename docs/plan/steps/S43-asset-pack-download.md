# S43: Asset pack download and checkpoint 3 (MV, trimmed)

Status: todo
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
- [ ] The zip for a demo solution (MockLLM) opens and every file is valid for its format.
- [ ] The manifest lists every asset with provenance and the draft status.
- [ ] A real run for T3, T2 and T1 completes with the user's approval and the user has reviewed the pack. Cost is logged.
- [ ] Contract test passes.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```

## Out of scope
- Asset history, versioning UI and the full Asset Library page. Publishing to a website. Release packs and next-launch picks (S41). Approval workflow (S36), which changes the "Draft, not approved" label later.

## Notes
