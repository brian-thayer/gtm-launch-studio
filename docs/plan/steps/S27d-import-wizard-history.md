# S27d: Aha! import wizard and import history

Status: todo
Milestone: ML
Depends on: S17c, S27b
Human in the loop: no
Size budget: about 600–800 changed lines plus tests, one session.

## Goal
From the dashboard, or from a launch page, a user imports an Aha! export in one guided flow:
- map launch groups;
- review each row with its Aha! identifiers, match and tier;
- import;
- see what changed.

Each launch keeps a readable history of its imports and their changes.

## Why it matters
This is how a team brings a whole release's context in, and how it tells whether a new export changed enough to act on.

## Read first
- `docs/plan/steps/S17b-launch-import-grouped.md` and `S17c-import-records-change-report.md`: the contracts.
- `frontend/src/components/AhaImportDialog.tsx` and `src/hooks/useAha.ts`: the existing single-row dialog, the multipart serializer and the column include and exclude controls.
- `docs/ux-content-rules.md`: dialogs, counts, errors and "(None)".

## Create / modify
- **`src/hooks/useAha.ts`:** `useLaunchImportPreview` (by `blob_key` after the first upload, so the file is sent once) and `useLaunchImport`. Both invalidate `["launches"]` and `["solutions"]`.
- **`src/components/imports/ImportWizard.tsx`**, a dialog or full-height sheet with steps:
  1. **Choose a file:** the sheet picker. A 422 for missing required columns stops here with: "This export has no Solution ID or Solution reference # column. Add both columns to the Aha! export, then select the file again."
  2. **Match launches:**
     - one row per group, showing its Aha! value, row count and a naming warning (icon plus text);
     - a "Select a launch" select (existing launches the user belongs to, "Create launch {value}", or "Skip these rows");
     - a near-match suggestion as a one-click choice;
     - a "Save as an Aha! launch name" checkbox.
  3. **Review solutions:**
     - a table per group with paging and search;
     - each row has a checkbox, Solution ID, reference #, name and a match badge: New, Update, Reference changed, No changes, Conflict, or Missing Solution ID;
     - a move notice with a "Move to this launch" checkbox;
     - the tier hint with a "Set tier" checkbox, and the facts count.
     - Blocked rows are unticked and disabled, with the reason.
  4. **Import:** the button reads "Import {n} solutions" ("Importing..." while busy).
  5. **What this import changed:** per-solution outcome and counts, each expandable to the fact changes. A link opens the launch.
- **Entry points:** an "Import from Aha!" button on the dashboard (unfiltered) and on the launch page (`launch_id` filter).
- **`src/components/launches/ImportsTab.tsx`** adds `imports` to `LAUNCH_TABS`. The history table shows when, who, file and summary counts. Opening a row shows its change report: per solution, the facts added, changed (old and new, with "{n}% of the text changed" from `change_ratio`) and retired.
- **`src/components/imports/FactChangeList.tsx`:** shared by step 5 and the Imports tab.
- **Single-row dialog:** `AhaImportDialog.tsx` shows the same missing-columns message and stays on the solution Context tab.
- **Tests:** `ImportWizard.test.tsx`, `ImportsTab.test.tsx` and handlers. Extend `e2e/launches.spec.ts`.

## Interfaces and contracts
- The S17b and S17c endpoints, through the generated client only.
- Change size is shown only as the API's `change_ratio`, as a percentage. Severity words (minor, moderate, major) arrive with S37 and are rendered as the API sends them. The UI never decides a band itself.

## Acceptance criteria
- [ ] The missing-columns 422 stops the wizard at step 1 with the message above.
- [ ] `launch_groups.csv` shows one group for `R1.2027` (after normalisation), a near-match suggestion for `R1 2027`, a warning for `WF-R-5 2027 R!`, and Skip preselected for `Parking lot` and blank.
- [ ] Conflict and missing-ID rows can't be ticked, and their reason is visible.
- [ ] After import, step 5 matches the API's response, and the launch's Imports tab lists the import.
- [ ] Importing the same file again shows every row as "No changes", and the change report shows no fact changes.
- [ ] Every control is keyboard-reachable. Each step has a heading. Focus moves to the step heading on Next.

## Verification
```bash
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
Manual check: import `fixtures/demo/aha/aha_launch_mix.xlsx` from the dashboard into two launches, then import `aha_export_v2.xlsx` and read the Imports tab.

## Out of scope
- Asset impact and severity of each change (S38c).
- Saved column mappings.

## Notes
