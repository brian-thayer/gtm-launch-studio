"""The plan, the generate action, the jobs and the drafts: ``/api/solutions/{id}/plan``, ``/generate``,
``/jobs``, ``/assets`` and ``/api/jobs/{id}``. What a solution's tier asks for, the explicit action that
queues the drafts, and the drafts themselves.

Routers only map. ``POST generate`` is the one place generation starts (invariant 2): a person with
``asset:generate`` asks, jobs are queued and audited, and the worker drafts them. Reading a plan, a job or a
draft starts nothing, and neither does a change of context (a draft's ``freshness`` is only advice).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, status

from gtm_studio.api.deps import DraftServiceDep, JobServiceDep
from gtm_studio.api.schemas.generation import (
    AssetDetailResponse,
    AssetKey,
    AssetSummaryResponse,
    GenerateRequest,
    GenerateResponse,
    JobResponse,
    PlanResponse,
    summaries,
)
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission

router = APIRouter(tags=["generation"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
Generator = Annotated[Actor, Depends(require(Permission.ASSET_GENERATE))]
SolutionId = Annotated[str, Path(max_length=36)]
NO_SOLUTION: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such solution, or no catalog is loaded."}
}
TIER_GONE: dict[int | str, dict[str, Any]] = {
    **NO_SOLUTION,
    409: {"description": "The solution's tier is no longer in the loaded catalog: set it again."},
}


@router.get("/solutions/{solution_id}/plan", response_model=PlanResponse, responses=TIER_GONE)
def get_plan(solution_id: SolutionId, actor: Reader, jobs: JobServiceDep) -> PlanResponse:
    """The assets the solution's tier asks for, and which can be drafted now. With no tier set, only the asset
    that recommends one. An applied trigger adds its assets and an opted-in optional asset joins them, each
    with its reason. The other optional and when-needed assets are listed as available later."""
    plan = jobs.plan_for(solution_id)
    return PlanResponse.from_plan(plan, to_draft=jobs.undrafted_count(solution_id, plan))


@router.post(
    "/solutions/{solution_id}/generate",
    response_model=GenerateResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"description": "No such solution, or no catalog is loaded."},
        409: {"description": "The tier is not set, the solution has no context, or two requests met."},
        422: {"description": "An asset in the request cannot be drafted."},
    },
)
def generate(
    solution_id: SolutionId, body: GenerateRequest, actor: Generator, jobs: JobServiceDep
) -> GenerateResponse:
    """Queue one drafting job per asset. With no `asset_keys` that is every planned asset that has no draft
    yet, so a tier change drafts only what the new tier adds, and the answer has no jobs when nothing is new.
    Naming assets drafts them again. Asking again for work already queued returns those jobs; `regenerate`
    queues new ones. The worker runs them, and `GET .../jobs` shows their progress."""
    queued = jobs.enqueue_generation(actor, solution_id, body.asset_keys, regenerate=body.regenerate)
    return GenerateResponse(jobs=[JobResponse.from_view(job) for job in queued])


@router.get("/solutions/{solution_id}/jobs", response_model=list[JobResponse], responses=NO_SOLUTION)
def list_jobs(solution_id: SolutionId, actor: Reader, jobs: JobServiceDep) -> list[JobResponse]:
    """The newest job of each asset, newest first."""
    return [JobResponse.from_view(job) for job in jobs.latest_jobs(solution_id)]


@router.get("/jobs/{job_id}", response_model=JobResponse, responses={404: {"description": "No such job."}})
def get_job(job_id: Annotated[str, Path(max_length=36)], actor: Reader, jobs: JobServiceDep) -> JobResponse:
    return JobResponse.from_view(jobs.get(job_id))


@router.get(
    "/solutions/{solution_id}/assets", response_model=list[AssetSummaryResponse], responses=NO_SOLUTION
)
def list_assets(
    solution_id: SolutionId, actor: Reader, drafts: DraftServiceDep
) -> list[AssetSummaryResponse]:
    """Each asset with a draft: its latest version's checks, whether the context changed since, and for the
    tier recommendation the recommendation itself. Each carries its review state: a draft nobody has approved
    is "Draft, not approved". It also names who may review it (`approver_roles`) and says whether the
    signed-in person may now (`can_review`)."""
    return summaries(drafts.list_assets(solution_id, actor))


@router.get(
    "/solutions/{solution_id}/assets/{asset_key}",
    response_model=AssetDetailResponse,
    responses={404: {"description": "No such solution, or no draft of that asset yet."}},
)
def get_asset(
    solution_id: SolutionId, asset_key: Annotated[AssetKey, Path()], actor: Reader, drafts: DraftServiceDep
) -> AssetDetailResponse:
    """The latest draft in full (Markdown, structured claims with their fact IDs, manifest, checks and missing
    inputs) and a summary of each older version. `asset.can_review` and `asset.approver_roles` say whether
    the signed-in person may decide on it and who may."""
    return AssetDetailResponse.from_detail(drafts.get_asset(solution_id, asset_key, actor))
