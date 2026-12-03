# S27: Solution workspace UI: solutions, context, tier, plan and Generate (trimmed for the generate-first slice)

Status: todo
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
