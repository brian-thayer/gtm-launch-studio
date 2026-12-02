"""``/api/aha``: upload an Aha! export (CSV or XLSX), see how each column is read, and turn one row into a
solution's facts.

Routers only map: the reading, the limits, the audit event and the transaction are the services'. An import
never sets the tier and never starts generation (invariant 2): the file's tier column is only a hint. An
upload belongs to the person who made it, so another person's ``blob_key`` is a 404.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from gtm_studio.api.deps import AhaImportServiceDep, get_settings
from gtm_studio.api.schemas.aha import ImportRequest, ImportResponse, PreviewResponse
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.settings import Settings

router = APIRouter(prefix="/aha", tags=["aha"])

Importer = Annotated[Actor, Depends(require(Permission.IMPORT_RUN))]
ImportWriter = Annotated[Actor, Depends(require(Permission.IMPORT_RUN, Permission.CONTEXT_WRITE))]

PREVIEW_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No catalog is loaded."},
    413: {"description": "The file is larger than the Aha! upload limit."},
    422: {
        "description": "Not a .csv or .xlsx export, content that doesn't match its type, a file over a limit "
        "(sheets, rows, columns), or a sheet or row that isn't in the file."
    },
}


@router.post("/preview", response_model=PreviewResponse, responses=PREVIEW_ERRORS)
def preview(
    file: Annotated[UploadFile, File(description="One .csv or .xlsx Aha! export.")],
    actor: Importer,
    service: AhaImportServiceDep,
    settings: Annotated[Settings, Depends(get_settings)],
    sheet: Annotated[str | None, Query(max_length=200, description="The sheet to detail.")] = None,
    row: Annotated[int | None, Query(ge=0, description="The row (0-based) to detail.")] = None,
) -> PreviewResponse:
    """Store the upload and show how every column of one row would be read. Nothing is imported: the first
    sheet with data and its first row are shown unless `sheet` and `row` say otherwise. The same file can be
    sent again to look at another row."""
    # One byte over the limit is enough to know it is too big, so a huge body is never held in memory.
    data = file.file.read(settings.aha_max_file_bytes + 1)
    return PreviewResponse.from_preview(
        service.preview(actor, file.filename or "", data, sheet=sheet, row=row)
    )


@router.post(
    "/import",
    response_model=ImportResponse,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Not your upload, no such solution, or no catalog is loaded."},
        422: {"description": "A sheet, row or column that isn't in the file, or a row with no values."},
    },
)
def import_row(body: ImportRequest, actor: ImportWriter, service: AhaImportServiceDep) -> ImportResponse:
    """Turn one row of an uploaded export into facts: every non-empty cell, under its own header. Into a new
    solution (no `solution_id`) or an existing one; a value already there adds nothing. It never sets the
    tier and starts nothing."""
    imported = service.import_row(
        actor,
        body.blob_key,
        body.sheet,
        body.row_index,
        solution_id=body.solution_id,
        include_ignored=body.include_ignored,
        exclude_columns=body.exclude,
    )
    return ImportResponse.from_imported(imported)
