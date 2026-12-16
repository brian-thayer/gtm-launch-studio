# S36: Review state machine and approvals by the approver role

Status: done (2026-12-15)
Milestone: ML
Depends on: S32c
Human in the loop: yes (confirm the transition rules below, and the decision that admin does not imply approval)
Size budget: about 600–800 changed lines plus tests, one session.

## Goal
A launch member who holds an asset's approver role can approve a draft version or request changes to it, and can reopen an approval. Every decision is enforced in the service layer and audited. The board, packs and renderers show the real review state.

## Why it matters
"Approved" is a column the team works toward, and invariant 4 (only the gate's or asset's approver role approves) has never been exercised. This closes the governance blockers in `docs/production-readiness.md` section 1.

## Read first
- `docs/adr/0010-launches.md` ("Review") and `docs/adr/0002-auth-rbac-audit.md`.
- `backend/src/gtm_studio/domain/identity.py` `can_approve`, and `domain/catalog.py` `approver_roles_for` and `tier_decider`.
- `backend/src/gtm_studio/domain/asset.py`: `DRAFT_STATUS` and `STATUS_LABELS` ("S36 adds the others").
- `backend/src/gtm_studio/services/packs.py`, `render/pack.py` and `render/html.py`: where "Draft, not approved" is written.
- `backend/src/gtm_studio/domain/prompting.py` `render_asset` and `assemble`: the asset-specific layer, after the cache breakpoints.
- **Old POC reference:**
  - `../GTM Operating System/gtm_os/workflow/gates.py`: `approve`, `request_changes` and `_require`. Port the transition rules and their tests, not the structure.
  - `../GTM Operating System/config/prompts/writer.md.j2`: the "Reviewer feedback on the previous version" section.

## Create / modify
- **`domain/review.py`** (pure):
  - `ReviewState`: `ready_for_review`, `approved` or `changes_requested`.
  - `Decision`: `approve`, `request_changes` or `reopen`. S37 adds `keep_current`.
  - `state_of(decisions) -> ReviewState`.
  - `apply(state, decision) -> ReviewState`, which raises `ConflictError` on an illegal transition.
- **Migration `0015_asset_reviews.py`:** `asset_reviews` (`id`, `asset_version_id`, `decision`, `comment`, `reviewer_user_id`, `at`). It is append-only, with an SQLite trigger like `audit_events`, and indexed on `asset_version_id`.
- **`services/reviews.py`:**
  - `ReviewService.decide(actor, version_id, decision, comment)` and `history(actor, solution_id, asset_key)`.
  - It checks:
    - membership;
    - `can_approve(actor, catalog.approver_roles_for(asset_key))`;
    - that the version is the latest for its asset;
    - that no job for that asset is queued or running.
- **`services/solutions.py` `set_tier`:** requires `can_approve(actor, approver_roles_for(tier_decider))`. The S17b `apply_tier` path inherits this.
- **`domain/readiness.py`:** adds the `approved` and `changes_requested` cells, and `done` counts approved cells. The board cell gains `can_review`, `reviewed_by` and `reviewed_at`. `Readiness` on `GET /api/launches` gains `ready_for_my_review` (cells the actor can review that are `ready_for_review`).
- **`domain/asset.py` and the pack and renderer banners:** an approved version is labelled "Approved by {name}, {date}". Others keep "Draft, not approved" or show "Changes requested". `PackSummaryResponse.by_status` uses the real states.
- **`services/generation.py` and `domain/prompting.py`:** when the latest decision on the asset's previous version is `request_changes`, the next draft's asset-specific layer gets a "Reviewer feedback on the previous version" section. It carries the role label and the comment, fenced as data, and goes after the last cache breakpoint.
- **Routes and schemas:** `api/routes/reviews.py` and `api/schemas/reviews.py`. Regenerate the client.
- **Docs:** `backend/CLAUDE.md`, ADR-0007 (mark "No approvals" superseded by ADR-0010), and the README capability table.

## Interfaces and contracts
- **Transitions:**

  | From | Decision | To | Rule |
  |---|---|---|---|
  | `ready_for_review` | `approve` | `approved` | |
  | `ready_for_review` | `request_changes` | `changes_requested` | comment required |
  | `approved` | `reopen` | `ready_for_review` | comment required |

  Anything else is a 409. A new version always starts at `ready_for_review`. An approval never carries over to a new version.
- **`POST /api/asset-versions/{version_id}/review`** (`asset:review` + membership):
  - Request: `{decision, comment?}`.
  - Response: `{state, decided_by, decided_at}`.
  - 403 when the actor lacks the approver role, with a message naming the roles. 409 for an illegal transition, a version that isn't the latest, or a running job.
- **`GET /api/solutions/{id}/assets/{asset_key}/reviews`:** returns `[{version, decision, comment, reviewer{id, display_name, role_labels}, at}]`.
- **`AssetSummary` and the version responses** gain `review_state`, `reviewed_by` and `reviewed_at`.
- **Audit actions:** `asset.approved`, `asset.changes_requested` and `asset.reopened`. The comment is stored in `asset_reviews` only, not in audit details.

## Acceptance criteria
- [x] Pat (product) can't approve a `battlecard` (approver `pmm`): 403 naming "Product Marketing (PMM)". Priya can.
- [x] An admin with no approver role can't approve (invariant 4).
- [x] ~~A non-member approver gets 404.~~ Dropped by the user's decision: any holder of the approver role may approve, with no team requirement (ADR-0011). A test shows an approver who is on no launch's team approves.
- [x] Request changes without a comment is a 422. Approving a version that isn't the latest is a 409. Deciding while that asset's job runs is a 409.
- [x] Regenerating after a "Request changes" puts the comment in the prompt's asset-specific layer. The cache-stable prefix is byte-identical (a test compares the prefix hash).
- [x] Setting a tier needs the tier decider's approver role. A PMM-only user gets 403 (or the catalog's actual rule).
- [x] The pack manifest and the HTML banner say "Approved by …" only for approved versions.
- [x] Every decision writes one `asset_reviews` row and one audit event in the same transaction.
- [x] The transition table is tested exhaustively in `tests/unit/test_review_domain.py`.

## Verification
```bash
cd backend && uv run gtm db upgrade && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api && npm run typecheck
```

## Out of scope
- Co-approvers and claim-triggered reviewers (backlog).
- Edit capture and edit distance.
- Judges (S35).
- `keep_current` (S37).
- The UI (S38b). Until S38b lands, the frontend still shows "Draft, not approved" for unapproved drafts, so the current UI tests keep passing.

## Notes

**Decisions the user made before the build (2026-12-15).** All four were the recommended option.
1. The branch started from `main` after a fast-forward to the S16c commit (`70480d5`).
2. **Team membership:** any holder of the asset's approver role may approve; being on the launch's team is not required. The team only feeds approver coverage. This closes the open point in ADR-0011 and drops the card's "non-member gets 404" criterion.
3. **Tier setting:** `SolutionService.set_tier` and the import wizard's `apply_tier` need the tier decider's approver roles. In the real catalog that is `tier_classification`, approved by `product` only, so admin, PMM and the other roles can't set a tier. In an import the row still imports; a non-decider's tier is skipped and listed in `tiers_not_applied` with the roles that can set it.
4. **Transition rules** as in the table above. An admin without an approver role can never approve.

**What was built beyond the card's list, and where it differs.**
- `asset_reviews` has a **`seq`** column, unique with `asset_version_id`. The Windows clock ties, so `seq` gives the order, and two reviewers deciding at once raise one `IntegrityError` that becomes a 409. The card's separate index on `asset_version_id` was left out: the unique index serves it. The service does not lock otherwise (single-writer assumption).
- The audit event goes on entity `solution` (like `asset.draft_generated`), so a solution's activity feed shows the decision. The comment is stored in `asset_reviews` only.
- The checks run in this order: unknown version 404, asset type no longer in the catalog 409, role 403, comment 422, not the latest 409, job in flight 409, illegal transition 409. The role check comes before the comment check, so a person who may not decide learns that first.
- `ReviewResultResponse` gained `label`. `LaunchImportResponse` gained `tiers_not_applied`. `Readiness.ready_for_my_review`, the board cell's `can_review`, `reviewed_by` and `reviewed_at`, and `review_state`, `reviewed_by` and `reviewed_at` on the asset and version responses are as the card says.
- **Status words:** `draft_not_approved`, `approved` and `changes_requested`. An approved file says "Approved by {name}, {d Mon yyyy}" (day month year, no comma, per `docs/ux-content-rules.md`). The pack's own status is `approved` only when it holds at least one file, every file is approved and nothing planned is missing; anything else is `draft_not_approved` (conservative on purpose: a pack never claims more than it holds). The pack summary's `by_status` has all three.
- **Reviewer feedback in the prompt:** the section carries the role label, never the person's name, and the comment is quoted line by line with closing tags defanged. Only the redraft right after a `request_changes` gets it. The cached system blocks stay byte-identical (a test compares the prompt hash).
- The test catalog `catalog_min` declares two more roles, `pmm` and `product`, and its `classify` asset is approved by both. That is what lets the ~60 existing tests that set a tier sign in as Priya or Pat. Tests on the real catalog (`test_generation`, `test_cli_solution`, `test_pack_real_catalog`) set the tier as Pat (`product`). `dev_role_catalog_dir` no longer renames `role_a` to `pmm`, since `pmm` is declared now.
- The access matrix has a new `approver` kind (setting a tier, approving a draft: for a holder of the role; an administrator or `cs` gets 403) and two new rows for the review routes.

**From the review.** The first `code-reviewer` run was BLOCKED on the e2e break above (fixed). Non-blocking items fixed: SQLite "busy" or "locked" on the decision's insert is now the same 409 as a unique-key clash (the contention helper moved from `job.py` to a shared `db/repositories/contention.py`, with a test); the reviewer's name in the DOCX and PPTX status line goes through `clean()` (a test fails without it); `frontend/CLAUDE.md` no longer says there is no approval at all, and records that the new board colours were not run through the dataviz validator (S38b owns that); stale "Every draft is not approved" wording in three route docstrings was corrected, which changed the OpenAPI descriptions.

**Frontend (minimal, the UI is S38b).** The regenerated client made the typecheck fail, so: `CELL_STATUS` has icons and bar colours for `changes_requested` and `approved` (and `ready_for_review` got its own icon and colour, so it no longer looks like an approval); the fixtures and two test expectations carry the new fields; the board's status chips now list the two new statuses. No screen can approve yet.

**Follow-ups.**
- **S38b** builds the approve, request changes and reopen UI and the "Ready for my review" view. The draft viewer still says "Draft, not approved" for an approved draft until then (it reads the label from `status_label` only in the pack and renderers).
- **e2e:** `solution-flow.spec.ts` set a tier as the administrator, which now answers 403 (on the demo catalog the decider is approved by `pmm`). It signs in as Priya Marketing now. `launches.spec.ts` already did, so it was never affected. `npm run e2e` ran with ports 8000 and 5173 free, so it started its own API on `storage/e2e.db` and left the dev database alone: 15 passed.
- The Aha! import wizard does not show `tiers_not_applied` yet: a person without the role who ticks "apply tier" sees the rows imported and no tier set, with no explanation. S38b (or a small fix to S27d's wizard) should show the reason the API now returns.
- The board has no way to show "who can review this" beyond approver coverage; a per-asset assignment is a backlog item.
- Co-approvers and claim-triggered reviewers are still backlog. A catalog asset with several approver roles means any one of them approves.
- Concurrency is guarded only by the unique `(asset_version_id, seq)` key. With more than one API process the job-in-flight check can race a worker that queues a job a moment later; that is acceptable for one writer and S37's freshness work should revisit it.
- **Before Postgres:** `decide` reads the latest decision and `add` then asks for `max(seq)` again. SQLite's write lock makes a clash a 409, but on Postgres (read committed) a second reviewer could land between the two reads and store an illegal history. Pass the expected `seq` into `add` so the unique key is a real optimistic lock.
- The Solution page and the launch's Solutions tab still show "Set tier" to everyone with `context:write`; an administrator now gets a 403 there (S38b).
- The second `code-reviewer` pass gave PASS WITH NITS, nothing blocking.
- **Roles changed after this step (ADR-0012, S46f, 2026-12-16).** The real catalog now declares two roles, `pmm` and `enablement`, so the approvals above that named `product`, `cs`, `support` and the rest read differently: a PMM sets a tier and approves the release notes, changelog and tier classification (the roles Product held), and Enablement approves the sales play, SE demo, support impact KB and CS impact. Nothing in the code changed; the catalog, the dev users and the tests did.
