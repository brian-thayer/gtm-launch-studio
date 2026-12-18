# GTM Launch Studio

Give it product context and it drafts the GTM assets that each solution's **tier** calls for, in your brand and voice, with every claim cited to a fact.

**Status: technical proof of concept, not production ready.** The generate-first slice (milestone MV, ADR-0007) is built: context in, a plan by tier, drafts by Claude on AWS Bedrock, deterministic checks, and downloads in final formats. So is milestone ML (ADR-0010): a team imports one Aha! export as a **launch**, drafts for its solutions, reviews them by role, and handles what changes when the export comes back. **Nothing is judged by an LLM yet.** A draft is labeled "Draft, not approved" until a person holding the asset's approver role approves it in the draft viewer. It runs on one Windows machine. To see what hosted, multi-user use still needs, read [docs/production-readiness.md](docs/production-readiness.md). Plans and status are in [docs/plan/ROADMAP.md](docs/plan/ROADMAP.md) and [docs/plan/STRATEGY.md](docs/plan/STRATEGY.md).

## What it does today

1. **Context in.** Users create a solution and add context to it: notes, documents (`.md`, `.txt`, `.docx`, `.pdf` with a text layer), and one row of an Aha! export (CSV or XLSX, any column set), whose columns they can preview and pick before importing. Each input becomes versioned, source-cited **facts** with stable IDs. Drafting reads an immutable **snapshot** of them (ADR-0003). A shared competitor profile from the catalog joins the snapshot when a plan needs it (ADR-0009).
2. **Tier.** "Recommend a tier" drafts a tier classification with its reasoning for each criterion. A user then sets the tier. The model never sets it.
3. **Plan.** Deterministic code works out which assets the tier needs from the catalog: core assets, assets switched on by a trigger fact, and optional assets a user opts into. Asset types that aren't defined yet are listed as "not defined yet".
4. **Draft.** Generation runs only when a user selects **Generate drafts** (or Regenerate). The API queues jobs and a separate worker drafts each asset with Claude on Bedrock (or `MockLLM`, the default). The prompt has cache-stable layers: policy, brand, tier, context snapshot, then the asset type's prompt and rubric. Uploaded text is fenced as untrusted data. Four draft families are supported: documents, tier classification, decks and battlecards.
5. **Check.** Deterministic checks run on every draft: grounding (each cited fact ID exists in the snapshot, and no claim is uncited), structure, brand terms and US spelling, visuals and slide count. The draft viewer shows the citations and every finding.
6. **Download.** One draft as Markdown, JSON, HTML, DOCX, PPTX or PDF, with on-brand charts and diagrams. The PDF is printed by headless Edge. You can also download an **asset pack**: a zip grouped by audience, with a manifest of each file's provenance.

7. **Launches.** A team imports one Aha! export whose rows name a launch (ADR-0010). A wizard groups the rows by launch name, sends each group to an existing launch, a new launch or Skip (a backlog value such as `Parking lot` is skipped by default, and a name that breaks the naming pattern earns a warning), and makes each row a solution matched by its Aha! Solution ID and reference #. Every signed-in person sees and works on every launch (ADR-0011): the launch's team, its owners and members, feeds approver coverage and decides who manages the launch. The **launch board** shows solutions by assets with one status per cell, and "Draft missing assets" queues a batch (at most 25 jobs) after a count and a confirmation.
8. **Review.** In the draft viewer, a person who holds the asset's approver role approves, asks for changes (with a comment, which the next draft is written with) or reopens an approval. An administrator without the role can't. Only the tier decider's approver role sets a tier. "Ready for my review" on the board and the dashboard counts what is waiting for you.
9. **Freshness.** A draft is stale only when a fact it cited changed or went, a fact its asset asks for arrived, or the tier changed. Each import reports which drafts it made stale and how much (minor, moderate or major, from `config/freshness.yaml`; the severity is advice). For a stale draft a person can **keep** it (an approval stays), **defer** the update, or **update** it, one draft at a time or launch-wide by severity, and the new draft is written with what changed. Nothing is drafted again by itself.

Every state-changing request needs a signed-in user with the right permission and writes an audit event in the same transaction. The Activity page shows them.

### Planned, not built yet

| Capability | Step |
|---|---|
| Rubric judges (an LLM panel) and auto-revision | S35 |
| Co-approvers, edit capture | backlog |
| Approved gate decisions as a generation trigger | S18 |
| LLM fact extraction from documents, context gaps and follow-up questions, corrections | S22–S24 |
| Aha! PDF import, the live Aha! API, saved column mappings | S20, S25, S19 |
| Knowledge base | S26 |
| Launch roll-up assets and release packs; narrated launch videos with captions | S41, S42 |
| Gold examples in the prompt (the slot exists, the catalog has none yet) | S14 |
| Dollar cost and budget caps (tokens are logged today) | S29b |
| Metrics and evals | S44, S45 |

## Capability status

| Area | Status | Notes |
|---|---|---|
| Sign-in | Built | Dev login (pick a seeded user) and OIDC with PKCE. OIDC is tested only against a fake identity provider |
| Roles and permissions | Built | Roles come from the catalog's approver roles and OIDC groups. No user-admin screen |
| Audit log | Built | Append-only table, in the same transaction as each change |
| GTM catalog | Built | 7 lifecycle gates, 3 tiers, 16 asset types, brand, spelling list, theme, icons, deck template. Validated at load, reloadable by an admin, read-only in the app |
| Solutions and context | Built | Notes, documents, a one-row Aha! CSV/XLSX import, facts and snapshots. Every signed-in reader sees every solution |
| Launches | Built | Create and manage launches, a launch's team, Aha! launch names, a naming check that only warns, and the import wizard with its history and a change report for each import. Every signed-in person works on every launch |
| Launch board | Built | Solutions by assets with a status per cell, filters, "Draft missing assets" with a cap of 25 per request, and readiness on the dashboard |
| Planner | Built | Core, triggered and optional assets by tier. Gate timing and due dates are not used yet |
| Jobs and worker | Built | Database queue, one worker process, the UI polls for progress |
| Drafting | Built | Bedrock or `MockLLM`, 4 draft families. `internal_launch_video` can't be drafted yet |
| Checks | Partial | Deterministic only. No LLM judges |
| Renderers and packs | Built | md, json, html, docx, pptx and pdf. At most 2 PDF prints at once per API process |
| Review and approval | Built | Approve, request changes and reopen in the draft viewer, by the asset's approver role only, and only `pmm` sets a tier in the real catalog (ADR-0012: the app has two working roles, PMM and Enablement, and an administrator who approves nothing). Co-approvers and claim-triggered reviewers are not built: an asset has any-one-of approvers |
| Freshness | Built | Measured staleness with a severity, the impact of each import, keep, defer and update, and a line-by-line compare of two versions. Severity thresholds are config to tune |
| Demo data | Built | `gtm seed demo-launch` makes a team launch from `fixtures/demo/aha/aha_launch_v1.xlsx`; `aha_launch_v2.xlsx` is the export that comes back |
| Cost control | Partial | Tokens logged per call, `max_tokens` and context-size caps. No dollar budget |
| Video | Not built | Needs a Windows worker (SAPI) |

## Architecture at a glance

- **Layers, enforced by import-linter:** `domain` (pure, no IO) ← `services` ← `api` and `worker`. `adapters` (LLM, storage, documents, Aha!) implement the ports that `services` depends on. Business rules never live in routers or the frontend.
- **Code decides, the LLM drafts.** The planner, tier setting, checks and state changes are deterministic Python. The model only writes drafts, which are structured output validated against a Pydantic schema per family.
- **The catalog is data.** Gates, tiers, asset types (spec, prompt, rubric), brand, theme and model routes come from `gtm_catalog/` and `config/`. The code has no GTM taxonomy and no company names.
- **The frontend talks to the API only** through a TypeScript client generated from its OpenAPI schema. A contract test fails when the two drift.
- **Proof-of-concept infrastructure:** SQLite in WAL mode, files on local disk under `storage/`, one API process and one worker, and the catalog loaded in each process. The target is Linux containers, Postgres, S3, an IAM role for Bedrock, a secrets manager and corporate OIDC. None of that is built.

More: [docs/architecture.md](docs/architecture.md), [docs/hosting.md](docs/hosting.md), and the ADRs in [docs/adr/](docs/adr/).

## Layout

| Path | What |
|---|---|
| `backend/` | FastAPI and Python 3.12 (uv): domain, services, adapters, renderers, API, worker, CLI |
| `frontend/` | React, Vite and TypeScript, with Playwright end-to-end specs |
| `gtm_catalog/` | Your GTM framework as reviewed files: brand, lifecycle, tiers, asset types, competitor profile, source material |
| `config/` | App configuration: model routes, the writer's standing prompt, Aha! column aliases, demo users, the demo launch's story, the OIDC group-to-role map |
| `fixtures/demo/` | Synthetic demo data, including a demo catalog. Never mix it with real catalog material |
| `scripts/` | `dev.ps1` (run everything), the Bedrock smoke run, and the deck-template builder |
| `docs/` | Architecture, hosting, production readiness, UI content rules, ADRs, and `plan/` (strategy, roadmap, step cards, progress log) |
| `.claude/` | Claude Code harness: settings, hooks, subagents, skills |

## Building it with Claude Code

Work proceeds through small **step cards** in `docs/plan/steps/`. The roadmap shows which step is next. At the time of writing, the user's review of the checkpoint 3 packs (S43) and walk-through of the seeded team launch (checkpoint L2, S46a) are open, and the judges (S35) come next.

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
uv run gtm --help                         # version, openapi, db, seed, worker, catalog, solution
uv run gtm db upgrade && uv run gtm seed dev-users   # migrate, then create the demo users (safe to repeat)
uv run gtm seed demo-launch [--draft]     # the demo team launch (safe to repeat); --draft only queues drafts
uv run gtm worker                         # drafts the jobs that Generate queues; restart it after a catalog change
uv run gtm catalog validate               # check the catalog (--path ../fixtures/demo/catalog for the demo one)
```

Drafting needs the worker running beside the API. With the default `GTM_LLM_PROVIDER=mock`, drafts come from `MockLLM` and cost nothing.

**A demo team launch.** `gtm seed demo-launch` imports `fixtures/demo/aha/aha_launch_v1.xlsx` as Priya (a dev user, `config/demo_launch.yaml`): three launches (`R1.2099`, `R2.2099` and `Demo pilot 2099`, a name that breaks the naming pattern; the year keeps them apart from any real launch), six solutions, the `Parking lot` rows skipped, Peyton (Enablement) on each launch's team, and tiers 3, 2 and 1 on three solutions. Run it after `gtm seed dev-users`, against the catalog the API and worker use (`GTM_CATALOG_DIR`). It drafts nothing, and it calls no model even with `--draft`, which only queues the jobs for a worker to write (`gtm worker`, on `MockLLM` unless you set the provider). It refuses `GTM_ENV=production`, and running it again changes nothing. It also refuses, before it writes anything, a launch that is not its own: one Priya can't manage, or one that holds solutions that are not in the export. To see freshness, import `aha_launch_v2.xlsx` from the launch page: one small edit, one removed cited fact, a changed reference # and one solution that moves launch. `uv run python ../fixtures/demo/aha/make_launch_samples.py` rebuilds both files.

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
| `GTM_LLM_PROVIDER` | `mock` | `mock` or `bedrock`. `bedrock` also needs `GTM_ALLOW_BEDROCK=1`, and reads the model routes from `config/models.yaml`. `scripts/dev.ps1 -Llm bedrock` sets both for the API and worker windows and runs `gtm bedrock check` first (see "Use real Claude" below). |
| `GTM_ALLOW_BEDROCK` | `false` | Bedrock calls cost money. Leave off unless you have decided to run them: with it off, `bedrock` is refused when the client is built. AWS credentials are never a `GTM_` setting; they come from the standard AWS chain (environment, profile or role). |
| `GTM_AWS_REGION` | unset | Region for Bedrock, used when `config/models.yaml` has no `region` (one there wins). |
| `GTM_MODELS_PATH` | `models.yaml` in `GTM_CONFIG_DIR` | The model routes file: which Bedrock model or inference-profile ARN answers each route (`writer`, `smoke`) and its `max_tokens` ceiling. A relative value resolves against the repo root. |
| `GTM_PROMPTS_DIR`, `GTM_MAX_CONTEXT_CHARS` | `<repo>/config/prompts`, `120000` | Prompt assembly: the folder holding the writer's standing instructions (`writer_policy.md`), and the most characters of facts one draft's context may hold (about 30k tokens). A draft whose context is over the limit is refused (`ContextTooLargeError`, a 409 once the generation API exists in S32) with a message naming both sizes; facts are never trimmed. A relative `GTM_PROMPTS_DIR` resolves against the repo root. |
| `GTM_MAX_UPLOAD_BYTES`, `GTM_UPLOAD_EXTENSIONS` | `10485760` (10 MB), `.md,.txt,.docx,.pdf` | Document upload (`POST /api/solutions/{id}/documents`). A larger file is refused with 413. The extension picks the reader and the content must match it; the client's MIME type is ignored. Uploaded files are stored by their sha256 under `GTM_STORAGE_DIR/blobs/`. Also set a body-size limit at the reverse proxy when hosting: the API reads the upload before it can refuse it. |
| `GTM_DOC_MAX_TEXT_CHARS`, `GTM_DOC_MAX_CHUNKS`, `GTM_DOC_CHUNK_CHARS` | `250000`, `200`, `2500` | What a document may hold once its text is extracted (a document over either cap is refused), and the size at which a long section is split into several facts. |
| `GTM_DOC_MAX_UNZIPPED_BYTES`, `GTM_DOC_MAX_PDF_PAGES`, `GTM_DOC_TIMEOUT_SECONDS` | `52428800` (50 MB), `200`, `20` | Guards against a hostile file: what a `.docx`'s ZIP may expand to, a PDF's page count, and how long reading one file may take. |
| `GTM_LAUNCH_NAMING_PATH` | `launch_naming.yaml` in `GTM_CONFIG_DIR` | The launch naming rules: the pattern a launch name should follow (with an example), the Aha! values that are not launches (such as a parking-lot bucket) and how alike two names must be to be flagged as near duplicates. A name that breaks the pattern only earns a warning. It is read on every request, so an edit applies at once. A relative path is relative to the repo root. |
| `GTM_AHA_COLUMNS_PATH` | `aha_columns.yaml` in `GTM_CONFIG_DIR` | The Aha! column aliases: which export headers are tagged with a catalog context key, how a row is named in the picker, and which noise columns (comments, to-dos) are left out by default. The importer keeps every non-empty cell whatever this file says; it is read on every request, so an edit applies at once. A relative path is relative to the repo root. |
| `GTM_FRESHNESS_PATH` | `freshness.yaml` in `GTM_CONFIG_DIR` | The freshness rules: which changes make a stale draft **major** (a changed tier, a cited fact that was removed, a new fact its asset asks for) and when several or large changes make it **moderate**. Severity is advice only: nothing is drafted again until a person asks. It is read on every request, so an edit applies at once. A relative path is relative to the repo root. |
| `GTM_AHA_MAX_FILE_BYTES`, `GTM_AHA_MAX_SHEETS`, `GTM_AHA_MAX_ROWS`, `GTM_AHA_MAX_COLUMNS`, `GTM_AHA_MAX_ROW_FACTS`, `GTM_AHA_MAX_IMPORT_ROWS` | `10485760` (10 MB), `20`, `5000`, `200`, `400`, `500` | Aha! export upload (`POST /api/aha/preview` and `/launch-preview`, `.csv` or `.xlsx`): the file size (413 over it), sheets, data rows per sheet, columns per sheet, and the facts one imported row may make (a long cell counts in pieces). Over any cap is refused with 422. `GTM_AHA_MAX_IMPORT_ROWS` is how many rows one `POST /api/aha/launch-import` may carry (more is a 422 and nothing is written: import in more than one go). A workbook is also checked against `GTM_DOC_MAX_UNZIPPED_BYTES`, and a long cell is split at `GTM_DOC_CHUNK_CHARS`. Set a body-size limit at the reverse proxy when hosting, as for documents. |
| `GTM_LAUNCH_GENERATE_MAX_JOBS` | `25` | The most drafting jobs one launch-wide generate request (`POST /api/launches/{id}/generate`) may queue. Each job is a paid model call, so a request that would queue more is refused with a 422 that names this limit and the total, and nothing is queued: the person narrows it to some solutions or assets. A dry run (`dry_run: true`) reports the total and `capped` instead of failing. |
| `GTM_LAUNCH_GENERATE_REVIEW_ABOVE` | `100` | When more than this many assets are still to draft in the whole launch, a launch-wide generate answer (dry run or real) carries `review_first: true` and the launch total (`launch_missing`), and the confirmation dialog advises reviewing this batch of drafts before asking for the next one. Advice only: nothing is blocked, because the cap above already makes the person ask again for each batch. |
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

### Use real Claude (Amazon Bedrock)

The worker writes **mock** drafts (placeholder text, free) unless you start the stack in real mode. Real mode **costs money**. Sign in to AWS first (the first time on a machine, run `aws configure sso` once: see `docs/running-the-app.md`), then add `-Llm bedrock`:

```powershell
aws sso login
powershell -File scripts/dev.ps1 -Llm bedrock                                   # real Claude
powershell -File scripts/dev.ps1 -Llm bedrock -Models storage/models.local.yaml # your own routes file
```

The script sets `GTM_LLM_PROVIDER=bedrock` and `GTM_ALLOW_BEDROCK=1` for the API and worker windows, runs the free preflight `uv run gtm bedrock check` (no model call, no account ID printed) and stops if it fails, names the setting to change, prints "REAL MODE: drafting calls Claude on Amazon Bedrock and costs money" and titles the worker window `gtm-worker (REAL)`. The app shows the mode under its menu, asks before each action that queues model calls, and says "Written by {model}" on each real draft. `uv run gtm bedrock check --call` makes one tiny real call; run it only when you mean to spend. Stop and start again without `-Llm` to return to mock. The steps are in `docs/running-the-app.md`.
