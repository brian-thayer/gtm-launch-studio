# S13c: Shared competitor profile as context

Status: done (2026-12-04)
Milestone: MV (added 2026-12-04)
Depends on: S13b, S16
Human in the loop: **yes**. The user supplies the competitors and their existing competitor facts, and decides where the profile lives (see Decisions).
Size budget: about 300–500 changed lines.

## Goal
One reusable set of competitors and positioning facts, not tied to a single solution, feeds every solution's context snapshot so the battlecard can cite it. Per-solution notes, Q&A answers and uploaded documents also fill the competitor context keys.

## Why it matters
A battlecard is only as good as its competitor facts, and invariant 5 requires every claim to cite a fact in the snapshot.

## Read first
- `docs/adr/0003-*` (facts and snapshots) and `backend/src/gtm_studio/services/` for how facts and snapshots are built (S16)
- `gtm_catalog/context_keys.yaml`: the `solution.competitors`, `solution.differentiators`, `solution.objections` keys from S13b
- `docs/plan/steps/S16-solutions-facts-snapshots.md`, `S21-document-upload.md`

## Decisions to confirm with the user first (AskUserQuestion)
1. **Where the profile lives.** Recommended: a file in the catalog (`gtm_catalog/competitors.yaml`), reviewed through git like the rest, loaded and hashed with the catalog. Alternative: a database table with an admin page. The file route matches "files plus review stay the source of truth".
2. **How it enters a solution.** Recommended: when a snapshot is built for a solution that plans a battlecard, the profile's entries are added as facts with stable keypaths (`competitor.<slug>.<field>`), tagged with the profile's source. Changing the profile makes dependent snapshots stale.
3. **Fields per competitor.** Proposed: name, summary, strengths, weaknesses, typical objections and answers, where we win, where we lose, proof points, source and date. Each value is one fact.

## Create / modify
- The profile file and its model in `domain/` (pure), loaded by `catalog/`. A validator check: slugs unique, every entry has a source and a date, no empty values.
- The snapshot builder in `services/`: add profile facts under the keypaths above. Fact IDs stay stable keypaths, never positional.
- `solution.competitors` / `differentiators` / `objections`: add the profile as a source in `context_keys.yaml`, and let the existing notes, Q&A and document paths fill them per solution.
- Tests with `MockLLM` only: snapshot contents, stable IDs, staleness when the profile changes, the validator rules.
- The user's real competitor material goes in `gtm_catalog/`, never in `fixtures/demo/`. A synthetic demo profile goes in `fixtures/demo/catalog`.

## Acceptance criteria
- [ ] A solution's snapshot contains the profile's facts with stable keypath IDs when a battlecard is planned, and not otherwise.
- [ ] Editing the profile changes the catalog version hash and marks existing snapshots as changed (a non-triggering hint, per ADR-0007).
- [ ] The validator rejects an entry with no source or date.
- [ ] A battlecard generated with `MockLLM` cites profile fact IDs that exist in the snapshot.
- [ ] No company or competitor names in code.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
```

## Out of scope
- LLM research (S13d). A UI for editing the profile. Retiring facts (see the S17 backlog item).

## Notes
Decisions confirmed with the user on 2026-12-04: the profile is a catalog file (`competitors.yaml`); it enters a solution only when the plan needs it; the proposed field set; build now and add the real material later. Design and reasons: ADR-0009.

Deviations and things the reviewer should look at:
- **The card said "when a battlecard is planned".** Code can't name an asset (invariant 7), so `planner.profile_applies` asks whether a defined asset in the tier's plan lists, in `required_context`, a context key a profile field feeds. The real battlecard does (`solution.competitors`, `solution.differentiators`); an item whose family isn't drafted yet still counts, because the tier asks for it.
- **Fields are data.** `competitors.yaml` defines its own `fields` (key, label, context key), so no field name or context key is in code. The validator requires each field's context key to list `profile` among its `sources` (done for `solution.competitors`, `solution.differentiators` and `solution.objections`, and for the demo's `aha.competitors`).
- **Two views of one set of facts.** Reads (`current_facts`, `current_snapshot_hash`, so also the viewer's citation lookup and the `context_changed` hint) add the profile's facts without writing; `build_snapshot` stores them in a `profile` source first. Needed because the viewer resolves citations against the facts list, and a snapshot freezes stored fact versions.
- **New schema change:** `context_sources.created_by_user_id` is nullable (`0010_profile_source`), because `gtm solution generate` builds snapshots with no actor. The `profile` kind reaches the API (`SourceResponse.kind`), so `openapi.json` and `schema.d.ts` changed, and `ContextTab` got the new kind plus no remove button for it (one component test).
- Each competitor's `name` is only in the fact labels, not a fact of its own. A list value is one fact with bullet lines.
- **Acceptance criterion 4 is proven with a stand-in, not a real battlecard.** The real `battlecard` has family `battlecard`, which has no writer schema until S34b, so none can be drafted today. The tests draft `deep_dive` (a `generic_doc` asset that needs the same kind of context key) on a copy of `catalog_min`, with a canned `MockLLM` answer that cites profile facts and with the default answer. S34b must add the same check for a real battlecard citing `F:competitor.*`.
- The real `gtm_catalog/competitors.yaml` has the fields and **no competitors**: the user's material is still to come. It carries two `TODO(confirm)` markers (the missing entries, and the field to context-key mapping, which is inferred). S34b and checkpoint 3 need real entries before a real run.

Follow-ups:
- Every asset of a solution sees the profile's facts, not only the battlecard (one shared snapshot keeps the cached prefix identical). If the profile grows large, consider a per-asset subset.
- A profile edit creates new fact versions in every solution that builds a snapshot afterwards (the old source is removed, a new one stored). Fine at this scale.
- The worker keeps the catalog it loaded at start-up (S33b): restart it after editing `competitors.yaml`.
- `gtm solution show` now loads the catalog (and so runs the idempotent role sync, like `generate`) so its hash matches what `generate` would freeze.
- Two `generate` requests on one solution right after a profile edit would both store a new `profile` source at `seq` = max + 1: an unmapped `IntegrityError` (a 500, not a `ConflictError`). It is the single-writer assumption of ADR-0006, a little easier to reach now. Map it to `ConflictError` in the repository when S33b or the hosting work touches concurrency.
- Until the user supplies entries, no real-catalog solution gets profile facts (the real profile is empty). The profile counts against `GTM_MAX_CONTEXT_CHARS` in every asset's context block: recheck when the real profile arrives.
- `ActivityPage.test.tsx` failed once in a full `npm run test` run (a slow first render under load) and passed alone: not caused by this step.
