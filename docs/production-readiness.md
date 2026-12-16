# Production readiness

What GTM Launch Studio still needs before hosted, multi-user internal use. This is for Engineering, who would harden it. Reviewed against the code on 16 Dec 2026, after S38c.

The app is a technical proof of concept. The generate-first slice (milestone MV) works end to end on one Windows machine: context, a plan by tier, Bedrock drafts, deterministic checks, and downloads. What's built is listed in the [README](../README.md#capability-status). This page lists only what is missing.

Milestone ML (10 to 16 Dec 2026, [ADR-0010](adr/0010-launches.md) and [ADR-0011](adr/0011-open-launches.md)) built several items that were open here: the review state machine and approver-only tier setting (S36, S38b), freshness (S37, S38c) and fact retirement (S17c). It also added launch teams (S16b), but ADR-0011 made every launch open to every signed-in person, so ownership is still an open question (section 2).

Each item gives a **step** (a card in [plan/steps/](plan/steps/) or a row in [plan/ROADMAP.md](plan/ROADMAP.md)), or **unscheduled** when no step owns it yet. Items marked **blocker** must be done before anyone outside the build team uses the app.

## 1. Governance: the product's core promise

The product promises drafts that are judged and then approved by someone holding the right role. Approval is built (S36 in the API, S38b in the draft viewer): invariant 4 is enforced in the service layer. Judges are not.

| Item | Blocker | Step |
|---|---|---|
| ~~Review state machine: request changes, approve, and approval by the gate's approver role only, enforced in the service layer~~ Built in S36 (2026-12-15): `POST /api/asset-versions/{id}/review`, append-only `asset_reviews`, an audit event per decision | | S36 (done) |
| ~~Approve, request changes and reopen in the draft viewer, and a compare of two versions~~ Built in S38b and S38c (2026-12-15 and 2026-12-16) | | S38b, S38c (done) |
| Edit capture: what a reviewer changes by hand, kept as eval data | | backlog |
| Co-approvers for mixed assets, and reviewers added when an asset makes a claim of their kind (Legal, Security, Finance and so on) | yes | S36, backlog |
| ~~Tier setting limited to the tier decider's approver roles~~ Built in S36 (2026-12-15): in the real catalog only a PMM sets a tier (ADR-0012, S46f: it was `product` before), in the API and in the Aha! import | | S36 (done) |
| Gate decisions and releases as data, and an approved gate decision as the generation trigger. Today only an explicit user action triggers generation | | S16b, S18 |
| Rubric judges (an LLM panel) and auto-revision. Today only deterministic checks run | | S35 |
| ~~Freshness: stale drafts measured from the facts a draft cited, a severity, keep and defer, and regenerate with what changed~~ Built in S37 and S38c (2026-12-16). The severity thresholds in `config/freshness.yaml` are the card's defaults, for the team to tune | | S37, S38c (done) |

## 2. Security and identity

| Item | Blocker | Step |
|---|---|---|
| Run the OIDC flow against the real identity provider (Entra ID or Okta). It is tested only against `FakeIdp` | yes | backlog (S09 follow-up) |
| Ownership and sharing. Launches are open to every signed-in person by design (ADR-0011): the launch team gates only who manages a launch (rename, archive, the team, moving solutions) and feeds approver coverage, so anyone with `context:write` can still change any solution. Decide before hosting whether that is acceptable, or add an ownership rule | yes | unscheduled (decision) |
| Threat model (prompt injection through uploads, personal data in examples, who may approve) and `docs/security.md`. [architecture.md](architecture.md) already links the missing file | yes | S47 |
| Final security review of the whole app | yes | S47 |
| Rate limiting. The app has none and relies on the reverse proxy, which must rate-limit sign-in | yes | S47 |
| Request body-size limits at the proxy. The API reads an upload before it refuses it | yes | S47 ([hosting.md](hosting.md)) |
| Sessions: logout doesn't revoke a stolen cookie, the cookie is signed but not encrypted, and rotating the secret signs everyone out. All accepted for the POC in the S09 review | | unscheduled |
| Identity-provider defaults: any user gets `viewer` (set *Assignment required* in Entra), and users in more than 200 groups get only the default roles (no Graph call) | | unscheduled |
| Uploads: virus scanning, a retention rule, and replacing a document with a new revision | | backlog (S21) |
| User administration (`user:admin` exists, no routes or screens) | | unscheduled |

## 3. Infrastructure

| Item | Blocker | Step |
|---|---|---|
| Postgres: add a driver (`pyproject.toml` has none), run the migrations and test suite on it, and test the `FOR UPDATE SKIP LOCKED` job claim, which has never run | yes | S47 |
| Postgres roles: the app connects as a role with SELECT and INSERT only on `audit_events`, so the audit log stays append-only | yes | S47 ([hosting.md](hosting.md)) |
| An S3 `BlobStore`. `LocalBlobStore` under `storage/` is the only one | yes | S47 |
| Container images for the API, worker and web app. No Dockerfile or compose file exists | yes | S47 |
| CI pipeline running the backend and frontend gates and the e2e specs. None exists | yes | unscheduled |
| Secrets in a secrets manager (session secret, OIDC client secret) | yes | S47 |
| Bedrock through an IAM role, with model access and region set per environment | yes | S47 |
| TLS at a reverse proxy serving the web app and `/api` from one https origin | yes | S47 ([hosting.md](hosting.md)) |
| Several API processes: catalog reload reaches only the process that served it (store the active `version_hash` in the database), and two processes adding the same role at once can raise `IntegrityError` | | backlog |
| PDF printing runs headless Edge inside the API process. The cap of 2 is per process, a waiting request holds a thread, and a client that disconnects doesn't stop its print. Move printing to a worker if demand grows. The POSIX branch that kills a print's process tree is untested | | backlog (S40d) |
| Asset packs are built in memory, and `formats=all` prints each PDF one after another | | backlog (S43) |
| Video needs a Windows worker (SAPI) or another TTS provider for Linux | | S42, backlog |
| Worker: job leases, backoff, capability tags, and reloading the catalog when it changes. Progress reaches the UI by polling, not SSE. Today the worker must be restarted after a catalog change | | S33b |

## 4. Cost and operations

| Item | Blocker | Step |
|---|---|---|
| Dollar cost per call and per run from a pricing config, and a per-job and per-day budget cap. Today tokens are logged in `llm_calls`, and `max_tokens` and context size are capped | yes | S29b |
| Client-side refusal fallback for Bedrock | | S29b |
| Backups and restore for the database and blob store | yes | unscheduled |
| Log and audit shipping to a SIEM, and a retention rule for audit events | | unscheduled |
| Metrics: first-pass approval, edit distance, judge–human agreement, cycle time, cost per pack | | S44 |
| Evals: golden scenarios and rubric scoring against gold examples | | S45 |
| Monitoring and alerting (health checks exist at `/api/health`, nothing watches them) | | unscheduled |

## 5. Correctness debt

| Item | Step |
|---|---|
| ~~Facts can't be retired~~ Built in S17c (2026-12-11): a re-imported row retires the `aha.*` facts it no longer carries, so a cell that grows or shrinks leaves exactly the current pieces | S17c (done) |
| An unmapped `office.layouts` key with a corporate deck template can still fail a download with a 422 | backlog (S40c) |
| `e2e/auth.spec.ts` is flaky under load | backlog (S43) |
| S40f leftovers: two UK spellings left in the catalog, a bare stem can match a real word, and the Brand tab doesn't show the spelling list | backlog (S40f) |
| Checkpoint 3 defects not yet triaged: the battlecard cited a fact ID that doesn't exist, 10 competitor blocks were empty, a bare call to action on the product page, a missing competitor, and a pre-run cost estimate about 1.6 times too low | S43 review |
| The logo is read on every request | backlog (S40c) |

## 6. Content readiness

These need the user's material or sign-off, not code.

| Item | Step |
|---|---|
| Gold examples for each asset type. The prompt has the slot, the catalog has none | S14 (blocked on material) |
| 10 asset types named in `tiers.yaml` but not defined (for example `customer_email`, `technical_guide`, `customer_notice`). `uv run gtm catalog validate` lists them. `datasheet` is in the backlog but not yet in `tiers.yaml` | backlog (`/add-asset-type`) |
| 56 `TODO(confirm)` markers across the brand files, asset types, competitor profile and context keys, each an answer the user still has to confirm | catalog review |
| A writer schema for the `email_set` family | after MV |
| Open sign-offs: the checkpoint 3 packs (S43), a rebuilt deck (S40b), the rendered battlecard (S40e), the visuals sample (S39b) and the battlecard and deck structures (S34b) | ROADMAP |
| The M2 milestone review | ROADMAP |
