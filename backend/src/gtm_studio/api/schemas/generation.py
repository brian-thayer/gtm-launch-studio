"""Request and response models for the plan, the jobs and the drafts (S32). A draft carries its review (S36):
its state, and who decided last and when (ADR-0010)."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from gtm_studio.api.schemas.freshness import FreshnessSummaryResponse
from gtm_studio.api.schemas.reviews import PersonResponse, RoleRefResponse
from gtm_studio.catalog.families import format_label
from gtm_studio.domain.drafting import TierRecommendation
from gtm_studio.domain.jobs import JobStatus, JobView
from gtm_studio.domain.planner import Plan, PlanOrigin, PlanStatus
from gtm_studio.domain.review import ReviewState
from gtm_studio.render.registry import renderable_formats
from gtm_studio.services.drafts import AssetDetail, AssetSummary

Audience = Literal["internal", "external"]
AssetKey = Annotated[str, Field(min_length=1, max_length=100)]


class _FromDomain(BaseModel):
    """Built from the domain dataclass of the same shape."""

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------- plan
class PlanItemResponse(_FromDomain):
    asset_key: str
    name: str
    audience: Audience | None
    family: str | None
    gate: str | None
    foundation: bool
    required_context: list[str]
    status: PlanStatus
    origin: PlanOrigin  # core, planned by an applied trigger, or opted into by a person
    reason: str | None  # why a trigger or an opt-in planned it ("Planned because: ..."); None for core
    primary_format: str | None = Field(
        description="The file the asset is meant to be, such as `pptx`. Null for an asset type that is not "
        "defined yet."
    )

    @computed_field(  # type: ignore[prop-decorator]
        description="`primary_format` as a person reads it, with its extension: `PowerPoint (.pptx)`."
    )
    @property
    def primary_format_label(self) -> str | None:
        return format_label(self.primary_format)


class AvailableLaterResponse(_FromDomain):
    asset_key: str
    name: str
    why: str
    optional: bool  # a person can opt into it (a when-needed asset is planned by its fact instead)


class PlanResponse(_FromDomain):
    """What the solution's tier asks for, plus the assets its facts and opt-ins add. With no tier, only the
    asset that recommends one."""

    tier_key: str | None
    items: list[PlanItemResponse]
    available_later: list[AvailableLaterResponse]
    to_draft: int = Field(
        description="How many drafts a plain Generate (no asset named) would queue now: the plannable assets "
        "that have no draft yet. Each is one model call. 0 when no tier is set."
    )

    @classmethod
    def from_plan(cls, plan: Plan, *, to_draft: int) -> "PlanResponse":
        return cls.model_validate(
            {
                "tier_key": plan.tier_key,
                "items": plan.items,
                "available_later": plan.available_later,
                "to_draft": to_draft,
            }
        )


# ---------------------------------------------------------------------------- jobs
class GenerateRequest(BaseModel):
    asset_keys: list[AssetKey] | None = Field(
        default=None,
        max_length=50,
        description="The assets to draft, again if they already have a draft. Omit to draft only the assets "
        "the tier plans that have no draft yet.",
    )
    regenerate: bool = Field(default=False, description="Queue new drafts even if these were already queued.")


class JobResponse(BaseModel):
    id: str
    solution_id: str
    asset_key: str
    status: JobStatus
    attempts: int
    error: str | None
    snapshot_id: str
    tier_key: str | None
    asset_version_id: str | None  # the draft, once the job has succeeded
    version: int | None
    created_by_user_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def from_view(cls, job: JobView) -> "JobResponse":
        version = job.progress.get("version")
        return cls(
            id=job.id,
            solution_id=job.solution_id,
            asset_key=job.asset_key,
            status=job.status,
            attempts=job.attempts,
            error=job.error,
            snapshot_id=str(job.payload.get("snapshot_id", "")),
            tier_key=job.payload.get("tier_key"),
            asset_version_id=job.progress.get("asset_version_id"),
            version=version if isinstance(version, int) else None,
            created_by_user_id=job.created_by_user_id,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )


class GenerateResponse(BaseModel):
    jobs: list[JobResponse]


# -------------------------------------------------------------------------- drafts
class ChecksResponse(_FromDomain):
    grounding_ok: bool
    unknown_ids: int
    uncited_claims: int
    brand_hard: int
    brand_soft: int
    tier_ok: bool | None


class WrittenByResponse(_FromDomain):
    kind: Literal["mock", "model"] = Field(
        description="`mock`: placeholder text from the mock model. `model`: a real model wrote it."
    )
    label: str = Field(description="The model's name (an account ID in an ARN is masked), or `mock`.")


class VersionSummaryResponse(_FromDomain):
    id: str
    version: int
    created_at: datetime
    tier_key: str | None
    created_by_user_id: str | None
    freshness: FreshnessSummaryResponse = Field(
        description="Whether what the draft was written from has changed in a way that touches it, and how "
        "much. Advice: it starts nothing."
    )
    checks: ChecksResponse
    missing_inputs: int
    review_state: ReviewState = Field(description="Where this version stands with its reviewers.")
    reviewed_by: PersonResponse | None = Field(description="Who decided last. Null until someone has.")
    reviewed_at: datetime | None
    written_by: WrittenByResponse | None = Field(
        description="Who wrote this version: the mock (placeholder text) or a named model. Null when no "
        "model call was logged for it."
    )


class AssetSummaryResponse(_FromDomain):
    asset_key: str
    name: str
    audience: Audience | None
    latest: VersionSummaryResponse
    version_count: int
    tier_recommendation: TierRecommendation | None
    formats: list[str]  # the spec's formats, primary first
    primary_format: str | None
    primary_format_label: str | None = Field(
        description="`primary_format` as a person reads it, with its extension: `PowerPoint (.pptx)`. Null "
        "when the catalog no longer defines the asset type."
    )
    format_labels: dict[str, str] = Field(
        description="Each of `formats` as a person reads it, so a screen keeps no list of file types."
    )
    renderable_formats: list[str]  # the ones of `formats` that can be downloaded now (S39; S40 adds more)
    review_state: ReviewState = Field(
        description="The latest version's state: approval belongs to one version."
    )
    reviewed_by: PersonResponse | None = Field(description="Who decided last on the latest version.")
    reviewed_at: datetime | None
    written_by: WrittenByResponse | None = Field(description="Who wrote the latest version.")
    approver_roles: list[RoleRefResponse] = Field(
        description="The roles that may review this asset: a person who holds any one of them can. Empty "
        "when the catalog no longer defines the asset type."
    )
    can_review: bool = Field(
        description="True when the signed-in person holds one of the approver roles and has a decision open "
        "on the latest draft: it is ready for review (approve or ask for changes) or approved (reopen). It "
        "does not look at jobs: a draft being redrafted is still refused (409) when decided on."
    )

    @classmethod
    def from_summary(cls, summary: AssetSummary) -> "AssetSummaryResponse":
        formats = sorted(summary.formats, key=lambda fmt: fmt != summary.primary_format)  # stable
        return cls.model_validate(
            {
                **{name: getattr(summary, name) for name in cls.model_fields if hasattr(summary, name)},
                "formats": formats,
                "primary_format_label": format_label(summary.primary_format),
                "format_labels": {fmt: format_label(fmt) or fmt for fmt in formats},
                "renderable_formats": renderable_formats(summary.family, formats),
            }
        )


class AssetDetailResponse(BaseModel):
    asset: AssetSummaryResponse
    rendered_md: str
    content: dict[str, Any]  # the structured draft: every claim with its fact_ids
    manifest: list[list[str]]  # [fact id, value hash] of each cited fact
    checks: dict[str, Any]
    missing_inputs: list[str]
    snapshot_hash: str
    catalog_version_hash: str
    older_versions: list[VersionSummaryResponse]

    @classmethod
    def from_detail(cls, detail: AssetDetail) -> "AssetDetailResponse":
        latest = detail.latest
        return cls(
            asset=AssetSummaryResponse.from_summary(detail.summary),
            rendered_md=latest.rendered_md,
            content=latest.content,
            manifest=latest.manifest,
            checks=latest.checks,
            missing_inputs=latest.missing_inputs,
            snapshot_hash=latest.snapshot_hash,
            catalog_version_hash=latest.catalog_version_hash,
            older_versions=[VersionSummaryResponse.model_validate(v) for v in detail.older],
        )


def summaries(items: list[AssetSummary]) -> list[AssetSummaryResponse]:
    return [AssetSummaryResponse.from_summary(item) for item in items]
