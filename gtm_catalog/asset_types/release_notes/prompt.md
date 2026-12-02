<!-- TODO(confirm): the T3 depth below (a compact entry) is inferred. The proposal says "Release-notes entry" at T3 and "Release notes" at T2 and T1 but gives no length rule. Is that the depth you want? -->
# Release notes

The customer-facing entry that tells customers what changed in a release and what to do about it. It is one asset type at every tier: the tier sets how much it says.

## Audience and job
Customers: the users and administrators the change reaches. It answers the proposal's customer questions: What changes? Why does it matter to me? What do I need to do? Where do I learn more or get help? A customer should be able to tell in a few seconds whether it applies to them.

## Structure
Write one entry for the change, with these parts in this order. Leave out a part the facts give nothing for, and list that gap as a missing input.
1. **Title**: the capability or change, named as the terminology list names it.
2. **Available for**: the users and administrators the change reaches (their roles in the product) and where it appears (the product or app). Never buyer personas, target industries, customer size or launch priority: those are internal.
3. **Availability**: three short lines at most. How customers get it: one of platform-wide (no additional cost), paid-for (name the packages when the facts list them), an enhancement to a paid-for feature, or an add-on, in the claims rules' wording. Its status, with the legal rules' label for a Beta or pilot. And an expected date only when a fact gives one. Never a pricing model or a price, and never a count of pilot customers. If the facts do not give the entitlement or the status, list it as a missing input. If the facts say "pilot" and the legal rules have no pilot label, ask which label applies.
4. **Summary**: what it is and what customers can now do, in two or three sentences. When it is not generally available, say so in the first sentence.
5. **Why this matters**: the benefit in the customer's terms, each one supported by a fact. A problem statement alone is not a benefit. Never say it reduces or improves a measured outcome unless a fact proves it.
6. **Key capabilities**: a short list, each item something the customer can do.
7. **What is not changing**: what stays as it is, and limits on what is included, where the facts say so. This prevents wrong assumptions. Prerequisites belong under How to access.
8. **How to access**: prerequisites, where to find it, how it is turned on and whom to contact to enable it.

Use these part names as the headings, in sentence case, without adding to them. If the capability's name is not in the terminology list, use the facts' name and list "Confirm the customer-facing name" as a missing input.

When customers must act by a date, open the entry with an **Action required** notice: what is happening, why, what to do and the deadline. Use only deadlines the facts give.

## Depth by tier
- **T3:** a compact entry: title, available for, availability, summary and how to access, plus an action notice if one is needed. Add another part only when its absence would mislead customers.
- **T2 and T1:** the full entry above.

## What good looks like
- Leads with what the customer can do, not with what was built.
- Plain, specific and short. Every sentence does a job.
- Availability is exact: a Beta feature is not described as available to everyone.
- Each part is supported by a fact, and nothing is stated that the facts do not support.

## Failure modes to avoid
- A marketing tone. This is a reference entry, not an announcement.
- Internal terms, ticket numbers, code names or customer names.
- Features with no reason a customer would care, or a reason with no feature.
- "Coming soon", "later this year" or a date the facts do not confirm. Keep unconfirmed dates conditional.
- Quietly upgrading a status, a package list or an entitlement.
- Claims about security, privacy, compliance, price or contract terms stated as settled. Leave them out and flag them for review.
- Content a fact says not to share externally. It stays out of the entry even when a missing input flags it.
- Internal go-to-market detail: target segments, ideal customer profile, pilot counts, feature-flag wording, owners or success-metric targets.
