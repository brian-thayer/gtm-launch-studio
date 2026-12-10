# S36: Review state machine and approvals by the approver role

Status: todo (revisit after checkpoint L1)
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
- [ ] Pat (product) can't approve a `battlecard` (approver `pmm`): 403 naming "Product Marketing (PMM)". Priya can.
- [ ] An admin with no approver role can't approve (invariant 4).
- [ ] A non-member approver gets 404.
- [ ] Request changes without a comment is a 422. Approving a version that isn't the latest is a 409. Deciding while that asset's job runs is a 409.
- [ ] Regenerating after a "Request changes" puts the comment in the prompt's asset-specific layer. The cache-stable prefix is byte-identical (a test compares the prefix hash).
- [ ] Setting a tier needs the tier decider's approver role. A PMM-only user gets 403 (or the catalog's actual rule).
- [ ] The pack manifest and the HTML banner say "Approved by …" only for approved versions.
- [ ] Every decision writes one `asset_reviews` row and one audit event in the same transaction.
- [ ] The transition table is tested exhaustively in `tests/unit/test_review_domain.py`.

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
