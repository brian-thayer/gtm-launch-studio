"""Reading a solution's stored drafts for the viewer (S32, ADR-0007). Read-only.

Each version carries its review (S36): ready for review, approved or changes requested, with who decided and
when. ``freshness`` (S37) says whether what a version was written from has changed in a way that touches it,
how severe, and whether a person chose to wait. Both are advice and never enqueue anything (invariant 2).

An asset also says who may review it (``approver_roles``, with labels) and whether the person asking has a
decision open on it (``can_review``, S38b), so the viewer never compares roles itself.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import ValidationError

from gtm_studio.domain.asset import AssetVersionView, ChecksSummary, summarize_checks
from gtm_studio.domain.drafting import TierRecommendation
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.freshness import FreshnessSummary
from gtm_studio.domain.identity import Actor, can_approve
from gtm_studio.domain.llm import WrittenBy, written_by
from gtm_studio.domain.readiness import RoleRef
from gtm_studio.domain.review import (
    DECISIONS_OPEN_TO_A_REVIEWER,
    PersonRef,
    ReviewStamp,
    ReviewState,
)
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.directory import role_labels_by_key
from gtm_studio.services.freshness import FreshnessService, Measured
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.reviews import review_stamps


@dataclass(frozen=True)
class VersionSummary:
    id: str
    version: int
    created_at: datetime
    tier_key: str | None
    created_by_user_id: str | None
    freshness: FreshnessSummary
    checks: ChecksSummary
    missing_inputs: int
    review: ReviewStamp = field(default_factory=ReviewStamp)
    # Who wrote it (S46e): the mock or a named model; None when no call was logged for it.
    written_by: WrittenBy | None = None

    @property
    def review_state(self) -> ReviewState:
        return self.review.state

    @property
    def reviewed_by(self) -> PersonRef | None:
        return self.review.reviewed_by

    @property
    def reviewed_at(self) -> datetime | None:
        return self.review.reviewed_at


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
    approver_roles: tuple[
        RoleRef, ...
    ] = ()  # who may review it: any one of them (empty if no longer defined)
    can_review: bool = False  # the actor holds one of those roles and a decision is open on the latest draft

    @property
    def review_state(self) -> ReviewState:
        """The latest version's review: what the asset is, as far as its reviewers are concerned."""
        return self.latest.review_state

    @property
    def written_by(self) -> WrittenBy | None:
        return self.latest.written_by

    @property
    def reviewed_by(self) -> PersonRef | None:
        return self.latest.reviewed_by

    @property
    def reviewed_at(self) -> datetime | None:
        return self.latest.reviewed_at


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
    review: ReviewStamp = field(default_factory=ReviewStamp)  # the version's review, for the file's banner


class DraftService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        freshness: FreshnessService,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._freshness = freshness

    def list_assets(self, solution_id: str, actor: Actor | None = None) -> list[AssetSummary]:
        """Each asset that has a draft, by asset type key. ``NotFoundError`` for an unknown solution.
        ``actor`` is who is asking, only so each asset can say whether they may review it (``can_review``);
        reading needs no actor (launches are open), and without one nothing is reviewable."""
        read = self._read(solution_id)
        grouped: dict[str, list[AssetVersionView]] = {}
        for version in read.versions:
            grouped.setdefault(version.asset_type_key, []).append(version)
        return [self._summary(group, read, actor) for group in grouped.values()]

    def get_asset(self, solution_id: str, asset_key: str, actor: Actor | None = None) -> AssetDetail:
        """The latest draft in full and the older versions' summaries. ``NotFoundError`` when the solution
        has no draft of that asset. ``actor`` is as in ``list_assets``."""
        read = self._read(solution_id)
        group = [version for version in read.versions if version.asset_type_key == asset_key]
        if not group:
            raise NotFoundError("no draft of this asset yet")
        return AssetDetail(
            summary=self._summary(group, read, actor),
            latest=group[-1],
            older=[_version_summary(version, read) for version in reversed(group[:-1])],
        )

    def get_version(self, version_id: str) -> RenderableVersion:
        """One stored version with what a renderer needs from the catalog. ``NotFoundError`` for an unknown
        ID."""
        with self._uow_factory() as uow:
            version = uow.assets.get_version(version_id)
            if version is None:
                raise NotFoundError("no such draft")
            stamp = review_stamps(uow, [version.id])[version.id]
        catalog = self._catalog.current
        asset = catalog.asset_types.get(version.asset_type_key)
        return RenderableVersion(
            version=version,
            name=asset.spec.name if asset else version.asset_type_key,
            family=asset.spec.family if asset else None,
            formats=list(asset.spec.formats) if asset else [],
            tier_labels={tier.key: tier.label for tier in catalog.tiers.tiers},
            max_slides=(asset.spec.length or {}).get("max_slides") if asset else None,
            review=stamp,
        )

    def _read(self, solution_id: str) -> "_Read":
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            versions = uow.assets.list_versions(solution_id)
            stamps = review_stamps(uow, [version.id for version in versions])
            labels = role_labels_by_key(uow)
            calls = uow.llm_calls.describe({v.llm_call_id for v in versions if v.llm_call_id})
        # Measured against the context as it is now, with the shared competitor profile in it when the
        # solution's plan needs it: editing the profile changes a draft that cited it.
        authors = {
            v.id: written_by(calls[v.llm_call_id].model) if v.llm_call_id in calls else None for v in versions
        }
        return _Read(versions, self._freshness.for_versions(versions), stamps, labels, authors)

    def _summary(self, group: list[AssetVersionView], read: "_Read", actor: Actor | None) -> AssetSummary:
        latest = group[-1]
        catalog = self._catalog.current
        asset = catalog.asset_types.get(latest.asset_type_key)
        roles = catalog.approver_roles_for(latest.asset_type_key) if asset else []
        summary = _version_summary(latest, read)
        return AssetSummary(
            asset_key=latest.asset_type_key,
            name=asset.spec.name if asset else latest.asset_type_key,
            audience=asset.spec.audience if asset else None,
            latest=summary,
            version_count=len(group),
            tier_recommendation=_recommendation(latest) if asset and asset.spec.decides == "tier" else None,
            family=asset.spec.family if asset else None,
            formats=list(asset.spec.formats) if asset else [],
            primary_format=asset.spec.primary_format if asset else None,
            approver_roles=tuple(RoleRef(role, read.labels.get(role, role)) for role in roles),
            can_review=actor is not None
            and can_approve(actor, roles)
            and summary.review_state in DECISIONS_OPEN_TO_A_REVIEWER,
        )


@dataclass(frozen=True)
class _Read:
    """What one read of a solution's drafts found: every version, each version's freshness and review, and the
    roles' labels."""

    versions: list[AssetVersionView]
    measured: dict[str, Measured]
    stamps: dict[str, ReviewStamp]
    labels: dict[str, str]
    authors: dict[str, WrittenBy | None]


def _version_summary(version: AssetVersionView, read: _Read) -> VersionSummary:
    measured = read.measured.get(version.id)
    return VersionSummary(
        id=version.id,
        version=version.version,
        created_at=version.created_at,
        tier_key=version.tier_key,
        created_by_user_id=version.created_by_user_id,
        freshness=measured.summary if measured else FreshnessSummary.unmeasured(),
        checks=summarize_checks(version.checks),
        missing_inputs=len(version.missing_inputs),
        review=read.stamps.get(version.id, ReviewStamp()),
        written_by=read.authors.get(version.id),
    )


def _recommendation(version: AssetVersionView) -> TierRecommendation | None:
    try:
        return TierRecommendation.model_validate(version.content)
    except ValidationError:  # a draft stored under an older schema: the Markdown is still there
        return None
