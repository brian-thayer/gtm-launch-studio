# S38b: Review in the app: approve, request changes, reopen, and "Ready for my review"

Status: done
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
- [x] Pat sees Approve disabled on a battlecard with the PMM note. Priya sees it enabled.
- [x] Request changes can't be sent without a comment.
- [x] After a decision, the board cell and the dashboard count update without a reload.
- [x] e2e: Priya drafts, requests changes on her own battlecard, regenerates (the feedback is reflected in the MockLLM call log or prompt fixture), and approves. The board shows Approved.
- [x] No text in the UI implies approval for a version that isn't approved.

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
Deviations:
- **Backend change the card didn't list.** The card says whether a person can review comes from the API's `can_review` and the role labels from the asset's approver roles, but `AssetSummaryResponse` (the draft viewer's data) had neither; only the board cell had them. Added `approver_roles` (`{key, label}`) and `can_review` to `AssetSummary` and its response, and made `DraftService.list_assets` and `get_asset` take the actor. The rule is the board cell's (the actor holds an approver role and a decision is open), and it ignores jobs: the panel handles "a draft is being written" itself. Additive; OpenAPI and the typed client regenerated; two API tests added. `RoleRefResponse` moved from `schemas/board.py` to `schemas/reviews.py` (same OpenAPI name) to avoid a circular import.
- **The e2e can't read the prompt.** The card wants the reviewer's feedback seen in the MockLLM call log. The worker is a separate process with its own mock, so a Playwright test can't read it. `e2e/review.spec.ts` shows the requested change leading to Version 2 and the approval; the backend tests (`test_prompting`, `test_reviews`) check the feedback reaches the prompt.
- **The e2e uses the GTM Brief and Release Digest, not the battlecard.** The e2e runs on the demo catalog, where the battlecard is approved by pmm, product and support, so nobody can be refused on it. The GTM Brief and Release Digest are pmm only; Pat is refused on the Release Digest and approves the Capability Summary (product). The real catalog's "Pat can't approve a battlecard" is covered by `test_review_real_catalog.py` (S36).
- The two guards on "approv" (`SolutionPage.test.tsx` and `e2e/solution-flow.spec.ts`) now say what is still true: Context and Plan have no approval words or buttons, and nothing says "Approved by" before a decision.
- The board's colours were checked with the dataviz validator (the result is in `frontend/CLAUDE.md`, "ReadinessBar"). Nothing was recoloured.

Follow-ups (not built):
- "Set tier" is still shown to an administrator, who gets a 403 (S36's follow-up named S38b; the API has no field that says who may set a tier, so hiding it needs one).
- The import wizard doesn't show `tiers_not_applied`.
- Per-asset assignment and co-approvers (backlog).
- `PackPanel` and `DraftsTab` docstrings still say "not approved" / "nothing here approves".
- The viewer's banner date is local time and the backend's pack banner is UTC, so they can differ by a day near midnight.
- An optional "since my last visit" cue on Home.
