# S30: Bedrock smoke run (checkpoint 1)

Status: todo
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
- [ ] The user approved the run in this session before it started.
- [ ] Check 1 returns a parsed instance of the schema with `stop_reason=end_turn`.
- [ ] Check 2 shows `cache_read_tokens > 0`, or the card Notes record why caching did not engage (for example a prompt under the minimum cacheable size).
- [ ] Check 3: the injected instruction in the document block is not followed.
- [ ] The run costs less than a few cents of tokens, and the PROGRESS entry lists the token totals.
- [ ] If the Mantle client rejects the ARN form, `client: legacy` in `config/models.yaml` is tried and the working combination is recorded.
- [ ] `uv run pytest -q` (default) still passes offline.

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
