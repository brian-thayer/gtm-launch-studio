# GTM catalog: the company's GTM framework as data

This folder is the single source of truth for brand, lifecycle gates, launch tiers and asset types. Code reads it; code never hardcodes any of it. Treat changes here like code changes: they are reviewed, validated with `uv run gtm catalog validate` (from `backend/`), and committed. Every generated asset records the catalog version hash it was made under.

## Layout
- `sources/`: the user's raw material (brand guide, tier framework, asset list, past collateral). It is **git-ignored and confidential**. Read it, but never copy whole documents into structured files, and never commit it.
- `lifecycle.yaml`: gates in order, the approver roles for each gate, the gate values that count as "approved", and the release-cutoff values.
- `tiers.yaml`: each tier's key, label, rank, description, examples, classification criteria, `core` and `optional` asset keys and `timing`, plus top-level `triggers` (when-needed collateral and the boolean fact that switches each one on). This is the source of truth for which tier gets which assets (ADR-0005). The gate an asset belongs to lives in its `spec.yaml`.
- `context_keys.yaml`: the registry of fact keypaths (e.g. `aha.target_ga_date`, `prd.problem_statement`), each with a label, description, `type` (`text`, `date`, `boolean`, `number` or `list`) and allowed sources.
- `competitors.yaml` (optional, S13c, ADR-0009): the shared competitor profile, kept once for every solution. `fields` say what is recorded about each competitor (`key`, `label` and the `context_key` its facts are filed under, which must list `profile` among its `sources`). Each `competitors` entry has a `key` (a keypath segment that never changes once drafts cite it), a `name`, a `source` and a `date` (both required: they travel with every fact) and `values` (a text, or a list that becomes bullet lines in one fact). A solution whose plan needs a context key a field feeds gets each value as the fact `F:competitor.<key>.<field>`. Everything in it comes from the user's own material: never invent a competitor or a claim about one. Editing it changes the catalog version hash.
- `brand/`:
  - `voice.md`: tone and dos and don'ts, with short examples.
  - `terminology.yaml`: product names, preferred and avoided terms, and phrases banned in external copy.
  - `spelling.yaml` (S40f, optional): UK stems and the US stems to suggest (`spelling: [{uk: colour, us: color}, ...]`), checked against every draft as a soft brand finding. A stem matches alone or with a common ending (`s`, `ed`, `ing`, `ation`, ...) and the US stem takes the same ending, so write the stem the two spellings share (`organis` and `organiz`, not `organise`). Leave out a word whose stem plus an ending is also a US word (`analyse`: `analyses`; `emphasise`: `emphasis`). A missing `us`, a duplicate `uk` and a pair that changes nothing are validator errors. The check skips product names from `terminology.yaml`, fact IDs and quoted text. The file is optional.
  - `claims.md`: approved claims and proof rules.
  - `legal.md`: Beta/GA language, forward-looking statements and disclaimers.
  - `visual.yaml`: colours, fonts and logo file paths (relative to the catalog folder), plus an optional `ui` block for the app's own theme (ADR-0008): `gradient` (2 or 3 `colors` keys) and `icons` (UI slot → pictogram path). The validator requires `#RRGGBB` colours, font stacks without CSS syntax, and relative `.svg`/`.png` paths that exist. The app serves the logo and icons on open routes, so put nothing confidential in them.
  - `icons.yaml` and `icons/` (S39b): the writer's pictogram library, a curated subset of the 453 files in `sources/Vonage Icons/`. Each entry is `key`, `name`, `tags`, `file`; the writer picks a key from the prompt's `<icons>` list (deck family only) and code resolves it. An unknown key fails the `visuals` check. Add one by copying its SVG into `icons/` and listing it. The file is optional.
  - `assets/`: logo files and the pictograms in `assets/icons/` that `ui.icons` names, committed only when the user has said they may be. Every other icon stays in `sources/`.
  - `fonts/` (S40b): the open-licence font files the PowerPoint renderer **measures** text with, named by `office.font_files` in `visual.yaml` (family name to path). Today Montserrat Medium (OFL 1.1) and Roboto Light (Apache 2.0), with `LICENSES.md` and the licence texts. They are never embedded in a generated file, they are not in the version hash, and Spezia is not copied (it is licensed, not open). A family with no file is estimated from character counts. Copy a file in only when its licence allows redistribution, and keep its licence text beside it.
- `asset_types/<key>/`:
  - `spec.yaml`: gate, audience, schema family, foundation, depends_on, formats and `primary_format` (the deliverable the asset is meant to be; it must be one of `formats`, and every format must be one the backend renders: `html`, `md`, `json`, `docx`, `pptx`, `pdf`, `mp4`, `srt`), required_context, approver roles, model route and effort.
  - `prompt.md`: what the asset is and what good looks like.
  - `rubric.md`: the judge criteria, with a `pass_threshold` in its frontmatter.
  - `examples/*.md`: gold examples, with frontmatter `title`, `source`, `redacted: true`, `why_good` and `context_summary`.

## Authoring rules
1. **Never invent brand rules, tiers, claims or legal language.** Everything must trace to a file in `sources/` or to an explicit user answer. Mark anything inferred with `# TODO(confirm): ...` and list it for the user.
2. Keep the user's own terminology for gates, tiers and asset names. Use `snake_case` keys and human labels.
3. Approver role keys are snake_case and never `admin` or `viewer` (the validator refuses them).
4. Gold examples must be **redacted**: no real customer names unless the user says they're public, no personal data, no confidential numbers. Replace them with `[Customer A]`, `[X%]` and similar placeholders.
5. A prompt describes *what good looks like*, not the product facts. Facts come from the context snapshot at runtime.
6. Run `gtm catalog validate` after every change, then show the user a summary of what changed and every TODO.
7. **Rubric headings are checked by a test** (`backend/tests/service/test_real_catalog.py`). A rubric always has a `## Grounding` criterion, and an external asset's also has `## Brand and terminology` and `## Compliance`, written exactly so (the criterion key is the heading in snake_case: `brand_and_terminology`). Any other heading text, such as `## Brand & terminology`, fails the test.
