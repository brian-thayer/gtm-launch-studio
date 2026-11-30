---
pass_threshold: 4
---
<!-- source: proposal slide 3 ("Concise changelog") and slide 2's internal questions ("What changed? What should I do when a customer asks?"). -->
Score each criterion from 1 to 5.

## Grounding

Every claim carries a fact ID that exists in the context snapshot, and nothing is stated that those facts do not support.

- **5:** Every change cites a supporting fact. Gaps are listed, none is filled with plausible wording.
- **3:** All changes are cited, but one line goes beyond its fact, or one gap is hidden.
- **1:** Uncited or invented changes, or citations to facts that are not in the snapshot.

## Specificity

Each line says what is different, where, and for whom, specifically enough to check against the product.

- **5:** Every line names the area, the change and who notices it, with before and after where the facts give both.
- **3:** Most lines are specific, but one or two are vague ("improved", "updated") or leave out who notices.
- **1:** Mostly vague lines, or lines that cannot be checked against the product.

## Concision

Short enough to scan in seconds, with nothing repeated from the release notes.

- **5:** Every line earns its place. Ordered by importance to customer-facing teams. No marketing language.
- **3:** Readable, but a line repeats another or carries marketing wording, or the order does not help the reader.
- **1:** Long, or a copy of the release notes, or a wall of text.

## Use by customer-facing teams

A seller or support person gets what changed and what to say when a customer asks.

- **5:** The summary line gives the change at once. Likely customer questions have one-line answers from the facts. Timing is stated as the facts give it.
- **3:** The change is clear but the likely customer questions are missing, or timing is vague.
- **1:** A reader can't tell what changed or what to say, or timing is stated more firmly than the facts allow.

## Clarity and terminology

Plain wording that follows the brand voice and the terminology list.

- **5:** Plain and active. Product names and preferred terms follow the terminology list. No avoided terms.
- **3:** Mostly plain, with one or two product-name or term slips.
- **1:** Jargon-heavy, or product names wrong or used interchangeably.
