# ADR-0010: Launches as the unit of team work, file-first Aha! import, and measured freshness

- Status: accepted (2026-12-10)
- Amends: ADR-0007 (one row is one solution, no approvals, the whole-snapshot "context changed" hint) and the "After MV" order in `docs/plan/ROADMAP.md`. Leaves ADR-0003 in force and implements its freshness rule.
- Amended by: ADR-0011 (2026-12-15) for **who may see and work on a launch**. Access by membership, as described below, is replaced by open access for every signed-in person; the rest of this ADR stands.

## Context
The generate-first slice (MV) works one solution at a time: one Aha! row in, one tier, one set of drafts. The product's real unit of work is a **launch**: one Aha! export names a product launch on every row, a launch holds several solutions at different tiers, and a team drafts, reviews and approves the assets together. The strategy planned a `Release` entity (S16b), a portfolio view (S27b), many-row import (S17b), approvals (S36) and freshness (S37), and every one of them was deferred.

What the user's real exports show (checked 2026-12-10):
- Every row carries `Product launch name`, and one file can span several launches.
- Most names follow `R<n>.<yyyy>`. The exceptions:
  - `Parking lot`: 123 of 308 rows, a backlog bucket, not a launch.
  - `WF-R-5 2027 R!`: doesn't conform.
  - `2026.3`: an older style.
- A second column, `Roll-up product launch name`, is sometimes blank.
- Neither sample has the Aha! `Solution ID` or `Solution reference #`. Without them, assets can't be traced back to an Aha! record.

## Decision

**Launch.**
- A `launch` is a named container of solutions with a target date.
- A solution belongs to at most one launch, and moving it is an audited action.
- It replaces the strategy's "Release" entity. Gate decisions stay with S18. Launch-level roll-up assets (a release briefing or pack covering several solutions) stay with S41 and will be built on `launches`.
- A launch's assets are the union of its solutions' tier plans. The planner is unchanged.

**Access by membership.**
- The creator owns the launch. Owners and admins add and remove members, and the last owner can't be removed.
- Members act on the launch and its solutions according to their global roles. Viewers stay read-only.
- A non-member gets 404 for the launch and its solutions.
- The check lives in the service layer (`LaunchAccess`), never in routers or the UI.
- Solutions made before launches (no `launch_id`) keep today's open access until someone moves them into a launch.

**Naming alignment, warn-only.**
- `config/launch_naming.yaml` holds a name pattern, an example, the values that are not launches (`Parking lot`) and a near-match ratio. The code holds no names (invariant 7).
- A name that doesn't conform gets a warning, but it can still create a launch.
- Mapping an Aha! value to a launch saves it as an alias (`launch_aliases`, unique on the normalised value), so the next import aligns automatically.
- Near-duplicates are flagged by a deterministic normalisation and similarity ratio. No LLM is involved.

**File-first import, one row one solution.**
- Import starts from the dashboard. The rows are grouped by launch-name value, read through the `launch_name` alias concept in precedence order.
- Each group maps to an existing launch (exact name, alias, or an accepted near match), a new launch, or Skip.
- Importing from a launch page uses the same flow, filtered to that launch.
- **Aha! `Solution ID` and `Solution reference #` are required columns.**
  - A file without them is refused, and the message names the headers.
  - A row with either value blank can't be imported.
  - There is no matching by name.
- **Matching:**
  - Solution ID first, because it stays stable.
  - A changed reference # on a known ID is updated and reported.
  - An ID and a reference # that point at two different solutions is a blocking conflict.
  - A solution made by hand is linked only by an explicit, audited choice.
- Both identifiers are stored on the solution and recorded on every asset version and in the pack manifest.
- The tier column stays a suggestion. It is applied only to rows the user ticks, and only by someone allowed to set tiers.
- Importing never starts generation (invariant 2).

**Imports are records.**
- Each import is an `aha_imports` row, and every fact version it writes links to it through its context source.
- A re-imported row retires `aha.*` facts that are absent from it, by writing a tombstone version that keeps the history. This closes the "facts can't be retired" debt.
- Per import, the app reports which facts were added, changed (old → new) and retired for each solution, who imported them and when.
- An `aha_import_solutions` row per solution an import handled (outcome, launch, where it came from, counts) lets one file that spans several launches be reported per launch without showing another launch's counts. `fact_versions.replaces_version` records which version a write replaced as a reader saw it, so the report says what the writer did even after a source is removed (S17c).

**Review (S36).**
- `asset_reviews` is append-only.
- A new version is `ready_for_review`. It goes to `approved` or to `changes_requested` (a comment is required), and an approval can be reopened.
- An approval attaches to one version.
- Only a holder of `approver_roles_for(asset)` can decide (invariant 4). Admin doesn't imply approval. ADR-0011 and S36 dropped the "who is a launch member" condition: the team feeds approver coverage only.
- Tier setting moves to the tier decider's approver roles (built in S36: in the real catalog only `product` sets a tier, and the Aha! import's `apply_tier` follows the same rule).

**Measured freshness (S37).** A version's baseline is its generation snapshot, or the snapshot recorded by its latest "Keep current draft". Pure `domain/freshness.py` compares the baseline with the current facts, using only data already stored (`manifest`, `snapshot_facts`, `fact_versions` and their sources):
- `changed` and `removed`: cited facts whose value changed or that were retired. Each carries the old and new value, a deterministic text-change ratio, and who changed it, through which import, and when.
- `added_required`: new facts for the asset's `required_context`.
- `tier_changed`.
- `stale_since`.
- `severity`: `minor`, `moderate` or `major`, from rules and thresholds in `config/freshness.yaml`.

Severity is advisory: it filters and sorts and never triggers anything. The user actions:
- **Keep current draft:** the asset's approver roles only. A reason is required, and any approval survives. It is recorded as a `keep_current` review that moves the baseline.
- **Defer:** any member with write permission. It is recorded with a fingerprint of the changes it saw, and lapses when that fingerprint changes.
- **Update:** an explicit, selective regenerate. The writer gets the old and new values of the changed facts in the asset-specific prompt layer.

A stale version that hasn't been kept can't be approved.

**Attribution.** Every piece shown on the board and in the viewer names the person and time behind it:
- the import that changed a fact;
- the draft;
- each review decision;
- each keep and each defer.

## Consequences
- **The roadmap changes:**
  - Milestone ML (12 steps) goes ahead of the rest of the post-MV order.
  - S36 and S37 move forward.
  - S17b and S27b are redefined for launches.
  - The "per-solution ownership" and "facts can't be retired" items are scheduled.
- **The re-exports block the real-data path.** The user's Aha! samples must be re-exported with the two identifier columns before the real-export tests and checkpoint L1 can use them. The demo fixtures gain the columns.
- **The single-row import must change too.** It requires the same identifier columns, so the two import paths can't diverge.
- **The board is costlier to read:** it is computed per launch from many solutions. Repositories gain batch reads, and a test bounds the query count.
- **Approval has a cost exposure.** A launch-wide Generate can queue many Bedrock calls, so a configured per-request cap applies until S29b's budget cap.
- **Still not covered:**
  - co-approvers and claim-triggered reviewers (backlog);
  - per-asset assignment;
  - "since your last visit".
