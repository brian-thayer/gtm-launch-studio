# ADR-0012: Two working roles: PMM and Enablement

- Status: accepted (2026-12-16, from the user's checkpoint L2 feedback)
- Amends: the role set the real catalog declared in S11 (`gtm_catalog/lifecycle.yaml`), and the system roles of ADR-0002 (`viewer` goes, in S46g). ADR-0010 and ADR-0011 are unchanged: launch roles (owner, member) are separate from the roles below.

## Context
S11 modelled the 14 functions of the user's "Approval roles and decision rights" table, so the real catalog declares 14 roles and the demo users had one person per role. At checkpoint L2 the user said that only two kinds of person use the app, Enablement and PMM, and that Product and the other teams do not.

## Decision
- **The app has two working roles and one system role.** `pmm` (label "Product Marketing (PMM)") and `enablement` (label "Enablement": Product Enablement and Sales Enablement merged), and the system role `admin`. The `viewer` system role is removed (S46g); a person with no role has no permissions.
- **Where each current approval goes** (the user's answers, 2026-12-16):

| Today | After |
|---|---|
| `product`: release notes, changelog, tier classification, and **setting a launch's tier** | `pmm` |
| `pmm`: battlecard, community hub entry, customer value positioning, pitch deck, product page | `pmm` |
| `product_enablement`: enablement snippet, internal briefing, internal launch video, SE demo | `enablement` |
| `sales_enablement`: sales play | `enablement` |
| `support`: support impact KB | `enablement` |
| `cs`: CS impact | `enablement` |
| Every other catalog role (`engineering_lead`, `professional_services`, `legal_privacy_compliance`, `security`, `finance_pricing`, `sales_leadership_revops`, `channel_partner`, `brand_comms`) | no longer declared |

- **Gate approvers** are derived from it, since an asset with no approvers of its own uses its gate's: G0, G1, G3 and G6 become `[pmm]`; G2, G4 and G5 become `[pmm, enablement]`. The user can correct any of them.
- **The tier decider is approved by `pmm`**, so `can_set_tier` (which reads the catalog) lets PMM set a tier and nobody else. Code does not change for this.
- **Roles stay catalog data** (invariant 7). This ADR decides the catalog's and the demo users' content, not a code rule. A role the catalog drops is deactivated by `sync_roles`; grants and history stay.
- **`admin` still cannot approve** (invariant 4): separation of duties is unchanged.
- The source document in `gtm_catalog/sources/` is not edited. The mapping above is where the change is recorded.

## Consequences
- Every asset has exactly one approver role of record, or two at a gate. PMM carries more (everything Product used to approve and the tier).
- A person who is only a Product, Support, CS or Legal user has no place in the app. Their earlier approvals and tiers stay in the history.
- With `viewer` gone there is no read-only role: a hosted deployment can't give a stakeholder look-only access (S46g's Notes). The OIDC example's `default_roles: [viewer]` goes with it.
- The catalog's `compliance` and brand rubric checks still run; "Needs review (Legal)" lines in a draft are notes for the person, not a role in the app.
