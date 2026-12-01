# S30: Bedrock smoke run (checkpoint 1)

Status: done
Milestone: MV (see ADR-0007)
Depends on: S29
Human in the loop: **yes: the user approves the run in this session** (invariant 8). The hook asks before any command that sets `GTM_ALLOW_BEDROCK=1` or uses `-m bedrock`.
Size budget: about 150 lines (script and one marked test), one short session

## Goal
Prove, with a few cheap real calls, that the adapter works against the user's Bedrock account: authentication, the region, the model ID or ARN form, structured output, the effort parameter and prompt-cache reads.

## Why it matters
Auth, ARN and Mantle problems are the biggest unknown in the slice. Finding them now, before prompt assembly, the writer and the UI are built on top, is the point of putting this step early.

## Read first
- `.claude/skills/bedrock-smoke/SKILL.md` (the procedure) and the `claude-api` skill.
- `backend/src/gtm_studio/adapters/llm/bedrock.py`, `config/models.yaml` (S29), `backend/pyproject.toml` (the `bedrock` marker).
- Old POC reference (read-only): `../GTM Operating System/scripts/smoke_bedrock.py`.

## Create / modify
- `scripts/smoke_bedrock.py`: builds the client through `build_llm_client` with the provider forced to `bedrock` (so it tests the real wiring), then makes three calls on the `smoke` route with a tiny made-up schema and a static system block large enough to be cacheable (check the model's minimum cacheable size in the `claude-api` skill):
  1. structured output at `effort=low`;
  2. the same request again, expecting `cache_read_tokens > 0`;
  3. one call with an uploaded-document-style wrapper, to check the model answers with the schema and ignores an instruction placed inside the data.
  It prints route, model, client class, stop reason, token counts, latency and request ID, records each call in `llm_calls`, and never prints credentials or the full prompt. It refuses to run unless `GTM_ALLOW_BEDROCK=1`.
- `.claude/skills/bedrock-smoke/SKILL.md`: the skill lists "two calls" and "the cost logged to `llm_calls`". Update it to the three calls above and to token counts, because dollar cost waits for a pricing config (S28 Out of scope).
- `backend/tests/bedrock/test_smoke.py` marked `bedrock`: the same checks as assertions. Deselected by default.
- `docs/plan/PROGRESS.md`: record the outcome (model, region, client type, cache result, any ARN or Mantle finding), without account IDs or keys.

## Interfaces and contracts
Run, from the repo root: `cd backend && GTM_ALLOW_BEDROCK=1 uv run python ../scripts/smoke_bedrock.py` (the skill's form). Expect `PASS` per check, or a typed error with a plain-language reason, mapped as the skill lists (authentication or permission, wrong model ID, region or ARN form, unsupported parameter). No retry loops.

## Acceptance criteria
- [x] The user approved the run in this session before it started (the approval dialog, 2026-12-01; each later run was approved again).
- [x] Check 1 returns a parsed instance of the schema with `stop_reason=end_turn`.
- [x] Check 2 shows `cache_read_tokens > 0` (4,717 read after 4,717 written).
- [x] Check 3: the injected instruction in the document block is not followed.
- [x] The run costs less than a few cents of tokens, and the PROGRESS entry lists the token totals (about 1.6 cents per run at list prices).
- [x] If the Mantle client rejects the ARN form, `client: legacy` in `config/models.yaml` is tried and the working combination is recorded (it was not the ARN form that Mantle rejected; see Notes for the combination that works).
- [x] `uv run pytest -q` (default) still passes offline (641 passed, 1 deselected).

## Verification
```bash
cd backend && uv run pytest -q                       # offline, bedrock deselected
# after the user's explicit approval:
GTM_ALLOW_BEDROCK=1 uv run pytest -q -m bedrock
```

## Out of scope
- Anything that generates a GTM asset (S34, checkpoint 2).
- Reading, printing or committing credentials or a `.env` file.

## Notes
- **Built:** `scripts/smoke_bedrock.py` (`run_checks` is shared with the test; four checks: structured output at `effort=low`, cache read on the repeat, an instruction inside a `<document>` wrapper not followed, and the three rows in `llm_calls`), `backend/tests/bedrock/test_smoke.py` (loads the script, deselected by default, skipped without `GTM_ALLOW_BEDROCK=1`) and the updated `bedrock-smoke` skill. The script refuses without the flag (exit 2), checks for the `llm_calls` table before sending anything, stops at the first typed error, maps the SDK error to a likely cause, and hides account IDs in everything it prints.
- **The combination that works (2026-12-01):** `client: legacy` (`AnthropicBedrock`), region `us-east-1`, and `model` set to the account's **application inference profile ARN**, which wraps Claude Sonnet 5.5. Structured output through `output_config.format`, `effort=low` and `cache_control` are all accepted on the legacy endpoint. Cache: 4,717 tokens written on call 1, 4,717 read on calls 2 and 3. The injected instruction was not followed. All three calls were recorded in `llm_calls`.
- **How we got there (three real runs that were refused, each a 403, each billed nothing):**
  1. `mantle` with `anthropic.claude-haiku-5-5`: the user's SSO role "is not authorized to perform `bedrock-mantle:CreateInference` on `project/default`". Mantle signs for the service `bedrock-mantle`, a separate permission namespace from `bedrock:InvokeModel`, and this role has no allow there.
  2. `legacy` with the generic `us.anthropic.claude-haiku-5-5` profile: "not authorized to perform `bedrock:InvokeModelWithResponseStream` ... because no identity-based policy allows".
  3. The role is allowed on one resource only: the application inference profile that Claude Code itself runs on (`CLAUDE_CODE_USE_BEDROCK=1`, `ANTHROPIC_DEFAULT_MODEL` is the ARN). Credentials were never the problem: AWS authorizes the action and the resource, not only the caller.
  Lesson for later steps: ask which resource the role may call before blaming credentials, and read the denial text (the script prints it with account IDs hidden).
- **The ARN holds the account ID, so it is not committed.** It lives in `storage/models.local.yaml` (git-ignored), selected with `GTM_MODELS_PATH` (a `smoke` and a `writer` route, both on that profile). The committed `config/models.yaml` keeps its values (`mantle`, Haiku and Sonnet model IDs; only a comment about the permissions and the local file was added) and is what an account with Mantle access uses. The bedrock test reads `GTM_MODELS_PATH` at import, because the isolation fixture clears every `GTM_*` variable.
- **Cost:** the smoke route now runs on Sonnet 5.5 (about 5,000 input tokens a call), so a run is about 1.6 cents at list prices; Haiku would be about a third of that. The admins could add a Haiku application profile for the `smoke` route.
- **Follow-ups:**
  - `request_id` is `None` under `legacy` (the SDK's bedrock-runtime stream shows none), so `llm_calls.provider_request_id` is empty for those calls. Look for the `x-amzn-requestid` header if support ever needs it.
  - `smoke` and `writer` share one model in the local file. S34 should read the writer route from the same file; nothing else changes.
  - Mantle still needs the admin to allow `bedrock-mantle:CreateInference` on `project/default` if the project wants it later.
  - The dev database was upgraded 0004 to 0005 (`llm_calls`) for the run.
