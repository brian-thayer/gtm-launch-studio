"""The generation plan: which assets a solution's tier asks for and which of them can be drafted now
(S32, ADR-0005, ADR-0007). Pure: code decides what is planned, a person decides when to run it.

V1 plans a tier's **core** assets with inheritance, the foundation asset first and the rest in catalog order.
Optional and triggered assets are listed in ``available_later`` and never planned (they need an opt-in or a
trigger decision, which comes after the generate-first slice). With no tier set, only the asset that decides
the tier is planned: nothing else is planned before a person has set the tier.
"""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.drafting import FAMILIES

PlanStatus = Literal["plannable", "not_defined", "family_not_supported"]


@dataclass(frozen=True)
class PlanItem:
    """One asset the tier asks for. A ``not_defined`` item (its key is in ``tiers.yaml`` but has no asset type
    folder) knows only its key; a ``family_not_supported`` item's output family has no schema yet."""

    asset_key: str
    name: str
    audience: Literal["internal", "external"] | None
    family: str | None
    gate: str | None
    foundation: bool
    required_context: tuple[str, ...]
    status: PlanStatus


@dataclass(frozen=True)
class AvailableLater:
    """An optional or when-needed asset the tier lists. It exists, but V1 does not plan it."""

    asset_key: str
    name: str
    why: str


@dataclass(frozen=True)
class Plan:
    tier_key: str | None
    items: tuple[PlanItem, ...]
    available_later: tuple[AvailableLater, ...]

    @property
    def plannable(self) -> tuple[PlanItem, ...]:
        return tuple(item for item in self.items if item.status == "plannable")


def plan(
    catalog: Catalog, tier_key: str | None, *, supported_families: Collection[str] | None = None
) -> Plan:
    """The plan for ``tier_key``. ``NotFoundError`` for a tier the catalog lacks. ``supported_families``
    defaults to the families the writer has a schema for."""
    supported = FAMILIES.keys() if supported_families is None else supported_families
    if tier_key is None:
        decider = catalog.tier_decider()
        return Plan(None, (_item(catalog, decider.spec.key, supported),) if decider else (), ())
    keys = catalog.core_assets(tier_key)
    items = sorted((_item(catalog, key, supported) for key in keys), key=lambda item: not item.foundation)
    return Plan(tier_key, tuple(items), _available_later(catalog, tier_key, set(keys)))


def profile_applies(catalog: Catalog, tier_key: str | None) -> bool:
    """Does the tier's plan need the shared competitor profile (S13c)? Yes when the profile has competitors
    and a defined asset in the plan lists, in its ``required_context``, a context key that one of the
    profile's fields files its facts under. Data decides, not an asset's name. An asset the family can't
    draft yet still counts: the tier asks for it. No tier, or one the catalog lacks, needs nothing."""
    profile = catalog.competitors
    if tier_key is None or not profile.competitors or not any(t.key == tier_key for t in catalog.tiers.tiers):
        return False
    keys = profile.context_keys()
    return any(keys.intersection(item.required_context) for item in plan(catalog, tier_key).items)


def _item(catalog: Catalog, key: str, supported: Collection[str]) -> PlanItem:
    asset = catalog.asset_types.get(key)
    if asset is None:
        return PlanItem(key, key, None, None, None, False, (), "not_defined")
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
    )


def _available_later(catalog: Catalog, tier_key: str, planned: set[str]) -> tuple[AvailableLater, ...]:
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
        later.append(AvailableLater(key, asset.spec.name if asset else key, " ".join(why) + note))
    return tuple(later)
