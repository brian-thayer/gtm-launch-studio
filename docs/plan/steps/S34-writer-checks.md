# S34: Writer, grounding and brand checks, stored drafts, and a generate CLI (trimmed for the generate-first slice; checkpoint 2)

Status: todo
Milestone: MV (see ADR-0007)
Depends on: S28, S29, S30, S31
Human in the loop: yes (**checkpoint 2:** the user approves a real Bedrock run in this session, reads the drafts, and decides whether the prompts are good enough to build the queue and UI on). An Opus session is recommended for the prompt-tuning half.
Size budget: about 700 lines of source and tests, one session for the build and a second for tuning

## Goal
Given a solution with facts and a tier, the backend drafts one asset: structured output with `fact_ids` on every claim, stored as a versioned draft together with its snapshot, the catalog hash, the LLM call and the results of two deterministic checks. A small CLI runs it so quality can be judged before any queue or UI exists.

## Why it matters
This is the first proof that the whole idea works (context in, brand-conformant, grounded draft out), and it is the cheapest place to tune prompts: a CLI loop, no worker, no browser.

## Read first
- `docs/adr/0007-generate-first-slice.md`, `docs/adr/0003-facts-and-snapshots.md`.
- `backend/src/gtm_studio/domain/prompting.py` (S31), `domain/llm.py`, `services/llm.py` (S28), `services/context.py` (`build_snapshot`), `services/catalog.py`.
- `gtm_catalog/brand/terminology.yaml` header ("the brand judge flags an avoid term ... Only `banned_external` is a hard failure") and `domain/catalog.py` (`Terminology`, `PreferredTerm`, `ProductName`).
- `catalog/families.py` (`KNOWN_FAMILIES`) and the spec `family` of each defined asset type (`generic_doc`, `classification`; `launch_video` is out of scope).
- Old POC reference (read-only): `../GTM Operating System/gtm_os/agents/schemas.py` (family schemas, `iter_claims`, claims with `fact_ids`) and `gtm_os/agents/writer.py` (61 lines). Port the schemas for `generic_doc` and `classification`; leave `battlecard`, `email_set` and `launch_video` for later.

## Create / modify
- `domain/drafting.py` (pure): the Pydantic output schemas.
  - `Claim(text, fact_ids: list[str])`; `Section(heading, claims: list[Claim])`; `GenericDraft(title, sections, missing_inputs: list[str])`.
  - `TierRecommendation(recommended_tier: str, confidence: Literal["high","medium","low"], criteria: list[CriterionAssessment], neighbours: list[...], missing_inputs, conditions_suggested: list[str])` following the structure in `tier_classification/prompt.md`, every statement again a `Claim`.
  - `FAMILIES: dict[str, type[BaseModel]]` for the two families, `iter_claims(draft)`, `render_markdown(draft) -> str` (plain Markdown for the viewer, without fact IDs in the text).
- `domain/checks.py` (pure): `check_grounding(draft, snapshot_fact_ids) -> GroundingResult(ok, unknown_ids, uncited_claims)`; `lint_brand(text, terminology, audience) -> BrandResult(hard: [..], soft: [..])`. Hard = `banned_external` phrases in an external asset. Soft = an "avoid" term where the file names a preferred one, and a `never` spelling of a product name. (First-use full-name rules are prose in the rules text and are left to the LLM judges, S35.) Matching is case-insensitive on whole words and reports the matched text, its suggestion and the claim. The lint reads the catalog's terminology, never a word list in code (invariant 7).
- `services/generation.py`: `GenerationService(uow_factory, llm: LlmService, catalog: CatalogService, policy_text, settings)`.
  - `generate_asset(actor, solution_id, asset_key, snapshot_id, *, job_id=None) -> AssetVersionView`: loads the catalog and the snapshot's facts, checks the asset type is defined and its family is supported (else `InvalidInputError`), requires the solution's tier unless the asset `decides` the tier, assembles (S31), calls the LLM with the route and effort from the asset's spec (`route` default `writer`), parses, runs both checks, and stores the version, the manifest and an audit event in **one** unit of work after the call returns.
  - A `TierRecommendation` whose `recommended_tier` is not a catalog tier key becomes a soft failure noted in `checks`; it never changes the solution's tier.
  - `LLMRefusalError` and `LLMTruncatedError` are recorded by S28 and surface as a failed result with a plain message; no automatic retry or revision in V1.
- `db/models/asset.py`, `db/repositories/asset.py`, migration: `assets` (`id`, `solution_id`, `asset_type_key`, `UNIQUE(solution_id, asset_type_key)`, `created_at`) and `asset_versions` (`id`, `asset_id`, `version` int with `UNIQUE(asset_id, version)`, `snapshot_id`, `snapshot_hash`, `catalog_version_hash`, `tier_key`, `content` JSON, `rendered_md` Text, `manifest` JSON `[(fact_id, value_hash)]` for the facts the draft cited, `checks` JSON, `missing_inputs` JSON, `llm_call_id`, `created_by_user_id`, `created_at`). A version is always a draft: there is no status column to approve (ADR-0007).
- Audit: `asset.draft_generated` with ids, version, token counts and check summaries, never the text.
- `cli.py`: `gtm solution show <solution_id>` (name, tier, sources, facts count, snapshot hash, assets and versions) and `gtm solution generate <solution_id> --asset <key> [--print]`. The command writes as the system (audited with no actor, like `seed dev-users`), refuses `GTM_ENV=production`, builds the client with `build_llm_client` (so a Bedrock run needs `GTM_LLM_PROVIDER=bedrock GTM_ALLOW_BEDROCK=1` and the hook asks), and prints the draft, the checks and the token counts. A non-classification asset needs the tier already set through the API.

## Interfaces and contracts
The prompt asks for the schema through structured output; `fact_ids` are the `F:<keypath>` display IDs. `check_grounding` normalises (`F:` prefix) before it compares. `assets` holds the identity, `asset_versions` is append-only; regenerating adds version n+1.

## Acceptance criteria
- [ ] Ported schema tests pass for `GenericDraft` and `TierRecommendation`, including `iter_claims` and rejecting a claim with no `fact_ids`.
- [ ] `tests/unit/test_checks.py`: an unknown fact ID is reported with its claim; an uncited claim is reported; a banned phrase in an external asset is hard, the same phrase in an internal one is not; an avoid-term gives its suggestion; word-boundary matching does not flag substrings; the real catalog's terminology loads and lints a sample paragraph.
- [ ] `tests/service/test_generation.py` (MockLLM only): a draft for each defined asset type of the real catalog at each tier it applies to is stored with `snapshot_hash`, `catalog_version_hash`, a manifest holding only cited facts that exist in the snapshot, and an `llm_calls` row; a second call adds version 2 and keeps version 1; an undefined type, an unsupported family and a missing tier are `InvalidInputError`; a mock draft citing an unknown ID is stored but flagged `grounding.ok = false`; the audit event holds no draft text.
- [ ] `tests/service/test_cli_solution.py`: `show` and `generate` run against a seeded solution on `MockLLM`; `generate` refuses production and refuses `bedrock` without the allow flag.
- [ ] **Checkpoint 2 (user-approved Bedrock run):** build a solution from a real or demo Aha! row plus a document, set a tier through the API, run `gtm solution generate` for `release_notes` and `tier_classification` with the Sonnet route. Review each draft with the `gtm-content-reviewer` agent and with the user. Record in `## Notes`: the token counts, what the reviewer and the user found (tone, structure, grounding, terminology), the prompt or rubric edits made, and the go or no-go for building the queue and UI. Prompt or rubric text edits go through the catalog files and `gtm catalog validate`, never into code.
- [ ] `lint-imports` and strict `pyright` pass; the default test run stays offline.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run lint-imports
uv run gtm catalog validate            # unchanged unless tuning edited catalog files
# checkpoint 2, after the user's explicit approval:
GTM_LLM_PROVIDER=bedrock GTM_ALLOW_BEDROCK=1 uv run gtm solution generate <solution_id> --asset release_notes --print
```

## Out of scope
- LLM judges and automatic revision (S35), the rubric scoring against gold examples (S45).
- Families `battlecard`, `email_set`, `deck` and `launch_video`.
- The planner, the queue and any API route (S32), any UI (S27).
- Approval, status transitions and edit capture (S36).

## Notes
