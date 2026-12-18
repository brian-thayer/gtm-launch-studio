# S46e: Real Claude mode: one switch, a preflight, and the UI says when a call costs money

Status: done
Milestone: ML
Depends on: S46a
Human in the loop: yes (the free parts need nobody; checking the real path needs the user's AWS sign-in and their explicit say-so for one small real call, invariant 8)
Size budget: about 600-800 changed lines plus tests. Two sessions if needed: split at the API (backend, script and docs first, then the UI).

## Goal
Switching the whole stack (API and worker) to the real model with the user's working AWS credentials is one explicit action with a free preflight. Whenever the app would start model calls, the UI says whether they are mock or real, and in real mode what they cost. The default stays mock.

## Why it matters
Checkpoint L2 needed hand-set environment variables (`GTM_LLM_PROVIDER`, `GTM_ALLOW_BEDROCK`, and `GTM_MODELS_PATH` for the account's private routes file) in whichever shell started a process, the shared `config/models.yaml` 403'd for the user's role, and nothing in the app said which mode drafts would run in. The user asked for the app to be "wired up correctly" for real credentials and for the UI to "make it clear when generating documents would trigger a real call".

## Read first
- `docs/adr/0007-*.md` and `backend/CLAUDE.md` ("LLM layer", "Which AWS permission a route needs").
- `README.md` (the `GTM_LLM_PROVIDER`, `GTM_ALLOW_BEDROCK`, `GTM_AWS_REGION` and `GTM_MODELS_PATH` rows), `docs/running-the-app.md`, `scripts/dev.ps1`, `scripts/smoke_bedrock.py`.
- `backend/src/gtm_studio/adapters/llm/__init__.py` (`build_llm_client`), `bedrock.py`, `routes.py`; `worker/runner.py` (`run_worker`, `build_job_runner`); `services/jobs.py`; `render/pack.py` or `services/packs.py` (`_public_model`, which masks an account ID in a model ARN).
- Frontend: `components/solutions/PlanTab.tsx` (Generate), `components/launches/BoardTab.tsx`, `DraftMissingDialog.tsx`, `UpdateDraftsDialog.tsx`, `components/drafts/DraftViewer.tsx` (Regenerate), `components/AppLayout.tsx`, `hooks/useGeneration.ts`.

## Create / modify
**Backend**
- **The worker reports its own mode.** The worker is a separate process, so the API's settings can disagree with it, and a badge built from them could say "mock" while the worker spends money. A `worker_heartbeats` table (migration, portable types): `worker_id`, `started_at`, `last_seen_at`, `provider` (`mock` or `bedrock`) and `model_label` (the `writer` route's model, with any account ID masked as the pack does). `run_worker` writes its row when it starts and at most every 10 seconds after, in its own small unit of work (no audit event: it is operational, not a change to anyone's data). A row not seen for 30 seconds is not running.
- `WorkerStatusService.current()` answers `mode` (`mock`, `bedrock`, `none` for no live worker, `mixed` when live workers disagree), `model_label` and `last_seen_at`.
- `GET /api/llm/status` (tag `llm`, any signed-in person). Its schema never depends on settings.
- **Where a draft came from.** `AssetSummary` and `VersionSummary` gain `written_by` (`{kind: "mock" | "model", label}`), read from the version's `llm_calls` row, so a mock draft and a real one can be told apart in the viewer. Today only the pack manifest has the model.
- **A plainer failure when AWS sign-in is missing or expired.** A botocore credential error (no credentials, expired token, SSO token expired) becomes an `LLMProviderError` whose message says "AWS sign-in is missing or has expired: run `aws sso login`, then try again". Still no request data or secrets in it.
- **`uv run gtm bedrock check [--call]`.** Free by default: it builds the client the way the worker does (so `GTM_ALLOW_BEDROCK` and the routes file are checked), prints the provider, each route's model label (account IDs masked), the client type and region, and whether the credentials resolve (`sts get-caller-identity`, printing the role's name only, never the account). With `--call` and `GTM_ALLOW_BEDROCK=1` it makes the one tiny smoke call. Exit 0 on success and 1 on a failed check; it says which setting to change. The AWS code lives under `adapters/llm/` (the SDK contract).

**Script and docs**
- `scripts/dev.ps1 -Llm bedrock` (default `mock`; `-Models <path>` optional). It sets `GTM_LLM_PROVIDER=bedrock` and `GTM_ALLOW_BEDROCK=1` for the API and the worker windows and, when `-Models` is given or `storage/models.local.yaml` exists, `GTM_MODELS_PATH`; runs `gtm bedrock check` first and stops with its message when it fails; prints "REAL MODE: drafting calls Claude on Amazon Bedrock and costs money"; names the worker window `gtm-worker (REAL)`. `-Stop` is unchanged. Say plainly in the docs that `aws sso login` comes first.
- `README.md` and `docs/running-the-app.md` get a "Use real Claude" section (sign in, start in real mode, check, go back to mock). `backend/CLAUDE.md` and `frontend/CLAUDE.md` follow.

**Frontend**
- `useLlmStatus` (refetch every 15 seconds and on window focus) feeds a status line in the app shell, always visible: "Drafts: mock model (placeholder text, free)", "Drafts: Claude on Amazon Bedrock, {model} (costs money)", "No worker is running: drafts wait in the queue" or "Workers disagree: check the worker windows". An icon and words, never colour alone.
- Every action that queues model calls says what will happen. In real mode it asks first and names the number: the Plan tab's Generate ("Draft 14 assets with Claude? This makes 14 calls to Amazon Bedrock and costs money."), the dialogs of "Draft missing assets" and "Update drafts" (their button reads "Draft 23 assets with Claude"), and the viewer's Regenerate. In mock mode each says "Mock mode: drafts are placeholder text" and asks for nothing extra. With no worker, each says the drafts will wait.
- The draft viewer says who wrote the version: "Written by {model}" or "Mock draft: placeholder text, not written by a model".

## Interfaces and contracts
- `GET /api/llm/status`: `{mode: "mock" | "bedrock" | "none" | "mixed", model_label: string | null, last_seen_at: string | null}`.
- `written_by: {kind, label}` on the asset and version summaries.
- Migration: `worker_heartbeats`. Default behaviour is unchanged: with no setting the provider is mock and nothing real is called.

## Acceptance criteria
- [x] With the default settings the shell line says mock and every generate action says drafts are placeholder text. (`RealMode.test.tsx`; e2e `solution-flow.spec.ts`)
- [x] With the worker started in real mode, the shell line names the model and every generate action asks first and names the number of calls. This holds even when the API process itself was started without the setting. (`test_a_real_worker_is_bedrock_..._even_though_this_api_runs_the_defaults`, `test_a_worker_built_for_real_calls_reports_it_even_when_the_settings_say_mock`, `RealMode.test.tsx`)
- [x] With no worker running, the UI says drafts will wait.
- [x] A draft written by the mock says so in the viewer, and one written by a model names it.
- [x] `gtm bedrock check` says which setting is wrong otherwise and makes no model call unless `--call` (tested with fake STS and `MockLLM` clients). By hand, 2026-12-18: with no AWS sign-in it failed on `credentials` and started nothing; after the user signed in it let the stack start. `--call` itself was **not run** (the user said it wasn't needed).
- [x] `scripts/dev.ps1 -Llm bedrock` refuses to start when the check fails, and the real-mode banner and window title appear when it starts. `-Llm mock` (or nothing) starts as before. By hand, 2026-12-18: the refusal was seen (the first start, before a sign-in); the user then started it in real mode and reported that drafting works. The banner text and window title were not shown to me.
- [x] An expired AWS sign-in fails a job with the plain message and no secret in it. (`test_bedrock_adapter.py` and `test_worker.py::test_an_expired_aws_sign_in_fails_the_job_...`)
- [x] No test makes a real call (invariant 8). The one real call the user may approve is `gtm bedrock check --call`: **it has not been made.**

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm openapi > ../frontend/openapi.json && cd ../frontend && npm run gen:api
npm run test && npm run lint && npm run typecheck && npm run format:check && npm run e2e
```
Then by hand, with the user: `aws sso login`, `powershell -File scripts/dev.ps1 -Llm bedrock`, read the banner and the shell line, and (with their say-so) `uv run gtm bedrock check --call`. Check the ports first (the e2e adopts an API already on 8000 and writes into its database).

## Out of scope
- Dollar cost, price tables and budget caps (S29b). The UI says a call costs money, not how much.
- Changing the model or the routes, or editing `config/models.yaml` (the account's private routes file stays git-ignored).
- Switching mode from inside the app, or storing credentials anywhere.
- Moving the e2e off the mock.

## Notes
**The by-hand check (2026-12-18, done by the user).** The first `scripts/dev.ps1 -Llm bedrock` stopped at `FAIL credentials` and started nothing, as designed. The machine had no SSO profile (`aws sso login` answered "Missing the following required SSO configuration values"), so the user ran `aws configure sso` and `aws sso login` with a profile, started the stack again in real mode and generated a few real drafts in the app, reporting that it works. I did not see the banner, the window title or the shell line, and no tool of mine called AWS or Bedrock. The tiny `gtm bedrock check --call` was **not run**: the user said it wasn't needed, and the real drafts show the route works.
- **Finding:** "run `aws sso login`" (the preflight's and the adapter's sign-in message) is not enough on a first set-up: with no SSO profile that command itself fails. `docs/running-the-app.md` now says to run `aws configure sso` once, or to set `AWS_PROFILE` to an SSO profile, first. Follow-up: say so in the message too ("or `aws configure sso` the first time").

**Deviations**
- `PlanResponse.to_draft` (a required int) was added beyond the card's interface list, so the UI gets the number of calls from the API and computes nothing (`JobService.undrafted_count`). `frontend/openapi.json` and `schema.d.ts` were regenerated.
- The SDK raises a **bare `RuntimeError("Could not resolve AWS credentials from session")`** when boto3 finds no credentials. The adapter reads that message's start (`SDK_NO_CREDENTIALS`), an exception to "never match error strings". A test runs the SDK's own `get_auth_headers`, so a changed message fails a test. The botocore sign-in errors (`SIGN_IN_ERRORS`) are matched by type.
- A **401** stays "Bedrock answered 401 (AuthenticationError)": an existing test pins it, and the card only names botocore credential errors. The preflight assumes AWS credentials (an STS identity check), not an API-key mode.
- The heartbeat is beaten by a **daemon thread every 10 s** (the card said "at most every 10 seconds"), so a model call that takes minutes does not make a working worker look dead. A clean stop deletes the row, and start-up prunes rows older than a day.
- The shell line is `aria-live="polite"`, not `role="status"`: page tests find the page's status by role and expect one.
- `LLM_STATUS_POLL_MS` is in `hooks/useLlmStatus.ts`, not `lib/polling.ts`: many tests replace that module with a factory that has only `JOBS_POLL_MS`, and vitest throws on any other export the shell reads.
- `gtm bedrock check --call` uses the `writer` route (the worker's) and is **not recorded in `llm_calls`**.
- `-Llm mock` sets `GTM_LLM_PROVIDER=mock` and removes `GTM_ALLOW_BEDROCK` explicitly, so a variable left in the user's shell cannot start a real run without the banner.
- When the model status is not known (still loading, or could not be read), a generate action **asks first** as if real (reviewer nit, fixed): not knowing counts as real, as in the backend.

**Follow-ups**
- One table for the status hints: `adapters/llm/preflight.py` `_HINTS` repeats `scripts/smoke_bedrock.py`'s.
- The preflight's AWS identity check covers credentials, not an API key (bearer token) set-up.
- A real action asks only when `calls` is not 0, and the count comes from the cached plan's `to_draft`, which may be up to 30 s old (the default `staleTime`): refetch the plan when the Generate button is pressed, or ask whenever the mode is real.
- `GET .../plan` calls two service methods (`plan_for`, then `undrafted_count`), so two units of work: one `JobService` method returning both would keep the router thinner.
- Dollar cost is S29b's: this step says only that a call costs money.
- The launch dialogs ("Draft missing assets", "Update drafts") note the mode but `mode === "bedrock"` only changes their button; a `mixed` worker shows the warning note and the plain button.
- Reviewer nits fixed: the preflight now hides an assumed role's session name (an SSO session is often an email) as well as the account ID; `dev.ps1` warns when `-Models` is given without `-Llm bedrock`; a job-level test feeds the sign-in message through the worker; a comment named a test file that does not exist.
- The e2e `solution-flow.spec.ts` had a race (its "N/M drafts ready" check matched "0/22", then `count()` did not wait for the tabs): it now waits for "N/N" and `toHaveCount(N)`. It still must run on a fresh database (`--repeat-each` shares one and fails at "Note added").
