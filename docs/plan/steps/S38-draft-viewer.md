# S38: Draft viewer and end-to-end flow (trimmed for the generate-first slice; checkpoint 3 moved to S43)

Status: done (code, tests and e2e 2026-12-03). Checkpoint 3 moved to S43 on 2026-12-04, so the first review of real AI copy happens once it can be read in the final formats.
Milestone: MV (see ADR-0007, ADR-0008)
Depends on: S27, S27c
Human in the loop: no (checkpoint 3 moved to S43)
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
- [x] ~~**Checkpoint 3 (user-approved Bedrock run):**~~ **Moved to S43 (2026-12-04), where it keeps this recording list.** with `GTM_LLM_PROVIDER=bedrock GTM_ALLOW_BEDROCK=1` in the dev runner, build one real solution from an Aha! row and a document, and generate the T3, T2 and T1 sets. Record in `## Notes`:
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
- 2026-12-03, implementation (branch `step/S38-draft-viewer`):
  - Built as carded. The Drafts tab has vertical inner tabs, one per asset; a stale draft's tab carries an icon and the hidden text "(context changed)". `components/drafts/DraftViewer.tsx` and `TierRecommendationPanel.tsx`, `useAsset`, `lib/checks.ts` (types for the untyped `checks` JSON), `lib/tiers.ts` (`usableTier`, moved out of `PlanTab` unchanged).
  - `e2e/backend.mjs` runs `gtm worker` beside the API; if either exits, both stop. `e2e/solution-flow.spec.ts` covers the whole slice on the mock LLM and aborts and records any request to a host other than localhost.
  - **Deviations:**
    - About 1,060 lines against the card's 550. Most of the difference is tests, plus the recommendation's reasoning (criteria table, why not the neighbouring tiers, conditions to confirm).
    - Button labels are "Regenerate draft" (verb + object), "Copy" and "Download .md".
    - A check with no stored result says "Grounding: not checked" or "Brand: not checked", instead of "0 problems".
  - **Follow-ups:**
    - `checks` has no type in the OpenAPI schema (`AssetDetailResponse.checks` is `dict`). Type it in the backend so the frontend reader can go.
    - Citations show each fact's **current** label and value, not the value the draft cited. Compare the manifest's `value_hash` with the current fact to mark a cited fact that has changed since (with S37).
    - Older versions (`older_versions`) are not shown; the viewer shows only the latest version (S38b or S43).
    - `npm run e2e` passed 12/12 at the default worker count, twice. The saturation noted at S27c did not show up here.
  - **Checkpoint 3: not yet run.** It needs the user's approval for a Bedrock run (`GTM_LLM_PROVIDER=bedrock GTM_ALLOW_BEDROCK=1` in the dev runner). It still has to record the token totals per run for T3, T2 and T1, the drafts judged good and bad, the checks' hit rates, and the next steps ranked by what hurt most.
