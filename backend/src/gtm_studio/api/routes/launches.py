"""``/api/launches``: a team's launches, their members, Aha! name aliases and solutions (S16b, ADR-0010).

Routers only map: the manage rules, the naming warnings, the audit event and the transaction are the
service's. Launches are open to every signed-in person (S16c, ADR-0011); managing one needs an owner or an
admin (403 for anyone else). Nothing here starts generation.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Response, status

from gtm_studio.api.deps import ActivityServiceDep, BoardServiceDep, LaunchServiceDep
from gtm_studio.api.schemas.activity import ActivityPage
from gtm_studio.api.schemas.board import (
    BoardResponse,
    LaunchGenerateRequest,
    LaunchGenerateResponse,
    LaunchListItemResponse,
)
from gtm_studio.api.schemas.launches import (
    AliasAdd,
    AliasResponse,
    LaunchCreate,
    LaunchCreated,
    LaunchDetailResponse,
    LaunchRename,
    LaunchResponse,
    MemberAdd,
    MemberResponse,
    NameWarningResponse,
)
from gtm_studio.api.schemas.solutions import SolutionCreate, SolutionResponse
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.launch import MemberView
from gtm_studio.services.activity import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from gtm_studio.services.board import GenerateRequest

router = APIRouter(prefix="/launches", tags=["launches"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
Writer = Annotated[Actor, Depends(require(Permission.CONTEXT_WRITE))]
Generator = Annotated[Actor, Depends(require(Permission.ASSET_GENERATE))]
LaunchId = Annotated[str, Path(max_length=36)]
CursorParam = Annotated[
    str | None, Query(max_length=300, description="`next_cursor` of the previous page. Opaque.")
]
LimitParam = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
NO_LAUNCH: dict[int | str, dict[str, Any]] = {404: {"description": "No such launch."}}
MANAGE: dict[int | str, dict[str, Any]] = {
    **NO_LAUNCH,
    403: {"description": "You are not an owner of the launch or an administrator."},
}


@router.post(
    "",
    response_model=LaunchCreated,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Another launch has this name, or an Aha! alias of it."}},
)
def create(body: LaunchCreate, actor: Writer, launches: LaunchServiceDep) -> LaunchCreated:
    """A new launch, owned by you. A name that doesn't follow the naming pattern, isn't a launch or resembles
    another launch is made anyway, with a warning."""
    launch, warnings = launches.create(actor, body.name, body.description, body.target_date)
    return LaunchCreated(
        launch=LaunchResponse.from_launch(launch),
        warnings=[NameWarningResponse.from_warning(w) for w in warnings],
    )


@router.get("", response_model=list[LaunchListItemResponse])
def list_launches(
    actor: Reader,
    launches: LaunchServiceDep,
    boards: BoardServiceDep,
    archived: Annotated[bool, Query(description="Include archived launches.")] = False,
) -> list[LaunchListItemResponse]:
    """The launches you belong to, newest first (an admin sees every launch), each with how far its
    solutions' drafts have come. With no catalog loaded every readiness is empty."""
    found = launches.list_for_actor(actor, include_archived=archived)
    readiness = boards.summaries(actor, [launch.id for launch in found])
    return [
        LaunchListItemResponse.from_launch_and_readiness(launch, readiness[launch.id])
        for launch in found
        if launch.id in readiness
    ]


@router.get("/{launch_id}", response_model=LaunchDetailResponse, responses=NO_LAUNCH)
def get(launch_id: LaunchId, actor: Reader, launches: LaunchServiceDep) -> LaunchDetailResponse:
    """The launch with its members, its Aha! aliases and the warnings about its name."""
    return LaunchDetailResponse.from_detail(launches.get(actor, launch_id))


@router.patch(
    "/{launch_id}",
    response_model=LaunchDetailResponse,
    responses={**MANAGE, 409: {"description": "Another launch has this name, or an Aha! alias of it."}},
)
def rename(
    launch_id: LaunchId, body: LaunchRename, actor: Writer, launches: LaunchServiceDep
) -> LaunchDetailResponse:
    """Rename the launch (an owner or an admin). The warnings for the new name are in `name_warnings`."""
    launches.rename(actor, launch_id, body.name)
    return LaunchDetailResponse.from_detail(launches.get(actor, launch_id))


@router.post("/{launch_id}/archive", response_model=LaunchResponse, responses=MANAGE)
def archive(launch_id: LaunchId, actor: Writer, launches: LaunchServiceDep) -> LaunchResponse:
    """Archive the launch (an owner or an admin). It leaves the default list; its solutions stay."""
    return LaunchResponse.from_launch(launches.archive(actor, launch_id))


@router.post(
    "/{launch_id}/members",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        **MANAGE,
        409: {"description": "It would leave the launch with no owner."},
        422: {"description": "An unknown role, or a user who doesn't exist or is inactive."},
    },
)
def add_member(
    launch_id: LaunchId, body: MemberAdd, actor: Writer, launches: LaunchServiceDep
) -> MemberResponse:
    """Add a person (an owner or an admin), or change the role of someone already in the launch."""
    view: MemberView = launches.add_member(actor, launch_id, body.user_id, body.role)
    return MemberResponse.from_view(view)


@router.delete(
    "/{launch_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **MANAGE,
        409: {"description": "The last owner can't be removed: make someone else an owner first."},
    },
)
def remove_member(
    launch_id: LaunchId,
    user_id: Annotated[str, Path(max_length=36)],
    actor: Writer,
    launches: LaunchServiceDep,
) -> Response:
    """Take a person out of the launch (an owner or an admin)."""
    launches.remove_member(actor, launch_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{launch_id}/aliases",
    response_model=AliasResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**MANAGE, 409: {"description": "Another launch already has this value as its name or alias."}},
)
def add_alias(
    launch_id: LaunchId, body: AliasAdd, actor: Writer, launches: LaunchServiceDep
) -> AliasResponse:
    """Save an Aha! value as another name for the launch (an owner or an admin), so the next import maps it by
    itself. Saving a value the launch already has returns it."""
    return AliasResponse.from_alias(launches.add_alias(actor, launch_id, body.aha_value))


@router.delete(
    "/{launch_id}/aliases/{alias_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=MANAGE,
)
def remove_alias(
    launch_id: LaunchId,
    alias_id: Annotated[str, Path(max_length=36)],
    actor: Writer,
    launches: LaunchServiceDep,
) -> Response:
    """Forget an alias (an owner or an admin)."""
    launches.remove_alias(actor, launch_id, alias_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{launch_id}/solutions",
    response_model=SolutionResponse,
    status_code=status.HTTP_201_CREATED,
    responses=NO_LAUNCH,
)
def create_solution(
    launch_id: LaunchId, body: SolutionCreate, actor: Writer, launches: LaunchServiceDep
) -> SolutionResponse:
    """A new solution with no tier and no context, inside the launch."""
    return SolutionResponse.from_solution(
        launches.create_solution_in(actor, launch_id, body.name, body.description)
    )


@router.get("/{launch_id}/board", response_model=BoardResponse, responses=NO_LAUNCH)
def get_board(launch_id: LaunchId, actor: Reader, boards: BoardServiceDep) -> BoardResponse:
    """The launch's board: every solution against every asset its plan asks for, a status for each, the
    counts, and whether the launch has someone who can approve each asset. It writes nothing."""
    return BoardResponse.from_board(boards.board(actor, launch_id))


@router.post(
    "/{launch_id}/generate",
    response_model=LaunchGenerateResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        200: {"description": "A dry run: how many drafts a real request would queue. Nothing was queued."},
        **NO_LAUNCH,
        422: {
            "description": "A solution or asset that is not part of the launch, or more drafts than one "
            "request may queue (the message names the limit and the total)."
        },
    },
)
def generate_for_launch(
    launch_id: LaunchId,
    body: LaunchGenerateRequest,
    response: Response,
    actor: Generator,
    boards: BoardServiceDep,
) -> LaunchGenerateResponse:
    """Queue the drafts the launch is missing: each planned asset that can be drafted and has no draft and no
    job in flight, for the solutions and assets you name (all when you name none). Ask with `dry_run` first
    to see the count. A solution with no context, or one the job service refuses, is listed in `skipped` and
    the others are still queued. A failed asset is not retried here. The worker drafts the jobs; the board
    shows their progress."""
    request = GenerateRequest(
        scope=body.scope,
        solution_ids=tuple(body.solution_ids) if body.solution_ids is not None else None,
        asset_keys=tuple(body.asset_keys) if body.asset_keys is not None else None,
        dry_run=body.dry_run,
        min_severity=body.min_severity,
        include_deferred=body.include_deferred,
    )
    result = boards.generate(actor, launch_id, request)
    if body.dry_run:
        response.status_code = status.HTTP_200_OK
    return LaunchGenerateResponse.from_result(result)


@router.get("/{launch_id}/activity", response_model=ActivityPage, responses=NO_LAUNCH)
def launch_activity(
    launch_id: LaunchId,
    actor: Reader,
    activity: ActivityServiceDep,
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_PAGE_SIZE,
) -> ActivityPage:
    """What happened in the launch, newest first: the launch's own events and those of its solutions. The IP
    address and browser of whoever acted are left out unless you hold `audit:read`."""
    return ActivityPage.from_page(activity.for_launch(actor, launch_id, cursor, limit))
