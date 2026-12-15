"""The asset pack: ``GET /api/solutions/{id}/pack`` (a zip) and ``.../pack/summary`` (what is in it) (S43).

Read-only, so no audit row, and it starts nothing (invariant 2): a pack holds the drafts that exist, and an
asset with no draft is listed in the manifest, not drafted. The files are made by the renderers (S39, S40) and
zipped by ``render.pack``; this router only gathers, builds and maps.
"""

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Response

from gtm_studio.api.deps import CatalogServiceDep, PackServiceDep
from gtm_studio.api.schemas.packs import PackSummaryResponse
from gtm_studio.auth.deps import require
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.pack import PackFormats
from gtm_studio.render.pack import build_pack
from gtm_studio.render.theme import brand_theme

router = APIRouter(tags=["packs"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
SolutionId = Annotated[str, Path(max_length=36)]
HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
NO_SOLUTION: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such solution, or no catalog is loaded."},
    409: {"description": "The solution's tier is no longer in the loaded catalog: set it again."},
}
PACK_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/zip": {}}, "description": "The zip of the solution's drafts."},
    **NO_SOLUTION,
}


@router.get(
    "/solutions/{solution_id}/pack/summary", response_model=PackSummaryResponse, responses=NO_SOLUTION
)
def pack_summary(solution_id: SolutionId, actor: Reader, packs: PackServiceDep) -> PackSummaryResponse:
    """What the pack holds now: the number of drafts by status, and the planned assets that have no draft
    (with the reason). Each draft has its own status: "Draft, not approved" until someone approves it."""
    return PackSummaryResponse.from_contents(packs.gather(solution_id))


@router.get("/solutions/{solution_id}/pack", response_class=Response, responses=PACK_RESPONSES)
def download_pack(
    solution_id: SolutionId,
    actor: Reader,
    packs: PackServiceDep,
    catalog: CatalogServiceDep,
    formats: Annotated[
        PackFormats, Query(description="`primary`: each asset's main format. `all`: every format it offers.")
    ] = "primary",
) -> Response:
    """One zip with the latest draft of every asset, in its primary format (`formats=primary`) or in every
    format it can be made in (`formats=all`), laid out as `<solution>/<audience>/<asset>.<format>` with a
    `manifest.json`. A planned asset with no draft is listed in the manifest, not drafted. Every file says
    its own status: "Draft, not approved", "Changes requested" or "Approved by <name>, <date>". A PDF needs
    Microsoft Edge on the server: without it the PDF is left out and the manifest says why."""
    contents = packs.gather(solution_id)
    pack = build_pack(contents, brand_theme(catalog, contents.formats_needed(formats)), formats)
    headers = {**HEADERS, "Content-Disposition": f'attachment; filename="{_safe_name(pack.file_name)}"'}
    return Response(pack.content, media_type=pack.media_type, headers=headers)


def _safe_name(name: str) -> str:
    """The file name for the download: letters, digits, dot, dash and underscore only."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)
