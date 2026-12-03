"""The app's own theme, from the loaded catalog's ``brand/visual.yaml`` (ADR-0008).

These three routes are **open**: the login page needs the theme before anyone has signed in. They are
read-only and hold nothing about users or solutions, only the colours, font stacks and image files the
catalog names. Files are served by slot, never by path. An SVG opened directly in the browser runs in this
origin, so every file goes out with ``nosniff`` and a sandboxing CSP that blocks script.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Path, Response

from gtm_studio.api.deps import CatalogServiceDep
from gtm_studio.api.schemas.branding import BrandingResponse
from gtm_studio.services.catalog import BrandingFile

router = APIRouter(prefix="/branding", tags=["branding"])

FILE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "Cache-Control": "public, max-age=300",
}
FILE_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/svg+xml": {}, "image/png": {}}, "description": "The image file."},
    404: {"description": "No catalog is loaded, or it names no such file."},
}


def _file(found: BrandingFile) -> Response:
    return Response(found.content, media_type=found.media_type, headers=FILE_HEADERS)


@router.get("", response_model=BrandingResponse)
def branding(catalog: CatalogServiceDep) -> BrandingResponse:
    """Colours, gradient, font stacks and image URLs for the app's theme. Empty with no catalog loaded."""
    return BrandingResponse.from_view(catalog.branding_view())


@router.get("/logo", response_class=Response, responses=FILE_RESPONSES)
def logo(catalog: CatalogServiceDep) -> Response:
    """The catalog's logo file."""
    return _file(catalog.logo_file())


@router.get("/icons/{slot}", response_class=Response, responses=FILE_RESPONSES)
def icon(slot: Annotated[str, Path(pattern=r"^[a-z0-9_]{1,40}$")], catalog: CatalogServiceDep) -> Response:
    """One UI pictogram, by the slot name ``visual.yaml`` maps it to."""
    return _file(catalog.icon_file(slot))
