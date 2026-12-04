# ADR-0009: The shared competitor profile is a catalog file whose values become facts in a solution's snapshot

- Status: accepted (2026-12-04)
- Builds on: ADR-0003 (facts and snapshots), ADR-0005 (the catalog as data), ADR-0007 (the generate-first slice).

## Context
A battlecard is only as good as its competitor facts, and invariant 5 says every claim cites a fact that exists in the snapshot the draft was made from. Competitor facts are not about one solution: the same few competitors and the same positioning apply to every solution. Typing them into each solution's notes would copy them everywhere and let the copies drift. Facts, though, belong to a solution (`(solution_id, keypath)`), and a snapshot freezes stored fact versions, so a shared profile has to become facts of each solution somewhere.

## Decision
- **Where it lives.** `competitors.yaml` in the catalog folder, optional. It is loaded and hashed with the catalog, so editing it changes `version_hash` and goes through git review like the rest. The file defines its own `fields` (key, label and the catalog context key each one feeds) and the `competitors`, each with a `source`, a `date` and `values` (a text, or a list that becomes bullet lines in one fact). No UI edits it (out of scope; "files plus review stay the source of truth").
- **Facts.** Each non-empty value is one fact with the keypath `competitor.<competitor key>.<field key>` and the label `<name>: <field label>`. The value ends with `Source: <source> (<date>)`, so a changed source or date is a changed fact. A list is one fact, never one fact per item, because a position is not a stable ID.
- **When a solution gets it.** Only when its plan needs it: `profile_applies(catalog, tier)` is true when the profile has competitors and a defined asset in the tier's plan lists, in `required_context`, a context key that a profile field feeds. Data decides: no asset name is in code. A tier or plan that does not need it gets nothing.
- **Two views, one hash.**
  - **A read** (`ContextService.current_facts`, `current_snapshot_hash`, so the facts list the draft viewer resolves citations against, `gtm solution show` and the `context_changed` hint) adds the profile's facts without writing, under the source id `profile`. Editing the profile and reloading the catalog is changed context at once.
  - **Building a snapshot** stores them first, in a `profile` source of that solution (`_sync_profile`), because a snapshot points at stored `fact_versions`. Nothing is written when the stored facts already equal the profile's. Otherwise the old source is removed and a new one holds every fact, which is also how a dropped competitor or field leaves the solution (a fact cannot retire by itself; see the S17 backlog item). The keypaths stay the same, so earlier citations still resolve, and older snapshots keep what they froze. `context.profile_synced` is audited in the same unit of work, with IDs, counts and hashes only.
  - Both views hash the same `(keypath, value_hash)` pairs, so the hint and the next snapshot agree.
- **The system may build it.** `gtm solution generate` builds snapshots with no actor, so `context_sources.created_by_user_id` is nullable (migration `0010_profile_source`): NULL is the system, as it already is for assets and jobs.
- **Not context a person supplied.** `ContextService.has_context` ignores the profile, so a solution with a tier and no notes is still refused ("no context yet"). A person cannot remove the profile source (`InvalidInputError`: edit `competitors.yaml`).
- **Validator.** Unique, keypath-safe keys; every entry has a non-empty `source` and a `date` (a missing or invalid date fails to load, naming the file); no empty values; every value belongs to a defined field; every field names a context key that exists and lists `profile` among its `sources`.

## Consequences
- Every asset of a solution drafted from one snapshot sees the profile's facts, not only the battlecard: the snapshot is shared so that the cached prompt prefix stays identical. The profile is small, and the cost is tokens, not correctness.
- A profile edit makes a draft show "context changed" only for a solution whose plan needs the profile; it starts nothing (invariant 2).
- Each profile edit adds fact versions to every solution that built a snapshot after it. Storage is acceptable at this scale (ADR-0003).
- The worker keeps the catalog it loaded at start-up (S33b), so a job queued after a profile edit is refused until the worker is restarted, as for any catalog edit.
- The competitive research of S13d will propose entries for a person to accept into this file; nothing here changes for it.
