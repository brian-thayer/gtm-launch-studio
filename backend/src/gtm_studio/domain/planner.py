"""The generation plan: which assets a solution's tier asks for and which of them can be drafted now
(S32, S32b, ADR-0005, ADR-0007). Pure: code decides what is planned, a person decides when to run it.

A plan has three kinds of item, in this order: the tier's **core** assets with inheritance, the assets that an
applied **trigger** adds, and the **optional** assets a person opted into. The foundation asset comes first.
Everything else keeps catalog order. The rest of what the tier lists (optional assets nobody chose, triggers
that do not apply) is ``available_later``. With no tier set, only the asset that decides the tier is planned:
nothing else is planned before a person has set the tier.

A plan is a list, not an action. Planning an asset starts no draft: generation needs a person's request
(invariant 2), so a change of fact or opt-in only changes the plan someone sees.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Literal

from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.drafting import FAMILIES
from gtm_studio.domain.solution import FactView, normalise_text

PlanStatus = Literal["plannable", "not_defined", "family_not_supported"]
PlanOrigin = Literal["core", "trigger", "opt_in"]

_REASON = "Planned because: "
OPT_IN_REASON = f"{_REASON}included for this solution"
_TRUE_VALUES = frozenset({"true", "yes", "y", "1"})


@dataclass(frozen=True)
class PlanChoices:
    """What the solution adds to its tier: the context keys with a confirmed true fact, and the optional
    assets a person opted into. Both are inputs, never decisions: ``plan`` applies the catalog's rules."""

    true_context_keys: frozenset[str] = frozenset()
    opted_in: frozenset[str] = frozenset()


NO_CHOICES = PlanChoices()


def is_true(value: str) -> bool:
    """Is a fact's text a yes? ``true``, ``yes``, ``y`` or ``1`` in any letter case. Anything else is not."""
    return normalise_text(value).casefold() in _TRUE_VALUES


def true_context_keys(facts: Iterable[FactView]) -> frozenset[str]:
    """The context keys that a confirmed fact tags and whose text is a yes. One true fact is enough: if two
    facts tag the same key and disagree, the key counts as true. That can only add an asset to the plan the
    person reads, so nothing is drafted by it."""
    return frozenset(
        fact.context_key
        for fact in facts
        if fact.context_key is not None and fact.confirmed and is_true(fact.value)
    )


@dataclass(frozen=True)
class PlanItem:
    """One asset in the plan. A ``not_defined`` item (its key is in ``tiers.yaml`` but has no asset type
    folder) knows only its key; a ``family_not_supported`` item's output family has no schema yet. ``reason``
    says why a trigger or an opt-in planned it (a core asset needs none). ``primary_format`` is the file the
    asset is meant to be (the spec's key, such as ``pptx``; None for an undefined type): a screen names it
    through the format table, which is infrastructure and so not visible here (S46b)."""

    asset_key: str
    name: str
    audience: Literal["internal", "external"] | None
    family: str | None
    gate: str | None
    foundation: bool
    required_context: tuple[str, ...]
    status: PlanStatus
    origin: PlanOrigin = "core"
    reason: str | None = None
    primary_format: str | None = None


@dataclass(frozen=True)
class AvailableLater:
    """An optional or when-needed asset the tier lists that the plan does not include. ``optional`` means a
    person can opt into it (a trigger's asset is planned by its fact instead)."""

    asset_key: str
    name: str
    why: str
    optional: bool = False


@dataclass(frozen=True)
class Plan:
    tier_key: str | None
    items: tuple[PlanItem, ...]
    available_later: tuple[AvailableLater, ...]

    @property
    def plannable(self) -> tuple[PlanItem, ...]:
        return tuple(item for item in self.items if item.status == "plannable")


def plan(
    catalog: Catalog,
    tier_key: str | None,
    choices: PlanChoices = NO_CHOICES,
    *,
    supported_families: Collection[str] | None = None,
) -> Plan:
    """The plan for ``tier_key`` with the solution's ``choices``. ``NotFoundError`` for a tier the catalog
    lacks. ``supported_families`` defaults to the families the writer has a schema for.

    A trigger applies when its ``context_key`` is among ``choices.true_context_keys`` and the tier is one of
    its ``tiers`` (every tier when it names none). A trigger with no ``context_key`` (a person decides) never
    applies here: nothing records that decision yet. An opt-in counts only for an asset the tier lists as
    optional. An asset already in the tier's core is never repeated, and one that a trigger plans keeps the
    trigger's reason."""
    supported = FAMILIES.keys() if supported_families is None else supported_families
    if tier_key is None:
        decider = catalog.tier_decider()
        return Plan(None, (_item(catalog, decider.spec.key, supported),) if decider else (), ())

    core = catalog.core_assets(tier_key)
    taken = set(core)
    items = [_item(catalog, key, supported) for key in core]

    triggered = _triggered(catalog, tier_key, choices, taken)
    taken.update(triggered)
    items += [
        _item(catalog, key, supported, "trigger", _REASON + "; ".join(labels))
        for key, labels in triggered.items()
    ]

    optional = catalog.optional_assets(tier_key)
    chosen = [key for key in optional if key in choices.opted_in and key not in taken]
    taken.update(chosen)
    items += [_item(catalog, key, supported, "opt_in", OPT_IN_REASON) for key in chosen]

    # A stable sort: the foundation first, every other asset in the order built above.
    items.sort(key=lambda item: not item.foundation)
    return Plan(tier_key, tuple(items), _available_later(catalog, tier_key, taken, set(optional)))


def profile_applies(catalog: Catalog, tier_key: str | None, choices: PlanChoices = NO_CHOICES) -> bool:
    """Does the solution's plan need the shared competitor profile (S13c)? Yes when the profile has
    competitors and a defined asset in the plan lists, in its ``required_context``, a context key that one of
    the profile's fields files its facts under. Data decides, not an asset's name. An asset the family can't
    draft yet still counts: the plan asks for it. No tier, or one the catalog lacks, needs nothing."""
    profile = catalog.competitors
    if tier_key is None or not profile.competitors or not any(t.key == tier_key for t in catalog.tiers.tiers):
        return False
    keys = profile.context_keys()
    return any(keys.intersection(item.required_context) for item in plan(catalog, tier_key, choices).items)


def _item(
    catalog: Catalog,
    key: str,
    supported: Collection[str],
    origin: PlanOrigin = "core",
    reason: str | None = None,
) -> PlanItem:
    asset = catalog.asset_types.get(key)
    if asset is None:
        return PlanItem(key, key, None, None, None, False, (), "not_defined", origin, reason)
    spec = asset.spec
    status: PlanStatus = "plannable" if spec.family in supported else "family_not_supported"
    return PlanItem(
        asset_key=key,
        name=spec.name,
        audience=spec.audience,
        family=spec.family,
        gate=spec.gate,
        foundation=spec.foundation,
        required_context=tuple(spec.required_context),
        status=status,
        origin=origin,
        reason=reason,
        primary_format=spec.primary_format,
    )


def _triggered(
    catalog: Catalog, tier_key: str, choices: PlanChoices, taken: Collection[str]
) -> dict[str, list[str]]:
    """The assets the applied triggers add, each with the labels of every trigger that names it, in catalog
    order. Assets in ``taken`` (the core) are left out."""
    added: dict[str, list[str]] = {}
    for trigger in catalog.triggers_for(tier_key):
        if trigger.context_key is None or trigger.context_key not in choices.true_context_keys:
            continue
        for key in trigger.assets:
            if key not in taken:
                labels = added.setdefault(key, [])
                if trigger.label not in labels:
                    labels.append(trigger.label)
    return added


def _available_later(
    catalog: Catalog, tier_key: str, planned: Collection[str], optional: Collection[str]
) -> tuple[AvailableLater, ...]:
    """Optional assets, then the tier's triggers, one entry per asset not already planned. An asset named
    more than once gets every reason."""
    reasons: dict[str, list[str]] = {}
    tier = catalog.tier(tier_key)
    for key in catalog.optional_assets(tier_key):
        reasons.setdefault(key, []).append(f"Optional at {tier.label}: a person opts in.")
    for trigger in catalog.triggers_for(tier_key):
        for key in trigger.assets:
            reasons.setdefault(key, []).append(f"When needed: {trigger.label}.")
    later: list[AvailableLater] = []
    for key, why in reasons.items():
        if key in planned:
            continue
        asset = catalog.asset_types.get(key)
        note = "" if asset is not None else " No asset type is defined for it yet."
        later.append(
            AvailableLater(key, asset.spec.name if asset else key, " ".join(why) + note, key in optional)
        )
    return tuple(later)
