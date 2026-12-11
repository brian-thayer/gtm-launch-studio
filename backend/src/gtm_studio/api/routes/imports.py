"""``/api/launches/{id}/imports``: what Aha! imports did to a launch (S17c, ADR-0010).

Read-only. The imports themselves are made by ``/api/aha/launch-import``. Routers only map: the membership
check is the service's, so a non-member gets a 404 that doesn't say whether the launch exists.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path

from gtm_studio.api.deps import ImportServiceDep
from gtm_studio.api.schemas.imports import ImportRecordResponse, SolutionChangesResponse
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission

router = APIRouter(prefix="/launches", tags=["imports"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
LaunchId = Annotated[str, Path(max_length=36)]
ImportId = Annotated[str, Path(max_length=36)]
NO_LAUNCH: dict[int | str, dict[str, Any]] = {404: {"description": "No such launch, or you are not in it."}}
NO_IMPORT: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such launch or import, an import that did not touch it, or you are not in it."}
}


@router.get("/{launch_id}/imports", response_model=list[ImportRecordResponse], responses=NO_LAUNCH)
def list_imports(launch_id: LaunchId, actor: Reader, imports: ImportServiceDep) -> list[ImportRecordResponse]:
    """The imports that put a solution in the launch, kept one there or took one out, newest first. Each
    summary counts only this launch's solutions."""
    return [ImportRecordResponse.from_item(i) for i in imports.list_for_launch(actor, launch_id)]


@router.get(
    "/{launch_id}/imports/{import_id}/changes",
    response_model=list[SolutionChangesResponse],
    responses=NO_IMPORT,
)
def import_changes(
    launch_id: LaunchId, import_id: ImportId, actor: Reader, imports: ImportServiceDep
) -> list[SolutionChangesResponse]:
    """What the import did to each of the launch's solutions: created, updated, unchanged or moved in or
    out, with the facts it added, changed (old value to new) and retired. The values are the ones people
    supplied."""
    return [SolutionChangesResponse.from_changes(c) for c in imports.changes(actor, import_id, launch_id)]
