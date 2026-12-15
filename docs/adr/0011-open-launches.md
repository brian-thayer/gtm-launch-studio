# ADR-0011: Launches are open to every signed-in person

- Status: accepted (2026-12-15)
- Amends: ADR-0010, the "Access by membership" section. Everything else in ADR-0010 stands.

## Context
Checkpoint L1 (the user's walk-through, 2026-12-15). Peyton (product enablement) imported an Aha! export and created R1.2027. Priya (PMM) could not see that launch: ADR-0010 gives a non-member an empty list and a 404. When she imported the same file, the three R1.2027 rows were blocked with "This solution is in a launch you are not a member of", and the file's "R1 2027" group defaulted to a second, look-alike launch. The user's requirement: **all users should be able to view and contribute towards each launch.**

A launch is the team's shared plan. Hiding it from the people who would import into it, draft for it or review it made the import produce look-alike launches and blocked rows, and nobody could tell from the screen why.

## Decision
**Access is open; roles still decide what a person may do.**
- Every signed-in person sees every launch and its solutions: the list, the board, the plan, the drafts, the imports and the activity.
- What a person may change is decided by their global role, as before. A viewer reads only. `context:write` changes context and tiers, `asset:generate` drafts, `import:run` imports. An import may target any live launch.
- An unknown launch ID is still a 404. There is no "private launch".
- A solution in no launch stays open, as before.

**Managing a launch stays with owners and admins** (the user's choice, 2026-12-15): rename, archive, the team, the Aha! names, and moving a solution into or out of a launch (an owner of both launches, or an admin). A person who isn't an owner gets a 403 for these, since the launch is no longer a secret.

**Membership becomes the launch's team, not an access gate.**
- The creator owns the launch. Owners and admins add and remove people, and the last owner can't be removed.
- The team is who the launch names: it feeds approver coverage on the Team tab. Adding someone grants no access, because everyone has it.
- **Decided in S36 (2026-12-15, the user's choice):** an approver does **not** need to be on the team. Any holder of the asset's approver role may approve, and an administrator with no such role may not (invariant 4). The team only feeds approver coverage on the board, so a launch with no one on it who holds a role shows the asset as uncovered, and anyone with the role can still approve it.

**Near matches in the import need a choice** (the user's choice, 2026-12-15). A file's launch name that is only a near match for an existing launch ("R1 2027" next to "R1.2027") has no default: the preview marks it `needs_choice`, its default target is Skip so nothing is created if a client ignores the flag, and the wizard won't continue until the person picks the existing launch, a new launch or Skip. An exact or alias match still defaults to the existing launch.

## Consequences
- `LaunchAccess` loses the membership check on solutions and launches. `LaunchAccess.require_manage` keeps the owner-or-admin check. `GET /api/launches` lists every live launch.
- The import no longer knows "a launch you are not a member of": that blocked-row reason and the group's `member` flag go.
- The activity feed of a launch is open to every signed-in reader, with `ip` and `user_agent` still hidden without `audit:read`.
- `tests/api/test_launch_access_matrix.py` changes meaning: it now proves that every signed-in role reaches every route according to its global permissions, and that a viewer never writes.
- Existing data needs no migration: `launch_members` rows stay as the team.
