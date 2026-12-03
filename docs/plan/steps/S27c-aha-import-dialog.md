# S27c: Aha! import preview dialog (replaces the S19 wizard in V1)

Status: todo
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
