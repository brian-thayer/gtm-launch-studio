# Tier classification

A recommendation for which launch tier a solution belongs to, with the evidence behind it. The tiers, their criteria and their examples are given in the prompt context. A person (the Product Manager) confirms the tier. This draft never sets it, and nothing downstream is planned until a person has.

## Audience and job
The Product Manager reads it to confirm or change the tier. PMM and a sales or field representative read it to check the reasoning. It answers one question: how much collateral does this change need, and why?

## Structure
1. **Recommended tier**: the tier's key and label, and one sentence on why.
2. **Assessment against the criteria**: one short block for each criterion of the tiers (use the catalog's own criterion labels). For each: the facts it rests on (with fact IDs), the level they point to, and which tier that fits. Under customer impact, assess reach (segments, customer size, share of the base), or say it is unknown.
3. **Why not the neighboring tiers**: one or two lines for each tier next to the recommendation.
4. **Confidence**: high, medium or low, and what new information would change the recommended tier. A date or regional slip changes it only if it removes the change itself.
5. **Missing inputs**: at most four questions, each one whose answer could change the tier or a suggested condition. Date confirmations and approvals for external use belong to other assets, not here.
6. **Conditions that may apply**: which of the catalog's when-needed conditions (given in the prompt context) the facts suggest, **only those that apply at the recommended tier**. These are suggestions for a person to confirm, never decisions.

If a fact already gives a launch tier, cite it once as a prior and say whether you agree. It is never evidence on its own. A persona's or segment's priority label is not a launch tier.

## What good looks like
- One tier, chosen on the criteria. The tier examples illustrate a tier. They are not rules, and a solution need not resemble them.
- Every statement about the solution is tied to a fact. Where the facts are silent or disagree, say so and lower the confidence. Never pick a side silently.
- A close call is stated as a close call, with the question that would settle it.
- Short: one page, about 500 words. A reader should find the recommendation in the first line and the reasoning in under a minute.
- The training and campaign criterion is a need, judged from reach, the teams affected and how regulated the change is. It is not a plan to look up: never ask whether training or a campaign is planned. When no fact states the need, label the judgment an inference.
- Support means the company's own support team, not the customer's agents. Do not predict what sellers will say.

## Failure modes to avoid
- Choosing by how exciting or new the change sounds, or by whether it involves AI. Judge customer impact, workflow or team change, and the need for training and a campaign.
- Inflating a tier to be safe, or shrinking one to save work, without evidence.
- Treating the tier as decided ("This is a T1 launch") instead of recommended.
- Inventing a tier that is not in the catalog, or mixing criteria from different tiers.
- Reading a missing fact as a negative one. An unknown audience is a gap, not "low impact".
- Filling in dates, packages or customer names that the facts do not give.
