"""``/api/aha``: upload an Aha! export (CSV or XLSX), see how each column is read, and turn one row into a
solution's facts.

Routers only map: the reading, the limits, the audit event and the transaction are the services'. An import
never sets the tier and never starts generation (invariant 2): the file's tier column is only a hint. An
upload belongs to the person who made it, so another person's ``blob_key`` is a 404.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from gtm_studio.api.deps import AhaImportServiceDep, get_settings
from gtm_studio.api.schemas.aha import (
    ImportRequest,
    ImportResponse,
    LaunchImportBody,
    LaunchImportResponse,
    LaunchPreviewResponse,
    PreviewResponse,
)
from gtm_studio.auth.deps import require
from gtm_studio.domain.aha_launch import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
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
        "(sheets, rows, columns), a sheet or row that isn't in the file, or a sheet without the Solution ID "
        "and Solution reference # columns (the body then also has `missing_required` and `expected_headers`)."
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
        409: {"description": "The row's Solution ID and reference # belong to different solutions."},
        422: {
            "description": "A sheet, row or column that isn't in the file, a row with no values or no "
            "Solution ID or reference #, or a sheet without those columns."
        },
    },
)
def import_row(body: ImportRequest, actor: ImportWriter, service: AhaImportServiceDep) -> ImportResponse:
    """Turn one row of an uploaded export into facts: every non-empty cell, under its own header. Into the
    solution that holds the row's Aha! Solution ID, a new one, or (with `solution_id`) a solution made by
    hand that takes the row's identifiers; a value already there adds nothing, and an Aha! fact the row no
    longer carries is retired (its history stays). It never sets the tier and starts nothing."""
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


LAUNCH_PREVIEW_ERRORS: dict[int | str, dict[str, Any]] = {
    **PREVIEW_ERRORS,
    404: {"description": "No catalog is loaded, or you are not a member of the `launch_id` launch."},
}


@router.post("/launch-preview", response_model=LaunchPreviewResponse, responses=LAUNCH_PREVIEW_ERRORS)
def launch_preview(
    file: Annotated[UploadFile, File(description="One .csv or .xlsx Aha! export.")],
    actor: Importer,
    service: AhaImportServiceDep,
    settings: Annotated[Settings, Depends(get_settings)],
    sheet: Annotated[str | None, Query(max_length=200, description="The sheet to read.")] = None,
    launch_id: Annotated[
        str | None, Query(max_length=36, description="Show only the groups that name this launch.")
    ] = None,
    group: Annotated[
        str | None,
        Query(max_length=200, description="Show only the rows of this launch group (its `normalized` key)."),
    ] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> LaunchPreviewResponse:
    """Store the upload and show it as a launch import would treat it: the launch groups, each with how its
    name matches a launch and where it goes by default (Skip for a backlog value or a blank), and one page
    of rows, each with how it matches a stored solution (by Aha! Solution ID) and why it can't be imported.
    Nothing is imported."""
    data = file.file.read(settings.aha_max_file_bytes + 1)
    return LaunchPreviewResponse.from_preview(
        service.launch_preview(
            actor,
            file.filename or "",
            data,
            sheet=sheet,
            launch_id=launch_id,
            group=group,
            page=page,
            page_size=page_size,
        )
    )


@router.post(
    "/launch-import",
    response_model=LaunchImportResponse,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"description": "Not your upload, a launch you are not a member of, or no catalog is loaded."},
        409: {"description": "A launch name that is taken, or an archived launch."},
        422: {
            "description": "A sheet, row, column or launch name the request gets wrong, more rows than the "
            "import limit, or a sheet without the Solution ID and Solution reference # columns."
        },
    },
)
def launch_import(
    body: LaunchImportBody, actor: ImportWriter, service: AhaImportServiceDep
) -> LaunchImportResponse:
    """Import the ticked rows of an uploaded export in one transaction: a failure writes nothing. Each
    launch group goes to a launch you belong to, a launch created for it (you become its owner) or nowhere.
    Each row becomes the solution that holds its Aha! Solution ID, or a new one. Rows it can't import are
    listed in `skipped` with a reason. A tier is set only for a row with `apply_tier`. It never starts
    drafting."""
    return LaunchImportResponse.from_imported(service.launch_import(actor, body.to_request()))
