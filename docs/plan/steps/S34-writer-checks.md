# S34: Writer, grounding and brand checks, stored drafts, and a generate CLI (trimmed for the generate-first slice; checkpoint 2)

Status: done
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
**Deviations from the card**
- `generate_asset` returns `GenerationResult(version, usage, model)`, not a bare `AssetVersionView`, so the CLI and the S32 job can show the token counts.
- `settings` is `GenerationSettings(max_context_chars, route_max_tokens)`. A service gets plain values, never `Settings` or `models.yaml`, and a draft asks for its route's full `max_tokens` ceiling.
- A refusal or truncation is `GenerationFailedError` (a `ConflictError`, 409). It stores no version; the `llm_calls` row is still written. An `LLMProviderError` passes through.
- Spec efforts `xhigh` and `max` are refused as "not supported yet", because the port's `Effort` is low, medium or high.
- `LlmCallRepository.record` returns the row ID, and `LlmService.generate_recorded` returns it with the result, so a version links its `llm_calls` row.
- `AssetService.list_versions` was added for `gtm solution show`.
- The old POC has no schema tests, so `test_drafting.py` is new.
- `domain/prompting.py` (S31) was changed at checkpoint 2. It told the model every when-needed condition "can apply at any tier" and dropped each condition's `tiers`. It now prints `(only at: ...)`, and the generation service flags a suggested condition that is unknown or does not apply at the recommended tier (`checks["tier"]`).
- The tier schema gained `ConditionSuggestion(condition, reason: Claim)`, and `confidence_reason` became a `Claim`, so those statements are grounding-checked too. `render_markdown` takes tier labels and uses US spelling.
- Size: about 1,900 lines against a budget of about 700, of which about 760 are tests.

**Checkpoint 2** (2026-12-02, approved by the user in the session)
- Data: the demo Aha! row "AI Proactive Outreach" (`fixtures/demo/aha/aha_export_v1.xlsx`, sheet Solutions, row 0) and `fixtures/demo/prds/ai-proactive-outreach.md`, uploaded through the API, gave 34 facts. The tier `t1` was set through the API by the dev PMM user (the user's choice; it was also the recommendation). Runs were on a separate `storage/checkpoint2.db`, with drafts and reviews in git-ignored `storage/checkpoint2/`. Model: the `writer` route from `storage/models.local.yaml` (Sonnet 5.5 application profile, `client: legacy`).
- Four calls (input / cache write / output tokens; every call read 0 from the cache):
  - `tier_classification` v1: 1,999 / 8,933 / 2,080;
  - `release_notes` v1: 2,311 / 8,212 / 2,106;
  - `tier_classification` v2: 2,480 / 9,669 / 5,069;
  - `release_notes` v2: 2,789 / 8,836 / 1,858.
- The first attempt failed before reaching AWS: the SSO token had expired (`TokenRetrievalError`). The CLI reported it cleanly and stored no version. The user ran `aws sso login --profile bedrock-apps`, and the CLI runs set `AWS_PROFILE=bedrock-apps`.
- v1 review (`gtm-content-reviewer`, the user agreed):
  - `release_notes` 3.2 of 5, REVISE. Grounding was fine (no invented numbers, names or dates). Compliance scored 2: it stated the pricing model although a fact forbids quoting it externally, and it exposed internal go-to-market detail (ICP, pilot count, launch priority, feature-flag wording). Customer clarity was weak (no benefits, the capability came late). It broke `voice.md` (Oxford commas, no contractions), which the term lint cannot see.
  - `tier_classification` 3.8 of 5, REVISE. T1 was defensible, but the draft ran to about 830 words. Free-text fields held uncited statements. It asked the circular question "is training planned?". It suggested two conditions scoped to T2/T3, which was the prompt bug above. It mixed UK and US spelling.
- Edits made (catalog validated after each, now `7f02b5951ee5`):
  - `config/prompts/writer_policy.md`: restricted-use facts bind the draft; one assertion per claim, cited wherever it appears; labels are not evidence; when to call facts a conflict; every voice-guide rule applies; a new "External assets" section; and, after v2, never mention the instructions, rules or context in the asset.
  - `release_notes/prompt.md`: "Available for" means users, not buyer personas; Availability has three lines, no pricing model and no pilot counts; the status goes in the Summary's first sentence; benefits must be backed by a fact; prerequisites go under How to access; heading names are fixed; the customer-facing name is confirmed.
  - `release_notes/rubric.md`: Compliance, Clarity and Brand levels tightened; headings unchanged.
  - `tier_classification/prompt.md`: reach under customer impact; an existing tier is a prior, not evidence; at most four tier-relevant questions; conditions only at the recommended tier; training need is an inference, not a plan; about 500 words.
  - `tier_classification/rubric.md`: matching changes, and US spelling.
  - Code: the schema descriptions in `domain/drafting.py`.
- v2: both drafts fixed the reviewers' main findings. No pricing or internal detail in the release notes, status first, exact headings, contractions. The tier draft had four decision-relevant questions, T1 conditions only, the prior cited and training judged as an inference. Remaining:
  - the release notes talked about "the claims rules" and "the context" (the policy line above fixes it; not yet re-run);
  - the tier reasons still start "Suggested for a person to confirm" despite the field description;
  - one Oxford comma copied from a fact.
- **Decision: GO** for the queue and UI (S32), by the user, with the one-line policy fix.

**Follow-ups**
- Prompt caching gave no cache reads in any of the 4 calls, which the S31 follow-up asked to check. A likely cause is that the structured-output schema is part of the cached prefix, so assets of different families never share it; the policy and schema also changed between runs. S32 should measure two same-family assets from one snapshot back to back, and if there are still no reads, check the minimum cacheable length on this profile.
- The tier draft's output doubled at v2 (2,080 to 5,069 tokens) while its text got shorter. Check whether thinking at `effort: high` accounts for it.
- The brand lint cannot check prose rules (serial comma, contractions, dates). They are left to the S35 judges. An optional Oxford-comma soft lint could be added.
- Product names such as the capability's customer-facing name are not in `terminology.yaml`. The legal rules have no pilot label (an existing TODO in `legal.md`).
- `SqlAssetRepository.add_version` reads the highest version and adds one. Concurrent writers would get an `IntegrityError`, as under ADR-0006's single-writer assumption. Revisit it in S33.
- `gtm solution generate` builds the snapshot before the service checks the asset, so a refused asset can still leave a new, harmless and audited snapshot.
- Missing-input flags ("Needs review (team)") don't point at the claim they concern. A structured `review_flags` field could come with S35 or S36.
