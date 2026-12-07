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
from gtm_studio.render.model import OfficeTheme, RenderInput, Theme
from gtm_studio.render.registry import render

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
    503: {"description": "The server lacks a tool the format needs: Microsoft Edge for PDF."},
}


@router.get("/drafts/{version_id}/render", response_class=Response, responses=RENDER_RESPONSES)
def render_draft(
    version_id: Annotated[str, Path(max_length=36)],
    format: Annotated[str, Query(pattern=r"^[a-z0-9]{1,8}$")],
    _: Reader,
    drafts: DraftServiceDep,
    catalog: CatalogServiceDep,
) -> Response:
    """The draft as a file in one of its asset type's formats (``html``, ``md``, ``json``, ``docx``,
    ``pptx``, ``pdf``), in the catalog's brand, as a download named ``<asset>-v<version>.<format>``. Every
    format but Markdown says it is a draft that nobody has reviewed. A PDF needs Microsoft Edge on the server
    (503 without it)."""
    found = drafts.get_version(version_id)
    if found.family is None:
        raise NotFoundError("this asset type is no longer in the catalog")
    branding = catalog.branding_view()
    logo = _logo(catalog) if branding.has_logo else None
    office = catalog.office_branding()
    theme = Theme(
        colors=branding.colors,
        fonts=branding.fonts,
        logo=logo[0] if logo else None,
        logo_media_type=logo[1] if logo else None,
        icons=catalog.writer_icons(),
        office=OfficeTheme(office.fonts, office.deck_template, office.layouts, office.theme_colors),
    )
    version = found.version
    item = RenderInput(
        asset_key=version.asset_type_key,
        asset_name=found.name,
        family=found.family,
        version=version.version,
        created_at=version.created_at,
        tier_key=version.tier_key,
        tier_labels=found.tier_labels,
        content=version.content,
        rendered_md=version.rendered_md,
        manifest=version.manifest,
        checks=version.checks,
        missing_inputs=version.missing_inputs,
        snapshot_hash=version.snapshot_hash,
        catalog_version_hash=version.catalog_version_hash,
        theme=theme,
    )
    rendered = render(item, format, found.formats)
    headers = {**HEADERS, "Content-Disposition": f'attachment; filename="{_safe_name(rendered.file_name)}"'}
    return Response(rendered.content, media_type=rendered.media_type, headers=headers)


def _safe_name(name: str) -> str:
    """The file name for the download: letters, digits, dot, dash and underscore only."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def _logo(catalog: CatalogServiceDep) -> tuple[bytes, str] | None:
    try:
        file = catalog.logo_file()
    except NotFoundError:  # a catalog whose logo file is gone still renders, without it
        return None
    return file.content, file.media_type
