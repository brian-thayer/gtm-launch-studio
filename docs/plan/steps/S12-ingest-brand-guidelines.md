# S12: Ingest the user's brand guidelines

Status: done
Milestone: M2
Depends on: S10b (can run before or in parallel with S11)
Human in the loop: **yes**. The user provides the brand material anywhere under `gtm_catalog/sources/`. **Already present:** a 2026 brand guide PDF, a UX content style guide PDF, and an icon folder (about 450 PNG/SVG files). The user reviews `terminology.yaml` and `legal.md` line by line, and confirms whether logo files may be committed.
Size budget: data only

## Goal
`gtm_catalog/brand/` (`voice.md`, `terminology.yaml`, `claims.md`, `legal.md`, `visual.yaml`) captures the company's real brand guidance, concisely and faithfully, ready to go into prompts and deterministic checks.

## Why it matters
`voice.md`, `claims.md` and `legal.md` go into the cached prompt prefix for every asset. `terminology.yaml` and `legal.md` drive hard judge rules. Errors here propagate into every asset.

## Read first
- `gtm_catalog/CLAUDE.md`, `.claude/agents/catalog-author.md`, `.claude/skills/ingest-brand-guidelines/SKILL.md`
- `backend/src/gtm_studio/domain/catalog.py` (`Brand`, `Terminology`, `Visual`)

## Procedure
1. Inventory the brand material under `gtm_catalog/sources/` (recursively). The PDFs are large: extract text with `pdftotext -layout <file> -` and read it in sections (see `catalog-author`). Confirm with the user which document wins when the brand guide and the UX content style guide disagree.
2. Run `/ingest-brand-guidelines`.
3. Size check: `voice.md`, `claims.md` and `legal.md` together should be about 2,500 words or less, since they're sent with every request and must stay sharp. If the guide is longer, summarize into rules and keep 1–2 short examples per rule. Tell the user what was condensed.
4. Icons are out of scope for the catalog: leave the icon folder in `sources/` and note its path in `visual.yaml` comments for S39. Logos: copy them into `gtm_catalog/brand/assets/` only if the user confirms they can be committed. Otherwise reference a path under `sources/` and note that rendering falls back to a text logo.
5. Run `uv run gtm catalog validate`.
6. Do a line-by-line review of `terminology.yaml` and `legal.md` with the user, since these become hard checks. Resolve every TODO.

## Acceptance criteria
- [ ] All 5 brand files exist, validate, and carry `# source:` comments.
- [ ] The user has signed off `terminology.yaml` and `legal.md` (recorded in PROGRESS with the date).
- [ ] `visual.yaml` colours are valid hex, with semantic names (primary, accent, text, background, success, warning, danger).
- [ ] Nothing from `sources/` is committed unless the user approved it.

## Verification
```bash
cd backend && uv run gtm catalog validate
git status --short gtm_catalog/   # expect: no files under sources/ except README.md
```

## Out of scope
- Renderer theming (S39).
- Judge rules that use the terminology (S35).

## Notes
- **The user's decisions (2026-11-30).** The brand guide wins over the UX content guide, and the UX guide only fills gaps. Both logo SVGs may be committed. `claims.md` and `legal.md` are drafted from the sources with TODOs for the gaps. The "VCC Terminology Guidelines" document isn't available. Commas and dates follow strict AP style (no Oxford comma, "Oct. 26, 2026"). `success` is Cyan. Agent Workspace and Intelligent Workspace are separate products. The UX guide's "log in, never sign in" rule is dropped. The user signed off `terminology.yaml` and `legal.md` as drafted.
- **What the sources really cover.** The brand guide holds the voice pillars, headline, subhead and CTA case, the palette, type and logo rules. It has no claims, legal, disclaimer, trademark or terminology content. The UX guide is UI microcopy and only fills gaps in `voice.md` and `terminology.yaml`. The product names and availability labels come from the 26.3 release blog and the 2026.3 release notes, which the user agreed to use. The card's wording that "the brand guide wins" is therefore narrower than it sounds: the guide states few mechanical rules, so most of `voice.md`'s mechanics are the UX guide's.
- **Deviations.** (1) The card says "resolve every TODO". 17 remain, by agreement, because they need Legal, a product-naming owner or the missing terminology document (list below). (2) `slide.logomark` holds the V symbol, because `Visual` has a single `logo` field. (3) Orange vs Peach, and the whole palette, were checked by hex against the RGB values printed in the guide (14 of 14 agree). The swatches themselves could not be rendered here, so the *role* mapping (primary, accent, text and so on) is inferred and flagged. (4) Two "Don't" examples in `voice.md`'s table (subhead and headline case) are case-flipped versions of the guide's own examples, not quotations. (5) After the user's sign-off, the reviewer's nits led to three small edits: the headline example "Quality Care is Critical Even on a Virtual Visit" was dropped from `voice.md` (it capitalizes "is", a verb, against the rule beside it); "currency codes" was added to the acronym exceptions, and the "allowed when space is tight" note now covers only "e.g." and "etc.", as UX 4.6.2 says; and the inferred "(a release number, not a calendar date)" was removed from `legal.md`.
- **Open TODO(confirm), by owner.** *Legal:* forward-looking statement and safe-harbor text, required disclaimers, the copyright line and a "Vonage Confidential" marker, third-party trademark rules. *Brand / content:* tone by audience, numbers and times, quotation marks, exclamation marks in marketing copy, an approved-claims list and house rules on superlatives, statistics, customer names and competitors, which phrases belong in `banned_external`. *Product naming:* whether VCES is current, the full name "Vonage Intelligent Workspace", ContactPad, "Admin Portal" capitalization, which availability labels are distinct (Beta, Early Access, Early Availability, Feature Preview, Alpha, Limited Availability), and whether the four entitlement categories apply beyond the 2026.3 notes. *Design:* the role-to-colour mapping, the Spezia font pairing and its Arial and Consolas fallbacks, and a white logo (the supplied SVG fill is `#231F20`, not `#000000`).
- **Follow-ups.** S39: use `gtm_catalog/sources/Vonage Icons/` (453 files), the gradient combinations (guide p.18-20), the extrusion and pictogram rules, and the white logo. Consider extending `Visual` to hold a logomark and a white logo, and a way to scope a term to certain asset types. Ask for the "VCC Terminology Guidelines" and replace the TODO-marked product names. The UX guide's UI button vocabulary (Create/Delete, Add/Remove, Duplicate/Copy, "Show more") wasn't carried over, since GTM assets aren't UI strings. S35 should treat `preferred` as a soft flag and `banned_external` (empty for now) as the only hard failure. `uv run gtm catalog validate --strict` still fails, only on the S13 asset-type gaps.
- **Reviewer follow-ups (PASS WITH NITS, no blockers).** (a) The brand Markdown carries `<!-- source: / TODO(confirm) -->` comments. The Catalog page shows them as text (react-markdown escapes raw HTML), and the prompt builder would send them in the cached prefix, including open questions such as "never name a competitor?". The prompt-builder step must strip HTML comments from brand Markdown, and the Catalog page should hide them. (b) `catalog/loader.py` doesn't list the logo files in `loaded_files`, so the catalog version hash ignores a logo change, and the validator doesn't check that `logo` and `slide.logomark` resolve or that colours are hex. Add both (a `test_real_catalog.py` check would do for now) when S39 or a validator step next touches them. (c) `success` Cyan (about 1.8:1 on white) and `warning` Orange (about 2.7:1) fail WCAG contrast as text or UI-component colours. S39 should use them only as fills beside a text label. (d) The `terminology.yaml` header says `preferred` is a soft flag and only `banned_external` fails. S35 hasn't decided that, so it should settle the behaviour and not inherit it from a data comment. (e) `voice.md` lists AM and PM as acronym exceptions while TODO (a) leaves AP time style (`3 p.m.`) open. Resolve them together.
- **For the reviewer.** Check that every rule in the five files traces to a `source:` note, that nothing was copied wholesale from `sources/`, and that the two logos are the only new tracked files outside `brand/*.md|yaml`.
