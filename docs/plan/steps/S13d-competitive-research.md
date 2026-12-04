# S13d: Competitive research with reviewed facts

Status: todo
Milestone: M2 (added 2026-12-04)
Depends on: S13c, S29
Human in the loop: **yes**. The user approves each Bedrock run (invariant 8) and accepts or rejects each proposed fact.
Size budget: about 400–600 changed lines.

## Goal
An explicit research action asks Claude to propose facts about the competitive landscape. Each proposal carries a source. A person accepts or rejects each one, and only accepted facts become part of the competitor profile, so only they can be cited.

## Why it matters
The user wants the LLM to research the landscape, but invariant 5 forbids claims with no vetted source and invariant 1 says code decides. Review keeps both.

## Read first
- `CLAUDE.md` invariants 1, 2, 3, 5 and 8, and "Claude on Bedrock"
- `backend/src/gtm_studio/llm/` and `adapters/` (S28, S29): the port and the Bedrock adapter
- S13c's profile model and where it lives

## Decisions to confirm with the user first
1. **Does Bedrock offer a web search tool to this app?** CLAUDE.md lists what isn't on Bedrock, and search isn't named either way. Check the SDK and the account. If there is no search tool, research uses the model's own knowledge plus documents the user supplies, and each proposal must say so. Do not invent sources.
2. **Source requirement.** Proposed: every proposal must have a source (URL or document) and an "as of" date, or it is marked `unsourced` and cannot be accepted into the profile without the reviewer adding a source.
3. **Who may accept.** Proposed: the `pmm` role (the battlecard approver). Enforce it in the service layer (invariants 3 and 4).

## Create / modify
- An LLM-backed service action (never automatic): `POST /api/competitors/research` (permission to be named; audit row in the same transaction; user-initiated only, so the safety rule holds). Structured output via a Pydantic schema; check `stop_reason`; use `MockLLM` in all tests.
- A proposals table (status `proposed`, `accepted`, `rejected`, reviewer, timestamp, source, as-of date) and endpoints to list, accept and reject. Accepting writes the fact into the competitor profile (S13c's store). Rejecting keeps the record so the same proposal isn't made again.
- Cost control: a per-run cap on `max_tokens` and context size, and the run shows a token estimate before the user confirms. No spend without the user's approval in the session.
- Frontend: a review list with source, date, accept and reject, in sentence-case UX copy per `docs/ux-content-rules.md`. Regenerate the API client.
- Prompt in `config/prompts/`: research instructions only. Uploaded documents are untrusted data in a fence.

## Acceptance criteria
- [ ] Research runs only on an explicit user action. No raw change triggers it.
- [ ] A proposal never reaches the snapshot until accepted. A rejected one never does.
- [ ] Only the named role can accept (service-layer test with another role refused).
- [ ] Every accepted fact has a source and an as-of date.
- [ ] Every state change writes an `audit_events` row.
- [ ] All tests use `MockLLM`. One Bedrock test behind `-m bedrock`, run only with the user's approval.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
cd frontend && npm run test && npm run lint && npm run typecheck && npm run format:check
```

## Out of scope
- Scheduled or automatic research. Auto-accepting proposals. Researching anything other than competitors.

## Notes
