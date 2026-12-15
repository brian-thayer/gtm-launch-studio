"""Freshness: how out of date a draft is, keeping it as it is, waiting, and what an import touched (S37).

Routers only map. Who may keep a draft is the asset's approver role (invariant 4), checked in the service;
``asset:review`` here is the floor. Neither keeping nor deferring starts a job (invariant 2): drafting again
is the explicit ``generate`` request.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from gtm_studio.api.deps import FreshnessServiceDep
from gtm_studio.api.schemas.freshness import (
    DeferRequest,
    FreshnessActionResponse,
    FreshnessResponse,
    KeepRequest,
    SolutionImpactResponse,
)
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission

router = APIRouter(tags=["freshness"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
Reviewer = Annotated[Actor, Depends(require(Permission.ASSET_REVIEW))]
Generator = Annotated[Actor, Depends(require(Permission.ASSET_GENERATE))]
VersionId = Annotated[str, Path(max_length=36)]
LaunchId = Annotated[str, Path(max_length=36)]
ImportId = Annotated[str, Path(max_length=36)]
NO_VERSION: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such draft, or no catalog is loaded."}
}


@router.get("/asset-versions/{version_id}/freshness", response_model=FreshnessResponse, responses=NO_VERSION)
def get_freshness(version_id: VersionId, actor: Reader, freshness: FreshnessServiceDep) -> FreshnessResponse:
    """How out of date one draft is: each cited fact that changed or was removed (old value, new value, who
    changed it, through which import and when), each new fact its asset asks for, a tier change, a severity
    and the history of keeps and deferrals. It writes nothing."""
    return FreshnessResponse.from_version(freshness.for_version(actor, version_id))


@router.post(
    "/asset-versions/{version_id}/keep",
    response_model=FreshnessActionResponse,
    responses={
        **NO_VERSION,
        403: {"description": "The person holds none of the asset's approver roles; the message names them."},
        409: {
            "description": "Not the newest draft, a new draft is being made, or the draft is up to date and "
            "has nothing to keep."
        },
        422: {"description": "A reason is required."},
    },
)
def keep_current(
    version_id: VersionId, body: KeepRequest, actor: Reviewer, freshness: FreshnessServiceDep
) -> FreshnessActionResponse:
    """Keep the draft as it is. The facts and tier as they are now become what it is measured against, and
    any approval it has survives. Only a holder of one of the asset's approver roles may, and a reason is
    required. It starts no job."""
    return FreshnessActionResponse.from_action(freshness.keep_current(actor, version_id, body.reason))


@router.post(
    "/asset-versions/{version_id}/defer",
    response_model=FreshnessActionResponse,
    responses={
        **NO_VERSION,
        409: {"description": "Not the newest draft, or the draft is up to date and has nothing to defer."},
    },
)
def defer_update(
    version_id: VersionId, body: DeferRequest, actor: Generator, freshness: FreshnessServiceDep
) -> FreshnessActionResponse:
    """Choose to wait on a stale draft. It holds while the same changes are the only ones outstanding, and
    lapses when another change arrives. Anyone who can generate assets may. It starts no job."""
    return FreshnessActionResponse.from_action(freshness.defer(actor, version_id, body.reason))


@router.get(
    "/launches/{launch_id}/imports/{import_id}/impact",
    response_model=list[SolutionImpactResponse],
    responses={404: {"description": "No such launch or import, or an import that did not touch the launch."}},
)
def import_impact(
    launch_id: LaunchId, import_id: ImportId, actor: Reader, freshness: FreshnessServiceDep
) -> list[SolutionImpactResponse]:
    """Which assets of each of the launch's solutions this import made stale, with each one's severity now
    and the facts the import changed that touch it. It writes nothing and queues nothing."""
    return [SolutionImpactResponse.from_impact(i) for i in freshness.impact(actor, launch_id, import_id)]
