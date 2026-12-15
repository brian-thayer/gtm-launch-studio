# S27d: Aha! import wizard and import history

Status: done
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

**Built 2026-12-14.** Frontend only: no backend or OpenAPI change. The wizard, the Imports tab and the Aha! reference column were checked against the real backend (e2e) and the demo workbooks `aha_launch_mix.xlsx` and `aha_export_v2.xlsx` (screenshots read, throwaway spec deleted).

### Deviations

- **The preview sends the file again; there is no `blob_key` call.** `POST /api/aha/launch-preview` takes a multipart `file` only (S17b: "re-uploading the file per page"), so `useLaunchImportPreview` sends the file once per page of 200 rows and returns every row (a sheet may have up to 5,000 rows, so up to 25 uploads one after another; see the follow-ups). The wizard needs every row's index to build the import, so paging and search are on screen over rows it already has. Search is client-side because the API has no search parameter. Backend follow-up: a `blob_key` option on the preview.
- **Step 4 is a confirm screen**, not just a button: it counts what will import per launch, the tiers, the names to save, says an unconfirmed move is skipped, and says how many facts the file no longer carries (the S17c follow-up: a re-import retires them; "Their history stays."). The count is the sum of the API's per-row `facts.retired` over the rows that will import. The button is there ("Import {n} solutions", "Importing...").
- **`ImportWizard` is a sibling dialog opened through a context, not a Radix `Dialog` around its children** (`AhaImportDialog`'s shape). On Home it sits inside Create launch's dialog, and a nested root takes that dialog's `DialogTrigger` (six Create launch tests timed out until this was changed). See frontend/CLAUDE.md.
- **`rowMoves` reads the row's current launch when the chosen target is not the default.** The preview's `moves` is computed for each group's default target only, so a group sent to another launch in step 2 would show the wrong move notice. It is presentation only: the import decides again and skips an unconfirmed move with its reason.
- **A group's naming warning has a fixed sentence** ("This name doesn't follow the launch naming pattern."): the group response has `conforms` only, not the API's own text.
- **The 422 body is read through a runtime guard** (`missingColumnsMessage`), not a type: the generated client has no body for it. The message is built from `missing_required`, so it is the card's text when both columns are missing and names the one that is when only one is. `expected_headers` is not used.
- **Both hooks invalidate the launches' and solutions' queries**, as the card says. For the preview the reason is the launch picker: it reads `GET /api/launches`, which should be current when the person chooses.
- **A file that fails to read forgets the last one.** The file, its preview and the choices change together, on success only. A new file that fails clears all three (the old `blob_key` would otherwise import under the new file's name); a sheet that fails to load keeps the file and the sheet still shown. Found by the first review.
- **"Save as an Aha! launch name" is unticked whenever a group's launch changes** (the select and the "Use {launch}" button). Found by the second review: the tick carried to a launch the person doesn't own, where the box showed unticked and disabled but the import still sent `save_alias: true`, and the API (owner-only) would have failed the whole import with a 403.
- **Result step finds each launch from the API's answer** (`solutions_created[].launch_id`, `solutions_moved[].to_launch_id`; an updated row stays in the launch its group was matched to), not by matching a created launch's name.
- **Small additions:** `Check` (a labelled native checkbox), a "Launch change" column in the review table, a write-permission note on the launch page for the Import button, and the Solutions tab's "Aha! reference" column now shows `aha_reference` (the S17b follow-up; `SolutionResponse` has carried it since S17c).

### Follow-ups

- A typed OpenAPI model for the missing-columns 422 (`missing_required`, `expected_headers`).
- A `blob_key` option on `launch-preview`, and the plan cached per upload, so a big file is not read and planned once per page.
- Put the naming-warning sentence, and a "can save alias" flag, in the group response (S17b follow-up); the wizard now reads `GET /api/launches/{id}` per target launch to disable "Save as an Aha! launch name" for a member who is not an owner.
- A preview that takes the chosen targets, so `moves` needs no re-derivation in the UI.
- No "tick all" or "untick all" for a group's rows.
- An import that changes nothing leaves no record (S17c), so it has no line on the Imports tab: step 5 says "Nothing changed" and the tab shows nothing new.
- The Imports tab shows every import with no paging (the API has none).
- **Prioritise the `blob_key` follow-up:** a sheet may have up to 5,000 rows (`aha_max_rows`; 500 is the import cap), so a big file is up to 25 sequential uploads of a file of up to 10 MB. (The wording in `useAha.ts`, this card and `frontend/CLAUDE.md` is corrected.)
- "Save as an Aha! launch name" shows its owner-only note while the launch is still loading, even to an owner.
- The missing-columns sentence reads "no A or B or C column. Add both columns" if a third required column is ever added (two today).
- For a near match the person isn't a member of, the note says "Matches {launch}, which you are not in", which presents a near match as a match.
- When every included row is blocked or has an unconfirmed move, step 4 says "Import 0 solutions" on a disabled button with no explanation, and nothing warns about the 500-row import limit before the API's 422.
- `launchPreview` (fixtures) is hand-written, not the backend's own preview of `launch_groups.csv`, and nothing checks they stay alike; the e2e covers neither the near match nor the off-pattern name. Add a backend contract fixture or those e2e cases.
- The change is about 1,550 lines outside tests, against a 600–800 budget (the confirm step, the Imports tab's report, the result step and `Check` are most of it).

### Review
- First review BLOCKED: a file that failed after a good one left the old preview importable; IDs built from group names had spaces (ARIA). Fixed with tests.
- Second review BLOCKED: `save_alias` carried over to a launch the person doesn't own. Fixed with a test that fails without the fix.
- Third review PASS WITH NITS (all six criteria met, no invariant broken). Fixed from it: the "Nothing changed" sentence when rows were skipped, a drop while a file is being read, a failed import's error after Back, the row-cap wording and the fixture's docstring, each with a test that fails without the fix. The rest is in the follow-ups.
- One run of the full e2e suite had one failure (`expect(locator).toContainText` failed; the test name was not captured). Two later full runs passed 14/14 and six parallel runs of the new test passed. It is probably one of the Activity-row assertions in `auth.spec.ts`, which read the newest rows of a feed that other specs write to in parallel.
- **Changed by S16c (ADR-0011, 2026-12-15):** `MatchStep`'s "Matches X, which you are not in" branch is gone. A near-match group starts with no choice ("Choose a launch") and Next stays off, with a status line, until it is set (`GroupChoice.pending`, from the API's `needs_choice`).
