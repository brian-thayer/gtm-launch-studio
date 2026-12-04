# S32b: Applied triggers and opted-in optional assets (trimmed)

Status: done (2026-12-04)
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
- **Size.** About 510 changed lines of source (the budget was 300–500), about 1,000 of tests and about 230 of generated client.
- **Decisions the card left open**
  - **A "true" fact** is a confirmed fact tagged with the trigger's `context_key` whose text is `true`, `yes`, `y` or `1` in any case. One true fact is enough when two tagged facts disagree: that can only add an asset to the plan a person reads, never start a draft.
  - **Precedence:** core, then trigger, then opt-in. An asset that is core is never repeated, and a trigger that applies keeps an asset the person also opted into (the plan shows the trigger's reason, no switch). Several triggers naming one asset give one item with every label.
  - **Opt-in** is for assets the tier lists as `optional` only (never inherited). It needs `context:write` (the same as the tier, checked in the service too), a tier, and writes `solution.optional_asset_set` in the same unit of work. The row is flipped in place, never deleted (`solution_optional_assets`, migration 0011). An opt-in for a tier the solution later leaves stays stored and the plan ignores it.
  - **`available_later` gained `optional`** (the S32 card had no such flag) and `PlanItem` gained `origin` and `reason`, so the UI can tell which entries get a switch without knowing any asset or trigger.
  - **Scope addition, needed for correctness:** `profile_applies` and `ContextService` now use the plan with its choices. Otherwise a battlecard that a trigger plans at T2 would be drafted without the competitor profile.
- **Question for the user (the card's "see Notes").** Triggered assets are mostly G4. In this slice **nothing is gated by lifecycle gate** (foundation gating is S32b-original, deferred), so `Generate drafts` with no asset list queues every plannable item of the plan, triggered and opted-in assets included, because the person who asks has seen the plan with its reasons. If G4 assets should wait for their gate decision, say so: the change is to leave `origin != "core"` items out of the default request and offer them per asset.
- **Follow-ups**
  - **No screen sets a trigger's boolean fact.** Only an Aha! import can tag a fact with a trigger key, and `config/aha_columns.yaml` has no alias for any of them, so in the app a T2 battlecard cannot be switched on yet. Options: person-switched triggers (ADR-0005, S27b), confirming an LLM-suggested fact (S22), or an alias for a custom Aha! field. A trigger with `context_key: null` (press and analyst content, the webinar) never applies for the same reason.
  - The Plan tab sorts the optional-asset switches by name. The API's order is items then `available_later`, and a switch would otherwise jump when toggled.
  - **Reviewer nit, left:** `set_optional_asset` accepts an asset that is optional at the tier but also core or triggered there. It stores and audits a choice with no visible effect and the UI shows no switch for it. No real-catalog tier overlaps today. Refuse it (or hide the stored choice) if a catalog ever lists one asset in both places.
  - **Reviewer nit, fixed:** two first opt-ins for one asset racing on the unique key raise `ConflictError` (409, retry) instead of a 500, as `JobRepository` does. A test simulates the lost lookup.
  - `gtm solution generate` and the worker are unchanged: a job for a triggered or opted-in asset is an ordinary job. The worker does not re-check that the asset is still in the plan when it runs, only the tier and catalog hash (as S32 left it).
