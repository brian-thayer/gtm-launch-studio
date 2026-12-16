# S46b: Orientation: who approves what on the board, a way back to the launch, the file type of every asset

Status: todo
Milestone: ML
Depends on: S46a, S46f (the approver roles it shows are the two working roles)
Human in the loop: no (decided at checkpoint L2, 2026-12-16: see "Checkpoint L2 feedback" in the S46a card)
Size budget: about 400-600 changed lines plus tests, one session. A small additive backend change and a frontend change.

## Goal
Three things that left the user lost at checkpoint L2:
1. The launch board says which role approves each asset.
2. A solution page links back to its launch's board.
3. Every asset says which file it produces, and the real file is the main download.

## Why it matters
At L2 the user signed in as the PMM and the PM and could not tell which assets they were expected to review, could not get back from a solution to the board, and saw a text outline where they expected a PowerPoint. The files themselves are good (the user opened the packs and approved the templates): the app only hides them.

## Read first
- `docs/plan/steps/S46a-team-launch-demo.md`, "Checkpoint L2 feedback".
- Backend: `domain/readiness.py` (`Column`, `board_columns`, `approver_coverage`), `services/board.py` (where the columns are built), `api/schemas/board.py` (`BoardColumnResponse`, `RoleRefResponse`), `domain/planner.py` (`PlanItem`), `api/schemas/generation.py` (`PlanItemResponse`, `AssetSummaryResponse` has `formats`, `primary_format` and `renderable_formats`), `render/registry.py` (`renderable_formats`), `catalog/families.py` (`KNOWN_FORMATS`).
- Frontend: `components/launches/BoardTab.tsx`, `ApproverCoverage.tsx`, `lib/board.ts`, `pages/SolutionPage.tsx`, `pages/LaunchPage.tsx`, `routes/index.tsx` (the solution route), `components/drafts/DraftViewer.tsx` (`DownloadMenu`, the header), `PackPanel.tsx`, `components/solutions/PlanTab.tsx`, `hooks/useLaunches.ts`.
- `docs/ux-content-rules.md` for every new string.

## Create / modify
**Backend (additive only)**
- A closed table of human labels for the file formats, next to `KNOWN_FORMATS` (`pptx` is "PowerPoint (.pptx)", `docx` is "Word (.docx)", `pdf`, `html`, `md`, `json`, `mp4`, `srt`), and a test that it covers every known format (a new format can't land without a label). The UI keeps no list of formats.
- `Column` and `BoardColumnResponse` gain `approver_roles` (`{key, label}` from `catalog.approver_roles_for`, empty for a type that is not defined yet), `primary_format` and `primary_format_label` (None for an undefined type). `PlanItem` and `PlanItemResponse` gain the same two format fields. `AssetSummaryResponse` gains `primary_format_label`.
- Regenerate `frontend/openapi.json` and `schema.d.ts` (`test_openapi_contract.py` fails otherwise).

**Frontend**
- **Who approves what.** The Board tab gets a "Who approves what" list above the grid (a `<details>`, open), grouped by approver role (two roles after S46f: PMM and Enablement): each role's label, then the assets it approves, from `columns[].approver_roles`. It is shown to everyone, and the person's own roles are marked ("You") from `me.role_info`. Each column header's `title` and accessible name also say "Approved by Product Marketing (PMM)" (or "... or Enablement" where both approve). **Do not redesign the grid here** (S46c and S46d do): keep the header text as it is and add only the title, the accessible name and the list.
- **Breadcrumb.** A `Breadcrumbs` component (`<nav aria-label="Breadcrumb"><ol>`, the last item `aria-current="page"`). `SolutionPage` shows "Launches › {launch name} › {solution name}" when the solution has a `launch_id` (the launch comes from `useLaunch`; the launch links to `/launches/$id?tab=board`, "Launches" to `/`), and "Solutions › {solution name}" otherwise. `LaunchPage` shows "Launches › {launch name}". While the launch loads the item shows no name rather than a wrong one.
- **File type.** The draft viewer's header says "Deliverable: PowerPoint (.pptx)" from `primary_format_label`. The primary download becomes a button, "Download PowerPoint (.pptx)", with the other `renderable_formats` in the menu ("More formats"); PDF keeps its fetch-first behaviour (S40d). A primary format with no renderer yet shows the label and "Not available yet" and no button. A line above the text says it is the working text and that the file is built from this version. The Plan tab lists each item's deliverable, and the board's column title carries it. The asset pack panel says each file is the asset's main format.

## Interfaces and contracts
- `GET /api/launches/{id}/board`: each column has `approver_roles: [{key, label}]`, `primary_format`, `primary_format_label`.
- `GET /api/solutions/{id}/plan`: each item has `primary_format` and `primary_format_label`.
- `GET /api/solutions/{id}/assets` and `.../assets/{key}`: `primary_format_label` beside `primary_format`.
- Nothing else changes. No new endpoint, no permission change, no audit event.

## Acceptance criteria
- [ ] The board's columns carry their approver roles and file format, and `test_openapi_contract.py` passes.
- [ ] On the board, as Priya (PMM) and as Peyton (Enablement), the "Who approves what" list shows the assets each role approves and marks the signed-in person's own role; an admin sees the same list.
- [ ] Every column header names its approvers in its title and accessible name.
- [ ] From the board, opening a solution shows "Launches › {launch} › {solution}", and the launch link lands on that launch's Board tab. A solution in no launch shows "Solutions › {solution}". The launch page has its own breadcrumb.
- [ ] A pitch deck's viewer says "Deliverable: PowerPoint (.pptx)" and its first action is "Download PowerPoint (.pptx)"; a sales play says Word (.docx). The Plan tab and the board column title show the same.
- [ ] A format table test fails when a known format has no label.
- [ ] No new string breaks `docs/ux-content-rules.md`.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api
npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
Check the ports first (the e2e adopts an API already on 8000 and writes into its database).

## Out of scope
- The board's layout and its horizontal scrolling (S46c, S46d).
- Keeping the board's filters when you come back from a solution (S46d: they need to live in the URL).
- Word or PowerPoint template changes: the user opened the packs at L2 and approved the files.
- Previewing a .pptx in the browser, storing generated files, or building files ahead of a download.
- Any change to who may approve.

## Notes
