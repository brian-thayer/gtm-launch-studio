# S27: Solution workspace UI: solutions, context, tier, plan and Generate (trimmed for the generate-first slice)

Status: done
Milestone: MV (see ADR-0007; split by ADR-0008 into S27a, S27, S27c and S38)
Depends on: S27a, S32, S16, S21
Human in the loop: no
Size budget: about 650 lines of frontend source and tests, one session

## Goal
In the browser, a logged-in user creates a solution, adds notes and documents, sets a tier, sees the planned assets, selects Generate and watches progress until each draft is ready. Reading the drafts is S38. Importing from Aha! is S27c.

## Why it matters
This is the core of the demo the slice exists for. It also proves that nothing in the UI invents rules: the plan, the tier recommendation and the freshness hint all come from the API.

## Read first
- `frontend/CLAUDE.md`, `docs/ux-content-rules.md`, `docs/adr/0007-generate-first-slice.md`, `docs/adr/0008-app-theme-from-catalog.md`.
- `frontend/src/routes/index.tsx`, `pages/CatalogPage.tsx` (tabs, sheet), `hooks/useCatalog.ts` and `useActivity.ts` (hook style, `unwrap`), `components/PageHeader.tsx`, `EmptyState.tsx`, `BrandIcon.tsx` (S27a), `components/ui/*`, `src/test/` (MSW handlers, fixtures, `renderApp`).
- The S16, S21 and S32 endpoints in `src/api/schema.d.ts`: solutions, notes, documents, facts, sources, tier, plan, generate, jobs and assets.

## Create / modify
- **Routes** under the authenticated route: `/solutions` (`SolutionsPage`) and `/solutions/$solutionId` (`SolutionPage`). Add "Solutions" to the sidebar with a lucide icon, and make it the home page's main call to action.
- **`SolutionsPage`:**
  - A `PageHeader` with the `solutions` pictogram.
  - A list showing name, tier and "Last updated".
  - A "Create solution" dialog with a name field (`Name*`).
  - An `EmptyState`: "No solutions yet" / "Create a solution to start." with a [Create solution] action. The "Import from Aha!" entry point is added in S27c.
- **`SolutionPage`:** a `PageHeader` (solution name, tier chip), then tabs **Context**, **Plan** and **Drafts**. The tabs are keyboard-operable, and the active tab is kept in the URL search (`?tab=`).
  - **Context:**
    - The facts table, grouped by source: label, value preview and the `F:` ID in mono.
    - "Add note": a textarea with a label, and the button "Add note".
    - "Upload document": a file input that accepts the server's extensions. Drag and drop is optional. While it runs, "Uploading file...". An `already_present` answer shows "This document is already in the solution".
    - "Remove source" with a confirm dialog: "Remove document?" / what happens / `Cancel | Remove document`.
    - API errors appear in an alert. A `detail` written for people is shown as it is; any other failure shows "Could not [action]. Try again."
  - **Plan:**
    - The tier select ("Select a tier"), labelled from `GET /api/catalog` tiers. Nothing is applied until the user sets the tier.
    - "Recommend a tier": a button that queues only the asset that decides the tier. Its recommendation then shows as a chip with "Use T2".
    - The planned asset table from `GET .../plan`, with status chips ("Ready to draft", "Not defined yet", "Not supported yet"), each with text and an icon, not colour only.
    - A short "Also available later" line.
    - A **Generate drafts** button. It is disabled, with the reason as helper text, until a tier is set, and for users without `asset:generate`.
  - **Progress:** `useJobs` polls `GET .../jobs` with `refetchInterval` only while a job is queued or running, then stops. A status line reads "Generating drafts... 2/5 ready", plus each job's status as text. A failed job shows its `error`, plus a "Retry draft" button (`regenerate: true` for that asset).
  - **Drafts:** a placeholder list of assets with a draft (name, version, "Context changed since this draft" badge). S38 adds the viewer.
- **Hooks in `src/hooks/`:**
  - Queries: `useSolutions`, `useSolution`, `useFacts`, `usePlan`, `useJobs`, `useAssets`.
  - Mutations: create, note, document, source removal, tier and generate. Each invalidates the queries it affects.
  - Types come from `src/api/types.ts` aliases of the generated schema.
- **Accessibility:** labelled controls, focus moves into the dialog and back, progress as text in a `role="status"` region, and tabs as a tablist.
- **Tests** (Vitest with MSW): the plan states (no tier, tier set), generate and polling to done (polling stops), a failed job, removing a source with confirm, the upload error and `already_present` answers, and disabling by permission (no `context:write`, no `asset:generate`: controls disabled with an explanation, everything still readable).
- `frontend/CLAUDE.md`: add the pages and hooks, and the "no approval UI in V1" rule.

## Interfaces and contracts
All data comes from the generated client. The UI never computes the plan, the tier recommendation, the checks or the freshness hint; it shows what the API returns.

## Acceptance criteria
- [ ] `npm run test` covers the cases above and passes; `npm run lint`, `typecheck` and `format:check` pass; the existing e2e specs still pass.
- [ ] Nothing in the UI uses the words "approved" or "approve" for a draft, and no button changes a draft's status.
- [ ] A user without `context:write` or `asset:generate` sees the controls disabled with an explanation; a viewer can read everything.
- [ ] Copy follows `docs/ux-content-rules.md` (sentence case, "Could not ...", verb + object buttons, no colour-only status).
- [ ] No hex colours in components: tokens only.

## Verification
```bash
cd frontend && npm run lint && npm run typecheck && npm run format:check && npm run test && npm run e2e
cd ../backend && uv run pytest -q    # contract test: the client is in sync
```
Manual check: run `powershell -File scripts/dev.ps1` and log in as a dev user who holds `asset:generate`. Create a solution, add a note, upload `fixtures/demo/prds/ai-proactive-outreach.md`, set a tier and select Generate drafts: the jobs reach "done" with MockLLM. Then log in as the viewer: the controls are disabled with explanations.

## Out of scope
- The Aha! import dialog (S27c); the draft viewer, citations, checks, copy and download (S38); the full end-to-end spec and checkpoint 3 (S38).
- Approve, reject or redline of drafts, review queues (S36, S38b). Triggers and optional-asset switches, the gaps panel (S24), the LLM fact-confirm screen (S22). Portfolio views, SSE progress, metrics.

## Notes
- 2026-12-03: the original card (S27 with S38 folded in) was split by ADR-0008. The import preview moved to S27c, the draft viewer, e2e flow and checkpoint 3 to S38, and the theme to S27a.
- **Size:** about 1,500 lines of source and about 900 of tests and fixtures, against a budget of 650. No criterion was left open, so the work was not split. The weight is in `PlanTab` (tier, recommendation, plan table, jobs, Generate) and `ContextTab` (notes, upload, facts, remove), and in `SolutionPage.test.tsx` (24 tests). Reviewers: the card was too small for what it lists.
- **Deviations:**
  - `dialog.tsx`, `textarea.tsx` and `select.tsx` were written by hand from the `radix-ui` package that is already installed (no `npx shadcn add`, no new dependency). The tier list is a **native `<select>`**: the browser's list is keyboard-operable and announced without a custom listbox.
  - "Use T2" sets the tier directly (one audited `PUT .../tier`); it is the user's explicit action and shows only for a tier the loaded catalog has and that is not already set. A recommendation naming an unknown tier (MockLLM does this) shows as a chip with no button.
  - "Recommend a tier" sends `regenerate: true` once a recommendation or an earlier job for that asset exists, and is disabled while that job is queued or running; "Retry draft" always sends it.
  - Generate is blocked in the UI only for a missing permission or a missing tier (the card's two cases). When there is no context, or nothing can be drafted, the backend's own reason shows in the alert under the button.
  - After a remove, "Document removed" (or "Note removed", "Aha! file removed") is said in a status message, because the row and the dialog are gone.
  - `useJobs` is called by `SolutionPage`, not by the Plan tab, so polling and the "drafts changed" refresh work whichever tab is open. The progress line counts only jobs of assets in the current plan.
  - `SOLUTION_TABS` is in `lib/navigation.ts` (a page file may not export constants: fast refresh).
- **Found by the tests and fixed:** Radix restores focus only to a `DialogTrigger`, and the remove dialog is controlled without one, so focus was lost on close. `ContextTab` now returns it to the row's button, or to the Facts heading once the row is gone. The test setup needed Node's own `FormData` and `File` for uploads (`src/test/multipart.ts`); jsdom's make a slow upload fail with a content-length mismatch.
- **Review:** `code-reviewer` was BLOCKED once (the UI showed the backend's raw `detail` text) and PASS WITH NITS on the second pass. Fixed: errors go through `lib/errors.ts` (`errorMessage`, `couldNot`), which builds "Could not [action]. [Reason]." only from a string `detail` on an answer below 500; `useJobs` reads the drafts again when the set of draft versions changes; the Recommend and tier-set cases above; the unused `trigger` prop; a 403 on the list shows `ForbiddenPage`; the dialog comment.
- **Follow-ups:**
  - The upload's `accept` list (`.md,.txt,.docx,.pdf`) is a hard-coded hint; the server's limits are not exposed by any endpoint. S27c or later could add one.
  - Facts are grouped from `GET .../facts`; there is no sources endpoint, so a source with no current fact cannot be listed or removed.
  - A draft's "Last updated" shows its latest version's time. S38 replaces the list with the viewer.
  - The e2e spec for this flow is S38's (checkpoint 3); S27 only keeps the existing specs passing.
  - The first test of a page file renders the router cold and took 1.8 s with all test files running; the open-page helpers wait up to 5 s. If other pages' tests start to flake the same way, raise `asyncUtilTimeout` once in `src/test/setup.ts`.
- **Manual check (done):** API, worker (`MockLLM`) and Vite on a throwaway database and the real catalog, driven in headless Edge: create a solution, add a note, upload `ai-proactive-outreach.md`, set T3, Generate drafts, "3/3 drafts ready" with 3 drafts listed; then as the viewer every control was disabled with an explanation. No Bedrock call.
