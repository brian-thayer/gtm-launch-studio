# S38c: Freshness in the app: severity on the board, import impact, keep, defer, selective update

Status: done
Milestone: ML
Depends on: S37, S38b
Human in the loop: no
Size budget: about 500–700 changed lines plus tests, one session.

## Goal
The team can see, for each import, which solutions' assets it affected and how much. They can read exactly what changed for an asset, then keep it, defer it or update it, one at a time or selectively across the launch.

## Why it matters
This is the user's "which pieces of which solution changed since the last Aha! import, and do we act now or later" requirement, made visible.

## Read first
- `docs/plan/steps/S37-freshness.md`: the contracts.
- `frontend/src/components/drafts/DraftViewer.tsx`: the "Context changed since this draft" badge, which this replaces.
- `frontend/src/components/solutions/DraftsTab.tsx`: the `context_changed` icon.
- `frontend/src/components/imports/FactChangeList.tsx` (S27d).

## Create / modify
- **`src/hooks/useFreshness.ts`:** `useFreshness(versionId)`, `useKeepCurrent`, `useDefer` and `useImportImpact`.
- **`BoardTab.tsx`:**
  - cells show "Needs update · Minor", "Approved, needs update · Major" or "Deferred" (icon plus text);
  - filters for severity and deferred;
  - **Update drafts**: select solutions and assets, preselected to moderate and major, not deferred. The dry-run count feeds a confirmation ("Update 7 drafts for 3 solutions?").
- **`ImportsTab.tsx`:** each import's detail gains an **Impact** section. For each solution, it lists the affected assets with severity and links to them, next to the fact changes.
- **`src/components/drafts/FreshnessPanel.tsx`** in the viewer:
  - "What changed since this draft": each changed or removed cited fact (old to new, "{n}% of the text changed", who, which import, when), required context added, and a tier change;
  - **Keep current draft** (a dialog with a required reason; disabled with a `PermissionNote` when the user isn't an approver);
  - **Defer update** (a dialog with a reason);
  - **Update draft** (regenerate);
  - the history of keeps and defers.
- **`src/components/drafts/VersionCompare.tsx`:** a line diff of `rendered_md` between two versions, as a redline. The diff runs in the browser over two API strings; no business rule is involved.
- **Remove the `context_changed` reads.** Drop the alias in the backend schema if S37 kept it, and regenerate the client.
- **Tests:** `FreshnessPanel.test.tsx` and `BoardTab.test.tsx`. Add `e2e/freshness.spec.ts`.

## Interfaces and contracts
- The S37 endpoints only. Severity words come from the API.
- **Copy:**
  - "Keep current draft", "Defer update", "Update draft", "Update drafts".
  - The dialog title "Keep {asset} as it is?".

## Acceptance criteria
- [x] After re-importing an edited file, the Imports tab's impact for that import lists exactly the assets the API reports, with severity.
- [x] The viewer's What changed panel shows the old and new values and who imported them.
- [x] Keep, as Priya, turns a PMM asset's cell fresh, and its approval stays. Pat sees Keep disabled with the note.
- [x] Defer hides the cell from the default "Needs update" filter, and it reappears after a further change. (The reappearing is the API's rule; see Notes.)
- [x] A selective Update drafts over two solutions queues only those, and cells return to ready for review.
- [x] Version compare shows added and removed lines with a text marker, never colour alone.

## Verification
```bash
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
cd ../backend && uv run pytest -q tests/api/test_openapi_contract.py
```

## Out of scope
- Per-user "since your last visit".
- Assigning updates to people.

## Notes
- **Deviations from the card**
  - **"Update drafts" starts on defaults, not on ticked rows.** The card says "select solutions and assets, preselected to moderate and major, not deferred". The board already ticks rows and picks assets for "Draft missing assets" (nothing ticked means all), so "Update drafts" reuses them, and its two options start on "Moderate and major" and "Include deferred drafts" off (`UPDATE_FLOORS`, `BoardTab`). Nothing is pre-ticked for the person.
  - **A deferred cell reads "Deferred · Minor"** (the card says "Deferred"): the severity stays, because the update is waiting, not gone. Its icon is a pause (`cellIcon`), and the full account is in its title and accessible name.
  - **The Deferred chip has no count.** The API's `counts_by_status` count deferred cells under their stale status and give no count of their own, and the UI must not compute one. The stale chips' counts therefore include deferred cells, which the filtered view leaves out; a note under the filters says so ("Drafts you deferred are not shown in this view").
  - **Keep's reason is required in the UI** as well as in the API. **Keep is also off while a job is in flight**, which closes S37's follow-up (`can_keep` ignores jobs).
  - **Import impact is on the Imports tab only**, not on the wizard's result step (which shows the same `ChangeReport` without `impact`).
  - **Compare reads the older Markdown from the existing render route** (`GET /api/drafts/{id}/render?format=md`), because `older_versions` has summaries only; no backend endpoint was added. It is offered only when the asset's `renderable_formats` include `md`. The diff is line-based (`lib/diff.ts`) and refuses a pair that would need over 4 million table cells.
  - **The backend alias is gone, including from the pack manifest.** `VersionSummary.context_changed`, `VersionSummaryResponse.context_changed`, `PackAsset.context_changed` and the manifest's `"context_changed"` key were removed; `freshness.stale` replaces them. The OpenAPI file and `schema.d.ts` were regenerated (the diff is the removed field), and seven backend tests now read `freshness.stale`.
  - **`e2e/review.spec.ts`** needed one change: its `getByText("Version 2")` also matched the new "Compare version 2 with" label, so it is now `exact`.
- **How the acceptance criteria were tested**
  - Import impact: `ImportsTab.test.tsx` ("impact on drafts") and `e2e/freshness.spec.ts` after a real re-import of an edited file.
  - What changed panel (old and new, who, the import's file name): `FreshnessPanel.test.tsx` and the e2e.
  - Keep as Priya (up to date again, approval stays, no job queued) and Pat (disabled with the roles that can): `FreshnessPanel.test.tsx` and the e2e.
  - Defer hides the cell from the "Needs update" view: `BoardTab.test.tsx` ("freshness") and the e2e. **"It reappears after a further change" is the API's rule** (the deferral lapses when the fingerprint changes, S37's `test_a_deferral_holds_while_the_same_changes_are_outstanding_and_lapses_on_a_new_one`); no frontend or e2e test drives a third import. The UI shows the API's `deferred` flag as it is.
  - Selective Update drafts over two solutions: `BoardTab.test.tsx` ("Update drafts": defaults, dry-run body, confirm, only the ticked solutions, nothing to update, cap, no permission) and the e2e (two solutions, only the two left, cells return to ready for review, the kept approval and the deferred draft untouched).
  - Version compare markers: `VersionCompare.test.tsx` and `lib/diff.test.ts`. **The e2e compare says "No differences"**: the mock model writes the same text for every version, so the redline itself is covered by the component tests.
- **Follow-ups**
  - The board has no per-cell `can_keep` (the viewer has it).
  - A `deferred` count in the API's `counts_by_status` would remove the mismatch between a stale chip's count and the filtered view.
  - A severity chosen with a non-stale status (for example Approved and Major) always shows nothing; harmless, but it can look broken.
  - The wizard's result step could show the impact too.
  - A frontend test that refetches with `deferred: false` would pin "it reappears after a further change" in the UI.
  - Size: about 1,500 changed source lines against the card's 500 to 700 (the panel, the dialog, the compare, the filters and the impact list are each a component); nothing outside the card's scope.
- Reviewer (`code-reviewer`): **PASS WITH NITS**, nothing blocking. Fixed: `hidesDeferred` restated `cellFilter`'s rule, so it is now one exported `leavesOutDeferred` (`lib/board.ts`) with a test. The rest are the follow-ups above.
