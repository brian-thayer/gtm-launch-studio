# S29: Bedrock adapter and `config/models.yaml` (trimmed for the generate-first slice)

Status: done
Milestone: MV (see ADR-0007)
Depends on: S28
Human in the loop: yes (approve `uv add anthropic boto3`, and confirm the AWS region and the model ID or inference-profile ARN to put in `config/models.yaml`; no secrets are read or printed)
Size budget: about 400 lines of source and tests, one session

## Goal
`llm_provider=bedrock` returns a real `LLMClient` that makes one structured-output call to Claude on Bedrock, honours effort and cache breakpoints, and turns every failure into a typed error. Tests exercise it only through a fake SDK object.

## Why it matters
It is the one piece of the slice that touches the paid service, so it is built small and proven in S30 before anything is stacked on it.

## Read first
- Load the `claude-api` skill first: it holds the current Bedrock and Mantle details. Then the root "Claude on Bedrock (runtime rules)" and invariant 8 (no Bedrock call without the user's approval in this session; this step makes none).
- `docs/plan/STRATEGY.md` section "Claude on Bedrock (runtime)" (about lines 138-160).
- `backend/src/gtm_studio/domain/llm.py`, `services/ports.py` (S28), `settings.py`, `audit/logging.py` (`QUIET_LIBRARIES`).
- Old POC reference (read-only): `../GTM Operating System/gtm_os/llm/bedrock_claude.py` (structured output, cache breakpoints, effort, refusal handling). Port the behaviour and its tests; do not keep its prompted-JSON fallback.

## Create / modify
- `pyproject.toml`: `uv add anthropic boto3` (after the user approves).
- `config/models.yaml` (new, app config, no taxonomy): `client: mantle | legacy`, `region` (optional, overrides `GTM_AWS_REGION`), and `routes:` keyed by route name: `writer` and `smoke` (the `bedrock-smoke` skill expects a `smoke` route), with room for `judge` and `extraction` later. Each route has `model` (a model ID or an inference-profile ARN) and `max_tokens`. Default `writer` is Sonnet 5.5 (`anthropic.claude-sonnet-5-5`); `smoke` uses the cheapest model the user has access to (the user confirms which). The file's header comment says "switch the writer to `anthropic.claude-opus-5-5` here". Effort is not in the file: it comes from each asset's `spec.yaml` through the request.
- `adapters/llm/routes.py`: loads and validates `models.yaml` with Pydantic (YAML is allowed in `adapters/`). An unknown route is an `InvalidInputError`-style failure at startup of the writer, not at call time.
- `adapters/llm/bedrock.py`: `BedrockLLM(routes, settings)` implements `LLMClient`.
  - Client: `anthropic.AnthropicBedrockMantle(aws_region=...)`, with the legacy `AnthropicBedrock` kept behind `client: legacy` (the old POC used it with an ARN; S30 shows which one accepts the ARN form).
  - One call: `messages.parse` (structured output with `request.output_model`), streamed and read with `.get_final_message()`; `output_config.effort` always set; `cache_control` on the blocks the request marks `cache=True`.
  - Never send `temperature`, `top_p`, an assistant prefill or `thinking: disabled`.
  - Check `stop_reason` before reading content: `refusal` raises `LLMRefusalError`, `max_tokens` raises `LLMTruncatedError`. Catch the SDK's typed exceptions (`anthropic.APIStatusError` and friends) and wrap them in `LLMProviderError`; never match error strings. Map `usage` including cache read and write tokens, and keep the SDK's request ID.
- `adapters/llm/__init__.py` `build_llm_client`: `bedrock` requires `settings.allow_bedrock` (else `LLMProviderError("Bedrock is disabled; set GTM_ALLOW_BEDROCK=1")`), builds the client lazily on first call so importing the app never needs credentials.
- `settings.py`: `models_path` (repo-root-relative, default `config/models.yaml`), documented in the README backend configuration table together with the existing `GTM_LLM_PROVIDER`, `GTM_ALLOW_BEDROCK` and `GTM_AWS_REGION`.
- A hard per-request guard: `max_tokens` comes from the route and may not be exceeded by the request.

## Interfaces and contracts
`BedrockLLM.generate(request: GenerationRequest) -> LLMResult` per S28. The adapter takes an injectable `sdk_client` so tests pass a fake with a `messages` attribute. Credentials come only from the standard AWS chain; nothing in the repo or the logs holds a key.

## Acceptance criteria
- [ ] `tests/unit/test_bedrock_adapter.py` (fake SDK, no network): the parse call receives the output model, effort and cache_control on the marked blocks and none of the forbidden parameters; a `refusal` and a `max_tokens` stop reason raise the typed errors; an SDK API error becomes `LLMProviderError` without echoing request text; usage and the request ID are mapped.
- [ ] `tests/unit/test_model_routes.py`: a valid file loads, an unknown route and a missing model fail clearly.
- [ ] `build_llm_client` refuses `bedrock` unless `allow_bedrock` is true, and `mock` never imports `anthropic`.
- [ ] `lint-imports` is clean: only `adapters/` imports `anthropic` and `boto3`.
- [ ] The default test run stays offline: `uv run pytest -q` makes no network call (the `bedrock` marker stays deselected).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
```

## Out of scope
- Running anything against AWS (S30, which the user approves).
- The refusal-fallback middleware, the per-job and per-day budget guard, and pricing (add them only if S30 or later runs show the need).
- Extra routes for judges and extraction.

## Notes
- **User's answers (2026-12-01):** `uv add anthropic boto3` approved (anthropic 2.15.0, boto3 1.44.16); region `us-east-1` (set in `models.yaml`, where it wins over `GTM_AWS_REGION`); `writer` is `anthropic.claude-sonnet-5-5`, `smoke` is `anthropic.claude-haiku-5-5`. Nothing was run against AWS.
- **Deviation: the schema goes in `output_config.format`, read with `messages.stream` + `get_final_message()`, not `messages.parse` / `output_format=`.** The SDK parses a streamed answer when its text block ends, which is before `message_delta` delivers `stop_reason`. A truncated or refused answer would then surface as a pydantic error and the `max_tokens` / `refusal` signal would be lost, so the card's "check `stop_reason` before reading content" could not hold. The adapter builds the schema with the public `anthropic.transform_schema`, reads the stream to the end, checks `stop_reason`, then validates the text itself. Root CLAUDE.md allows `output_config.format`.
- **Deviation: `models_path` is `Path | None` plus a `models_file` property** (default `models.yaml` in `GTM_CONFIG_DIR`), the same shape as `oidc_role_map_path` / `oidc_role_map_file`. The README already says `GTM_CONFIG_DIR` holds the model routes. Relative values still resolve against the repo root.
- **Added a fourth import-linter contract** ("Only adapters talk to the model SDKs": api, worker, auth, audit, catalog, db and cli may not import `anthropic`, `boto3` or `botocore`; `allow_indirect_imports = true` because `api.deps` reaches the adapters through `build_llm_client` on purpose). domain and services were already covered.
- Edited S28's `tests/api/test_llm_deps.py`: its `test_bedrock_is_not_built_yet` asserted `NotImplementedError`, which S29 removes. It now asserts that `bedrock` without `GTM_ALLOW_BEDROCK` is refused.
- A request over its route's `max_tokens` is **refused** (`LLMProviderError`) rather than clamped, and an unknown route at call time is the same error; `ModelRoutes.require(name)` is the start-up form (`ModelRoutesError`, an `InvalidInputError`) the S34 writer should call when it is built. The real SDK client is built only inside `BedrockLLM`, which re-checks `allow_bedrock` (so a direct construction can't bypass `build_llm_client`).
- A blank system block is dropped and its cache breakpoint moves to the block before it: S31's empty examples layer would otherwise send an empty text block, which the API refuses.
- Size: about 870 lines (source 293, tests 547, config 29) against a 400-line budget. The tests are the excess: a status-error matrix, the lazy-client cases and a signature-binding test against the real SDK clients.
- **For S30 to confirm:** (1) whether Mantle accepts the inference-profile ARN form, or `client: legacy` is needed; (2) the request ID: the SDK reads the `request-id` header, and Bedrock may send `x-amzn-requestid` instead, in which case `LLMResult.request_id` stays `None`; (3) that `anthropic.claude-haiku-5-5` is enabled for the account; (4) that the 400/422 reason text is enough to diagnose a rejected parameter; (5) the real `cache_creation_input_tokens` / `cache_read_input_tokens` on a two-call run; (6) that `anthropic.claude-haiku-5-5` and the `legacy` client both accept `output_config.effort` and `output_config.format`: the adapter always sends both, and nothing has confirmed either.
- **S28's two follow-ups for S29, decided:** (1) *Lock or lifespan build for the client:* left as is. `BedrockLLM` builds no SDK client until a call and loads only a small YAML file, so two concurrent first requests at worst build two adapters and one wins; the SDK client itself is built under a lock inside `BedrockLLM`. (2) *Backstop for non-typed exceptions:* the adapter translates `anthropic.AnthropicError` (every SDK error, including response-validation errors), `botocore`'s `BotoCoreError` and, at client set-up, `ValueError`. Any other exception from inside the SDK call would be a bug and propagates un-recorded, loudly. A `LlmService` backstop (`except Exception`, record as `error`, re-raise) stays an option for S34, when the writer first runs a real call.
- **Review: `code-reviewer` PASS WITH NITS, no blockers.** Applied: status, connection and other SDK failures now carry `model=route.model`, so `llm_calls` records the real model and not `unknown`; the status-error test puts the prompt marker in the provider's reason and asserts that only a 400 repeats it (before, the assertion could not fail); the Haiku / `legacy` question joined the S30 list above. **Known trade-off:** a 400 or 422 repeats up to 300 characters of the provider's own reason in `LLMProviderError.message`, so a rejected parameter can be diagnosed in S30. If a provider ever quotes request text there, cut that echo.
- Not done, as the card says: refusal-fallback middleware, budget guard, pricing, judge and extraction routes. `Effort` in the port is `low | medium | high`, so `xhigh` / `max` can't be requested yet.
