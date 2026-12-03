# Re-plan: generate-first vertical slice (while S14 gold examples are pending)

## Context
S14 (gold examples) waits on colleagues, and the roadmap parks everything after M2 behind `/review-milestone M2`. The goal is to get to a working UI sooner: a user drops product-solution context in (an Aha! CSV/XLSX export, documents, notes), picks or confirms a tier, and the system drafts the tier's GTM assets with Claude on Bedrock, following the brand and voice already ingested (S12). Aha! exports are not consistently structured from one solution to the next, so the importer must make sense of whatever columns a file has. Everything else (approvals, judges, freshness, rendering, video, metrics) moves behind that proof.

This plan does two things: it answers "what is the bare minimum", and, once approved, it records the new order in `docs/plan/ROADMAP.md`, an ADR and short step cards. It does not build the slice. The build steps run later, one per session, with `/implement-step`.

## What I found
- **S14 blocks nothing in code.** A missing gold example is a validator *warning* (`catalog_rules.py` ~l.199); no spec or prompt references examples; S14's own card says prompt use belongs to S31 and evals to S45. The real blocker for M3+ is the *process*: the roadmap has Opus write M3's step cards at the M2 review. This re-plan replaces that for the slice.
- **The catalog is ready to drive generation.** 9 asset types (spec, prompt, rubric each), brand (about 5-6k tokens), 3 tiers with inheritance, `context_keys`. `Catalog` already exposes `core_assets(tier)`, `tier_decider()`, `asset_type(key)`, `brand.*`, `version_hash` (`domain/catalog.py`, `services/catalog.py`).
  - Tier output with today's catalog: **T3 = 3 assets** (tier_classification, release_notes, changelog), **T2 = 5** (+ enablement_snippet, community_hub_entry), **T1 = 7** (+ customer_value_positioning, support_impact_kb). The other 7 T1 core types are not defined yet; the planner lists them as "not defined" instead of failing. Defining them is catalog work (`/add-asset-type`) you can do in parallel.
- **Nothing exists for the generation side.** No solutions, facts, jobs, assets or `llm_calls` tables. No `LLMClient` port. `anthropic`/`boto3` are not dependencies. `adapters/` is empty, the worker is an idle heartbeat, `config/models.yaml` doesn't exist, and the frontend has no upload, job or SSE code. `Settings` already has `llm_provider`, `allow_bedrock`, `aws_region`. Permissions `solution:read`, `context:write`, `import:run`, `asset:generate` already exist in `domain/identity.py`.
- **Aha! exports really do vary.** The two samples in `fixtures/demo/aha/` already differ: `aha_list_features.csv` has "Solution name / Initiative objectives / Strategic Positioning ...", while `aha_export_v1.xlsx` has several sheets and "Reference # / Workflow status / Launch tier / Target GA date ...". The old POC handled this with an alias table (`config/aha_mapping.yaml`: first match wins, case/punctuation-insensitive, record-type prefixes tolerated, noise columns such as comments and to-dos ignored) plus a re-mapping wizard. The wizard (S19) also asks about lifecycle stage and gate, which V1 doesn't have.
- **Follow-ups the slice must absorb** (PROGRESS S12/S13): strip HTML comments (`source:`/`TODO(confirm)`) from brand and prompt text before it reaches a prompt; pass the confirmed tier into assembly so each prompt's "Depth by tier" section works.

## Verdict on your assumptions
| Step | Verdict | Why |
|---|---|---|
| S19 import wizard | **Replace with a one-screen import preview** | The wizard's questions (lifecycle stage, gate, unknown statuses) don't exist in V1. The preview covers what V1 needs: pick sheet and row, see how each column was read, toggle columns. Full wizard stays deferred. |
| S20 Aha! PDF adapter | **Defer** | Aha!-layout-specific, fiddly (335 lines in the old POC), partial snapshots. |
| S21 document upload | **Pull forward, trimmed** | The "drop documents in" path. `ingest/docs.py` (96 lines, no internal imports) ports almost as is. |
| S17 Aha! CSV/XLSX | **Pull forward, generic** | In the slice (your amendment). Any column set works through labelled pass-through; aliases only add hints. Mapping profiles, status/stage mapping and multi-row merge stay deferred. |
| S22 LLM fact extraction | **Defer** (your choice) | Chunks, notes and Aha! columns become citable facts directly, so no extra paid call and no confirm screen. Trade-off: citations are chunk-level and there is no gap detection or LLM trigger suggestion yet. The prompts' "missing inputs" output stands in for gaps. |
| M4 (S28-S31) | **Pull forward, trimmed** | Required. Drop refusal middleware, budget guard, pricing/cost, and the examples layer (S14 plugs in later). |
| Not on your list but required | **S16, S32, S33, S34 trimmed; S27 + S38 as one UI slice** | Without a solution/fact model, a planner, a job runner, a writer and a viewer there is nothing to demo. |
| S18, S23, S24, S25, S26, S35-S37, S39-S47 | **Defer** | See the final order below. |

## Bare-minimum slice (V1)
**User flow:** sign in -> create a solution, or **upload an Aha! CSV/XLSX and create one from a row** -> optionally paste notes and upload md/txt/docx/pdf -> see the context facts -> choose a tier (dropdown; the file's tier column, if any, is only a *suggestion*; optional "Recommend a tier" runs `tier_classification` and preselects its answer) -> see the planned asset list (defined types, plus "not defined yet" rows) -> **Generate** -> progress -> read each draft with citations, brand/grounding check results, and its "missing inputs" -> regenerate one asset, or add context and regenerate. Export is copy / download `.md`.

**What gets built (trimmed):**
- **Domain + DB (S16):** `Solution` (with confirmed tier), `ContextSource` (note | document | aha_file), `Fact` + `FactVersion` (ADR-0003 shape, insert-only), `ContextSnapshot` (immutable, content-hashed). Fact IDs: `note.<id>`, `doc.<doc>.<slug>`, `aha.<column-slug>`. Skip Release, GateDecision, precedence, superseding.
- **Aha! CSV/XLSX reader (S17 trimmed), built to survive any column set:**
  - **Reading:** stdlib `csv` (delimiter sniffing, UTF-8 with BOM, cp1252 fallback) and `openpyxl` in read-only mode with cached values, never formulas. No pandas. Every sheet is read; the first non-empty row is the header; blank and duplicate headers are repaired (`_2`). Hard caps on file size, sheets, rows and columns, because the file is untrusted input.
  - **Facts, nothing dropped:** each non-empty cell of the chosen row becomes a fact whose label is the original header and whose key is `aha.<normalised-header>`. Rich-text/HTML cells are converted to plain text with the stdlib parser; dates become ISO; long text is chunked like documents. A different file with different columns simply yields different facts.
  - **Making sense of columns:** an editable `config/aha_columns.yaml` (ported from the old POC's `aha_mapping.yaml`, no code change to extend) lists aliases for the few concepts the app uses: row name, tier hint, target GA date, status. Matching ignores case and punctuation and tolerates a record-type prefix. An alias hit *tags* the fact (it doesn't duplicate it), so later steps (gap detection, timing) can use `context_keys` without re-parsing. Noise columns (comments, to-dos, watchers, attachments) are ignored by default and can be switched on per import.
  - **Import preview (replaces the S19 wizard in V1):** after upload, pick a sheet and a row (named from the alias, falling back to the first non-empty text column), and see every column marked *recognised / passed through / ignored*, with a per-column include toggle. "New solution" or "Add to existing solution" is an explicit choice; there is no silent matching.
  - **Re-import and drift:** same solution, different columns: new columns add facts, a changed value adds a new `FactVersion`, a column that is absent this time keeps its earlier fact. A re-import never starts generation (invariant 2); it only raises the "context changed" hint.
  - **Tier hint:** a value such as "Tier 1" or "T1" is matched to a catalog tier by key or rank and shown as "file says T1". A person still sets the tier.
  - **One row = one solution** (your answer). Merging several rows into one solution is out (stable row keys needed), as are Aha! PDF, mapping profiles and status-to-stage mapping.
- **LLM (S28-S30):** `LLMClient` port and a schema-driven `MockLLM` (tests use only this); Bedrock adapter (Mantle, `messages.parse`, streaming `.get_final_message()`, `output_config.effort`, `stop_reason` check, typed exceptions, cache breakpoints on the two prefix blocks); `config/models.yaml` with a `writer` route (Sonnet 5.5; Opus is a one-line switch); `llm_calls` table with token counts (no dollar cost until a pricing config exists).
- **Documents (S21):** `BlobStore` port + local-disk adapter, extraction and heading-chunk adapter ported from `ingest/docs.py`, upload endpoint with size/type limits; uploaded text is wrapped as untrusted data in prompts.
- **Prompt assembly (S31):** pure function, layers in the CLAUDE.md order: policy -> brand (voice, claims, legal, terminology, comments stripped) -> tier framework -> [cache] -> snapshot facts with IDs and their labels, grouped by source -> [cache] -> asset prompt + rubric criteria + tier depth + output schema, with an empty examples slot. Includes the byte-stable-prefix test and a guard that fails loudly when the context is larger than a configured budget.
- **Writer (S34):** structured output for the `generic_doc` and `classification` families (port `agents/schemas.py`): sections with claims carrying `fact_ids`, plus `missing_inputs`. Each `AssetVersion` records `snapshot_id`, a `(fact_id, value_hash)` manifest, catalog `version_hash`, and `llm_call_id`. **Deterministic checks replace the judges:** every `fact_id` exists in the snapshot (invariant 5), and a brand lint over `terminology.yaml` (avoid -> use, `never`, `banned_external`). Defer families `battlecard`, `email_set`, `deck`, `launch_video`.
- **Planner + jobs (S32, S33):** pure `plan(tier, catalog) -> ordered assets` (core with inheritance, foundation first, undefined types flagged; no stage, gate approvals, timing or BLOCKED). A `jobs` table, a worker claim loop (atomic claim, status, attempts, error, idempotency key), UI polling `GET /api/jobs/{id}`. No SSE, leases, backoff or `requires` tags. The worker loads the catalog at start.
- **UI (S27 + S38, trimmed):** Solutions list, a Solution workspace (Context | Plan & drafts), notes/document/Aha! inputs with the import preview, tier control, Generate with progress, draft viewer reusing `components/Markdown.tsx`. Drafts are labelled "Draft, not reviewed". There are no approve buttons. Add a Playwright e2e on `MockLLM`.
- **Non-triggering freshness hint:** "context changed since this draft" by comparing snapshot hashes. It never starts generation.

## New order (milestone "MV: generate-first slice")
Original IDs are kept so cards, commits and `/implement-step` still work. The deferred remainder of a trimmed step gets a `b` suffix (S16b, S17b, S33b, ...).

| # | Step | Human / checkpoint |
|---|---|---|
| 1 | S28 trimmed: LLM port, MockLLM, `llm_calls` | |
| 2 | S29 trimmed: Bedrock adapter, `config/models.yaml` | approve `uv add anthropic boto3` |
| 3 | S30: smoke run | **You approve the run. Checkpoint 1: auth, model/ARN, Mantle, structured output, cache read** |
| 4 | S16 trimmed: solution, context, facts, snapshots, notes API | (steps 1-3 and 4 are independent) |
| 5 | S21 trimmed: upload, extraction, chunks | approve `uv add python-multipart python-docx pypdf` |
| 6 | S17 trimmed: generic Aha! CSV/XLSX reader, aliases config, preview API | approve `uv add openpyxl`; **share 2-3 real exports with different columns (redacted is fine) as test fixtures** |
| 7 | S31 trimmed: prompt assembly | |
| 8 | S34 trimmed: writer, checks, assets, `gtm solution generate` CLI harness | **Checkpoint 2: you approve a real Sonnet run of release_notes and tier_classification on a solution built from an Aha! row plus a document. Review with the `gtm-content-reviewer` agent and tune prompts here, before any queue or UI** |
| 9 | S32 + S33 trimmed: planner, jobs, worker, plan/generate/job/asset API | |
| 10 | S27 + S38 trimmed: workspace UI, import preview, draft viewer, e2e | **Checkpoint 3: demo a real solution end to end, T3, T2 and T1** |

**After the slice, in this order (all remain on the roadmap):** S14 gold examples (then plug into the S31 slot) and the M2 review -> opt-in triggers/optional assets (unlocks `onboarding_guide`) -> S35 LLM judges against rubrics -> S22 extraction + S24 gaps (+ S23 corrections), which also gives the importer an optional LLM column-interpretation pass -> S36 approvals/RBAC and the co-approver decision -> S37 freshness -> S17b/S19 (multi-row merge, mapping profiles, status/stage and gate questions) and S18, S20 -> S39-S43 rendering and video -> S44-S47. About 20 steps sat in front of the first draft in the old order; the slice is 10, each trimmed.

## Deliberate deviations (recorded in ADR-0007)
- Generation is triggered by an **explicit, audited user action** (confirm tier, press Generate), which invariant 2 allows. No `GateDecision` or lifecycle stage in V1; all defined core assets are G1. The Aha! status and gate columns are kept as facts the writer can read, but they decide nothing.
- **Nothing is approved in V1.** No approve endpoint exists, so invariant 4 holds trivially, and the UI must not imply approval.
- Facts are chunk, note or column level and count as confirmed (the user supplied them). `FactVersion` is kept so IDs survive S22/S23.
- Polling instead of SSE; no job leases. Brand adherence = prompt layer + deterministic lint, not an LLM judge.
- Invariants 3, 5, 6, 7, 8 hold unchanged: every state-changing endpoint is authenticated, permissioned and audited (including each import and each tier decision); services take ports; no taxonomy in code (aliases live in `config/`, the lint and planner read the catalog); tests use `MockLLM`.

## Risks and open items
- **Bedrock access.** You said it's ready and to use the connection already used for this app. I haven't read any credentials (rule 9). Before S29, confirm the AWS region/profile and the model ID or inference-profile ARN that go in `config/models.yaml` and the README configuration table. This answer is not an approval to call Bedrock: S30 and checkpoint 2 each need your explicit go-ahead.
- **Aha! variety is the new risk.** Two sample files can't prove "any structure". Mitigation: the pass-through rule never drops data, the preview makes the interpretation visible, and step 6 asks for a few real exports as fixtures. Known limits: a very wide export (many long columns) inflates the prompt (budget guard fails loudly); a file with no recognisable name column falls back to a "Row N" label for the picker only, never for a fact ID.
- **Quality without gold examples** will be weaker on tone and structure. Mitigation: the rubrics and prompts exist, checkpoint 2 tunes them, and the examples slot is reserved.
- **Prompt injection from uploaded files and cells:** data-wrapped, no tools, output is a draft only; size, type, row and chunk caps at upload.
- **SQLite with API + worker writers:** one worker, WAL and `busy_timeout` already set, `BEGIN IMMEDIATE` claim.
- **Cost:** at most about 7 calls per run, shared prefix cached, `max_tokens` capped, Sonnet default, tokens logged per call.
- **New dependencies need your approval per step** (listed in the table above).

## What approval changes right now (docs only)
1. `docs/plan/ROADMAP.md`: add milestone "MV: generate-first slice" with the table above; mark S19 (replaced by the preview), S20, S22, S18, S23-S26, S35-S37 as deferred behind it; note that S14 and the M2 review no longer block the slice.
2. `docs/adr/0007-generate-first-slice.md`: the deviations above and the trimmed scope per step, including the Aha! import rules (one row = one solution, pass-through, aliases tag but don't duplicate, no silent matching).
3. `docs/plan/steps/`: short cards for the ten slice steps (goal, trimmed scope, port-from files, verification, out of scope), in the existing template (`_TEMPLATE.md`). The roadmap has Opus write cards at milestone reviews; say if you'd rather run that in an Opus session.
4. `docs/plan/PROGRESS.md`: one entry recording the re-plan. Update root/backend CLAUDE.md only when a step changes a convention.
No code, catalog or config changes.

## Critical files (for the later build steps)
- Reuse: `domain/catalog.py` (`core_assets`, `tier_decider`, `asset_type`, `brand`, tiers `key`/`rank`), `services/catalog.py` (`current`, `version_hash`), `services/ports.py` (`UnitOfWork`, `AuditLog`), `auth/deps.py` (`current_actor`, `require`), `domain/identity.py` (`Permission`), `catalog/families.py`, frontend `components/Markdown.tsx`, `src/hooks/*` patterns, `.claude/agents/gtm-content-reviewer`, `fixtures/demo/aha/*` and `backend/tests/fixtures` (sample exports).
- Port (read-only, never edit) from `../GTM Operating System/`: `gtm_os/ingest/docs.py`, `gtm_os/ingest/aha_file.py` (column normalisation only), `config/aha_mapping.yaml` (aliases and ignore patterns), `gtm_os/agents/schemas.py`, `gtm_os/agents/writer.py`, `gtm_os/llm/base.py`, `gtm_os/llm/bedrock_claude.py`, and the mapping parts of `tests/test_ingest_events.py` as the behavioural spec. `workflow/orchestrator.py` is a spec only.
- New: `domain/` (solution, planner, prompting, brand_lint), `services/` (solutions, context, generation, jobs), `adapters/{llm,docs,aha,storage}/`, `db/models` + migrations, `worker/runner.py`, `api/routes/` + schemas, `config/models.yaml`, `config/aha_columns.yaml`, `frontend/src/pages/` (Solutions, Solution) with an import-preview component, plus a regenerated `frontend/openapi.json` and `schema.d.ts` with each endpoint change.

## Verification
- **This re-plan:** open ROADMAP.md and confirm every moved step has a status and a reason; `uv run gtm catalog validate` is unchanged (no catalog edits); ADR-0007 and the ten cards exist and link from the roadmap.
- **Each build step:** its card's commands: `uv run pytest -q`, `ruff check .`, `pyright`, `lint-imports`, the OpenAPI contract test, and `npm run lint | typecheck | test | e2e` where the frontend changes, plus `code-reviewer` with no blocking findings.
- **Aha! reader (step 6):** tests run the two shipped sample exports plus a synthetic file with unknown columns, a different delimiter and encoding, an HTML cell, duplicate and blank headers, a multi-sheet workbook and an over-size file. They assert that no non-empty column is dropped, ignored columns are reported, and fact IDs stay the same when the same row is re-imported with extra columns.
- **Slice acceptance:** with `MockLLM`, the Playwright e2e goes Aha! file -> preview -> solution, plus a document -> tier -> Generate -> drafts visible, each citing fact IDs that exist in its snapshot. With Bedrock (approved), checkpoint 3 produces a T3, a T2 and a T1 set for one real solution, every draft passes the grounding and brand checks, and you judge tone and structure.
