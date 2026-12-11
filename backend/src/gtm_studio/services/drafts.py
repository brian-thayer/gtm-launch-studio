"""Reading a solution's stored drafts for the viewer (S32, ADR-0007). Read-only.

Every version is a draft that nobody has reviewed: V1 has no approval (S36), so nothing here says otherwise.
``context_changed`` is a hint that the solution's facts differ from the ones a version was drafted from. It
never enqueues anything (invariant 2).
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import ValidationError

from gtm_studio.domain.asset import AssetVersionView, ChecksSummary, summarize_checks
from gtm_studio.domain.drafting import TierRecommendation
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWorkFactory


@dataclass(frozen=True)
class VersionSummary:
    id: str
    version: int
    created_at: datetime
    tier_key: str | None
    created_by_user_id: str | None
    context_changed: bool
    checks: ChecksSummary
    missing_inputs: int


@dataclass(frozen=True)
class AssetSummary:
    asset_key: str
    name: str
    audience: Literal["internal", "external"] | None  # None when the catalog no longer defines the type
    latest: VersionSummary
    version_count: int
    tier_recommendation: TierRecommendation | None  # only for the asset that decides the tier
    family: str | None = None  # None when the catalog no longer defines the type
    formats: list[str] = field(default_factory=list[str])  # the spec's, in its order
    primary_format: str | None = None


@dataclass(frozen=True)
class AssetDetail:
    summary: AssetSummary
    latest: AssetVersionView
    older: list[VersionSummary]  # newest first


@dataclass(frozen=True)
class RenderableVersion:
    version: AssetVersionView
    name: str
    family: str | None  # None when the catalog no longer defines the type
    formats: list[str]
    tier_labels: dict[str, str]
    max_slides: int | None = None  # the asset type's ``length.max_slides``, for the PPTX renderer's warning


class DraftService:
    def __init__(
        self, uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._context = context

    def list_assets(self, solution_id: str, *, actor: Actor | None = None) -> list[AssetSummary]:
        """Each asset that has a draft, by asset type key. ``NotFoundError`` for an unknown solution, and for
        one in a launch ``actor`` isn't a member of (``actor=None`` skips that check: it is for internal
        callers, never for a request)."""
        versions, current = self._read(solution_id, actor)
        grouped: dict[str, list[AssetVersionView]] = {}
        for version in versions:
            grouped.setdefault(version.asset_type_key, []).append(version)
        return [self._summary(group, current) for group in grouped.values()]

    def get_asset(self, solution_id: str, asset_key: str, *, actor: Actor | None = None) -> AssetDetail:
        """The latest draft in full and the older versions' summaries. ``NotFoundError`` when the solution
        has no draft of that asset, or ``actor`` may not see the solution."""
        versions, current = self._read(solution_id, actor)
        group = [version for version in versions if version.asset_type_key == asset_key]
        if not group:
            raise NotFoundError("no draft of this asset yet")
        return AssetDetail(
            summary=self._summary(group, current),
            latest=group[-1],
            older=[_version_summary(version, current) for version in reversed(group[:-1])],
        )

    def get_version(self, version_id: str, *, actor: Actor | None = None) -> RenderableVersion:
        """One stored version with what a renderer needs from the catalog. ``NotFoundError`` for an unknown
        ID, and for a draft of a solution ``actor`` may not see."""
        with self._uow_factory() as uow:
            version = uow.assets.get_version(version_id)
            if version is None:
                raise NotFoundError("no such draft")
            solution = uow.solutions.get(version.solution_id)
            if solution is not None:
                try:
                    LaunchAccess.require(uow, actor, solution)
                except NotFoundError:
                    raise NotFoundError("no such draft") from None
        catalog = self._catalog.current
        asset = catalog.asset_types.get(version.asset_type_key)
        return RenderableVersion(
            version=version,
            name=asset.spec.name if asset else version.asset_type_key,
            family=asset.spec.family if asset else None,
            formats=list(asset.spec.formats) if asset else [],
            tier_labels={tier.key: tier.label for tier in catalog.tiers.tiers},
            max_slides=(asset.spec.length or {}).get("max_slides") if asset else None,
        )

    def _read(self, solution_id: str, actor: Actor | None) -> tuple[list[AssetVersionView], str]:
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            LaunchAccess.require(uow, actor, solution)
            versions = uow.assets.list_versions(solution_id)
        # With the shared competitor profile in it, when the solution's plan needs it: editing the profile
        # is changed context.
        return versions, self._context.current_snapshot_hash(solution_id)

    def _summary(self, group: list[AssetVersionView], current_hash: str) -> AssetSummary:
        latest = group[-1]
        asset = self._catalog.current.asset_types.get(latest.asset_type_key)
        return AssetSummary(
            asset_key=latest.asset_type_key,
            name=asset.spec.name if asset else latest.asset_type_key,
            audience=asset.spec.audience if asset else None,
            latest=_version_summary(latest, current_hash),
            version_count=len(group),
            tier_recommendation=_recommendation(latest) if asset and asset.spec.decides == "tier" else None,
            family=asset.spec.family if asset else None,
            formats=list(asset.spec.formats) if asset else [],
            primary_format=asset.spec.primary_format if asset else None,
        )


def _version_summary(version: AssetVersionView, current_hash: str) -> VersionSummary:
    return VersionSummary(
        id=version.id,
        version=version.version,
        created_at=version.created_at,
        tier_key=version.tier_key,
        created_by_user_id=version.created_by_user_id,
        context_changed=version.snapshot_hash != current_hash,
        checks=summarize_checks(version.checks),
        missing_inputs=len(version.missing_inputs),
    )


def _recommendation(version: AssetVersionView) -> TierRecommendation | None:
    try:
        return TierRecommendation.model_validate(version.content)
    except ValidationError:  # a draft stored under an older schema: the Markdown is still there
        return None
