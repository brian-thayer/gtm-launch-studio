"""Gathering a solution's asset pack (S43): the latest draft of each asset, what the plan asks for that has no
draft, and each draft's provenance. Read-only, so no audit row, and it starts nothing (invariant 2).

The files themselves are made by ``render.pack`` from what this returns: a service never imports a renderer.
Each file says whether its draft is stale (S37) and carries its version's review (S36): "Draft, not approved",
"Changes requested" or "Approved by ...".
"""

from collections.abc import Callable
from datetime import datetime

from gtm_studio.domain.asset import AssetVersionView, summarize_checks
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.freshness import FreshnessSummary
from gtm_studio.domain.pack import (
    FAMILY_NOT_SUPPORTED,
    NOT_DEFINED,
    NOT_DRAFTED,
    TYPE_DROPPED,
    PackAsset,
    PackContents,
    PackMissing,
)
from gtm_studio.domain.planner import PlanItem
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.freshness import FreshnessService
from gtm_studio.services.jobs import JobService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.reviews import review_stamps

_WHY_NOT_PLANNED = {"not_defined": NOT_DEFINED, "family_not_supported": FAMILY_NOT_SUPPORTED}


class PackService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        jobs: JobService,
        freshness: FreshnessService,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._jobs = jobs
        self._freshness = freshness
        self._clock = clock

    def gather(self, solution_id: str) -> PackContents:
        """The pack's contents: each asset's latest draft (planned assets in plan order, then any other
        drafted asset by key), and the planned assets that have no file, with the reason. ``NotFoundError``
        for an unknown solution or no catalog; ``ConflictError`` when the solution's tier is no longer in the
        loaded catalog (the plan cannot be made)."""
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
        plan = self._jobs.plan_for(solution_id)
        with self._uow_factory() as uow:
            versions = uow.assets.list_versions(solution_id)
            latest: dict[str, AssetVersionView] = {}
            for version in versions:  # by key then version, so the last one seen is the newest
                latest[version.asset_type_key] = version
            calls = uow.llm_calls.describe({v.llm_call_id for v in latest.values() if v.llm_call_id})
            stamps = review_stamps(uow, [v.id for v in latest.values()])
        measured = self._freshness.for_versions(list(latest.values()))

        catalog = self._catalog.current
        tier_labels = {tier.key: tier.label for tier in catalog.tiers.tiers}
        order = [item.asset_key for item in plan.items if item.asset_key in latest]
        order += sorted(key for key in latest if key not in order)

        assets: list[PackAsset] = []
        missing: list[PackMissing] = []
        for key in order:
            version = latest[key]
            asset = catalog.asset_types.get(key)
            if asset is None:
                missing.append(PackMissing(key, key, None, None, TYPE_DROPPED))
                continue
            spec = asset.spec
            call = calls.get(version.llm_call_id) if version.llm_call_id else None
            assets.append(
                PackAsset(
                    asset_key=key,
                    name=spec.name,
                    audience=spec.audience,
                    gate=spec.gate,
                    family=spec.family,
                    formats=tuple(sorted(spec.formats, key=lambda fmt: fmt != spec.primary_format)),
                    primary_format=spec.primary_format,
                    max_slides=(spec.length or {}).get("max_slides"),
                    tier_label=tier_labels.get(version.tier_key) if version.tier_key else None,
                    version=version,
                    checks=summarize_checks(version.checks),
                    freshness=(
                        m.summary if (m := measured.get(version.id)) else FreshnessSummary.unmeasured()
                    ),
                    model=call.model if call else None,
                    prompt_hash=call.prompt_hash if call else None,
                    review=stamps[version.id],
                )
            )
        missing += [_missing(item) for item in plan.items if item.asset_key not in latest]
        return PackContents(
            solution_id=solution.id,
            solution_name=solution.name,
            tier_key=solution.tier_key,
            tier_label=tier_labels.get(solution.tier_key) if solution.tier_key else None,
            catalog_version_hash=catalog.version_hash,
            tier_labels=tier_labels,
            generated_at=self._clock(),
            assets=tuple(assets),
            missing=tuple(missing),
        )


def _missing(item: PlanItem) -> PackMissing:
    reason = NOT_DRAFTED if item.status == "plannable" else _WHY_NOT_PLANNED[item.status]
    return PackMissing(item.asset_key, item.name, item.audience, item.gate, reason)
