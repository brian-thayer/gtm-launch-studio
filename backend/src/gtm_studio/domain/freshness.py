"""Measured freshness of one draft version (S37, ADR-0003, ADR-0010). Pure: no IO, no framework.

A version is **stale** when what it was written from has changed in a way that touches it:

- a fact it cited changed (a new value) or was removed (``changed`` and ``removed``);
- a fact its asset type lists in ``required_context`` appeared that the version's baseline didn't have
  (``added_required``);
- the solution's tier is no longer the one it was written for (``tier_changed``).

A change to any other fact leaves it fresh. This replaces the whole-snapshot hash hint (``context_changed``),
which called every draft stale when any fact changed.

The **baseline** is what the version is measured against: the snapshot it was generated from, or the snapshot
a person recorded with "Keep current draft". The comparison reads only values already stored (the version's
manifest, the baseline's facts, the current facts). Severity comes from ``FreshnessRules``
(``config/freshness.yaml``, invariant 7) and is advice: it filters and sorts, and it never starts a draft
(invariant 2). Code decides, not a model (invariant 1).
"""

import hashlib
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm_studio.domain.changes import FactChange, change_ratio
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.domain.review import COMMENT_MAX_CHARS
from gtm_studio.domain.solution import FACT_ID_PREFIX, FactView

Severity = Literal["minor", "moderate", "major"]
SEVERITY_ORDER: tuple[Severity, ...] = ("minor", "moderate", "major")
SEVERITY_LABELS: Mapping[Severity, str] = {"minor": "Minor", "moderate": "Moderate", "major": "Major"}
"""Sentence case, as every label in the UI. One entry per severity, least to most."""


def at_least(severity: Severity | None, floor: Severity) -> bool:
    """Whether ``severity`` is ``floor`` or worse. No severity (a fresh draft) is never at least anything."""
    return severity is not None and SEVERITY_ORDER.index(severity) >= SEVERITY_ORDER.index(floor)


class MajorCause(StrEnum):
    """What can make a stale draft ``major``. The file lists the ones that do."""

    TIER_CHANGED = "tier_changed"
    CITED_FACT_REMOVED = "cited_fact_removed"
    REQUIRED_CONTEXT_ADDED = "required_context_added"


class ModerateRules(BaseModel):
    """When a stale draft that is not major is ``moderate``: either line crossed is enough."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cited_facts_changed_at_least: int = Field(ge=1)
    any_change_ratio_at_least: float = Field(gt=0, le=1)


class FreshnessRules(BaseModel):
    """The thresholds, from ``config/freshness.yaml``. No default: the file is the only source."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    major_if: frozenset[MajorCause]
    moderate_if: ModerateRules


# ---------------------------------------------------------------- the measure
@dataclass(frozen=True)
class FactOrigin:
    """Who changed a fact, through which import and when. All None for a fact nobody supplied (the shared
    competitor profile comes from the catalog)."""

    user_id: str | None = None
    import_id: str | None = None
    at: datetime | None = None


@dataclass(frozen=True)
class FactRemoval:
    """How a cited fact left the context. ``token`` names the event (the tombstone's version ID, or the ID
    of the source that was removed), so two different removals have different fingerprints."""

    token: str
    origin: FactOrigin


@dataclass(frozen=True)
class FactDelta:
    """One cited fact that changed or was removed, with who did it. The values are what people supplied: show
    them, never put them in an audit event."""

    change: FactChange
    origin: FactOrigin
    token: str  # the current version's ID, or the removal's token: what the fingerprint counts


@dataclass(frozen=True)
class AddedFact:
    """A fact that the asset's ``required_context`` asks for and the baseline didn't have."""

    keypath: str
    label: str
    context_key: str
    origin: FactOrigin
    token: str  # the version's ID


@dataclass(frozen=True)
class Freshness:
    """Whether a version is stale and exactly why. ``fingerprint`` is the same for the same set of changes,
    so a deferral lapses when it changes. ``severity`` is None for a fresh version."""

    stale: bool
    changed: tuple[FactDelta, ...]
    removed: tuple[FactDelta, ...]
    added_required: tuple[AddedFact, ...]
    tier_changed: bool
    cited_total: int
    stale_since: datetime | None
    severity: Severity | None
    fingerprint: str

    @property
    def changed_count(self) -> int:
        """Cited facts that changed or were removed."""
        return len(self.changed) + len(self.removed)

    def keypaths_from_import(self, import_id: str) -> frozenset[str]:
        """The facts that make the version stale **and were written by this import**: a cited fact it changed
        or retired, or a fact the asset asks for that it added. A fact an earlier import wrote, or a person
        typed in, is not among them, and neither is a tier change. What an import's impact lists."""
        return frozenset(
            [d.change.keypath for d in (*self.changed, *self.removed) if d.origin.import_id == import_id]
            + [a.keypath for a in self.added_required if a.origin.import_id == import_id]
        )


@dataclass(frozen=True)
class FreshnessSummary:
    """What a list or a manifest says about a version's freshness: whether it is stale, how severe, how many
    cited facts changed or left (of ``cited_total``), and whether a person chose to wait."""

    stale: bool
    severity: Severity | None
    changed_count: int
    cited_total: int
    deferred: bool

    @classmethod
    def of(cls, fresh: "Freshness", *, deferred: bool) -> "FreshnessSummary":
        return cls(fresh.stale, fresh.severity, fresh.changed_count, fresh.cited_total, deferred)

    @classmethod
    def unmeasured(cls) -> "FreshnessSummary":
        """A version nobody measured (a hand-made value in a test, or a type the catalog dropped): fresh."""
        return cls(False, None, 0, 0, False)


@dataclass(frozen=True)
class Diff:
    """The fact-level part of the measure, without rules: what the generation prompt needs, too."""

    changed: tuple[FactDelta, ...]
    removed: tuple[FactDelta, ...]
    added_required: tuple[AddedFact, ...]


@dataclass(frozen=True)
class DeferralRecord:
    """One "wait on this stale draft". It holds while the draft's fingerprint is still ``fingerprint``."""

    id: str
    asset_version_id: str
    seq: int
    fingerprint: str
    reason: str
    deferred_by_user_id: str
    at: datetime


def clean_defer_reason(reason: str | None) -> str:
    """The reason as stored: trimmed, and optional (a person waiting for more complete information owes no
    explanation). ``InvalidInputError`` (422) when it is over the comment limit."""
    text = (reason or "").strip()
    if len(text) > COMMENT_MAX_CHARS:
        raise InvalidInputError(f"Keep the reason under {COMMENT_MAX_CHARS:,} characters.")
    return text


def is_deferred(fresh: Freshness, deferral: DeferralRecord | None) -> bool:
    """A stale draft is deferred while its latest deferral saw the same changes. A new change (another
    fingerprint) lifts it, and a fresh draft is never deferred."""
    return fresh.stale and deferral is not None and deferral.fingerprint == fresh.fingerprint


def cited_keypaths(manifest: Iterable[Iterable[str]]) -> list[str]:
    """The keypaths a version's manifest (``[[fact_id, value_hash], ...]``) cites, in manifest order."""
    found: list[str] = []
    for entry in manifest:
        fact_id = next(iter(entry), "")
        found.append(fact_id.removeprefix(FACT_ID_PREFIX))
    return found


def origin_of(fact: FactView) -> FactOrigin:
    """Who supplied this version of a fact and when. Unknown for a fact the catalog supplies."""
    return FactOrigin(fact.source.created_by_user_id, fact.source.import_id, fact.created_at)


def removed_keypaths(
    cited: Iterable[str], baseline: Mapping[str, FactView], current: Mapping[str, FactView]
) -> list[str]:
    """The cited facts the baseline had and the current context no longer has. The caller reads how each one
    left (``FactRemoval``) for exactly these."""
    return [key for key in dict.fromkeys(cited) if key in baseline and key not in current]


def diff(
    cited: Iterable[str],
    required_context: Collection[str],
    baseline: Mapping[str, FactView],
    current: Mapping[str, FactView],
    removals: Mapping[str, FactRemoval],
) -> Diff:
    """Compare the baseline with the current facts. ``cited`` are keypaths; one the baseline doesn't hold
    (it was already gone when the baseline was recorded) is not measured. Facts are compared by
    ``value_hash``, as ADR-0003 says, so a whitespace-only edit is no change."""
    changed: list[FactDelta] = []
    removed: list[FactDelta] = []
    for key in dict.fromkeys(cited):
        before = baseline.get(key)
        if before is None:
            continue
        now = current.get(key)
        if now is None:
            gone = removals.get(key, FactRemoval(f"removed:{key}", FactOrigin()))
            removed.append(
                FactDelta(
                    FactChange(key, before.label, "retired", before.value, None, 1.0), gone.origin, gone.token
                )
            )
        elif now.value_hash != before.value_hash:
            ratio = change_ratio(before.value, now.value)
            changed.append(
                FactDelta(
                    FactChange(key, now.label, "changed", before.value, now.value, ratio),
                    origin_of(now),
                    now.version_id or now.value_hash,
                )
            )
    wanted = frozenset(required_context)
    added = [
        AddedFact(
            fact.keypath, fact.label, fact.context_key, origin_of(fact), fact.version_id or fact.value_hash
        )
        for key, fact in sorted(current.items())
        if fact.context_key is not None and fact.context_key in wanted and key not in baseline
    ]
    return Diff(tuple(changed), tuple(removed), tuple(added))


def severity_of(rules: FreshnessRules, found: Diff, *, tier_changed: bool) -> Severity | None:
    """``None`` when nothing makes the version stale, otherwise ``major`` when a cause the rules list is
    present, ``moderate`` when enough cited facts changed or one changed a lot, else ``minor``."""
    if not (found.changed or found.removed or found.added_required or tier_changed):
        return None
    causes: set[MajorCause] = set()
    if tier_changed:
        causes.add(MajorCause.TIER_CHANGED)
    if found.removed:
        causes.add(MajorCause.CITED_FACT_REMOVED)
    if found.added_required:
        causes.add(MajorCause.REQUIRED_CONTEXT_ADDED)
    if causes & rules.major_if:
        return "major"
    deltas = (*found.changed, *found.removed)
    biggest = max((delta.change.change_ratio for delta in deltas), default=0.0)
    moderate = rules.moderate_if
    if len(deltas) >= moderate.cited_facts_changed_at_least or biggest >= moderate.any_change_ratio_at_least:
        return "moderate"
    return "minor"


def fingerprint_of(found: Diff, *, current_tier: str | None, tier_changed: bool) -> str:
    """sha256 over the sorted identities of the changes: the same set of changes gives the same value, and
    any new change (another version of a fact, another removal, another tier) gives another."""
    tokens = [f"changed:{d.change.keypath}:{d.token}" for d in found.changed]
    tokens += [f"removed:{d.change.keypath}:{d.token}" for d in found.removed]
    tokens += [f"added:{a.keypath}:{a.token}" for a in found.added_required]
    if tier_changed:
        tokens.append(f"tier:{current_tier}")
    return hashlib.sha256("\n".join(sorted(tokens)).encode("utf-8")).hexdigest()


def freshness(
    *,
    cited: Iterable[str],
    required_context: Collection[str],
    baseline: Mapping[str, FactView],
    current: Mapping[str, FactView],
    removals: Mapping[str, FactRemoval],
    version_tier: str | None,
    current_tier: str | None,
    tier_changed_at: datetime | None,
    rules: FreshnessRules,
) -> Freshness:
    """Measure one version. ``baseline`` and ``current`` are facts by keypath; ``removals`` says how each
    cited fact that left did (see ``removed_keypaths``). A version drafted with no tier (the asset that
    recommends one) can't have a changed tier. ``tier_changed_at`` dates a tier change for ``stale_since``."""
    cited_list = list(dict.fromkeys(cited))
    found = diff(cited_list, required_context, baseline, current, removals)
    tier_changed = version_tier is not None and version_tier != current_tier
    moments = [delta.origin.at for delta in (*found.changed, *found.removed)]
    moments += [added.origin.at for added in found.added_required]
    if tier_changed:
        moments.append(tier_changed_at)
    dated = [moment for moment in moments if moment is not None]
    stale = bool(found.changed or found.removed or found.added_required or tier_changed)
    return Freshness(
        stale=stale,
        changed=found.changed,
        removed=found.removed,
        added_required=found.added_required,
        tier_changed=tier_changed,
        cited_total=len(cited_list),
        stale_since=min(dated) if dated else None,
        severity=severity_of(rules, found, tier_changed=tier_changed),
        fingerprint=fingerprint_of(found, current_tier=current_tier, tier_changed=tier_changed),
    )
