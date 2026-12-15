"""``GET /api/drafts/{version_id}/render?format=``: one stored draft as a file (S39).

Read-only, so no audit row, and it starts nothing (invariant 2). The renderers are pure functions in
``gtm_studio.render``; this router only looks the draft and the brand up and maps errors. A format the asset
type's spec does not list, or one with no renderer yet, is a 422. DOCX, PPTX and PDF came with S40.
"""

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Response

from gtm_studio.api.deps import CatalogServiceDep, DraftServiceDep
from gtm_studio.auth.deps import require
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.render.model import RenderInput
from gtm_studio.render.registry import render
from gtm_studio.render.theme import brand_theme

router = APIRouter(tags=["drafts"])

Reader = Annotated[Actor, Depends(require(Permission.SOLUTION_READ))]
# The page is generated from model output, so it is sandboxed: no script, no network, inline style and the
# inline logo only.
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox",
    "Cache-Control": "no-store",
}
RENDER_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "content": {
            "text/html": {},
            "text/markdown": {},
            "application/json": {},
            "application/pdf": {},
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document": {},
            "application/vnd.openxmlformats-officedocument.presentationml.presentation": {},
        },
        "description": "The draft in the format asked for.",
    },
    404: {"description": "No such draft."},
    422: {"description": "The asset type does not offer that format, or it cannot be rendered yet."},
    503: {
        "description": "The server lacks a tool the format needs (Microsoft Edge for PDF), or PDF "
        "printing is busy. A busy answer carries a `Retry-After` header: the seconds to wait.",
        "headers": {
            "Retry-After": {
                "description": "Seconds to wait before asking again. Only on the busy answer.",
                "schema": {"type": "integer"},
            }
        },
    },
}


@router.get("/drafts/{version_id}/render", response_class=Response, responses=RENDER_RESPONSES)
def render_draft(
    version_id: Annotated[str, Path(max_length=36)],
    format: Annotated[str, Query(pattern=r"^[a-z0-9]{1,8}$")],
    actor: Reader,
    drafts: DraftServiceDep,
    catalog: CatalogServiceDep,
) -> Response:
    """The draft as a file in one of its asset type's formats (``html``, ``md``, ``json``, ``docx``,
    ``pptx``, ``pdf``), in the catalog's brand, as a download named ``<asset>-v<version>.<format>``. Every
    format but Markdown says what the version is: a draft nobody has approved, changes requested, or
    approved by whom and when. A PDF needs Microsoft Edge on the server
    (503 without it), and only a few print at once: a busy server waits a few seconds, then answers 503 with
    `Retry-After`."""
    found = drafts.get_version(version_id)
    if found.family is None:
        raise NotFoundError("this asset type is no longer in the catalog")
    item = RenderInput.from_version(
        found.version,
        name=found.name,
        family=found.family,
        tier_labels=found.tier_labels,
        theme=brand_theme(catalog, [format]),
        max_slides=found.max_slides,
        review=found.review,
    )
    rendered = render(item, format, found.formats)
    headers = {**HEADERS, "Content-Disposition": f'attachment; filename="{_safe_name(rendered.file_name)}"'}
    return Response(rendered.content, media_type=rendered.media_type, headers=headers)


def _safe_name(name: str) -> str:
    """The file name for the download: letters, digits, dot, dash and underscore only."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)
