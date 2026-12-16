# Architecture (living document: update it at each milestone review)

## Flow
```
Context in ──► Facts / Snapshots ──► Planner ──► Jobs ──► Writer ─► Judges ─► Review ─► Publish
(Aha! file,     (stable IDs,        (gate ×      (worker)  (Claude on  (rules +   (RBAC     (HTML/DOCX/
 PDF, docs,      value hashes,       tier ×                 Bedrock,    rubric     approver, PPTX/PDF/
 notes, Q&A,     precedence)         catalog)               cached      LLM)       audit)    MP4+SRT)
 Aha! API)            │                                     prefix)                   │
                      └──── snapshot diff ──► stale assets ──► regenerate-with-diff ◄──┘
```

## Layers (`backend/src/gtm_studio/`)
| Layer (high to low) | May import | Must not import |
|---|---|---|
| `cli` | everything | — |
| `api`, `worker` | everything below; they wire adapters into services | each other |
| infrastructure: `adapters`, `db`, `auth`, `audit`, `catalog` | each other, `services` (port definitions), `domain`, third-party libraries | `api`, `worker`, `cli` |
| `services` | `domain`, the port protocols | fastapi, starlette, anthropic, boto3, concrete adapters (they're injected) |
| `domain` | stdlib, pydantic | sqlalchemy, fastapi, starlette, anthropic, boto3, httpx, `gtm_studio.settings`, any adapter, file IO |

The layering rules are enforced by three `import-linter` contracts in `backend/pyproject.toml` (`uv run lint-imports`). The infrastructure packages form one layer on purpose: `audit` writes `db` models and `auth` binds the actor into `audit.context`, so they must be able to import one another. `gtm_studio.settings` sits outside the layers; only `domain` is forbidden from importing it.

## Ports (protocols defined by services)
`UnitOfWork` (implemented: `services/ports.py`, `db/uow.py`) · `Repositories` (per aggregate) · `LLMClient` (implemented: `services/ports.py`, `adapters/llm/mock.py`; the Bedrock adapter is S29) · `LlmCallRepository` (implemented: reached as `uow.llm_calls`) · `JobQueue` · `BlobStore` · `AuditLog` (implemented: `services/ports.py`, `audit/sql_audit_log.py`; reached as `uow.audit`) · `AhaSource` · `KnowledgeSource` · `DocumentExtractor` · `Renderer` (per format and family) · `TTSProvider` · `Clock` · `AuthProvider`

## Key aggregates
- `User`, `Role`, `UserRole`.
- `AuditEvent`, `LlmCall`.
- `Catalog` (in memory, with a version hash; roles synced to the DB).
- `Launch` (with its members and Aha! launch names), `Solution`, `ContextSource`, `Fact`, `FactVersion`, `ContextSnapshot`, `AhaImport` (what each import changed). `GateDecision` is not built yet.
- `Asset` (solution × asset type), `AssetVersion` (content JSON, snapshot ID, manifest, catalog version, model usage), `AssetReview` and `AssetDeferral` (append-only decisions), `JudgeResult` (not built yet).
- `Job`.

## Launches, review and freshness (milestone ML)
- **A launch** ([ADR-0010](adr/0010-launches.md)) is a named container of solutions with a team (owners and members) and Aha! launch names. It is open to every signed-in person ([ADR-0011](adr/0011-open-launches.md)): roles decide what a person may change, and the team feeds approver coverage and decides who manages the launch. A solution in no launch is open too.
- **One import, many solutions.** The launch preview groups an export's rows by launch name, and the launch import writes the chosen rows in one transaction. A row is matched to a solution by its Aha! Solution ID, never by name. Each import leaves an `aha_imports` record, so every fact version traces to an import and a person, and a fact that a re-imported row no longer carries is retired by a tombstone version.
- **The board is a read model** (`BoardService`): solutions by planned assets, with a status per cell taken from the plan, the latest draft, its review state, its job and its freshness, in a fixed number of queries. It writes nothing. Launch-wide generate is the only action on it, behind a count, a cap and an explicit request (invariant 2).
- **Review** (`ReviewService`): append-only `asset_reviews`, the transition table in `domain/review.py`, and approval only by a holder of the asset's approver role, checked in the service (invariant 4). A new draft always starts unapproved.
- **Freshness** (`FreshnessService`): a draft is stale when a fact it cited changed or went, a fact its asset asks for arrived, or its tier changed. The severity comes from `config/freshness.yaml` and is advice. Keep and defer are append-only rows, and an update is a request that queues a job. A stale draft waits for a person, and an approval survives a keep.
- **Demo data.** `gtm seed demo-launch` calls the same services as the API, as real dev users named in `config/demo_launch.yaml`, so every change it makes is audited with an actor.

## Claude on Bedrock
See the root `CLAUDE.md` § "Claude on Bedrock". Model routes live in `config/models.yaml`, e.g. `foundation` / `writer` / `judge` / `extract` / `smoke` → model ID or ARN, effort and `max_tokens`. The default for every route is Opus 5.5. Prices are in `config/pricing.yaml`.

## Deployment shape (target, not POC)
- API container and worker containers on Linux, plus one Windows worker for SAPI video.
- Postgres; S3 for the `BlobStore`.
- An IAM role for Bedrock; Secrets Manager.
- OIDC through the corporate IdP.

See `docs/hosting.md` (from S09) and `docs/security.md` (from S47).
