# S38: Draft viewer, end-to-end flow and checkpoint 3 (trimmed for the generate-first slice)

Status: todo
Milestone: MV (see ADR-0007, ADR-0008)
Depends on: S27, S27c
Human in the loop: yes (**checkpoint 3:** the user approves a real Bedrock run on a real solution and judges the T3, T2 and T1 sets)
Size budget: about 550 lines of frontend source and tests, one session

## Goal
A user reads each draft with its citations, check results and missing inputs, regenerates one explicitly, and copies or downloads it as Markdown. One Playwright test drives the whole slice on MockLLM, and the user judges a real Bedrock run.

## Why it matters
The viewer is where the user judges the drafts. Its banner and the absence of any approval control keep V1 honest about what a draft is.

## Read first
- `frontend/CLAUDE.md`, `docs/ux-content-rules.md`, ADR-0007.
- `components/Markdown.tsx` (safe renderer: no images, no raw HTML), the S27 `SolutionPage` Drafts tab, `useAssets`, and the `GET /solutions/{id}/assets/{asset_key}` schema (`checks`, `missing_inputs`, `manifest`, `context_changed`, versions).
- `e2e/`, `e2e/backend.mjs`, `e2e/helpers.ts`.

## Create / modify
- **Drafts tab:** one inner tab per asset, showing its latest version. `useAsset` loads one draft.
- **`components/drafts/DraftViewer.tsx`:**
  - A persistent banner: "Draft, not reviewed".
  - The rendered Markdown, through the `Markdown` component only. Never `dangerouslySetInnerHTML`.
  - A citations panel: each `fact_ids` entry resolved to its label and a snippet from the facts query. An unknown ID shows as a warning, with text and an icon.
  - Check badges: "Grounding: OK" or "Grounding: 3 problems"; "Brand: 1 hard, 2 soft", each listing the matched text and the suggestion.
  - The "Missing inputs" list.
  - Tier, version and "Last updated".
  - "Context changed since this draft": a badge, with no automatic action.
  - A **Regenerate** button: explicit, sends `regenerate: true`, disabled without `asset:generate`.
  - **Copy** (to the clipboard, with a "Copied to clipboard" status) and **Download .md**.
- **Tier recommendation:** the asset that decides the tier shows its recommendation and reasoning, plus the "Use T2" action from S27.
- **`e2e/solution-flow.spec.ts`** (Playwright on Edge): log in, import an Aha! sample row, add a note, upload a small document, set a tier, select Generate drafts, see drafts that each cite fact IDs, and see the "Draft, not reviewed" banner.
- **`e2e/backend.mjs`:** start the API **and the worker** on a temp database with `GTM_LLM_PROVIDER=mock` and the demo catalog. The test fails if any request leaves the machine (`page.route` on non-localhost URLs).
- **Tests:** the viewer (banner, citations, the unknown-ID warning, both check badges, missing inputs, the stale badge), regenerate, copy and download, and disabling by permission.
- `frontend/CLAUDE.md`: add the viewer and the e2e worker.

## Acceptance criteria
- [ ] `npm run test` covers the cases above and passes; `lint`, `typecheck` and `format:check` pass.
- [ ] `npm run e2e` passes on `MockLLM`, including the existing specs.
- [ ] Nothing in the UI uses the words "approved" or "approve" for a draft, and no button changes a draft's status.
- [ ] **Checkpoint 3 (user-approved Bedrock run):** with `GTM_LLM_PROVIDER=bedrock GTM_ALLOW_BEDROCK=1` in the dev runner, build one real solution from an Aha! row and a document, and generate the T3, T2 and T1 sets. Record in `## Notes`:
  - the token totals per run;
  - the drafts the user judged good and bad;
  - the checks' hit rates;
  - the next steps, ranked by what hurt most (for example S14 examples, S35 judges, S22 extraction, S24 gaps, more asset types).

## Verification
```bash
cd frontend && npm run lint && npm run typecheck && npm run format:check && npm run test && npm run e2e
cd ../backend && uv run pytest -q
```
Manual check: run `powershell -File scripts/dev.ps1`, log in as a dev user who holds an approver role, and click through the flow above in the browser.

## Out of scope
- Approve, reject, or edit and redline drafts; review queues (S36, S38b).
- Rendering to HTML, DOCX, PPTX or PDF, the pack index, and downloads other than `.md` (M6). Judge flags (S35).

## Notes
- 2026-12-03: carded on its own again by ADR-0008. It was folded into the S27 card; this is the viewer part of it, plus that card's e2e spec and checkpoint 3.
