"""Request and response models for freshness: how out of date a draft is, and keeping, deferring and import
impact (S37, ADR-0010). The values in a change are the ones people supplied: they are shown, never audited."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm_studio.api.schemas.reviews import PersonResponse
from gtm_studio.domain.freshness import AddedFact, FactDelta, FreshnessSummary, Severity
from gtm_studio.domain.review import ReviewState
from gtm_studio.services.freshness import (
    FreshnessAction,
    SolutionImpact,
    VersionFreshness,
)

SeverityName = Severity


class FreshnessSummaryResponse(BaseModel):
    """Whether a draft is stale, how severe, and how many of the facts it cited changed or left. Advice only:
    it never starts a draft."""

    model_config = ConfigDict(from_attributes=True)

    stale: bool = Field(
        description="True when a fact the draft cited changed or was removed, a fact its asset type asks for "
        "was added, or the tier changed, and nobody has kept it as it is."
    )
    severity: SeverityName | None = Field(description="Null for a fresh draft.")
    changed_count: int = Field(description="Cited facts that changed or were removed.")
    cited_total: int = Field(description="Facts the draft cited.")
    deferred: bool = Field(
        description="True while a person's choice to wait holds: it lapses when another change arrives."
    )

    @classmethod
    def from_summary(cls, summary: FreshnessSummary) -> "FreshnessSummaryResponse":
        return cls.model_validate(summary)


class FreshnessFactChangeResponse(BaseModel):
    """One cited fact that changed or was removed, and who did it."""

    keypath: str
    label: str
    kind: Literal["changed", "removed"]
    old: str | None = Field(description="The value the draft was measured against.")
    new: str | None = Field(description="The value now. Null for a removed fact.")
    change_ratio: float = Field(description="How different the text is: 0 the same, 1 nothing in common.")
    changed_by: PersonResponse | None = Field(description="Null when no person supplied it.")
    import_id: str | None = Field(description="The Aha! import that wrote it, when one did.")
    at: datetime | None

    @classmethod
    def from_delta(
        cls, delta: FactDelta, kind: Literal["changed", "removed"], names: dict[str, str]
    ) -> "FreshnessFactChangeResponse":
        user = delta.origin.user_id
        return cls(
            keypath=delta.change.keypath,
            label=delta.change.label,
            kind=kind,
            old=delta.change.old,
            new=delta.change.new,
            change_ratio=delta.change.change_ratio,
            changed_by=PersonResponse(id=user, display_name=names.get(user, "")) if user else None,
            import_id=delta.origin.import_id,
            at=delta.origin.at,
        )


class AddedFactResponse(BaseModel):
    """A fact the asset type asks for that the draft didn't have."""

    keypath: str
    label: str
    context_key: str
    added_by: PersonResponse | None
    import_id: str | None
    at: datetime | None

    @classmethod
    def from_added(cls, added: AddedFact, names: dict[str, str]) -> "AddedFactResponse":
        user = added.origin.user_id
        return cls(
            keypath=added.keypath,
            label=added.label,
            context_key=added.context_key,
            added_by=PersonResponse(id=user, display_name=names.get(user, "")) if user else None,
            import_id=added.origin.import_id,
            at=added.origin.at,
        )


class FreshnessActionResponse(BaseModel):
    """A keep or a deferral, naming the person behind it."""

    kind: Literal["keep", "defer"]
    reason: str
    by: PersonResponse
    at: datetime

    @classmethod
    def from_action(cls, action: FreshnessAction) -> "FreshnessActionResponse":
        return cls(
            kind=action.kind,
            reason=action.reason,
            by=PersonResponse(id=action.by_user_id, display_name=action.by_name),
            at=action.at,
        )


class FreshnessResponse(FreshnessSummaryResponse):
    """The full freshness of one draft version."""

    version_id: str
    solution_id: str
    asset_key: str
    version: int
    is_latest: bool = Field(description="Only the newest version of an asset can be kept or deferred.")
    stale_since: datetime | None = Field(description="When the earliest change that makes it stale was made.")
    tier_changed: bool
    fingerprint: str = Field(
        description="The same for the same set of changes: a deferral holds while it is."
    )
    changed: list[FreshnessFactChangeResponse]
    removed: list[FreshnessFactChangeResponse]
    added_required: list[AddedFactResponse]
    can_keep: bool = Field(
        description="True when the signed-in person holds an approver role for the asset and the newest "
        "draft is stale."
    )
    history: list[FreshnessActionResponse] = Field(description="Every keep and deferral, oldest first.")

    @classmethod
    def from_version(cls, found: VersionFreshness) -> "FreshnessResponse":
        fresh = found.measured.freshness
        names = dict(found.names)
        return cls(
            stale=fresh.stale,
            severity=fresh.severity,
            changed_count=fresh.changed_count,
            cited_total=fresh.cited_total,
            deferred=found.measured.deferred,
            version_id=found.version_id,
            solution_id=found.solution_id,
            asset_key=found.asset_key,
            version=found.version,
            is_latest=found.is_latest,
            stale_since=fresh.stale_since,
            tier_changed=fresh.tier_changed,
            fingerprint=fresh.fingerprint,
            changed=[FreshnessFactChangeResponse.from_delta(d, "changed", names) for d in fresh.changed],
            removed=[FreshnessFactChangeResponse.from_delta(d, "removed", names) for d in fresh.removed],
            added_required=[AddedFactResponse.from_added(a, names) for a in fresh.added_required],
            can_keep=found.can_keep,
            history=[FreshnessActionResponse.from_action(a) for a in found.history],
        )


class KeepRequest(BaseModel):
    reason: str | None = Field(
        default=None,
        max_length=10_000,
        description="Required: say why the draft is still right. Stored with the keep, never in the audit "
        "trail.",
    )


class DeferRequest(BaseModel):
    reason: str | None = Field(
        default=None,
        max_length=10_000,
        description="Optional: why you are waiting. Stored with the deferral, never in the audit trail.",
    )


class ImpactAssetResponse(BaseModel):
    asset_key: str
    severity: SeverityName = Field(description="The draft's severity now, over all its changes.")
    changed_facts: list[str] = Field(description="Keypaths of the facts this import changed that touch it.")
    review_state: ReviewState
    deferred: bool


class SolutionImpactResponse(BaseModel):
    """The assets of one solution that an import made stale."""

    solution_id: str
    solution_name: str
    assets: list[ImpactAssetResponse]

    @classmethod
    def from_impact(cls, impact: SolutionImpact) -> "SolutionImpactResponse":
        return cls(
            solution_id=impact.solution_id,
            solution_name=impact.solution_name,
            assets=[
                ImpactAssetResponse(
                    asset_key=a.asset_key,
                    severity=a.severity,
                    changed_facts=list(a.changed_facts),
                    review_state=a.review_state,
                    deferred=a.deferred,
                )
                for a in impact.assets
            ],
        )
