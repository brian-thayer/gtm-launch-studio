# S27c: Aha! import preview dialog (replaces the S19 wizard in V1)

Status: done
Milestone: MV (see ADR-0007, ADR-0008)
Depends on: S27, S17
Human in the loop: no
Size budget: about 450 lines of frontend source and tests, one session

## Goal
A user uploads an Aha! CSV or XLSX export, sees how each column of the chosen row will be read, chooses which columns to include, and creates a solution from the row or adds it to an existing one.

## Why it matters
Aha! exports differ from one solution to the next. The preview makes the importer's reading visible before anything is written, and it is the fastest way to give a solution rich context.

## Read first
- `frontend/CLAUDE.md`, `docs/ux-content-rules.md`, ADR-0007 (the import rules: one row is one solution, pass-through, aliases tag and don't duplicate, no silent matching).
- `backend/CLAUDE.md` "Aha! import", and the `POST /api/aha/preview` and `POST /api/aha/import` schemas in `src/api/schema.d.ts`.
- The S27 pages and hooks (`SolutionsPage`, `SolutionPage`, `useSolutions`).

## Create / modify
- **`components/AhaImportDialog.tsx`**, opened by "Import from Aha!" on `SolutionsPage` and on the Context tab of `SolutionPage`:
  - **Step 1:** select a file ("Drag and drop or select an Aha! export (.csv, .xlsx)"). While it runs, "Uploading file...".
  - **Step 2, the preview:**
    - Sheet tabs, and a row picker showing label and index.
    - The column table: header, role chip ("Recognised", "Passed through", "Ignored", each with text and an icon), sample value, and an "Include column" switch per column. Ignored columns are off by default.
    - The tier hint ("File says T1", a suggestion only).
    - The target: **Create solution** or **Add to existing solution** (a select, "Select a solution"). When the dialog is opened from a solution, it starts as "Add to existing solution" with that solution selected.
  - **Step 3, the summary:** "Imported row 'X': 12 added, 2 changed, 3 unchanged", and an "Open solution" link. A no-change import says "Nothing new in this row".
  - Focus is trapped in the dialog and returns to the trigger. Each step has a heading. Errors use the "Could not ..." pattern.
- **Hooks:** `useAhaPreview` and `useAhaImport` mutations. Import invalidates `useSolutions`, `useSolution` and `useFacts`.
- Add the "Import from Aha!" action to the `SolutionsPage` empty state.
- **Tests:** roles and chips, include toggles (ignored off by default, sent as `include_ignored` and `exclude`), the tier hint, switching sheet and row (a new preview), new versus existing target, the summary counts, the no-change answer, an upload error, and disabling for users without `import:run` or `context:write`.

## Interfaces and contracts
The dialog sends what the preview returned (`upload_id` or blob key, sheet, row index, include and exclude lists). It never matches a row to a solution by itself, and it never sets the tier.

## Acceptance criteria
- [ ] `npm run test` covers the cases above and passes; `lint`, `typecheck` and `format:check` pass.
- [ ] Importing never sets the tier and never starts generation. The hint shows only as a chip.
- [ ] Copy follows `docs/ux-content-rules.md`; status chips are not colour only.

## Verification
```bash
cd frontend && npm run lint && npm run typecheck && npm run format:check && npm run test && npm run e2e
```
Manual check: import a row from `fixtures/demo/aha/aha_export_v1.xlsx` as a new solution. Then import another row into it: the summary shows changed and unchanged counts.

## Out of scope
- Multi-row merge, saved mapping profiles, status and stage mapping (S17b, S19). Aha! PDF (S20).

## Notes

- **Size: about 2x the budget** (about 450 lines estimated): the dialog is 410 lines after Prettier, the hooks, switch and upload helper about 80, the shared fixtures and handlers about 110, and the tests about 330. The overrun comes from the card's own scope (three steps, the column table, sheet and row switching, two entry points, about ten test topics), not from extras. Agreed with the user mid-step.
- **The dialog is split in two** (`AhaImportDialog`, the root and content; `AhaImportButton`, the trigger) and **wraps the page** (`SolutionsPage` puts it around its whole `<section>`). A single self-contained component put the dialog inside the empty state. Importing the first solution swaps the empty state for the list, which unmounted the dialog before the summary showed. Mocked tests never hit it (their list is never empty); a run against the real backend did. `AhaImportDialog.test.tsx` has the regression test, including focus returning to the new header button.
- **Tier chip text** is the catalog's label, so with the real catalog it reads "File says T1: Strategic launch", not "File says T1". `tier_hint` is a tier key (`t1`), looked up with `useTiers().tierLabel`.
- **`include_ignored` and `exclude` are header text**, not slugs: that is what the backend matches. Two columns with the same header text would be ambiguous (backend contract, not changed here).
- Added by hand: `components/ui/switch.tsx` (the `radix-ui` package was already installed, so no CLI run) and `lib/upload.ts` (the multipart serializer, now shared with `useAddDocument`). `SolutionsPage` copy changed in two places, with the existing tests updated: the empty state ("Create a solution or import one from an Aha! export to start.") and the reader note ("...create or import them").
- Small extras: "Solution created" in the summary, "Showing the first 200 of N rows" when a sheet has more rows than the picker lists (`PICKER_ROWS`), a message for a file with no rows, and a note for a user who has `context:write` but not `import:run` (no role has that mix in V1; `permissions_for` gives approver roles both).
- **Manual check done** against the real API, the demo catalog and `fixtures/demo/aha/aha_export_v1.xlsx` with a throwaway Playwright spec: row 1 became a new solution ("AI Proactive Outreach", no tier, no drafts), then row 2 ("CRM Lite") was added to it with changed and unchanged counts. With the **real catalog** the preview of row 1 gives `tier_hint: t1`, 4 recognised and 18 passed-through columns. With the demo catalog every column is "Passed through" and there is no hint, because the aliases tag real-catalog keys the demo catalog lacks.

Follow-ups:
- **No e2e spec was committed.** The throwaway spec passed alone (6.8 s) but added enough load to the shared run that other specs failed. S38 should add the import to its end-to-end spec together with a fix for the suite, below.
- **`npm run e2e` is flaky at the default worker count.** With 7 workers on 14 cores the one shared API saturates (a preview took 5.5 s, a catalog reload 9 s) and specs reach 20 to 30 s against a 30 s limit. This happened before this step's changes were in (22.9 s) and again with only the existing specs; with `--workers=3` all 11 pass in 35 s. Pin `workers` or raise `timeout` in `playwright.config.ts`.
- `ActivityPage.test.tsx` failed once in a parallel run (the first render exceeded the default 1 s `findBy` timeout) and passed alone and in three later full runs. Give its first query the same 5 s as the solution tests.
- The row picker lists at most 200 rows (`PICKER_ROWS`); a later row of a bigger file can't be reached from the UI. Needs a row-number input or paging in S17b/S19.
- Step 2 has no "Select another file": close the dialog and open it again.
- The empty state still says "...or import one from an Aha! export" to a user who has `context:write` but not `import:run`; the disabled button's note explains. No V1 role has that mix.
- Review: `code-reviewer` PASS WITH NITS (nothing blocking). Fixed: the "no rows" message now names the sheet when a later sheet is empty, an earlier import's error clears when the row or sheet changes (both with a test), and `frontend/CLAUDE.md` has the serializer's new home, `ahaHandlers` and the dialog-wraps-the-page rule.
- The working tree also holds three unrelated Tailwind class rewrites (`brand.tsx`, `ui/table.tsx`, `index.css`) and `.claude/plans/` from before this step. They are not part of it and are not in its commit.
