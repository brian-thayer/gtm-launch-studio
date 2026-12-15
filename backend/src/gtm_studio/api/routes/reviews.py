"""Review a draft: ``POST /api/asset-versions/{version_id}/review`` and the asset's decision history (S36).

The router only maps. Who may decide, on which version and when is the service's rule
(``services/reviews.py``, invariant 4): this route's permission is the floor (``asset:review``), and the
asset's approver roles are checked there. Reviewing starts nothing (invariant 2): it never queues a job.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from gtm_studio.api.deps import ReviewServiceDep
from gtm_studio.api.schemas.reviews import ReviewEntryResponse, ReviewRequest, ReviewResultResponse
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.review import Decision

router = APIRouter(tags=["reviews"])

Reviewer = Annotated[Actor, Depends(require(Permission.ASSET_REVIEW))]
Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
VersionId = Annotated[str, Path(max_length=36)]
REVIEW_RESPONSES: dict[int | str, dict[str, Any]] = {
    403: {"description": "The person holds none of the asset's approver roles; the message names them."},
    404: {"description": "No such draft, or no catalog is loaded."},
    409: {
        "description": "Not the latest draft of its asset, a new draft is being made, the decision is not "
        "allowed from the draft's state, or another reviewer decided at the same moment."
    },
    422: {"description": "A comment is required for this decision."},
}


@router.post(
    "/asset-versions/{version_id}/review",
    response_model=ReviewResultResponse,
    responses=REVIEW_RESPONSES,
)
def review_version(
    version_id: VersionId, body: ReviewRequest, actor: Reviewer, reviews: ReviewServiceDep
) -> ReviewResultResponse:
    """Approve a draft, ask for changes, or reopen an approval. Only a holder of one of the asset's approver
    roles may (an administrator is not one unless they also hold the role). A new draft always starts ready
    for review: an approval belongs to one version. Asking for changes or reopening needs a comment."""
    return ReviewResultResponse.from_decided(
        reviews.decide(actor, version_id, Decision(body.decision), body.comment)
    )


@router.get(
    "/solutions/{solution_id}/assets/{asset_key}/reviews",
    response_model=list[ReviewEntryResponse],
    responses={404: {"description": "No such solution."}},
)
def list_reviews(
    solution_id: Annotated[str, Path(max_length=36)],
    asset_key: Annotated[str, Path(min_length=1, max_length=100)],
    actor: Reader,
    reviews: ReviewServiceDep,
) -> list[ReviewEntryResponse]:
    """Every decision on every version of the asset, oldest first, each naming the person who made it."""
    return [ReviewEntryResponse.from_entry(entry) for entry in reviews.history(solution_id, asset_key)]
