# GTM Launch Studio

Give it evolving product context and it drafts the GTM assets each solution's **tier** and **lifecycle stage** call for. As the context changes, it iterates on those assets. Every asset is grounded in cited facts, checked by automated judges, and approved by a named human with the right role before it ships.

Status: **technical proof of concept**. It runs locally and is designed so Engineering can harden it for hosted, multi-user internal use. See [docs/plan/STRATEGY.md](docs/plan/STRATEGY.md) and [docs/plan/ROADMAP.md](docs/plan/ROADMAP.md).

## How it works

1. **Context in.** Users add context over time: Aha! exports (CSV, XLSX or PDF), uploaded documents (PRDs, specs, research), notes and corrections, and answers to the system's follow-up questions. A live Aha! API connector comes later. Each input becomes versioned, source-cited **facts**.
2. **Plan.** Deterministic code decides which assets a solution needs from:
   - its lifecycle gate;
   - its approved GTM tier;
   - the GTM catalog (your brand, tier framework and asset types).

   Only an approved gate decision triggers generation.
3. **Draft.** Claude on **AWS Bedrock** drafts each asset from the context snapshot, brand guidelines, the asset type's rubric and gold examples. Every claim cites fact IDs.
4. **Judge, then review.** Automated checks and rubric judges score the draft. A reviewer holding the gate's approver role approves it or requests changes. Every action is audit-logged against a real user.
5. **Iterate.** When facts change, the affected assets are flagged **stale** and a redlined update is proposed.
6. **Publish.** Assets render to HTML, DOCX, PPTX, PDF, and narrated launch MP4s with SRT captions.

## Layout

| Path | What |
|---|---|
| `backend/` | FastAPI and Python 3.12 (uv): domain, services, adapters, API, worker |
| `frontend/` | React, Vite and TypeScript |
| `gtm_catalog/` | Your GTM framework as reviewed files: brand, lifecycle, tiers, asset types, gold examples |
| `fixtures/demo/` | Synthetic demo data: Aha! exports, PRDs and knowledge-base docs |
| `docs/` | Strategy, roadmap, step cards, ADRs, architecture, security, hosting |
| `.claude/` | Claude Code harness: settings, hooks, subagents, skills |

## Building it with Claude Code

Work proceeds through small **step cards** in `docs/plan/steps/`:

- **Planning and milestone reviews:** an Opus session, running `/review-milestone M#`.
- **Implementation:** a fresh Sonnet session per step (`claude --model sonnet`), running `/implement-step S##`.

## Backend quick start

Needs Python 3.12 and [`uv`](https://docs.astral.sh/uv/). Install `uv` once with `py -m pip install --user uv`, and make sure `%APPDATA%\Python\Python312\Scripts` is on your PATH.

```bash
cd backend
uv sync                                   # creates backend/.venv and installs everything
uv run pytest                             # tests (Bedrock tests are excluded)
uv run ruff check . && uv run ruff format --check .
uv run pyright                            # types (strict for domain/ and services/)
uv run lint-imports                       # layering contracts
uv run uvicorn gtm_studio.api.app:create_app --factory --reload --port 8000
# then open http://127.0.0.1:8000/api/health and http://127.0.0.1:8000/api/docs
uv run gtm --help                         # version, openapi, db, seed, worker
uv run gtm db upgrade && uv run gtm seed dev-users   # migrate, then create the demo users (safe to repeat)
```

Configuration comes from `GTM_*` environment variables, or from a git-ignored `backend/.env`. Every setting is optional:

| Variable | Default | Meaning |
|---|---|---|
| `GTM_ENV` | `dev` | `dev`, `test` or `production`. Production turns off the interactive API docs, marks the session cookie `Secure`, and refuses to start with the dev login or the built-in session secret. |
| `GTM_AUTH_PROVIDER` | `dev` | `dev` (pick a seeded user, no password) or `oidc` (sign in through Entra ID, Okta or another OpenID Connect provider; see `docs/hosting.md`). Must be `oidc` in production. |
| `GTM_OIDC_ISSUER`, `GTM_OIDC_CLIENT_ID`, `GTM_OIDC_CLIENT_SECRET`, `GTM_OIDC_REDIRECT_URL` | unset | Required when the provider is `oidc`. Also `GTM_OIDC_SCOPES`, `GTM_OIDC_GROUP_CLAIM`, `GTM_OIDC_ROLE_MAP_PATH` (default `oidc_roles.yaml` in `GTM_CONFIG_DIR`, copied from `config/oidc_roles.example.yaml`) and `GTM_FRONTEND_BASE_URL` (default `http://localhost:5173`). In production every URL must be https. |
| `GTM_SESSION_SECRET` | built-in dev value | Signs the session cookie. Required in production: at least 32 random characters. |
| `GTM_DB_URL` | `sqlite:///<repo>/storage/gtm_studio.db` | SQLAlchemy URL. A relative SQLite path resolves against the repo root. |
| `GTM_STORAGE_DIR` | `<repo>/storage` | Local runtime data. |
| `GTM_CATALOG_DIR` | `<repo>/gtm_catalog` | The GTM framework as data. A relative value resolves against the repo root (for example `fixtures/demo/catalog`). The `--path` option of `gtm catalog` commands is different: it resolves against the working directory. |
| `GTM_CONFIG_DIR` | `<repo>/config` | App configuration (dev users, model routes, pricing). |
| `GTM_LLM_PROVIDER` | `mock` | `mock` or `bedrock`. `bedrock` also needs `GTM_ALLOW_BEDROCK=1`, and reads the model routes from `config/models.yaml`. |
| `GTM_ALLOW_BEDROCK` | `false` | Bedrock calls cost money. Leave off unless you have decided to run them: with it off, `bedrock` is refused when the client is built. AWS credentials are never a `GTM_` setting; they come from the standard AWS chain (environment, profile or role). |
| `GTM_AWS_REGION` | unset | Region for Bedrock, used when `config/models.yaml` has no `region` (one there wins). |
| `GTM_MODELS_PATH` | `models.yaml` in `GTM_CONFIG_DIR` | The model routes file: which Bedrock model or inference-profile ARN answers each route (`writer`, `smoke`) and its `max_tokens` ceiling. A relative value resolves against the repo root. |
| `GTM_PROMPTS_DIR`, `GTM_MAX_CONTEXT_CHARS` | `<repo>/config/prompts`, `120000` | Prompt assembly: the folder holding the writer's standing instructions (`writer_policy.md`), and the most characters of facts one draft's context may hold (about 30k tokens). A draft whose context is over the limit is refused (`ContextTooLargeError`, a 409 once the generation API exists in S32) with a message naming both sizes; facts are never trimmed. A relative `GTM_PROMPTS_DIR` resolves against the repo root. |
| `GTM_MAX_UPLOAD_BYTES`, `GTM_UPLOAD_EXTENSIONS` | `10485760` (10 MB), `.md,.txt,.docx,.pdf` | Document upload (`POST /api/solutions/{id}/documents`). A larger file is refused with 413. The extension picks the reader and the content must match it; the client's MIME type is ignored. Uploaded files are stored by their sha256 under `GTM_STORAGE_DIR/blobs/`. Also set a body-size limit at the reverse proxy when hosting: the API reads the upload before it can refuse it. |
| `GTM_DOC_MAX_TEXT_CHARS`, `GTM_DOC_MAX_CHUNKS`, `GTM_DOC_CHUNK_CHARS` | `250000`, `200`, `2500` | What a document may hold once its text is extracted (a document over either cap is refused), and the size at which a long section is split into several facts. |
| `GTM_DOC_MAX_UNZIPPED_BYTES`, `GTM_DOC_MAX_PDF_PAGES`, `GTM_DOC_TIMEOUT_SECONDS` | `52428800` (50 MB), `200`, `20` | Guards against a hostile file: what a `.docx`'s ZIP may expand to, a PDF's page count, and how long reading one file may take. |
| `GTM_AHA_COLUMNS_PATH` | `aha_columns.yaml` in `GTM_CONFIG_DIR` | The Aha! column aliases: which export headers are tagged with a catalog context key, how a row is named in the picker, and which noise columns (comments, to-dos) are left out by default. The importer keeps every non-empty cell whatever this file says; it is read on every request, so an edit applies at once. A relative path is relative to the repo root. |
| `GTM_AHA_MAX_FILE_BYTES`, `GTM_AHA_MAX_SHEETS`, `GTM_AHA_MAX_ROWS`, `GTM_AHA_MAX_COLUMNS`, `GTM_AHA_MAX_ROW_FACTS` | `10485760` (10 MB), `20`, `5000`, `200`, `400` | Aha! export upload (`POST /api/aha/preview`, `.csv` or `.xlsx`): the file size (413 over it), sheets, data rows per sheet, columns per sheet, and the facts one imported row may make (a long cell counts in pieces). Over any cap is refused with 422. A workbook is also checked against `GTM_DOC_MAX_UNZIPPED_BYTES`, and a long cell is split at `GTM_DOC_CHUNK_CHARS`. Set a body-size limit at the reverse proxy when hosting, as for documents. |
| `GTM_PDF_MAX_CONCURRENT`, `GTM_PDF_WAIT_SECONDS` | `2`, `5` | PDF printing (`format=pdf` and the asset pack). Each print holds a server thread and a headless Edge for up to a minute, so at most this many run at once **per API process**. A request that finds them all busy waits up to this many seconds, then gets a 503 with a `Retry-After` header (in a pack, the PDF is left out and the manifest says why). Both must be above 0. With several API processes the real cap is the number of processes times this value. |
| `GTM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. |
| `GTM_CORS_ORIGINS` | empty | Comma-separated browser origins allowed to call the API cross-origin. Normally unset: the Vite proxy keeps everything same-origin. `*` is rejected. |

## Frontend quick start

Needs Node 24.

```bash
cd frontend
npm install
npm run dev                  # http://localhost:5173, proxies /api to the API on 127.0.0.1:8000
npm run lint && npm run typecheck && npm run test
npm run e2e                  # Playwright on the installed Edge; starts the API and Vite itself
```

The frontend talks to the backend only through a client generated from the API's OpenAPI schema. After you add or change an endpoint, regenerate it and commit the results (a backend test fails if you forget):

```bash
cd backend && uv run gtm openapi > ../frontend/openapi.json
cd ../frontend && npm run gen:api       # writes src/api/schema.d.ts
```

## Run everything (Windows)

```powershell
powershell -File scripts/dev.ps1          # API, worker and web, each in its own window
powershell -File scripts/dev.ps1 -Stop    # stop them
powershell -File scripts/dev.ps1 -Catalog fixtures/demo/catalog   # pick the catalog (default: gtm_catalog/ once it has a lifecycle.yaml, else the demo one)
```

It refuses to start if ports 8000 or 5173 are in use, migrates the database and seeds the demo users, waits until the frontend can reach the API, then prints the URLs. Open http://localhost:5173 and pick a demo user on the login page; the home page then shows an "API: ok" badge when the whole chain works. `uv` doesn't have to be on PATH: the script finds it in `%APPDATA%\Python\Python3*\Scripts`.
