"""``/api/solutions``: create a solution, add notes and documents, remove a wrong source, set the tier and
read the facts. A solution's optional assets are opted into here too.

Routers only map: validation of the values, the audit event and the transaction are the services'. In V1 any
signed-in reader sees every solution (per-solution ownership is a hosting-readiness item, ADR-0007), and any
holder of ``context:write`` may change one. Nothing here starts generation.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Path, Response, UploadFile, status

from gtm_studio.api.deps import (
    ContextServiceDep,
    ImportServiceDep,
    LaunchServiceDep,
    SolutionServiceDep,
    get_settings,
)
from gtm_studio.api.schemas.launches import SolutionLaunchSet
from gtm_studio.api.schemas.solutions import (
    DocumentResponse,
    FactResponse,
    NoteCreate,
    OptionalAssetResponse,
    OptionalAssetSet,
    SolutionCreate,
    SolutionResponse,
    TierSet,
)
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.solution import Solution
from gtm_studio.services.imports import ImportService
from gtm_studio.settings import Settings

router = APIRouter(prefix="/solutions", tags=["solutions"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
Writer = Annotated[Actor, Depends(require(Permission.CONTEXT_WRITE))]
SolutionId = Annotated[str, Path(max_length=36)]
NO_SOLUTION: dict[int | str, dict[str, Any]] = {404: {"description": "No such solution."}}


def _with_import(solution: Solution, imports: ImportService) -> SolutionResponse:
    """The solution with the newest Aha! import that handled it."""
    return SolutionResponse.from_solution(solution, imports.last_import_for([solution.id]).get(solution.id))


@router.post("", response_model=SolutionResponse, status_code=status.HTTP_201_CREATED)
def create(body: SolutionCreate, actor: Writer, solutions: SolutionServiceDep) -> SolutionResponse:
    """A new solution with no tier and no context."""
    return SolutionResponse.from_solution(solutions.create(actor, body.name, body.description))


@router.get("", response_model=list[SolutionResponse])
def list_all(
    actor: Reader, solutions: SolutionServiceDep, imports: ImportServiceDep
) -> list[SolutionResponse]:
    """Every solution, newest first, each with the newest Aha! import that handled it."""
    found = solutions.list_for_actor(actor)
    last = imports.last_import_for([s.id for s in found])
    return [SolutionResponse.from_solution(s, last.get(s.id)) for s in found]


@router.get("/{solution_id}", response_model=SolutionResponse, responses=NO_SOLUTION)
def get(
    solution_id: SolutionId, actor: Reader, solutions: SolutionServiceDep, imports: ImportServiceDep
) -> SolutionResponse:
    return _with_import(solutions.get(solution_id, actor=actor), imports)


@router.post(
    "/{solution_id}/notes",
    response_model=FactResponse,
    status_code=status.HTTP_201_CREATED,
    responses=NO_SOLUTION,
)
def add_note(
    solution_id: SolutionId, body: NoteCreate, actor: Writer, context: ContextServiceDep
) -> FactResponse:
    """Add pasted text. It becomes one source and one fact, `F:note.<n>`."""
    return FactResponse.from_view(context.add_note(actor, solution_id, body.text, body.title))


@router.post(
    "/{solution_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": DocumentResponse,
            "description": "The same file was added before: the existing source.",
        },
        404: {"description": "No such solution."},
        413: {"description": "The file is larger than the upload limit."},
        422: {"description": "An empty file, a type that is not read, content that does not match its type."},
    },
)
def add_document(
    solution_id: SolutionId,
    file: Annotated[UploadFile, File(description="One md, txt, docx or pdf file.")],
    response: Response,
    actor: Writer,
    context: ContextServiceDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentResponse:
    """Upload one document. Its text is split on headings and each chunk becomes a fact, `F:doc.<n>.<slug>`.
    The same bytes uploaded again return the existing source (200) and add nothing."""
    # One byte over the limit is enough to know it is too big, so a huge body is never held in memory.
    data = file.file.read(settings.max_upload_bytes + 1)
    added = context.add_document(actor, solution_id, file.filename or "", data)
    if not added.created:
        response.status_code = status.HTTP_200_OK
    return DocumentResponse.from_added(added)


@router.get("/{solution_id}/facts", response_model=list[FactResponse], responses=NO_SOLUTION)
def facts(solution_id: SolutionId, actor: Reader, context: ContextServiceDep) -> list[FactResponse]:
    """The solution's facts at their current versions, by source then keypath."""
    return [FactResponse.from_view(f) for f in context.current_facts(solution_id, actor=actor)]


@router.delete(
    "/{solution_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"description": "No such solution, or the solution has no such source."}},
)
def remove_source(
    solution_id: SolutionId,
    source_id: Annotated[str, Path(max_length=36)],
    actor: Writer,
    context: ContextServiceDep,
) -> Response:
    """Hide a source and its facts from the current facts and from later snapshots. Nothing is deleted."""
    context.remove_source(actor, solution_id, source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/{solution_id}/tier",
    response_model=SolutionResponse,
    responses={
        404: {"description": "No such solution, or no catalog is loaded."},
        422: {"description": "The catalog has no such tier."},
    },
)
def set_tier(
    solution_id: SolutionId,
    body: TierSet,
    actor: Writer,
    solutions: SolutionServiceDep,
    imports: ImportServiceDep,
) -> SolutionResponse:
    """Set the tier (a key of the loaded catalog). It is audited and starts nothing."""
    return _with_import(solutions.set_tier(actor, solution_id, body.tier_key), imports)


@router.put(
    "/{solution_id}/launch",
    response_model=SolutionResponse,
    responses={
        403: {"description": "You are in a launch involved but are not an owner of it."},
        404: {"description": "No such solution or launch, or you are not in a launch involved."},
    },
)
def set_launch(
    solution_id: SolutionId,
    body: SolutionLaunchSet,
    actor: Writer,
    launches: LaunchServiceDep,
    imports: ImportServiceDep,
) -> SolutionResponse:
    """Put the solution in a launch, take it out (`launch_id` null) or move it between two. It needs an owner
    (or an admin) of every launch it leaves or enters, and it is audited."""
    return _with_import(launches.move_solution(actor, solution_id, body.launch_id), imports)


@router.put(
    "/{solution_id}/optional-assets/{asset_key}",
    response_model=OptionalAssetResponse,
    responses={
        404: {"description": "No such solution, or no catalog is loaded."},
        409: {"description": "The tier is not set, or is no longer in the loaded catalog."},
        422: {"description": "The solution's tier does not list that asset as optional."},
    },
)
def set_optional_asset(
    solution_id: SolutionId,
    asset_key: Annotated[str, Path(min_length=1, max_length=100)],
    body: OptionalAssetSet,
    actor: Writer,
    solutions: SolutionServiceDep,
) -> OptionalAssetResponse:
    """Opt into an optional asset of the solution's tier, or out of it. It is audited, changes only the plan
    and starts no draft: generating stays a separate, explicit action."""
    solutions.set_optional_asset(actor, solution_id, asset_key, body.opted_in)
    return OptionalAssetResponse(asset_key=asset_key, opted_in=body.opted_in)
