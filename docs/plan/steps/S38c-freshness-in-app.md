# S38c: Freshness in the app: severity on the board, import impact, keep, defer, selective update

Status: todo (revisit after checkpoint L1)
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
- [ ] After re-importing an edited file, the Imports tab's impact for that import lists exactly the assets the API reports, with severity.
- [ ] The viewer's What changed panel shows the old and new values and who imported them.
- [ ] Keep, as Priya, turns a PMM asset's cell fresh, and its approval stays. Pat sees Keep disabled with the note.
- [ ] Defer hides the cell from the default "Needs update" filter, and it reappears after a further change.
- [ ] A selective Update drafts over two solutions queues only those, and cells return to ready for review.
- [ ] Version compare shows added and removed lines with a text marker, never colour alone.

## Verification
```bash
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
cd ../backend && uv run pytest -q tests/api/test_openapi_contract.py
```

## Out of scope
- Per-user "since your last visit".
- Assigning updates to people.

## Notes
