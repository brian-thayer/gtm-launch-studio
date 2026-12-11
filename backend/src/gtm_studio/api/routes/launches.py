"""``/api/launches``: a team's launches, their members, Aha! name aliases and solutions (S16b, ADR-0010).

Routers only map: the membership rules, the naming warnings, the audit event and the transaction are the
service's. A non-member gets a 404 for a launch (and for its solutions): the answer doesn't say whether it
exists. Managing a launch needs an owner or an admin. Nothing here starts generation.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Response, status

from gtm_studio.api.deps import LaunchServiceDep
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

router = APIRouter(prefix="/launches", tags=["launches"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
Writer = Annotated[Actor, Depends(require(Permission.CONTEXT_WRITE))]
LaunchId = Annotated[str, Path(max_length=36)]
NO_LAUNCH: dict[int | str, dict[str, Any]] = {404: {"description": "No such launch, or you are not in it."}}
MANAGE: dict[int | str, dict[str, Any]] = {
    **NO_LAUNCH,
    403: {"description": "You are in the launch but are not an owner of it."},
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


@router.get("", response_model=list[LaunchResponse])
def list_launches(
    actor: Reader,
    launches: LaunchServiceDep,
    archived: Annotated[bool, Query(description="Include archived launches.")] = False,
) -> list[LaunchResponse]:
    """The launches you belong to, newest first (an admin sees every launch)."""
    return [
        LaunchResponse.from_launch(launch)
        for launch in launches.list_for_actor(actor, include_archived=archived)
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
