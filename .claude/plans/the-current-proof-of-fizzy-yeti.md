# Plan: Launches, a team launch board and real review status (new milestone ML)

## Context

Today the app works one solution at a time: create a solution, import one Aha! row, set its tier, generate, and read the drafts. The intended product works by **launch**:
- A team imports an Aha! export where every row names its product launch.
- The app groups rows into launches. Each row becomes a solution with its own tier.
- For every solution in a launch, the app shows which GTM assets still need drafting, which are drafted, which are out of date and **how far** out of date, and which are approved.
- It makes clear what each import changed, so the team can choose what to regenerate now and what to leave until the information is more complete.
- The user's dashboard lists their launches with aggregate readiness. Each launch opens a child page with the solutions × assets board.

What exists that we build on (from exploring the code):
- **The old strategy had this concept, but every part was deferred:** Release as an entity (S16b), the portfolio view (S27b), many-row import (S17b) and release packs (S41). No `launch`, `release`, owner or approval column exists.
- **Statuses today:**
  - A plan item is `plannable`, `not_defined` or `family_not_supported` ([planner.py](backend/src/gtm_studio/domain/planner.py)).
  - A draft is only `draft_not_approved` ([asset.py](backend/src/gtm_studio/domain/asset.py)).
  - "Context changed" is a whole-snapshot hash comparison ([drafts.py:143](backend/src/gtm_studio/services/drafts.py#L143)).
- **Metadata already stored that freshness can use:**
  - `asset_versions`: `manifest` (cited `(fact_id, value_hash)` pairs), `snapshot_id`, `tier_key`, `catalog_version_hash`, `created_by_user_id` and `created_at`.
  - `snapshot_facts`: the exact fact versions present at generation.
  - `fact_versions`: `source_id`, and through `context_sources`, who supplied each value and when.
  - Nothing reads `manifest` yet.
- **Approval helpers are ready but unused:** `can_approve()` ([identity.py:169](backend/src/gtm_studio/domain/identity.py#L169)) and `Catalog.approver_roles_for()` ([catalog.py:289](backend/src/gtm_studio/domain/catalog.py#L289)).
- **The Aha! importer** reads every row but imports one per call ([services/aha.py](backend/src/gtm_studio/services/aha.py) `import_row`).
  - It has no row key, it doesn't read the launch name, and it can't retire facts.
  - Its tier is a hint only, though an alias already exists ([config/aha_columns.yaml](config/aha_columns.yaml)).
- **Launch names in the real exports:**
  - Most follow `R<n>.<yyyy>` (`R1.2027`, `R2.2027`, `R3.2027`, `R1.2028`).
  - The outliers are `Parking lot` (123 of 308 epic rows, a backlog bucket, not a launch), `WF-R-5 2027 R!` (13 rows) and `2026.3` (3 rows, an older style).
  - The features export also has `Roll-up product launch name`, which is blank on 4 rows.
  - **Neither sample has the Solution identifiers.** The features export has no ID column, and the epics export has only `Opportunity reference #`. The demo XLSX files have a generic `Reference #`. The samples need re-exporting with `Solution ID` and `Solution reference #`.
- **Frontend:**
  - Landing is `HomePage` (area cards). The solution page has Context, Plan and Drafts tabs.
  - `frontend/CLAUDE.md` forbids approval UI "in V1", and `SolutionPage.test.tsx` enforces that.

## Decisions (the user's answers, 10 Dec 2026)

1. **Assets are per solution now.** The board is the union of each solution's tier plan. Launch-level roll-up assets stay in S41.
2. **One row is one solution.** It is matched by its Aha! identifiers, which are **required** (see 9).
3. **S36 (approvals) and S37 (freshness) are pulled into this milestone.**
4. **Access:** the creator owns the launch and adds members, members act according to their global roles, and admins see everything.
5. **Import is file-first, grouped by launch.** Import starts from the dashboard. Rows are grouped by launch name, and each group maps to an existing launch (exact name, saved alias or near match), a new launch, or Skip. Importing from inside a launch is the same flow, filtered to that launch.
6. **Naming is warn-only.** A naming pattern and a list of non-launch values come from config. A name that doesn't conform gets a warning but can still create a launch. Mapping an Aha! value to a launch saves it as an alias, so the next import aligns automatically. Near-duplicates are flagged.
7. **Minor changes:**
   - **Keep current draft:** an approver of that asset records the version as reviewed against the new context. Any approval survives, and a reason is required.
   - **Defer:** any member with write permission defers the update. The asset stays "needs update" but leaves the default to-do view until a later import changes its facts again.
   - Both are audited.
8. **Attribution on every piece:**
   - who imported each fact change;
   - who drafted, reviewed, approved, kept or deferred each version, and when;
   - shown on the board and in the viewer.
9. **Aha! Solution ID and Solution reference # are required** so identifiers match across systems.
   - A file without both columns is refused at preview, with a message naming the expected headers.
   - A row with either value blank is listed but can't be imported, with the reason shown.
   - There is no matching by name.
   - Matching uses Solution ID first, because it stays stable. A changed reference # on the same ID is updated and reported in the change report.
   - An ID and a reference # that point at two different solutions is a blocking conflict for that row.
   - Both identifiers are shown on the board and the solution page, and carried in every asset version's metadata and the asset pack manifest, so each asset traces back to its Aha! record.
   - A solution created by hand (no Aha! IDs) is linked only by an explicit "Link to this solution" choice in the preview, which is audited.

**Defaults I've chosen (open to change at the card stage):**
- Solutions created before launches keep open access and appear under "Not in a launch".
- Non-members get 404.
- A stale draft can't be approved until it is updated or kept.
- "Request changes" comments feed the next draft.
- A launch-wide Generate request is capped by config, as a cost guard until S29b.
- Staleness severity is advisory only. It never triggers generation (invariant 2).

## How staleness is measured (S37, the core of the per-asset metadata)

Pure `domain/freshness.py` compares a version's **baseline** with the current facts. The baseline is the snapshot it was drafted from, or the snapshot at its latest "Keep current draft". It returns:
- `changed` and `removed`: the cited facts (from `manifest`) whose value hash changed or that were retired. For each fact: the old and new value, a text-change ratio (difflib, deterministic), and the import or source, user and time that changed it.
- `added_required`: new facts whose `context_key` is in the asset type's `required_context`.
- `tier_changed`: the version's `tier_key` differs from the solution's tier.
- `cited_total`, `stale_since` (the earliest change) and `age_days`.
- `severity`: `minor`, `moderate` or `major`. The rules and thresholds come from `config/freshness.yaml` (invariant 7), for example: major if the tier changed, a cited fact was removed or required context was added; moderate if at least N cited facts changed or any change ratio is at least X; otherwise minor.
- `deferred`: true while a deferral's change fingerprint (the set of changed fact-version IDs) still matches.

New storage is needed only for the user actions:
- "Keep" is recorded as a review decision (`keep_current` with `baseline_snapshot_id`).
- "Defer" is an `asset_deferrals` row (`asset_version_id`, `fingerprint`, `reason`, `by`, `at`).

Everything else is derived from data already stored, so it stays exact and auditable.

## Proposed steps: milestone ML, "Launches and team review"

ML goes right after MV. The S43 checkpoint 3 review continues in parallel. Where the roadmap already reserved an ID for the same idea, ML reuses it. Each backend step is followed by its frontend step.

| # | Step | Title | Depends on | Human |
|---|---|---|---|---|
| 1 | **S16b** | Launches: model, membership, access, naming rules and aliases (backend), ADR-0010 | S43b | confirm the naming pattern and the non-launch values |
| 2 | **S27b** | Launches dashboard and launch page shell (frontend) | S16b | review the page structure |
| 3 | **S17b** | File-first Aha! import grouped by launch: required Solution ID and reference #, group mapping, moves, tier (backend) | S16b | **re-export the Aha! samples with Solution ID and Solution reference #**; confirm the column aliases |
| 4 | **S17c** | Import records, per-import change report, fact retirement (backend) | S17b | |
| 5 | **S27d** | Import wizard and import history with "what this import changed" (frontend) | S17c, S27b | |
| 6 | **S32c** | Launch board read model, launch activity, selective launch-wide drafting (backend) | S17c | pick the per-request job cap |
| 7 | **S27f** | Launch board UI and dashboard readiness, **checkpoint L1** | S32c, S27d | **review the launch flow on MockLLM** |
| 8 | **S36** | Review state machine and approvals by the approver role (backend) | S32c | confirm the transition rules |
| 9 | **S38b** | Review in the app: approve, request changes, reopen, "Ready for my review" (frontend) | S36, S27f | |
| 10 | **S37** | Freshness: impact and severity, Keep current draft, Defer, Update with what changed (backend) | S36, S17c | **set the severity thresholds** |
| 11 | **S38c** | Freshness in the app: severity on the board, impact of the last import, keep, defer, selective update (frontend) | S37, S38b | |
| 12 | **S46a** | Team launch demo story, seed and multi-user e2e, **checkpoint L2** | S38c | **approve an optional small real Bedrock run; review** |

### 1. S16b: Launches, model, membership, access, naming (backend)
- **ADR-0010:**
  - A launch is the unit of work. It replaces the strategy's "Release": gate decisions stay with S18, and roll-up assets with S41.
  - Access is by membership. A solution belongs to at most one launch.
  - Launch names are aligned by a config pattern plus saved aliases, warn-only.
- **Migration:**
  - `launches`: `name`, `description`, `target_date`, `created_by_user_id`, `archived_at`, timestamps.
  - `launch_members`: `launch_id`, `user_id`, `role` (`owner` or `member`), `added_by_user_id`, `added_at`.
  - `launch_aliases`: `launch_id`, `aha_value`, `normalized` (unique), `added_by_user_id`, `added_at`.
  - `solutions.launch_id`: nullable foreign key.
- **`config/launch_naming.yaml`:** `pattern` (regex, for example `^R[1-9]\.\d{4}$`), an `example`, `non_launch_values: [Parking lot]` and `near_match_ratio`. Only the names live in config; the code holds none (invariant 7).
- **`domain/launch_naming.py`** (pure):
  - `normalize`: casefold, trim, and collapse punctuation and spaces.
  - `conforms(name, pattern)`.
  - `match(value, launches, aliases)` returns exact, alias, near (with a suggestion), non-launch or none.
- **`services/launches.py`:**
  - `create` (the creator becomes the owner; returns naming warnings), `rename`, `archive`, `list_for_actor` and `get`.
  - `add_member` and `remove_member` (the last owner stays), `add_alias` and `remove_alias`, `create_solution_in` and `move_solution`.
  - Each method follows the uow + `uow.audit.record` pattern ([solutions.py:45-53](backend/src/gtm_studio/services/solutions.py#L45-L53)).
- **A shared `LaunchAccess` check** in the solution, context, job, draft, pack and Aha! services. Routers don't decide access.
- **Endpoints:**
  - `/api/launches` CRUD and archive.
  - Members and aliases sub-resources.
  - `POST /api/launches/{id}/solutions` and `PUT /api/solutions/{id}/launch`.
  - `GET /api/users?q=`, a directory search for adding members.
- **Audit actions:** `launch.created`, `launch.renamed`, `launch.archived`, `launch.member_added`, `launch.member_removed`, `launch.alias_added`, `launch.alias_removed` and `solution.moved`.
- **Tests:** an access matrix (owner, member, non-member, admin, viewer member) over every solution endpoint, and naming cases built from the observed real values.

### 2. S27b: Launches dashboard and launch page shell (frontend)
- **Home becomes the dashboard:**
  - "Your launches" cards with the name, target date and solution count, plus a naming warning badge when a name doesn't conform.
  - A Create launch dialog that shows the pattern example and a warning.
  - A "Not in a launch" card.
- **Route `/launches/$launchId`** has a breadcrumb back to Home and tabs in the URL. This step builds:
  - **Solutions:** create a solution, an inline tier select (extract the logic from PlanTab's `TierSection`), and Move to launch.
  - **Team:** members, add and remove, and the Aha! names (aliases) list.
- Update the page names in [docs/ux-content-rules.md](docs/ux-content-rules.md) and [frontend/CLAUDE.md](frontend/CLAUDE.md).
- **e2e:** create a launch, add a member, the member sees it, and a non-member doesn't.

### 3. S17b: File-first Aha! import grouped by launch (backend)
- **Config ([config/aha_columns.yaml](config/aha_columns.yaml)):**
  - `solution_id` concept: `Solution ID`.
  - `solution_reference` concept: `Solution reference #`, `Solution reference`.
  - Both are marked `required: true`, a new config flag that the loader validates.
  - `launch_name` concept, in precedence order: `Product launch name`, `Roll-up product launch name`, `Release`.
- **New `solutions` columns:** `aha_solution_id` (unique) and `aha_reference` (unique), both nullable for solutions made by hand.
- **Pure matching:** `domain/aha.py` gains `match_row(ids, existing) -> new | update | reference_changed | conflict | blocked_missing_id`.
- **Asset metadata:** `asset_versions` record the solution's Aha! identifiers at generation. The pack manifest ([packs.py](backend/src/gtm_studio/services/packs.py)) includes them.
- **Single-row import:** the existing single-row import (S17 and S27c) applies the same required-column rule, so the two paths can't diverge.
- **Fixtures:** update the demo fixtures (`fixtures/demo/aha/*.xlsx` via `make_samples.reference.py`, and `backend/tests/fixtures/aha/`) to add both columns. Add a fixture missing them, for the refusal test. `test_aha_real_exports.py` expects the re-exported samples.
- **`POST /api/aha/launch-preview`** (optional `launch_id` filter) returns `groups[]`, one per launch-name value:
  - `aha_value`, `conforms`, and `match` (exact, alias, near with a suggestion, non-launch, or none);
  - `rows[]` (paged): Solution ID, reference #, label, match (new, update, reference changed, unchanged, conflict or missing ID), the current launch if the row moves between launches, and the tier hint.
  - A file missing either required column gets a 422 that names the expected headers.
  - Non-launch and blank groups default to Skip.
  - Reuse `classify_columns`, `plan_row`, `row_label` and `tier_hint` from [domain/aha.py](backend/src/gtm_studio/domain/aha.py).
- **`POST /api/aha/launch-import`:**
  - Request: `groups:[{aha_value, target:{launch_id}|{create:{name}}|"skip", save_alias}]` and `rows:[{index, include, apply_tier, confirm_move, link_to_solution_id?}]`.
  - Conflict and missing-ID rows are refused even if the user includes them.
  - It runs in one transaction under a configured row cap.
  - Creating a launch makes the importer its owner. An existing launch needs membership.
  - A tier is set only for rows the user ticked.
  - A move between launches needs `confirm_move`.
  - Everything is audited.

### 4. S17c: Import records, change report, fact retirement (backend)
- **`aha_imports`:** `upload_id`, `sheet`, `imported_by_user_id`, `at` and a summary. `context_sources.import_id` links every fact version to the import that wrote it, which gives the "who and when" for each fact change.
- **Fact retirement** (fixes the backlog item; S37 needs it): when a row is re-imported, an `aha.*` keypath that is now absent gets a tombstone `FactVersion`. `current_facts` drops it and the history stays. This changes [services/context.py](backend/src/gtm_studio/services/context.py).
- **Change report:**
  - `GET /api/launches/{id}/imports` returns the history.
  - `GET /api/launches/{id}/imports/{import_id}/changes` returns, for each solution, the facts added, changed and retired: label, old value, new value and text-change ratio, plus solutions created and moved.
  - Every solution gains `last_import_id`, `last_import_at` and `changed_in_last_import`.
- **Tests:** `multi_sheet.xlsx` (11 rows) for create, re-import with edits, unchanged, retirement and a move. The real-export tests run too.

### 5. S27d: Import wizard and import history (frontend)
- **Wizard:**
  1. Upload and pick the sheet.
  2. **Launch groups:** map each group to a launch, a new launch or Skip, with near-match suggestions, naming warnings and a "Save as an alias" checkbox.
  3. **Rows:** checkbox, Solution ID and reference #, match badge (including "Reference changed", "Conflict" and "Missing Solution ID", each with its reason), move notice, the tier hint with "Set tier", and "Link to this solution" for solutions made by hand. Paging and search.
     - If the file lacks the required columns, the wizard stops at upload and names the headers to add to the Aha! export.
  4. Import.
  5. **What this import changed:** a summary per solution.
- **Launch page "Imports" tab:** the import history, and each import's change report (the facts that changed for each solution, old to new, with who and when).
- The single-row dialog stays for a solution's Context tab. Share hooks with [useAha.ts](frontend/src/hooks/useAha.ts).

### 6. S32c: Board read model, activity, selective drafting (backend)
- **`domain/readiness.py`** (pure) holds `cell_status(...)` and `summarize(cells)`.
  - The status set is extensible. This step: `not_available`, `to_draft`, `drafting`, `draft_failed`, `ready_for_review`. S36 and S37 add theirs.
  - Readiness means approved and current ÷ plannable cells.
- **`GET /api/launches`** gains summary counts.
- **`GET /api/launches/{id}/board`** returns:
  - columns: the planned asset types, in catalog order;
  - rows: each solution with its tier, Aha! Solution ID and reference #, and its `changed_in_last_import` flag;
  - cells: status, version, job status and attribution (drafted by and when);
  - summary counts;
  - approver coverage, e.g. "No member can approve Battlecard".
- **Bounded queries:** batch repository methods, and a test that the query count doesn't grow with the number of solutions.
- **`POST /api/launches/{id}/generate`** takes `{scope: "missing", solution_ids?, asset_keys?, dry_run}` and returns counts by solution. It is capped by config, loops over `JobService.enqueue_generation`, and is an explicit user action only.
- **`GET /api/launches/{id}/activity`** returns audit events for the launch and its solutions.

### 7. S27f: Board UI and dashboard readiness, checkpoint L1
- **Board tab:**
  - A solutions × asset types grid with a sticky solution column. Follow the [MatrixTab.tsx](frontend/src/components/catalog/MatrixTab.tsx) pattern.
  - Cells show an icon plus text. Extract `StatusLabel` from [PlanTab.tsx](frontend/src/components/solutions/PlanTab.tsx).
  - A "Changed in the last import" marker on rows, and status filters.
  - A cell links to `/solutions/$id?tab=drafts&asset=<key>`.
- **Selective Draft missing assets:** pick solutions and assets, then a confirm dialog that gets its count from `dry_run`. Polls while anything is drafting.
- **Dashboard:** readiness bars. Load the `dataviz` skill when building them.
- **Team tab:** approver coverage. A new **Activity tab** is added.
- **Checkpoint L1:** the user imports `aha_launch_mix.xlsx` into two launches, sets tiers, drafts selectively on MockLLM and reviews the experience.

### 8. S36: Review state machine and approvals (backend)
- **`asset_reviews`** is append-only: `asset_version_id`, `decision` (`approve`, `request_changes` or `reopen`; S37 adds `keep_current`), `comment`, `reviewer_user_id`, `at`.
- **`domain/review.py`** (pure): a new version is `ready_for_review`, which goes to `approved` or to `changes_requested` (a comment is required). An approved version can be reopened. Approval attaches to a version.
- **Invariant 4 in the service:** `can_approve(actor, catalog.approver_roles_for(key))` plus membership. Admin doesn't imply approval. No decision while that asset's job is running.
- **Tier setting** is limited to the tier decider's approver roles, and the import's `apply_tier` obeys the same rule.
- **Endpoints:** `POST /api/asset-versions/{id}/review` and the review history.
- **Board:** gains `approved`, `changes_requested` and a per-cell `can_review`.
- **Packs and renderers:** approved assets say "Approved by {name}, {date}".
- **Prompt:** the latest "Request changes" comment goes into the next draft's asset-specific prompt layer, fenced.
- **Out of scope:** co-approvers and edit capture.

### 9. S38b: Review in the app (frontend)
- **Viewer:** Approve, Request changes and Reopen, shown as permission-aware disabled controls with a `PermissionNote`. Add the review history and switch the banner by state.
- **Board:** a "Ready for my review" filter.
- **Rule change:** remove the "no approval UI in V1" rule from [frontend/CLAUDE.md](frontend/CLAUDE.md), and replace the guard in `SolutionPage.test.tsx`.
- **e2e:** Pat (product) can't approve a PMM-only battlecard. Priya (PMM) requests changes, regenerates and approves.

### 10. S37: Freshness, impact, keep, defer, update (backend)
- **`domain/freshness.py`:** as described in "How staleness is measured" above. It replaces `context_changed` in drafts, packs and the board.
- **Board statuses:** `needs_update` and `approved_needs_update`, each with a severity, attribution of the change, and `deferred`.
- **Impact:** `GET /api/launches/{id}/imports/{import_id}/impact` lists, for each solution, the assets each change affects, with their severity.
- **Actions:**
  - **Keep current draft** (`keep_current` review decision): approver roles only, a reason is required, the approval survives, and the baseline moves.
  - **Defer** (`asset_deferrals`): any member with write permission. It lapses when the change fingerprint changes.
- **Update:**
  - `POST /api/launches/{id}/generate {scope: "needs_update", min_severity?, solution_ids?, asset_keys?, dry_run}`. Deferred assets are excluded by default.
  - The writer gets a "what changed since the last version" section (old and new values) in the asset-specific layer.
- **Rules:**
  - Approving a stale, un-kept version is refused (409).
  - Safety-rule test (invariant 2): a re-import that changes facts marks assets stale and queues nothing.

### 11. S38c: Freshness in the app (frontend)
- **Board cells:** "Needs update · Minor", "Approved, needs update · Major" and "Deferred". Filters by severity.
- **Imports tab:** the impact of each import (which solution's assets each change affects).
- **Viewer:** a "What changed" panel (old to new, ratio, who and when), plus Keep current draft (with a reason), Defer and Update draft.
- **Version compare:** a redline between `rendered_md` versions.
- **Board:** a selective bulk "Update drafts". The default selection is moderate and major, not deferred. A confirm dialog shows the count.

### 12. S46a: Team launch demo story and checkpoint L2
- **Seed:** `gtm seed demo-launch` (refuses in production).
- **Demo file:** a second demo export with minor and major changes, one move between launches, a non-conforming name and a `Parking lot` group.
- **Playwright spec** with three users:
  - The owner imports, maps groups and drafts.
  - The approver approves.
  - A re-import makes assets stale. The approver keeps the minor ones, and the owner updates the major ones.
  - A non-member sees nothing.
- **Docs:** update the README, [docs/architecture.md](docs/architecture.md) and [docs/production-readiness.md](docs/production-readiness.md).
- **Checkpoint L2:** with the user's approval, an optional small real Bedrock run.

### Later, not in ML
- S41: launch roll-up assets.
- Asset assignment to people and "since your last visit".
- Co-approvers.
- Trigger switches.
- Gate decisions (S18).
- Judges (S35).

## What I do once you approve this plan (docs only, no code)

1. Create branch `plan/ml-launches`. The current branch's uncommitted README and PROGRESS edits are left alone.
2. Write `docs/adr/0010-launches.md`. It covers launches, membership, naming and aliases, file-first import, and the freshness and severity model.
3. Add milestone ML to [docs/plan/ROADMAP.md](docs/plan/ROADMAP.md):
   - Re-sequence "After MV".
   - Mark the reused IDs as pulled into ML.
   - Move the "facts can't be retired" backlog item to S17c and "per-solution ownership" to S16b.
4. Write the 12 step cards from [_TEMPLATE.md](docs/plan/steps/_TEMPLATE.md). Write S16b to S27f in full. Write S36 to S46a in full too, marked "revisit after checkpoint L1".
5. Add the PROGRESS.md entry and the production-readiness note. Commit only if you ask.

## Verification

- **Planning docs:**
  - every card has the template's sections and a runnable Verification block;
  - every `Depends on` resolves in ROADMAP;
  - every path a card names exists;
  - the ADR and ROADMAP links resolve.
- **Each implementation step:**
  - backend: `uv run pytest -q`, `ruff`, `pyright` and `lint-imports`;
  - frontend: `npm run test`, `lint`, `typecheck` and `e2e`;
  - `test_openapi_contract.py` after endpoint changes;
  - `code-reviewer` with no blocking findings;
  - the checkpoint L1 and L2 manual runs on MockLLM, plus Bedrock only with the user's approval.
