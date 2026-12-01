---
name: bedrock-smoke
description: Verify Claude-on-Bedrock access with three small structured-output calls (checks the model/route config, structured outputs, effort, prompt-cache reads and the untrusted-document wrapper). Costs about 0.5 to 2 cents, depending on the route's model; requires explicit user approval.
disable-model-invocation: true
---

# Bedrock smoke test

1. Show the user what will run: 3 calls on the `smoke` route from `config/models.yaml`, the model ID or ARN, the client (`mantle` or `legacy`), the AWS region, and a cost estimate (about 5,000 input tokens a call: roughly 0.5 cent a run on Haiku, 1.6 cents on Sonnet 5.5, at list prices). Ask for explicit approval. The database must be migrated first (`uv run gtm db upgrade`), because each call is recorded in `llm_calls`.
2. From the repo root: `cd backend && GTM_ALLOW_BEDROCK=1 uv run python ../scripts/smoke_bedrock.py`. The guard hook will also ask. The same checks run as a test with `GTM_ALLOW_BEDROCK=1 uv run pytest -q -m bedrock`. If the account only lets the role call its own application inference profile, put `GTM_MODELS_PATH=<local routes file>` in front of both commands (see `backend/CLAUDE.md`, "Which AWS permission a route needs").
3. Report each item with its value (the script prints them):
   - client and model;
   - check 1, structured output parsed at `effort=low` with `stop_reason=end_turn`, and `cache_write` on call 1;
   - check 2, `cache_read` on call 2, which should be above 0;
   - check 3, the instruction placed inside the `<document>` wrapper was not followed;
   - check 4, three rows recorded in `llm_calls`;
   - token counts, latency and request ID per call. Dollar cost is not logged until a pricing config exists (S28 left it out), so report token totals.
4. On failure the script maps the typed SDK error to a likely cause:
   - `PermissionDeniedError` (403): the role may not call that action on that resource. The script prints AWS's own text, which names both: read it first (credentials are usually fine);
   - `AuthenticationError` or an AWS credentials error: credentials missing or expired (run `aws sso login`);
   - `NotFoundError`: wrong model ID, region or ARN form (try `client: legacy` in `config/models.yaml`);
   - `BadRequestError`: a parameter isn't supported on this endpoint.

   Don't retry in a loop.
