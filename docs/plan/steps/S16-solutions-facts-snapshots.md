# S16: Solutions, context sources, facts and snapshots (trimmed for the generate-first slice)

Status: done
Milestone: MV (see ADR-0007, ADR-0003)
Depends on: S15 (the catalog service validates tier keys)
Human in the loop: no
Size budget: about 600 lines of source and tests plus the generated client files, one session

## Goal
A user can create a solution, add pasted notes, remove a wrong source, set the solution's tier, and read the solution's facts. The backend can freeze the current facts into an immutable, content-hashed snapshot. Every state change is permissioned and audited.

## Why it matters
Facts with stable IDs and snapshots are what every draft cites (invariant 5) and what later freshness work compares. The identities chosen here are the ones S21, S17, S22, S23 and S37 build on, so they are fixed now even though most behaviour is deferred.

## Read first
- `docs/adr/0003-facts-and-snapshots.md` (identity and snapshot rules), `docs/adr/0007-generate-first-slice.md` (what is trimmed), `docs/adr/0006-backend-conventions-after-m1.md`.
- `backend/CLAUDE.md` (services take a `UnitOfWorkFactory`; audit in the same unit of work; migrations for SQLite and Postgres; `IdMixin`, `TimestampMixin`).
- `backend/src/gtm_studio/services/catalog.py` (`CatalogService.current`), `services/identity.py` and `db/repositories/identity.py` (the service and repository style), `api/routes/catalog.py` (router style, tags), `domain/audit.py` (`AuditAction`), `domain/identity.py` (`Permission`).
- `gtm_catalog/context_keys.yaml` header: the `aha` source and the keys that facts may be tagged with.
- Old POC reference (read-only, concepts only): `../GTM Operating System/gtm_os/models.py`.

## Create / modify
- `domain/solution.py` (pure):
  - `Solution`, `ContextSourceKind = "note" | "document" | "aha_file"`, `ContextSource`, `FactVersion`, `Fact`, `Snapshot`, `SnapshotFact`;
  - `fact_display_id(keypath) -> "F:<keypath>"`, `value_hash(value) -> sha256 of the normalised text` (strip, collapse whitespace, NFC), `slugify(text)`;
  - `snapshot_hash(fact_versions)`: sha256 over the sorted `(keypath, value_hash)` pairs, so equal content gives an equal hash.
- `services/ports.py`: `SolutionRepository` (`uow.solutions`) and `ContextRepository` (`uow.context`) with the methods below.
- `services/solutions.py`: `SolutionService` (`create`, `get`, `list_for_actor`, `set_tier`) and `services/context.py`: `ContextService` (`add_note`, `remove_source`, `current_facts`, `build_snapshot`, `current_snapshot_hash`). Audit actions added to `AuditAction`: `solution.created`, `solution.tier_set`, `context.note_added`, `context.source_removed`, `context.snapshot_built`.
- `db/models/solution.py`, `db/repositories/solution.py` and one migration. Tables:
  - `solutions`: `id`, `name` (<= 200), `description` (nullable), `tier_key` (nullable), `tier_set_by_user_id`, `tier_set_at`, `created_by_user_id`, `created_at`, `updated_at`.
  - `context_sources`: `id`, `solution_id`, `seq` (per solution, assigned once, never reused: `UNIQUE(solution_id, seq)`), `kind`, `label`, `blob_key` (nullable, S21), `meta` JSON (nullable), `created_by_user_id`, `created_at`, `removed_at` (nullable), `removed_by_user_id`.
  - `facts`: `id`, `solution_id`, `keypath`, `created_at`, `UNIQUE(solution_id, keypath)`.
  - `fact_versions`: `id`, `fact_id`, `version` (integer, 1, 2, ...; `UNIQUE(fact_id, version)`), `source_id`, `label` (the human heading or column header), `value` (Text), `value_hash`, `context_key` (nullable: the catalog key an alias tagged it with, S17), `confirmed` (bool, true in V1), `created_at`. No timestamp ordering: use `version`, because the Windows clock ties.
  - `context_snapshots`: `id`, `solution_id`, `content_hash`, `created_at`, `UNIQUE(solution_id, content_hash)`; `snapshot_facts`: `snapshot_id`, `fact_version_id`.
- A fact's **current version** is the highest `version` whose source is not removed. Removing a source hides its facts from `current_facts` and from the next snapshot; nothing is deleted. If a newer version of the same keypath exists from a live source it wins.
- `api/schemas/solutions.py`, `api/routes/solutions.py` (tag `solutions`; every route has `current_actor` through `require(...)`):
  - `POST /api/solutions` (`context:write`) `{name, description?}` -> 201.
  - `GET /api/solutions` and `GET /api/solutions/{id}` (`solution:read`). For V1 any reader sees every solution; per-solution ownership is a hosting-readiness item, recorded in the ADR notes.
  - `POST /api/solutions/{id}/notes` (`context:write`) `{title?, text}` -> 201. Text is limited (for example 20,000 characters). The note becomes one source and one fact, keypath `note.<seq>`.
  - `GET /api/solutions/{id}/facts` (`solution:read`) -> `[{id: "F:...", keypath, label, value, source: {id, kind, label, seq}, version, context_key}]`.
  - `DELETE /api/solutions/{id}/sources/{source_id}` (`context:write`) -> 204 (a soft removal, audited).
  - `PUT /api/solutions/{id}/tier` (`context:write`) `{tier_key}`; the key must exist in the loaded catalog (else 422). In V1 any holder of `context:write` may set it. S36 tightens this to the roles in `approver_roles_for(tier_decider)`, because the catalog says the Product Manager confirms the tier.
  - The snapshot endpoint is internal to S32 (jobs); no route here.
- Regenerate `frontend/openapi.json` and `src/api/schema.d.ts`; update `src/test/fixtures.ts` only if existing types change.

## Interfaces and contracts
```python
class ContextService:
    def add_note(self, actor: Actor, solution_id: str, text: str, title: str | None) -> FactView
    def remove_source(self, actor: Actor, solution_id: str, source_id: str) -> None
    def current_facts(self, solution_id: str) -> list[FactView]
    def build_snapshot(self, actor: Actor | None, solution_id: str) -> SnapshotView   # idempotent by content hash
    def current_snapshot_hash(self, solution_id: str) -> str                         # no write
def add_fact_version(...)  # repository: creates the fact on first use, then version n+1 only when value_hash differs
```
Fact IDs are `F:<keypath>`; the keypaths are `note.<seq>` here, `doc.<seq>.<slug>` (S21) and `aha.<column-slug>` (S17). A keypath never contains a position that can change.

## Acceptance criteria
- [ ] `tests/unit/test_solution_domain.py`: `value_hash` is equal for text that differs only in surrounding or repeated whitespace or in Unicode normalisation (NFC), and different for anything else, including letter case; `snapshot_hash` is order-independent and changes when a value changes.
- [ ] `tests/service/test_context_service.py`: two notes get `note.1` and `note.2`; adding a fact whose value is unchanged creates no new version; a changed value creates version 2 and the old snapshot still holds version 1; `build_snapshot` twice returns the same snapshot; removing a source drops its facts from the next snapshot but not from the earlier one; a removed source's sequence number is never reused.
- [ ] `tests/service/test_solution_service.py` and `tests/api/test_solutions_api.py`: every state-changing endpoint writes its audit event in the same transaction (a forced failure rolls both back); a viewer gets 403 on every write; an unknown tier key is 422; setting the tier is audited with the old and new value; unauthenticated calls are 401 (the route-list test in `tests/api/test_auth.py` passes without changing its allowlist).
- [ ] `lint-imports`, `pyright` (strict for `domain/` and `services/`) and the OpenAPI contract test pass; `test_migrations.py` agrees with the models.
- [ ] No endpoint, test or log exposes note text in an audit `details` field (audit holds ids and hashes only).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi | diff - ../frontend/openapi.json && echo "client in sync"
cd ../frontend && npm run typecheck && npm run test
```

## Out of scope
- Documents (S21), Aha! files (S17), LLM extraction (S22), corrections and precedence between sources (S23), `GateDecision`, `Release`, lifecycle stage.
- Per-solution ownership and sharing (hosting item).
- The planner, jobs and drafts (S32, S34).
- Any frontend page (S27).

## Notes
- **Built to the card**, with these choices where it left room:
  - Domain names follow the card (`Solution`, `ContextSource`, `Fact`, `FactVersion`, `Snapshot`); the ORM rows keep their plain names in `db/models/solution.py` and the repositories import them as `...Row`. `SnapshotFact` exists only as the ORM row and table: the repositories return `FactView` for snapshot members (it carries the `fact_version_id` and `value_hash` S34's manifest needs), and `SnapshotView` is a `Snapshot` with its facts. `Fact` and `FactVersion` are domain values the repository returns from `add_fact_version`.
  - `FactView` is the one fact value (display ID, label, value, hash, version, source, context key). The API's `FactResponse` leaves out `value_hash`, `version_id` and `confirmed`.
  - Both repositories are in `db/repositories/solution.py`, the migration is `0006_solutions_context` (hand-tidied from the autogenerated file), and the shared test fixture `audit_fails` is in `tests/conftest.py`.
  - A note's source label and its fact label are the title, else `Note` (the sequence number is on `source.seq`, because the number is not known before the source row exists).
  - Setting the tier to the value it already has changes nothing and writes no event. Removing a source that is already removed is a 204 with no second event. `list_for_actor` ignores the actor in V1; it is the seam for ownership.
  - `solution.created` puts the solution `name` in `details` (not note text, and any reader can already see the name). Everything else in `details` is an ID, a `seq`, a key or a hash.
- **Follow-ups (from the review, none blocks):**
  - **S17 / S23: one source per version.** `add_fact_version` returns the current version when the hash is unchanged, so the version stays attributed to the first source. A re-import (a second `aha_file` source with an unchanged `aha.status`) followed by removing the first import would hide the fact although a live source still says it. S17 must decide: add a version when the source differs, or link a fact to every source that supplied the value. Notes can't hit it (one source per keypath).
  - **S32 / S33: concurrent writers.** `seq` is `max + 1` and `build_snapshot` looks up before it inserts, so two writers racing for the same `seq` or hash get an `IntegrityError` (a 500), or SQLite "database is locked". The constraints keep the data right. S33 already owns `IntegrityError` -> `ConflictError` and `BEGIN IMMEDIATE` (ADR-0006), and S32's worker will be the first concurrent builder of snapshots: re-read after a conflict.
  - `context_sources` has no `updated_at` although a removal changes the row; the card's column list was followed (`removed_at` and `removed_by_user_id` say what happened).
  - The tier is set by any holder of `context:write`; S36 narrows it to the tier decider's approver roles.
