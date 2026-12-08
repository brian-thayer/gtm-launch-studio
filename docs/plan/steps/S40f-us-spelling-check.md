# S40f: US spelling check in the brand lint

Status: done (2026-12-08)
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
- [x] "contact centres", "colour", "licences", "behaviour" and "organised" are each flagged with the US suggestion.
- [x] "center", "color" and "license" (the verb) are not flagged.
- [x] A product name that keeps a UK spelling in `terminology.yaml` is not flagged.
- [x] The finding is soft, and the existing brand-check tests still pass.
- [x] The rebuilt S40 sample documents pass the check.
- [x] The user has reviewed the list (2026-12-08: "keep it as drafted"; the `TODO(confirm)` marker is removed).

## Verification
```bash
cd backend && uv run pytest -q && uv run ruff check . && uv run pyright && uv run lint-imports
uv run gtm catalog validate
```
Changed from the original card: `catalog validate` runs without `--strict`. Strict already fails on 26 errors that this step did not add (16 "no gold examples", 10 "asset has no asset type folder yet"). S27a made the same change for the same reason.

## Out of scope
- A full spell checker or a dictionary of every word. Rewriting existing catalog text. Other languages.

## Notes
- **Built.**
  - `brand/spelling.yaml`: 66 pairs in seven groups, each pair a lower-case stem the two spellings share. The header says how a stem matches, and lists what is left out and why.
  - `SpellingPair` and `Brand.spelling` (`domain/catalog.py`), loaded by `catalog/loader.py` (optional, in `loaded_files`, so it is hashed and its markers are counted).
  - `catalog_rules._check_spelling`: a blank `us`, a repeated `uk`, a stem that is not 2 to 40 lower-case letters, a pair that changes nothing and a `us` that is also a `uk` are errors. A pair with no `us` key fails to load, naming the file and `spelling.N.us`.
  - `checks.lint_brand` and `lint_draft` take `spelling=`; `GenerationService` passes `catalog.brand.spelling`. Rule name `spelling`, always soft.
  - Tests: `tests/unit/test_spelling.py` (the check, the real list, the validator, the file) and one in `tests/service/test_generation.py` (a stored draft, and the audit event holds a count only).
- **Deviations.**
  - The endings are a code constant, `SPELLING_ENDINGS` (`s`, `e`, `es`, `ed`, `ing`, `ings`, `er`, `ers`, `ation`, `ations`, `ational`, `al`, `ally`, `able`, `ably`, `ite`, `ites`, `ful`, `less`): English word endings, not GTM taxonomy. The card names four; the `-ise` verbs need `e`, `er` and `ational` too.
  - The US stem takes the same ending, so a stem must be one the two spellings share. A word whose stem plus an ending is also a US word cannot be listed (`analyse` with `analyses`, `emphasise` with `emphasis`); the file says so. `centred` and `centring` are separate pairs because `centre` plus `d` is not `center` plus `d`.
  - A spelling finding is not added where an `avoid` or `never` finding already covers the word, so "contact centre" and a lone "licence" stay one finding (the real catalog's `avoid` list already has both).
  - Quotation skipping covers double quotes (curly, or straight within one line) and Markdown `>` lines (after at most three spaces, and not before a number, so "> 50% of organisations" is still checked; the reviewer found that case). Single quotes are not treated as quotations: an apostrophe can't be told from one.
  - `GET /api/catalog/brand` returns `Brand`, so `spelling` is in the API contract. `frontend/openapi.json` and `frontend/src/api/schema.d.ts` were regenerated (additive), and the `catalogBrand` test fixture got `spelling: []`. Neither is in the card's file list.
  - The "rebuilt S40 sample documents" are the drafts built by `storage/samples/make.py`, `make_s40.py` and `make_s40e.py` (git-ignored). They already use US spellings, so they pass without a change; all six drafts were linted with the real catalog.
- **Follow-ups.**
  - The draft viewer has no label for the rule: `BRAND_RULE` in `DraftViewer.tsx` lacks `spelling`, so a finding reads `"centres" (soft)` with "Suggestion: Centers". Add `spelling: "US spelling"` (the card said no UI change).
  - The writer's prompt does not carry the list, so a model that copies a UK spelling from a source fact is only caught afterwards. Adding the pairs, or one line, to the brand layer changes the cache-stable prefix, so decide it on its own.
  - Two UK spellings are left in the catalog's own text: `modelled` in `asset_types/onboarding_guide/spec.yaml` (line 19) and `labelled` in `asset_types/tier_classification/rubric.md` (line 43). Out of scope here ("rewriting existing catalog text").
  - The Brand tab of the catalog page does not show the list.
  - A stem may match with no ending, which is wrong when the bare stem is a real word: "de minimis" (a legal term) is flagged with the suggestion "minimiz". Rare, and only the `-is` stems can do it. If it shows up, drop `minimis` from the list, or add an optional per-pair `endings` field that can require one (the same field would let `analyse` be listed without `analyses`).
