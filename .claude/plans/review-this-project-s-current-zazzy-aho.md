# Plan: README rewrite to current state + production-readiness doc

## Context
`README.md` describes the target product, not what's built. It claims rubric judges, approver sign-off, stale flagging with redlines, MP4/SRT video, Aha! PDF import and "every claim cites fact IDs" as if they work. The code (verified by inventory, 2026-12-10) has none of the first five: every output is labelled "Draft, not approved". The user wants the README to reflect the current state, with the production gap list in a new linked doc.

## Review findings (the basis for both files)

**Built (MV slice, through S43b):**
- Identity: dev login and OIDC (tested only against FakeIdp), roles from catalog and OIDC groups, 9 permissions, append-only `audit_events`, Activity page.
- Catalog-as-data: 7 gates (G0–G6), 3 tiers, 16 asset types (15 draftable; `internal_launch_video` has no renderer), brand voice, terminology, US spelling list, theme, icons, deck template, competitor profile. `gtm catalog validate/show`, admin reload, read-only Catalog page.
- Context: solutions, notes, document upload (md/txt/docx/pdf text layer, hostile-file guards), Aha! CSV/XLSX one-row import with a column preview, versioned facts and immutable snapshots, tier recommendation and tier setting, optional-asset opt-ins.
- Generation: a deterministic planner (core, triggers, optional), a DB job queue with a polling worker, a layered cache-stable prompt, Bedrock writer (Sonnet route) or MockLLM, 4 draft families (generic_doc, classification, deck, battlecard), deterministic checks (grounding, structure, brand/spelling lint, visuals, slide count), an `llm_calls` token log.
- Output: draft viewer with citations and checks, renderers md/json/html/docx/pptx/pdf (PDF via headless Edge, capped per process), on-brand SVG charts, an asset pack zip by audience with a manifest.
- Quality gates: 85 backend test files (unit/service/api, Bedrock opt-in), 4 Playwright specs, ruff/pyright/import-linter, an OpenAPI contract test.

**Not built:** LLM judges (S35), the review/approval state machine (S36/S38b), freshness/stale + redlines (S37; only a non-triggering "context changed" hint), video/TTS (S42), releases (S41), LLM fact extraction, gaps and corrections (S22–S24), Aha! PDF import and live API (S20/S25), knowledge base (S26), metrics/evals (S44/S45), gold examples (S14 blocked on material), cost/budget caps (S29b).

**Architectural assumptions:** single host, SQLite WAL, local blob store under `storage/`, one API process plus one worker, PDF printing inside the API process with a per-process cap, catalog loaded per process (reload doesn't propagate), Windows-only video worker, a proxy expected to provide rate limiting and body-size limits. Target (STRATEGY/architecture): Linux containers, Postgres with separate owner/app roles, S3 BlobStore, IAM role for Bedrock, Secrets Manager, OIDC through a corporate IdP, TLS reverse proxy.

## Change 1: rewrite `README.md`
Keep: title, layout table, backend/frontend quick starts, config table, run-everything section (all accurate; the config table matches `settings.py`).

Edit:
1. **Intro + Status:** "technical proof of concept; the generate-first slice (MV) is complete; drafts only, nothing is judged or approved yet. Not production ready: see docs/production-readiness.md."
2. **"How it works" → two sections:**
   - **What it does today**: the six steps rewritten to the built behaviour (context in = notes, documents, Aha! CSV/XLSX row; plan = tier + catalog, triggered by an explicit Generate; draft = Bedrock or MockLLM, 4 families; checks = deterministic only; output = viewer, 6 formats, pack zip). Fix "Only an approved gate decision triggers generation" → "Generation runs only when a user asks for it; gate decisions come later (S18)."
   - **Planned, not built yet**: one line each with the step ID (judges S35, approvals S36, freshness/redlines S37, video S42, releases S41, Aha! PDF/API S20/S25, extraction S22, metrics/evals S44/S45, gold examples S14).
3. **New "Capability status" table:** area | status (built / partial / planned) | step. Around 15 rows.
4. **New "Architecture at a glance":** 5–6 bullets on layers, ports, facts/snapshots, the job queue, catalog as data, and POC vs target infra. Link `docs/architecture.md` and the ADRs.
5. **Layout table:** add `config/`, `scripts/`; change the `docs/` row to drop "security" (no `docs/security.md` yet) and list what exists.
6. **Quick start:** add `gtm catalog`, `gtm solution` to the `gtm --help` comment; note that drafting needs the worker running.
7. **"Building it with Claude Code":** keep, and point to ROADMAP for the current step (S43 checkpoint-3 review open).

Follow `docs/ux-content-rules.md` for wording (plain, short, US spelling, no product or company names).

## Change 2: new `docs/production-readiness.md`
Written for Engineering, who would harden it. Sections, each a checklist with status, owning step or "unscheduled", and a source link:
- **Security and identity:** a real IdP test, per-solution ownership/sharing, tier-setting by role (S36), session revocation and cookie encryption, app-level rate limiting, upload AV scanning and retention, the S47 threat model (prompt injection through uploads, PII in examples), `docs/security.md` itself.
- **Governance (invariants 2 and 4 are only partly exercised):** the approval state machine and co-approvers, gate decisions as the generation trigger (S18), judges, freshness.
- **Infrastructure:** a Postgres driver and testing `SKIP LOCKED`, Postgres audit roles, an S3 BlobStore, containers/Docker, CI pipeline (none exists), secrets manager, Bedrock IAM, a multi-process catalog reload and role-insert race, moving PDF printing out of the API process, a Linux TTS or Windows worker.
- **Cost and operations:** a pricing config, per-job/day budget caps (S29b), metrics, log shipping/SIEM, backups, packs built in memory.
- **Correctness debt:** fact retirement (S17 backlog), unmapped deck layouts, the flaky `auth.spec.ts`, S40f leftovers, the open checkpoint-3 defects (bad fact ID in battlecard, empty competitor blocks).
- **Content readiness:** gold examples, 12 undefined asset types, user sign-offs still open (S39b, S40b, S40e, S43).

Also fix in passing: `docs/architecture.md` links to `docs/security.md` ("from S47"). Leave the link but make sure the README doesn't link a missing file. (No edit to architecture.md; out of scope.)

## Files
- Edit: `README.md`
- New: `docs/production-readiness.md`
- Log the doc change in `docs/plan/PROGRESS.md` (a short entry, no step ID). Branch `docs/readme-current-state` if committing; commit only if the user asks.

## Verification
- Check every claim against code: grep routes in `backend/src/gtm_studio/api/routes/`, renderers in `render/registry.py`, CLI in `cli.py`, asset types in `gtm_catalog/asset_types/`.
- Every relative link in both files resolves (`ls` each path).
- `cd frontend && npx prettier --check ../README.md ../docs/production-readiness.md` if prettier covers markdown; otherwise a manual read.
- No company or product names, no `.env` content, US spelling.
