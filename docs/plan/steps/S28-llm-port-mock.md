# S28: LLM port, MockLLM and the `llm_calls` log (trimmed for the generate-first slice)

Status: done
Milestone: MV (see ADR-0007)
Depends on: S15b (the M1 and M2 code steps)
Human in the loop: no
Size budget: about 450 lines of source and tests, one session

## Goal
Services can ask "an LLM" for a structured answer through a port, tests get a deterministic `MockLLM`, and every call leaves a token-count row in `llm_calls`. Nothing in this step talks to AWS.

## Why it matters
Everything after it (prompt assembly, the writer, the worker) is built and tested against this port, so the Bedrock adapter (S29) can arrive without touching them.

## Read first
- `docs/adr/0007-generate-first-slice.md` (the slice), `backend/CLAUDE.md` (layering, audit, migrations, tests) and the root "Claude on Bedrock" rules.
- `backend/src/gtm_studio/services/ports.py` (how ports and the `UnitOfWork` are declared), `db/uow.py`, `db/repositories/identity.py`, `db/models/audit.py` (a model, repository and migration to copy the style of).
- `backend/src/gtm_studio/settings.py` (`llm_provider`, `allow_bedrock`, `aws_region` exist and nothing reads them yet).
- Old POC reference (read-only): `../GTM Operating System/gtm_os/llm/base.py`: the request and result shapes. Do not port its pricing table.

## Create / modify
- `domain/llm.py` (pure Pydantic and dataclasses): `PromptBlock(text, cache: bool)`, `GenerationRequest`, `Usage`, `LLMResult`, and the typed errors `LLMError` (base), `LLMRefusalError`, `LLMTruncatedError` and `LLMProviderError`. Also `FACT_ID_PATTERN`, the regex for a fact reference in prompt text (`F:` then a keypath). S31 renders facts with it and `MockLLM` reads it.
- `services/ports.py`: `LLMClient` Protocol (`generate(request) -> LLMResult`) and `LlmCallRepository` (`record(...)`), exposed as `uow.llm_calls`.
- `services/llm.py`: `LlmService(client, uow_factory)`. `generate(actor, request, *, job_id=None, catalog_version=None)` calls the client **outside** any open transaction, then records the call (success, refusal, truncation or provider error) in its own unit of work and re-raises the typed error. It hashes the prompt (sha256 over the blocks and user text) and stores only the hash, never the text.
- `adapters/llm/mock.py`: `MockLLM(responder=None)`. The default responder builds a minimal valid instance of `request.output_model` from its schema, and fills any field named `fact_ids` from the `FACT_ID_PATTERN` matches in the request text (up to two), so grounding checks pass in tests and in the e2e run. A test passes its own `responder(request) -> BaseModel` or a list of canned results. It also supports raising a given `LLMError`, and records the requests it got (`.calls`).
- `adapters/llm/__init__.py`: `build_llm_client(settings)`. `mock` returns `MockLLM`; `bedrock` raises `NotImplementedError("S29")` for now. `llm_provider="bedrock"` additionally needs `allow_bedrock=True` (S29 enforces it).
- `db/models/llm.py`, `db/repositories/llm.py`, a migration. Table `llm_calls`: `id`, `created_at`, `user_id` (nullable FK), `job_id` (nullable, no FK until S32 adds the jobs table), `purpose` (an asset type key, `smoke` or `tier`), `route`, `model`, `status` (`ok | refusal | truncated | error`), `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `latency_ms`, `provider_request_id` (nullable), `prompt_hash`, `catalog_version` (nullable). Append-only by convention, with no update path. Add an index on `(created_at)`.
- `api/deps.py`: `get_llm_service`. No endpoint in this step.
- `audit/logging.py`: confirm `anthropic` and `boto3` are in `QUIET_LIBRARIES` already. Never log request text.

## Interfaces and contracts
```python
class PromptBlock(BaseModel): text: str; cache: bool = False        # cache=True ends a cache breakpoint after this block
class GenerationRequest(BaseModel):
    purpose: str; route: str; effort: Literal["low", "medium", "high"]
    system_blocks: list[PromptBlock]; user: str
    output_model: type[BaseModel]; max_tokens: int
class Usage(BaseModel): input_tokens: int; output_tokens: int; cache_read_tokens: int = 0; cache_write_tokens: int = 0
class LLMResult(BaseModel): parsed: BaseModel; usage: Usage; model: str; stop_reason: str; latency_ms: int; request_id: str | None = None
```

## Acceptance criteria
- [ ] `tests/unit/test_mock_llm.py`: the default responder returns a valid instance for a nested model, cites fact IDs found in the prompt, returns different results for different schemas, raises a configured `LLMRefusalError`, and records calls.
- [ ] `tests/service/test_llm_service.py`: a successful call writes one `llm_calls` row with the token counts and `status=ok`; a refusal and a truncation write a row with that status and re-raise; no row holds prompt text, only `prompt_hash`; a failed `record` does not hide the original error.
- [ ] The migration upgrades and `test_migrations.py` agrees with the model.
- [ ] `lint-imports` is clean: `domain/llm.py` and `services/llm.py` import neither `anthropic` nor `boto3`.
- [ ] `tests/` never calls Bedrock (there is no adapter yet).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
```

## Out of scope
- The Bedrock adapter, `config/models.yaml` and the budget guard (S29).
- Dollar cost and pricing config (a later step; tokens only here).
- The jobs table and the FK on `llm_calls.job_id` (S32).
- Refusal fallback middleware (a follow-up after the smoke run shows it is needed).

## Notes
- Deviations, all small:
  - `record(...)` takes one `LlmCallRecord` (a frozen dataclass in `domain/llm.py`) instead of fourteen arguments; `prompt_hash(request)` lives in `domain/llm.py` too, so S31 and S34 can reuse it.
  - `LLMError` carries optional `usage`, `model` and `request_id`. Without them a refusal or a truncation could not log the tokens it cost; a call that learned no model is stored as `unknown`.
  - A failure to write the `llm_calls` row is logged and swallowed on **both** paths. The card only requires it on the error path; on the success path it avoids throwing away an answer that has been paid for. The cost is a missing cost row, and the log line names the purpose, route and status.
  - `GenerationRequest.purpose` and `route` are bounded to 100 and 50 characters, matching the columns, so an over-long value fails at construction and not as a lost row on Postgres.
  - `api.deps.get_llm_service` builds the client on first use and keeps it in `app.state.llm_client`, rather than in the lifespan: `GTM_LLM_PROVIDER=bedrock` would otherwise stop the whole app from starting until S29. No endpoint uses it yet.
  - The default `MockLLM` answer gives every list one item (not zero), so a nested `claims: list[Claim]` with `fact_ids` actually cites facts and a grounding check passes for a reason, not vacuously.
  - `tests/service/test_migrations.py`: the head is now `0005_llm_calls`; the 0003 to 0004 test upgrades to 0004 explicitly, so it keeps testing that step.
- Follow-ups (reviewer's non-blocking notes):
  - S29: `get_llm_service` builds the client lazily with no lock, so two concurrent first requests may each build one and one wins. Harmless for the mock; decide for the Bedrock client (build it in the lifespan once it exists, or lock).
  - S29: only `LLMError` is recorded. The adapter must translate every SDK exception into a typed error, or a paid call that raises something else leaves no row. Catching `Exception` in `LlmService` as a backstop is an option once the adapter exists.
  - S34: `MockLLM`'s default answer always fills `fact_ids` with what the prompt cites, so a schema that demands at least one `fact_ids` fails validation inside the mock when the prompt has no `F:` facts. It also ignores string `pattern` constraints and tuple schemas. Give the writer's schemas none of these, or pass a responder.
  - M7: `llm_calls` has no index on `user_id` (cost per user will want one) and no dollar cost (pricing config).
