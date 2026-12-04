# S13c: Shared competitor profile as context

Status: todo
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
