# S27: Solution workspace UI: context in, drafts out (S27 + S38, trimmed for the generate-first slice; checkpoint 3)

Status: todo
Milestone: MV (see ADR-0007)
Depends on: S32, S17, S21
Human in the loop: yes (**checkpoint 3:** the user approves a real Bedrock run on a real solution and judges the T3, T2 and T1 sets)
Size budget: about 700 lines of frontend source and tests, one session. If it runs over, split the import preview (S27a) from the workspace (S27).

## Goal
In the browser, a signed-in user creates a solution (from scratch or from an Aha! row), adds notes and documents, chooses a tier, sees the planned assets, presses Generate, watches progress and reads each draft with its citations, checks and missing inputs.

## Why it matters
This is the demo the slice exists for. It also proves that nothing in the UI invents rules: the plan, the tier hint, the checks and the freshness hint all come from the API.

## Read first
- `frontend/CLAUDE.md`, `docs/adr/0007-generate-first-slice.md`.
- `frontend/src/routes/index.tsx` (the authenticated route tree), `pages/CatalogPage.tsx` (tabs, sheet), `pages/HomePage.tsx`, `hooks/useCatalog.ts` and `useActivity.ts` (query and mutation hook style, `unwrap`), `components/Markdown.tsx` (safe renderer: no images, no raw HTML), `components/ui/*`, `src/test/` (MSW handlers, fixtures, `renderApp`), `e2e/` and `e2e/backend.mjs`.
- The endpoints from S16, S21, S17 and S32 in the regenerated `src/api/schema.d.ts`. Permission checks use `can(me, "...")` for presentation only; the server enforces them.

## Create / modify
- Routes under the authenticated route: `/solutions` (`SolutionsPage`: list, "New solution", "Import from Aha!") and `/solutions/$solutionId` (`SolutionPage`). Add a "Solutions" link to the app shell, and make it the home page's main call to action.
- `SolutionPage` has three areas:
  - **Context:** the facts table grouped by source (label, value preview, the `F:` ID), "Add note" (textarea), "Upload document" (file input, drag and drop optional), remove a source (with confirm). Shows upload errors from the API as they are.
  - **Plan:** the tier control (a select of the catalog's tiers, labelled from `GET /api/catalog`; "file says T1" chip when the import returned a hint; "Recommend a tier" button that runs only the classification asset and then shows its recommendation as a chip with "Use T2"; nothing is applied until the user sets the tier); the planned asset table from `GET .../plan` with status chips (`plannable`, "not defined yet", "not supported yet") and a short "also available later" line; a **Generate** button (disabled with the reason until a tier is set, and for users without `asset:generate`).
  - **Drafts:** one tab per asset with its latest version. The viewer shows a persistent banner "Draft, not reviewed", the rendered Markdown (`Markdown` component only; never `dangerouslySetInnerHTML`), a citations panel (each `fact_ids` entry resolved to its label and a snippet from the facts query, with unknown IDs shown as a warning), check badges (grounding: ok or N problems; brand: N hard, N soft with the matched text and suggestion), the "missing inputs" list, tier and version info, "Context changed since this draft" (a badge, no automatic action), a **Regenerate** button (explicit, with `regenerate: true`), and **Copy** and **Download .md**.
- `components/AhaImportDialog.tsx` (the S19 replacement): upload a file, then show sheet tabs, a row picker (label and index), and the column table (header, role chip: recognised, passed through, ignored; a per-column include switch; ignored columns off by default), the tier hint, and a choice **New solution** or **Add to an existing solution** (a select). A summary after import: added, changed, unchanged.
- Hooks in `src/hooks/`: `useSolutions`, `useSolution`, `useFacts`, `usePlan`, `useAssets`, `useAsset`, `useJobs` (polls with `refetchInterval` only while a job is queued or running, then stops), and mutations for create, note, document, source removal, tier, Aha! preview and import, and generate. Mutations invalidate the affected queries. Types come from `src/api/types.ts` aliases of the generated schema.
- Accessibility: labelled controls, focus management in the dialog, status text for progress (not colour only), keyboard-operable tabs.
- Tests: Vitest with MSW for the plan states (no tier, tier set), generate and polling to done, the viewer (banner, citations, checks, missing inputs, stale badge), the import preview (roles, include toggles, hint), and permission-based disabling.
- `e2e/solution-flow.spec.ts` (Playwright on Edge): sign in, import an Aha! sample row, add a note, upload a small document, set a tier, Generate, see drafts that each cite fact IDs, and see the "Draft, not reviewed" banner. `e2e/backend.mjs` starts the API **and the worker** on a temp database with `GTM_LLM_PROVIDER=mock` and the demo catalog, and the test fails if any request leaves the machine.
- `frontend/CLAUDE.md`: add the new pages, hooks and the "no approval UI in V1" rule.

## Interfaces and contracts
All data comes from the generated client. The UI never computes the plan, the tier hint, the checks or the freshness hint; it shows what the API returns.

## Acceptance criteria
- [ ] `npm run test` covers the cases above and passes; `npm run lint`, `typecheck` and `format:check` pass.
- [ ] `npm run e2e` passes on `MockLLM`, including the existing specs.
- [ ] Nothing in the UI uses the words "approved" or "approve" for a draft, and no button changes a draft's status.
- [ ] A user without `context:write` or `asset:generate` sees the controls disabled with an explanation; a viewer can read everything.
- [ ] **Checkpoint 3 (user-approved Bedrock run):** with `GTM_LLM_PROVIDER=bedrock GTM_ALLOW_BEDROCK=1` in the dev runner, build one real solution from an Aha! row and a document and generate the T3, T2 and T1 sets. Record in `## Notes`: the token totals per run, the drafts the user judged good and bad, the checks' hit rates, and the next steps ranked by what hurt most (for example S14 examples, S35 judges, S22 extraction, S24 gaps, more asset types).

## Verification
```bash
cd frontend && npm run lint && npm run typecheck && npm run format:check && npm run test && npm run e2e
cd ../backend && uv run pytest -q    # contract test: the client is in sync
```
Manual check: `powershell -File scripts/dev.ps1`, sign in as a dev user holding an approver role, then click through the flow above in the browser.

## Out of scope
- Approve, reject or edit-and-redline of drafts, review queues (S36, S38b).
- Rendering to HTML, DOCX, PPTX or PDF, the pack index and downloads other than `.md` (M6).
- Triggers and optional-asset switches, the context-gaps panel and follow-up questions (S24), the LLM fact-confirm screen (S22).
- Releases and portfolio views, SSE progress, metrics pages.

## Notes
