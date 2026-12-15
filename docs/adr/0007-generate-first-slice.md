# ADR-0007: Generate-first vertical slice before the approval, judging and freshness machinery

- Status: accepted (2026-11-30)
- Amends: the M3 to M5 ordering in `docs/plan/ROADMAP.md`. Leaves ADR-0003, ADR-0004 and ADR-0005 in force: the slice builds a subset of each.
- Partly superseded by ADR-0010 and S36 (2026-12-15): "No approvals" below no longer holds. A draft can be approved by a holder of its approver role, and setting a tier now needs the tier decider's approver roles.

## Context
M2's last human-gated step (S14, gold examples) waits on colleagues, and the roadmap holds M3 behind `/review-milestone M2`. Meanwhile the whole value proposition (a user supplies product context and gets brand-conformant drafts for the assets their tier requires) is unproven end to end: nothing exists for solutions, facts, jobs, assets or `llm_calls`, and no code calls Claude. The original order puts about 20 steps (ingest wizards, extraction, gaps, approvals, judges, freshness) in front of the first visible draft.

Checked on 2026-11-30: S14 blocks nothing in code. A missing gold example is a validator warning, no spec or prompt references examples, and the card hands their use to S31 (prompts) and S45 (evals). The catalog already has nine asset types with prompts and rubrics, the brand layer (about 5 to 6k tokens), three tiers with inheritance and the context-key registry.

## Decision
Build the smallest path from context to drafts first (milestone **MV**), then resume the original order. The slice is ten steps: S28, S29, S30, S16, S21, S17, S31, S34, S32 (with S33) and S27 (with S38). Each keeps its original ID and a trimmed scope; the deferred remainder of a step gets a `b` suffix when it is carded.

**Inputs.** Pasted notes, documents (md, txt, docx, pdf) and an Aha! CSV/XLSX row. Aha! exports are not consistently structured, so the importer never depends on a fixed column set:
- every non-empty cell of the chosen row becomes a fact that keeps its header as its label, with the key `aha.<normalised-header>`; nothing is dropped, so a file with different columns simply yields different facts;
- an editable `config/aha_columns.yaml` (aliases, ignored noise columns) only *tags* a fact with a catalog context key; it never duplicates or renames it, and it contains no company or product names (invariant 7);
- one row is one solution; merging several rows needs stable row keys and is deferred (S17b);
- an import preview (sheet, row, and each column marked recognised, passed through or ignored) replaces the S19 wizard, whose lifecycle-stage and gate questions don't exist in V1;
- importing never starts generation, and the file's tier column is a *suggestion* that a person confirms.

**Facts.** Chunks, notes and Aha! columns are the facts. No LLM extraction (S22) and no confirm screen in V1. Facts count as confirmed because the user supplied them. `Fact` and `FactVersion` keep ADR-0003's identity `(solution_id, keypath)`, so IDs do not change when extraction, corrections and precedence arrive. Versions use an integer counter, not a timestamp, because the Windows clock ties.

**Generation trigger (invariant 2).** An explicit, audited user action: a person with `context:write` sets the tier, and a person with `asset:generate` presses Generate or Regenerate. There is no `GateDecision` and no lifecycle stage in V1; every defined core asset is treated as a G1 draft. Aha! status and gate columns are facts the writer may read; they decide nothing, and re-importing changed values never triggers anything. **Generate is net-new work only (2026-12-09, after checkpoint 3).** Pressing Generate with no asset named drafts the planned assets that have no draft yet, so raising the tier drafts only what the new tier adds: the first real run re-drafted all 22 assets across three tiers when 14 were new. An existing draft, stale or written for another tier, is drafted again only when a person names it (Regenerate) or sets `regenerate`.

**No approvals (invariant 4). Superseded by ADR-0010 and S36 (2026-12-15): there is an approve endpoint now, and the tier rule below is in force.** V1 has no approve endpoint, so no asset can be approved by the wrong role. Every draft is labelled "Draft, not approved" (S43 renamed it from "not reviewed": by checkpoint 3 a person has reviewed the drafts, so "not reviewed" stopped being true), and the UI must not imply approval. Setting the tier needs only `context:write` in V1, although the catalog names the Product Manager as the tier's confirmer; S36 tightens it to `approver_roles_for(tier_decider)`.

**Drafting.**
- Prompt layers follow the CLAUDE.md order (policy, brand, tier framework, snapshot, asset), with HTML comments stripped from every catalog text and an empty slot for gold examples.
- Output schemas cover the `generic_doc` and `classification` families. The other families (`battlecard`, `email_set`, `deck`, `launch_video`) are not drafted yet, and the planner shows their assets as "not supported yet".
- Every claim carries `fact_ids`. A deterministic grounding check (every ID exists in the draft's snapshot) and a brand lint over `terminology.yaml` replace the LLM judges. Only `banned_external` is a hard failure, as `terminology.yaml` says; everything else is a soft flag.
- The writer route defaults to Sonnet 5.5 while the flow is tuned; Opus 5.5 is a one-line change in `config/models.yaml`. Effort comes from each asset's `spec.yaml`.
- Costs are logged as tokens per call (`llm_calls`); dollars wait for a pricing config.

**Execution.** A `jobs` table and the existing worker process (ADR-0004), with one job per asset, an idempotency key per snapshot, and UI polling instead of SSE. No leases, backoff or capability tags. On start the worker fails any job left `running` (one worker is assumed).

**Safe by construction.** Uploaded files and cells are untrusted data, wrapped as such in prompts, size and count capped. The model has no tools and returns a draft only.

## Consequences
- A first real draft, and a first quality read on the prompts, arrives after about eight sessions instead of about twenty. Prompt tuning (checkpoint 2) happens before any queue or UI exists.
- Citations are chunk or column level, there is no gap detection, and an LLM cannot suggest a trigger yet. The prompts' "missing inputs" output stands in for gaps.
- Quality is judged by the user, the deterministic checks and the `gtm-content-reviewer` agent until gold examples (S14) and LLM judges (S35) land. Without examples, tone and structure will be weaker.
- When S22 (extraction), S23 (corrections), S35 (judges), S36 (approvals), S37 (freshness) and S17b/S19 (multi-row, mapping profiles, stage and gate questions) arrive, they extend these tables and services. They do not replace them, because the identities (fact keypaths, snapshot hashes, idempotency keys) are the ones ADR-0003 and ADR-0004 already define.
- The slice records `snapshot_id`, the `(fact_id, value_hash)` manifest and the catalog `version_hash` on every draft, so S37 can compute staleness later. V1 shows only a non-triggering "context changed since this draft" hint.
- Per-solution ownership and sharing are not in the slice (S16): any signed-in reader sees every solution, and any holder of `context:write` may change one. `SolutionService.list_for_actor` is where ownership will apply; it is a hosting-readiness item in the roadmap backlog.
- Known gap carried forward: the catalog cannot express all-of co-approvers (S11/S13 backlog item). It matters only once approvals exist (S36).
