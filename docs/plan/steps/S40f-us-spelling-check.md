# S40f: US spelling check in the brand lint

Status: todo
Milestone: MV (added 2026-12-07, from the user's review of S40)
Depends on: S40
Human in the loop: **yes**. The user reviews the spelling list before it goes into the catalog.
Size budget: about 150–300 changed lines, one session.

## Goal
A draft that uses UK spellings ("contact centres", "colour", "licences") gets a brand finding that suggests the US spelling.

## Why it matters
The brand voice asks for US English. The user found UK spellings in a rendered file and the lint passed them: `terminology.yaml` avoids only "contact centre" and "licence", and the check matches whole words, so plurals and other forms slip through.

## Read first
- `gtm_catalog/brand/terminology.yaml` and `gtm_catalog/brand/voice.md` (the US English rule)
- `backend/src/gtm_studio/domain/checks.py` (the brand check: whole-word `avoid` matching and severity)
- `docs/ux-content-rules.md` (US English) and `docs/adr/` (brand lint decisions)
- `gtm_catalog/CLAUDE.md`

## Create / modify
- `gtm_catalog/brand/spelling.yaml` (new): pairs of `uk` and `us` stems, for example centre/center, colour/color, licence/license, behaviour/behavior, organis/organiz. Draft the list from the common UK/US differences and from words already in the catalog, and **ask the user to confirm it**.
- A spelling check in `domain/checks.py` that matches a UK stem plus its common endings (plural, `-ed`, `-ing`, `-ation`), case-insensitively. It gives a **soft** finding with the US word as the suggestion. It must not touch a product name listed in `terminology.yaml`, a fact ID, or a quotation from a source.
- The catalog schema and `catalog validate` accept and check the new file: a missing US form is an error, and so is a duplicate stem.
- The viewer already renders brand findings, so there is no UI change.

## Acceptance criteria
- [ ] "contact centres", "colour", "licences", "behaviour" and "organised" are each flagged with the US suggestion.
- [ ] "center", "color" and "license" (the verb) are not flagged.
- [ ] A product name that keeps a UK spelling in `terminology.yaml` is not flagged.
- [ ] The finding is soft, and the existing brand-check tests still pass.
- [ ] The rebuilt S40 sample documents pass the check.
- [ ] The user has reviewed the list.

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
uv run gtm catalog validate --strict
```

## Out of scope
- A full spell checker or a dictionary of every word. Rewriting existing catalog text. Other languages.

## Notes
<Filled in by the implementer.>
