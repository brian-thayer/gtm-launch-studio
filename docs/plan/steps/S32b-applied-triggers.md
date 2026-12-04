# S32b: Applied triggers and opted-in optional assets (trimmed)

Status: todo
Milestone: MV (added 2026-12-04)
Depends on: S32, S13b
Human in the loop: no
Size budget: about 300–500 changed lines.

## Goal
The planner adds the assets a solution's confirmed trigger facts require, and the optional assets a user opts into, so a T2 solution gets a battlecard when `solution.changes_customer_conversations` is true, and an onboarding guide when a workflow change is flagged.

## Why it matters
Without it, `battlecard` at T2, `onboarding_guide` and every other when-needed type never generate, and T2 packs look thin. S32's Notes call this the next step after the slice.

## Read first
- `docs/plan/steps/S32-planner-jobs.md` (what V1 does: `Plan.available_later`), `docs/adr/0005-catalog-requirement-model.md`, `docs/adr/0007-*`
- `gtm_catalog/tiers.yaml` (`triggers`, `optional`, `tiers:` filters), `gtm_catalog/lifecycle.yaml` (gates)
- `backend/src/gtm_studio/services/` planner

## Create / modify
- Planner (pure domain function, as the rest): a trigger applies when its `context_key` fact is `true` in the solution's current facts and the solution's tier is in the trigger's `tiers` (all tiers if absent). Applied triggers add their assets to the plan with the reason ("Planned because: <trigger label>"), and a trigger already satisfied by core is not repeated.
- Opt-in for optional assets: a stored per-solution choice with the user's identity, an audit row in the same transaction, and a permission check. Endpoint plus the workspace control (one checkbox per optional asset in the plan panel; UX copy per `docs/ux-content-rules.md`). Regenerate the API client and commit it.
- **Safety rule (invariant 2):** a changed trigger fact never starts a job by itself. It changes the plan the user sees. Generation still needs the user's explicit action.
- Gate: only assets whose gate is satisfiable are generated, as S32 already does. Triggered assets are mostly G4: show them in the plan with their gate. Whether G4 assets are generated before the G4 decision is a question for the user (see Notes). Default for the MV: plan and allow the user to generate them manually.
- Tests: trigger true or false, tier filter, tier change, opt-in and opt-out, audit rows, permission refused, no job created by a fact change.

## Acceptance criteria
- [ ] A T2 solution with the conversations-change fact true plans `battlecard`, with the reason shown. With it false, it doesn't.
- [ ] Opting into `internal_launch_video` or another optional asset adds it, and is audited.
- [ ] Changing a fact never enqueues a job (test).
- [ ] The plan panel shows triggered and optional assets with their reasons.
- [ ] OpenAPI client regenerated and the contract test passes.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check
```

## Out of scope
- Catch-up when a tier or trigger changes after generation, foundation gating changes, DAG, BLOCKED and due dates (S32b original scope, stays deferred). Leases and backoff (S33b).

## Notes
