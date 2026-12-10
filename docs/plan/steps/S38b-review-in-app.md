# S38b: Review in the app: approve, request changes, reopen, and "Ready for my review"

Status: todo (revisit after checkpoint L1)
Milestone: ML
Depends on: S36, S27f
Human in the loop: no
Size budget: about 400–600 changed lines plus tests, one session.

## Goal
Reviewers decide on drafts in the draft viewer. Everyone sees the review state and history. Each person can filter the board, and see on the dashboard, the drafts waiting for their review.

## Why it matters
It turns the board into a team workflow: drafters see what came back, and approvers see what is theirs.

## Read first
- `docs/plan/steps/S36-review-approvals.md`: the contracts and messages.
- `frontend/CLAUDE.md`: the "No approval UI in V1" rule, which this step removes.
- `frontend/src/pages/SolutionPage.test.tsx`: the guard against "approv" text and approve buttons (about lines 690–705), which this step replaces.
- `frontend/src/components/drafts/DraftViewer.tsx`: the banner (about line 332) and the badges.

## Create / modify
- **`src/hooks/useReviews.ts`:** `useReviewHistory` and `useDecide`. A decision invalidates the asset, `["launches", id, "board"]` and the pack summary.
- **`src/components/drafts/ReviewPanel.tsx`** in the viewer:
  - the state badge (icon plus text);
  - **Approve**, **Request changes** (a dialog with a required comment) and **Reopen approval** (a dialog with a required comment);
  - each control is disabled with a `PermissionNote` when the API says the user can't decide, e.g. "Only Product Marketing (PMM) can approve this asset". The role labels come from the asset's approver roles in the API, not the UI;
  - the review history list (who, role, decision, comment and when).
- **`DraftViewer.tsx`:** the banner follows the state: "Draft, not approved", "Changes requested by {name}" or "Approved by {name}, {date}".
- **`BoardTab.tsx`:** a "Ready for my review" filter (cells with `can_review` and `ready_for_review`) and "Changes requested" in the status filters.
- **`HomePage.tsx`:** a "Waiting for your review: {n}" line per launch card, from `readiness.ready_for_my_review` on `GET /api/launches` (added in S36).
- **`frontend/CLAUDE.md` and `docs/ux-content-rules.md`:** remove the V1 approval rule and add the review copy (button names, dialog titles).
- **Tests:** replace the SolutionPage guard with tests of the new states and the disabled controls. Add `ReviewPanel.test.tsx`, and `e2e/review.spec.ts`.

## Interfaces and contracts
- The S36 endpoints only. Whether the user can review comes from the API's `can_review`. The UI never compares roles.
- **Copy:**
  - "Approve draft", "Request changes", "Reopen approval".
  - The dialog title "Request changes to {asset}?".
  - On success: "Draft approved" and "Changes requested".

## Acceptance criteria
- [ ] Pat sees Approve disabled on a battlecard with the PMM note. Priya sees it enabled.
- [ ] Request changes can't be sent without a comment.
- [ ] After a decision, the board cell and the dashboard count update without a reload.
- [ ] e2e: Priya drafts, requests changes on her own battlecard, regenerates (the feedback is reflected in the MockLLM call log or prompt fixture), and approves. The board shows Approved.
- [ ] No text in the UI implies approval for a version that isn't approved.

## Verification
```bash
cd backend && uv run pytest -q
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```

## Out of scope
- Staleness and Keep current draft (S38c).
- Redline compare (S38c).
- Comments that aren't review decisions.

## Notes
