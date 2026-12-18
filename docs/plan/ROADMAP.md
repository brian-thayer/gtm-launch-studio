# Roadmap

Strategy and rationale: [STRATEGY.md](STRATEGY.md). Step cards: [steps/](steps/). Progress log: [PROGRESS.md](PROGRESS.md).

**How to run a step:** open a fresh session in this folder with `claude --model sonnet`, then `/implement-step S##` (or `/implement-step next`).
**At a milestone boundary:** use an Opus session and run `/review-milestone M#`. It verifies the milestone and writes the next milestone's step cards in full.

Status values: `todo` · `in progress` · `done` · `blocked`. **Human** marks steps that need user input or material.

## M0: Repo and harness (Opus)
| Step | Title | Status | Depends on | Human |
|---|---|---|---|---|
| S00 | Repo, git, docs skeleton, ADRs 0001–0004 | done | — | |
| S01 | CLAUDE.md files, `.claude/` settings, hooks, agents, skills, roadmap, M1–M2 step cards | done | S00 | |

## M1: Skeleton, identity, audit (step cards written in full)
| Step | Title | Status | Depends on | Human |
|---|---|---|---|---|
| S02 | Backend scaffold (uv, FastAPI, settings, CLI, quality gates) | done | S01 | approve the `uv` install |
| S03 | Frontend scaffold (Vite React TS, Tailwind/shadcn, Router/Query, tests) | done | S02 | approve `npm install` |
| S04 | Dev runner, Vite proxy, OpenAPI → TS client loop | done | S02, S03 | |
| S05 | Database foundation (SQLAlchemy 2, Alembic, SQLite WAL, test fixtures) | done | S04 | |
| S06 | Users, roles, permissions, dev login, sessions | done | S05 | |
| S07 | Audit log, request IDs, structured logging, activity API | done | S06 | |
| S08 | Frontend login, app shell, protected routes, Activity page | done | S04, S07 | |
| S09 | OIDC provider skeleton, hosting notes, security review | done | S07 | |
| — | **/review-milestone M1** (Opus) | done (2026-11-25) | S02–S09 | |

## M2: GTM catalog from the user's material (step cards rewritten at the M1 review, 2026-11-25)
Order: run the code steps first (S10a → S10 → S10b → S15 → S15b), because they need nothing from the user and the demo catalog stands in. Run the human-gated ingest steps as the material and the user's time allow: S12 can start right after S10b (the brand material is already in `sources/`), and S11 needs the lifecycle answers. See ADR-0005 for the catalog schema and ADR-0006 for the backend conventions.

| Step | Title | Status | Depends on | Human |
|---|---|---|---|---|
| S10a | Backend conventions from the M1 review (errors, uow dependency, clock, role key, audited seeding, audit index, template test DB) | done | S09 | |
| S10 | Catalog models (core / optional / triggers / timing), loader, version hash, `gtm catalog show`, `catalog_min` | done | S10a | |
| S10b | Catalog validator, `gtm catalog validate`, demo catalog | done | S10 | |
| S15 | Catalog in the app: service, role sync, read API, admin reload, "no catalog" state | done | S10b | |
| S15b | Catalog page; login follow-ups (SSO `next`, error messages, server-error page, `safeNext` parity) | done | S15 | approve `npm install react-markdown` |
| S11 | Ingest tier framework and lifecycle (`/ingest-tier-framework`) | done | S10b | **lifecycle gates and approvers, answers, sign-off** |
| S12 | Ingest brand guidelines (`/ingest-brand-guidelines`) | done | S10b | **review terminology and legal, logo decision** |
| S13 | Define asset types (`/add-asset-type`) | done | S11 | **MVP set, review** |
| S14 | Gold examples (`/add-gold-example`) | blocked (waiting on the user's colleagues' examples; nothing in code needs it, see MV) | S13 | **examples, redaction sign-off** |
| S13d | Competitive research: LLM-proposed facts, human-accepted, with sources (added 2026-12-04) | deferred (after MV) | S13c, S29 | **approve each Bedrock run; accept or reject facts** |
| — | **/review-milestone M2** (Opus) | blocked (runs when S14 lands, or after MV checkpoint 3, whichever the user chooses) | S10a–S15b | |

## MV: Generate-first slice (re-sequenced 2026-11-30; step cards written; ADR-0007)
**Goal:** a user drops product context into the UI (an Aha! CSV/XLSX row whose columns can differ from one export to the next, documents, notes), sets a tier, and gets Claude-drafted assets for that tier that follow the brand and voice already in `gtm_catalog/brand/`. Drafts cite facts, are checked deterministically for grounding and terminology, and are labelled "Draft, not approved": nothing is approved, judged by an LLM, rendered or made stale-aware yet. Gold examples (S14) and the M2 review no longer block this work. Each step below is the trimmed version of the original step with the same ID; what a card leaves out is listed in its Out of scope and in the "After MV" order. The LLM track (S28 to S30) and the context track (S16, S21, S17) are independent, so either can go first; S31 needs the context track and S34 needs both.

| Step | Title | Status | Depends on | Human |
|---|---|---|---|---|
| S28 | `LLMClient` port, schema-driven `MockLLM`, `llm_calls` (tokens) | done | S15b | |
| S29 | Bedrock adapter (Mantle, structured output, effort, cache breakpoints, typed errors), `config/models.yaml` | done | S28 | approve `uv add anthropic boto3`; confirm region and model ID or ARN |
| S30 | Bedrock smoke run (**checkpoint 1**) | done | S29 | **the user approves the run** |
| S16 | Solutions, context sources, facts and snapshots (ADR-0003), notes API, tier setting | done | S15 | |
| S21 | Document upload, BlobStore, text extraction, heading chunks as facts | done | S16 | approve `uv add python-multipart python-docx pypdf` |
| S17 | Aha! CSV/XLSX import for any column set: pass-through facts, alias tags, preview API | done | S16, S21 | approve `uv add openpyxl`; **2 to 3 real exports as fixtures** |
| S31 | Layered, cache-stable prompt assembly (brand layer, untrusted-data fence, tier depth) | done | S16, S17, S21 | |
| S34 | Writer, `generic_doc` and `classification` schemas, grounding and brand checks, stored drafts, `gtm solution generate` (**checkpoint 2**) | done | S28, S29, S30, S31 | **the user approves a real run and judges the drafts** |
| S32 | Planner, job queue, worker and the generation API (S32 + S33, polling) | done | S34 | |
| S27a | Brand theme from the catalog (palette, fonts, logo, pictograms), app shell, UX copy pass (ADR-0008) | done | S15b | approve `npm install @fontsource/*` and committing 13 pictograms (agreed 2026-12-03) |
| S27 | Solution workspace UI: solutions list, context, tier, plan, Generate with progress | done | S27a, S32, S16, S21 | |
| S27c | Aha! import preview dialog | done | S27, S17 | |
| S38 | Draft viewer (citations, checks, regenerate, copy, download), end-to-end spec. Checkpoint 3 moved to S43 on 2026-12-04 | done (2026-12-03) | S27, S27c | |
| S13b | Primary format per asset type, PPTX on three types, new `battlecard` and `pitch_deck` types (added 2026-12-04) | done | S38 | **review the primary-format table and the two new types** |
| S13e | Define five more T1 core types: `sales_play`, `product_page`, `se_demo`, `internal_briefing_training`, `cs_impact` (added 2026-12-04) | done (2026-12-04) | S13b | **per-type answers and review** |
| S13c | Shared competitor profile as context for the battlecard (added 2026-12-04). **Gather the user's competitor material now, in parallel** | done (2026-12-04; the machinery and an empty `gtm_catalog/competitors.yaml`. **The user's competitors are still to add**, before S34b and checkpoint 3) | S13b, S16 | **competitors, existing facts, where the profile lives** |
| S32b | Applied triggers and opted-in optional assets, trimmed (added 2026-12-04) | done (2026-12-04; a trigger fact is set only by an Aha! alias so far, see the card's Notes) | S32, S13b | |
| S34b | Writer schemas for the `battlecard` and `deck` families | done (2026-12-04; two real drafts made; the user's review of the structures is open) | S34, S13b | **review the structures; approve a real run** |
| S39 | HTML, MD and JSON renderers with the brand theme and a family registry; download menu in the viewer (promoted from M6) | done (2026-12-04) | S34, S38 | **review a rendered sample; approve one small real Bedrock run (early smoke check)** |
| S39b | Charts, diagrams and icons as structured visuals rendered to on-brand SVG | done (2026-12-07; the user's brand review of a sample is open) | S39, S34b | **review samples; icon list** |
| S40 | DOCX, PPTX and PDF renderers, embedding the S39b visuals (promoted from M6) | done (2026-12-07; the user signed off the look) | S39, S39b, S34b | approve `uv add python-pptx`; **review a DOCX and a PPTX** |
| S40b | Renderer layout fixes: every visual drawn, no comparison overlap, one chart title, measured text fit, a `max_slides` check (added 2026-12-07, from S40's follow-ups) | done (2026-12-08; warn-only `max_slides` and committed fonts decided; the user's sign-off of the rebuilt deck is open) | S40 | decide what `max_slides` does; **review a rebuilt deck**; where the measured fonts come from |
| S40e | Battlecard HTML and PDF (added 2026-12-07) | done (2026-12-08; the user's sign-off of the rendered HTML and PDF is open) | S40 | **review a rendered battlecard** |
| S40f | US spelling check in the brand lint, from a catalog list (added 2026-12-07, from the user's review of S40) | done (2026-12-08; 66 pairs in `brand/spelling.yaml`, the user reviewed and kept the list) | S40 | **review the spelling list** |
| S43 | Asset pack download (zip by audience, with manifest) and **checkpoint 3** (moved here from S38 on 2026-12-04): a real run on T3, T2 and T1 solutions, reviewed by the user in the final formats (promoted from M7) | in progress (2026-12-09: the pack, its API and the Drafts-tab panel are built and verified on `MockLLM`; **checkpoint 3's real run is done (2026-12-09, 22 Bedrock calls, results in the card); the user's review and scores of the T3, T2 and T1 packs are open**) | S40, S40b, S40e, S40f, S32b, S13e | **the user reviews the packs and decides which defects become cards** |
| S43b | Checkpoint 3 fixes the user picked (added 2026-12-09): US spelling as the writer's default, and a bare Generate drafts only assets with no draft, so a tier change drafts only what it adds | done (2026-12-09; built and verified on `MockLLM`, plus one user-approved real draft with no UK spelling, a single sample) | S43 | |
| S40c | Load-time `office.layouts` check and per-catalog caching of the deck template and icons (added 2026-12-07; hosting readiness, after S43) | done (2026-12-09; the template is opened at load, files are read once per loaded catalog; see the card's Notes for one follow-up) | S40 | |
| S40d | Cap concurrent PDF prints with a busy answer (added 2026-12-07; hosting readiness, after S43) | done (2026-12-09; cap 2, wait 5 s, PDF fetched first in the viewer, PDFs stay in the API process; see the card's Notes for follow-ups) | S40 | **pick the cap** |

**MV order, re-sequenced 2026-12-04 (goal: an array of GTM assets, in several formats, by tier, as early as possible):** S38 (done) → S13b → S13e → S13c (the user's competitor material, gathered in parallel from the start) → S32b → S34b → S39 → S39b → S40 → S40b, S40e and S40f (the renderer fixes, battlecard HTML and PDF, and the US spelling check, added 2026-12-07) → S43 and checkpoint 3 (the first review of real AI copy, once it can be read in the final formats). Deferred past the MV, after S43: S40c (load-time layout check and caching) and S40d (PDF cap), both hosting readiness; change monitoring (S37), video (S42 and `internal_launch_video`), gold examples (S14), evals and metrics (S44, S45), releases (S41), competitive research (S13d). Judges (S35) and the approval workflow (S36, S38b) come right after checkpoint 3; until then every pack is labelled "Draft, not approved". `customer_email` (needs the `email_set` family) stays out of the MV.

**After MV (re-sequenced 2026-12-10, ADR-0010): milestone ML (launches, team review and freshness) comes first**, then the original steps resume in this order: S14 gold examples (into the empty slot S31 leaves) and `/review-milestone M2` → opt-in triggers and optional assets (unlocks `onboarding_guide`) → S35 judges → S22 extraction with S24 gaps and S23 corrections (and an optional LLM column-meaning pass for the Aha! importer) → the co-approver decision (S36 itself is in ML) → S19 (saved mapping profiles, stage and gate questions), S18, S20 → S13d competitive research → S41 launch roll-up assets (built on ML's `launches`) and S42 video (the rest of M6) → M7.

## ML: Launches and team review (added 2026-12-10; ADR-0010; step cards written)
**Goal:** a team imports one Aha! export that names a product launch on every row. The app:
- groups rows into launches, warning when a name doesn't follow the naming convention and saving aliases;
- makes each row a solution matched by its required Aha! `Solution ID` and `Solution reference #`, with its own tier;
- shows each launch as a solutions × assets board: to draft, ready for review, changes requested, approved, and needs update with a severity;
- reports what each import changed and which assets it affects;
- lets members keep, defer or selectively update stale assets;
- restricts approval to the asset's approver role.

The dashboard lists the user's launches with aggregate readiness. Every signed-in person can see and work on every launch (S16c, ADR-0011; ADR-0010 had access by membership); a launch's team lists its owners and members. Assets stay per solution; launch-level roll-up assets are S41. The S43 checkpoint 3 review continues in parallel. S36 and S37 are pulled forward from M5, and S16b, S17b and S27b are redefined for launches. Cards S36 to S46a are marked "revisit after checkpoint L1".

| Step | Title | Status | Depends on | Human |
|---|---|---|---|---|
| S16b | Launches: model, membership, access, naming rules and aliases (backend) | done | S43b | confirm the naming pattern and non-launch values |
| S27b | Launches dashboard and launch page shell | done (2026-12-11; the user's review of the page structure is open, see the card's Notes) | S16b | review the page structure |
| S17b | File-first Aha! import grouped by launch, required Solution ID and reference #, moves, tier | done (2026-12-11) | S16b | confirm the aliases in `config/aha_columns.yaml` `row_fields` (the re-exported sample arrived) |
| S17c | Import records, per-import change report, fact retirement | done (2026-12-11) | S17b | |
| S27d | Aha! import wizard and import history | done (2026-12-14) | S17c, S27b | |
| S32c | Launch board read model, launch activity, selective launch-wide drafting | done (2026-12-14; the cap was set to 25 by the user the same day, and `cap`, `launch_missing` and `review_first` were added, see the card's Notes) | S17c | (cap chosen: 25) |
| S27f | Launch board UI and dashboard readiness (**checkpoint L1**) | done (2026-12-14; **the user's walk-through of the launch flow on MockLLM is open**; follow-up the same day: cap 25, and advice to review a batch first when a launch has over 100 assets to draft, see the card's Notes) | S32c, S27d | **review the launch flow on MockLLM** |
| S16c | Open launches: every signed-in person sees and works on every launch; near matches need a choice (ADR-0011, from checkpoint L1 feedback) | done | S27f | |
| S36 | Review state machine and approvals by the approver role (moved from M5) | done (2026-12-15; any holder of the approver role approves, no team requirement; only `product` sets a tier in the real catalog) | S32c | |
| S38b | Review in the app: approve, request changes, reopen, "Ready for my review" (moved from M5) | done | S36, S27f | |
| S37 | Freshness: impact and severity, Keep current draft, Defer, Update with what changed (moved from M5) | done | S36, S17c | **set the severity thresholds** (the card's defaults are in; tune `config/freshness.yaml`) |
| S38c | Freshness in the app: severity on the board, import impact, keep, defer, selective update | done | S37, S38b | |
| S46a | Team launch demo story, seed and multi-user e2e (**checkpoint L2**) | done (2026-12-16; checkpoint L2 walked through, the real Bedrock run done (22 drafts, all ok); feedback became S46b to S46d, see the card) | S38c | |
| S46b | Orientation from checkpoint L2: who approves what on the board, a way back from a solution to its launch, and the file type of every asset | done (2026-12-17) | S46a, S46f | |
| S46c | Board layout design: mockups, no code (from checkpoint L2: too much horizontal scrolling) | done (2026-12-17; the user picked option A, the compact matrix, with option B's summary above each launch; mockups in `docs/design/board/`) | S46a | |
| S46d | Board layout build | done (2026-12-17: the compact matrix plus the launch summary; part 2 adds `by_tier` and `by_role` to the board API) | S46c, S46b | |
| S46e | Real Claude mode: one switch, a preflight, and the UI says when a call costs money (from checkpoint L2) | done | S46a | **an AWS sign-in and the user's say-so for one small real call** (done by the user on 2026-12-18; the tiny `--call` was not run) |
| S46f | Two approver roles: PMM and Enablement, plus admin (ADR-0012, the user's mapping of 2026-12-16) | done | S46a | |
| S46g | Drop the `viewer` system role (user's decision, 2026-12-16; read the card's consequences) | todo | S46f | |

**ML order:** S16b → S27b → S17b → S17c → S27d → S32c → S27f (checkpoint L1) → S16c → S36 → S38b → S37 → S38c → S46a (checkpoint L2) → S46f (two roles) → S46b → S46c (the user picked a layout) → S46d, with S46g (drop viewer) any time after S46f and S46e (real Claude mode) any time after S46a. Each backend step is followed by its frontend step, so every slice can be seen working. Not in ML: per-asset assignment, "since your last visit", co-approvers, trigger switches, gate decisions (S18) and judges (S35). Catalog work (`/add-asset-type` for the 17 undefined types) can run in parallel at any time; the planner lists an undefined type as "not defined yet".

## M3: Progressive product context (outline; the MV steps were carded on 2026-11-30; the rest are written at the M2 review)
Status of each step: **MV** = built in the generate-first slice, trimmed (see its card); **deferred** = waits behind MV.

| Step | Title | Ports from old POC |
|---|---|---|
| S16 | **MV (trimmed).** Domain: Solution, ContextSource, Fact/FactVersion, ContextSnapshot (ADR-0003). Release became Launch in ML (S16b, ADR-0010); GateDecision stays with S18 | `gtm_os/models.py` (concepts only) |
| S17 | **MV (trimmed, any column set).** Aha! CSV/XLSX adapter. Many-row import grouped by launch, row identity and fact retirement moved to ML (S17b, S17c); saved mapping profiles and status mapping stay with S19 | `ingest/aha_file.py`, `ingest/base.py`, `config/aha_mapping.yaml`, `tests/test_ingest_events.py` (mapping parts) |
| S18 | Deferred. Safety-rule decision derivation over snapshots (needs lifecycle stage and gate decisions) | `events.py`, `tests/test_ingest_events.py` |
| S19 | Deferred. Import wizard UI (unknown statuses, fill in missing stage/gate/tier). MV's one-screen import preview (in S27) replaces its V1 needs | `workflow/import_questions.py`, `app/pages/1_Import_Aha.py`, `tests/test_import_questions.py` |
| S20 | Deferred. Aha! PDF adapter (partial snapshots) | `ingest/aha_pdf.py`, `tests/test_ingest_pdf.py` |
| S21 | **MV (trimmed).** Document upload, BlobStore, text extraction, heading chunks (md, txt, docx, pdf) | `ingest/docs.py` |
| S22 | Deferred. LLM fact extraction → proposed facts → user confirms (untrusted-input guard) | — |
| S23 | Deferred. Notes and corrections, precedence, provenance (MV has notes, with no corrections) | — |
| S24 | Deferred. Context gaps (`required_context` × tier × gate, plus each trigger's boolean fact) and follow-up questions. MV's "missing inputs" list in each draft stands in | — |
| S25 | Deferred. Aha! API port + local mock API + webhook stub | `ingest/aha_api.py` (design notes) |
| S26 | Deferred. Knowledge base (FTS5) behind `KnowledgeSource` | `context/local_kb.py`, `knowledge/` |
| S27 | **MV (trimmed; split by ADR-0008 into S27a theme, S27 workspace, S27c import preview and S38 viewer).** Solution workspace UI. The portfolio view became the launch dashboard and board in ML (S27b, S27f); trigger switches are still unscheduled (optional-asset opt-ins were built in S32b) | `app/Home.py`, `app/pages/3_Asset_Matrix.py` (ideas only) |

## M4: LLM layer on Bedrock (outline; S28 to S31 were pulled into MV and carded on 2026-11-30)
| Step | Title | Ports |
|---|---|---|
| S28 | **MV (trimmed).** `LLMClient` port, schema-driven `MockLLM`, `llm_calls` log. Dollar cost and pricing deferred | `llm/base.py` (pricing idea) |
| S29 | **MV (trimmed).** Bedrock adapter (Mantle, parse, streaming, effort, cache breakpoints), `config/models.yaml`. Refusal middleware and the budget guard deferred to S29b | `llm/bedrock_claude.py` |
| S30 | **MV.** Smoke script, `/bedrock-smoke`, `bedrock` pytest marker. **The user approves the run** | `scripts/smoke_bedrock.py` |
| S31 | **MV (trimmed).** Layered, cache-stable prompt assembly. The examples layer stays an empty slot until S14 | `config/prompts/*`, `agents/prompting.py` |

## M5: Generation engine and review (outline; S32, S33, S34 and S38 were pulled into MV and carded on 2026-11-30)
| Step | Title | Ports |
|---|---|---|
| S32 | **MV (trimmed, with S33).** Planner: core with inheritance, foundation first, undefined types flagged. Applied triggers, opted-in optional assets, catch-up, foundation gating, DAG, BLOCKED and due dates deferred to S32b | `workflow/orchestrator.py`, `tests/test_workflow.py` |
| S33 | **MV (trimmed, folded into S32's card).** Job queue and worker with polling. SSE, leases, backoff, `requires` tags, and the worker reloading the catalog when `version_hash` changed deferred to S33b | — |
| S34 | **MV (trimmed).** Writer, `generic_doc` and `classification` schemas, manifests, deterministic checks, generate CLI. Other families deferred | `agents/writer.py`, `agents/schemas.py` |
| S35 | Deferred. Judges: deterministic + rubric LLM panel + auto-revision | `agents/judges.py`, `config/prompts/judge.md.j2` |
| S36 | **Moved to ML.** Review state machine, RBAC approvals. Edit capture still deferred | `workflow/gates.py` |
| S37 | **Moved to ML.** Freshness: fact-level diff, severity, keep, defer, regenerate with what changed | `workflow/gates.py` (stale), `orchestrator.refresh_stale` |
| S38 | **MV (trimmed, own card again since ADR-0008).** Draft viewer with citations and checks, plus the slice's e2e spec. Checkpoint 3 moved to S43. Approve and request changes are ML's S38b, and the redline is S38c; judge flags wait for S35 | `app/pages/4_Review_Queue.py` (ideas only) |

## M6: Launch and video (outline; S39, S39b, S40 and S43 moved into the MV on 2026-12-04)
| Step | Title | Ports |
|---|---|---|
| S41 | Launch roll-up assets on ML's `launches` (a release briefing or pack across member solutions, stale over its members), next-launch pick | `workflow/launch.py`, `tests/test_launch.py` |
| S42 | Launch videos: scene schema, budget, SAPI + ffmpeg, SRT, preview (Windows worker) | `render/video.py`, `render/video_budget.py`, `tts/`, `config/video.yaml` |

## M7: Demo story, measurement, hardening readiness (outline)
| Step | Title |
|---|---|
| S44 | Metrics: first-pass approval, edit distance, judge↔human agreement, cycle time, cost per pack and per user |
| S45 | Evals: golden scenarios, rubric scoring against gold examples, `/run-evals` |
| S46 | Seeded demo storyline + Playwright end-to-end test (MockLLM) |
| S47 | `docs/security.md`, `docs/hosting.md` hardening checklist, final security review |

## Backlog (unscheduled)
- **Co-approvers and claim-triggered reviewers (S11, decide at the M2 review):** the lifecycle document requires co-approvers for mixed assets and reviewers (Legal, Security, Finance, Support, Channel, Communications) added only where an asset makes a relevant claim. The catalog has any-one-of approver lists only, so S11 encoded the accountable approver and left the rest. Either a schema step (required co-approvers, conditional reviewers) or part of the review state machine (S36); the G5 "all selected assets approved" check belongs with it. Detail: S11 card Notes. **A concrete case from S13 (user, 2026-11-30):** `onboarding_guide` is created by Enablement and the whole group of teams that use it (product, support, cs) must sign it off. Today any one of them can approve alone.
- **From the generate-first slice (ADR-0007), hosting readiness:**
  - Per-solution ownership and sharing: in MV any signed-in reader sees every solution (S16). **Scheduled in ML (S16b):** launch membership. Solutions outside any launch stay open.
  - Upload retention, virus scanning and replacing a document with a new revision (S21).
  - ~~**Facts can't be retired (S17, before S32 reads snapshots).**~~ Done in S17c: a re-imported row retires the `aha.*` facts it no longer carries with a tombstone version, so a cell that grows or shrinks leaves exactly the current pieces. Notes, documents and the profile are never retired by an import (S23 covers corrections).
  - **Unmapped deck layouts (S40c follow-up):** when a catalog sets `office.deck_template` but maps only some `office.layouts` keys, an unmapped key falls back to python-pptx's default layout name (`powerpoint._DEFAULT_LAYOUTS`), which a corporate template will not have, so that key is still a 422 at download. The load-time check covers only the names the catalog writes. The real catalog maps all eight keys. Check the fallback names too, or make an unmapped key an error when a template is set.
  - Tier-setting by the tier decider's approver roles only (S36, now in ML); in MV any holder of `context:write` sets it.
  - Dollar cost per call and per run from a pricing config, and a per-job and per-day budget cap (S29b); MV logs tokens and caps `max_tokens` and the context size.
- **Concurrent role inserts:** two processes syncing the same new role key at once (several API processes starting together, or a reload racing an OIDC sign-in) can raise an `IntegrityError` in `put_role` / `ensure_role`. Retry on conflict, with the multi-process hosting item below (S33 covers `IntegrityError` → `ConflictError`).
- **Catalog reload across processes** for hosting with several API processes: store the active `version_hash` in the database and have each process reload when it differs (S15 reloads only the process that served the request; S33 covers the worker).
- Activity page: the actor filter becomes a select once an endpoint lists users (S08 follow-up). ML's S16b adds `GET /api/users`.
- Type-aware ESLint once there is more feature code (S03 follow-up).
- Run the OIDC flow against a real IdP (Entra ID or Okta) before hosting (S09 follow-up; the flow is only tested against `FakeIdp`).
- Editing the catalog in the UI (files plus review stay the source of truth until then).
- **Asset types S13 left out** (run `/add-asset-type <key>`; each is already named in `tiers.yaml`, and until it has a folder the validator warns). Every T1 asset below should set `depends_on: [customer_value_positioning]`, the foundation brief.
  - ~~define asset types `battlecard` and `pitch_deck`~~: defined in S13b (both internal, PPTX primary, PMM approves, G1; `battlecard` is T1 core plus the T2 `customer_conversations_change` trigger, `pitch_deck` is T1 core only; neither depends on `customer_value_positioning`). Their structures and approver wait for the user's review.
  - define asset type `datasheet`: T1, external, family `generic_doc`, PDF primary. Split from the old combined deck-and-datasheet key (the deck is `pitch_deck`, S13b).
  - define asset type `customer_email`: T1 core, G1, family `email_set`. Stays separate from `customer_notice`.
  - define asset type `team_heads_up`: T3 optional, G1.
  - define asset type `technical_guide`: `technical_surface_affected` trigger, G4. The source says "technical / API guide or clear security / compliance information": decide whether that is one type.
  - define asset type `pricing_service_description`: `commercial_terms_change` trigger, G4, external.
  - define asset type `deal_guidance`: `commercial_terms_change` trigger, G4, internal (sellers).
  - define asset type `service_delivery_guide`: `professional_services_in_offer` trigger, G4. The source lists SOW, implementation plan and service guidance: decide one type or several.
  - define asset type `partner_enablement`: `partner_involved` trigger, G4.
  - define asset type `customer_notice`: `customers_must_discover_or_act` trigger, G4. An in-app notice or a short direct email at any tier. Stays separate from `customer_email`.
  - define asset type `press_analyst_content`: `broad_audience_justified` trigger, G4.
  - define asset type `webinar`: `broad_audience_justified` trigger, G4.
- **User action:** put `%APPDATA%\Python\Python312\Scripts` on the Windows user PATH so the format and stop-test hooks run (S02 follow-up; they skip quietly until then).
- Live Aha! API connector (replaces the mock behind `AhaSource`; needs an API key and a service user).
- Postgres in docker-compose for local parity testing.
- A non-SAPI TTS provider for Linux hosting (needs the user's decision; currently out of scope).
