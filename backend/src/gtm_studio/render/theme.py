"""Where the catalog meets the renderers (S40b, S43): the brand theme, the Office theme, and the slide counter
the writer is given.

The renderers themselves have no catalog IO: whoever calls them passes the theme in. These helpers are the
shared glue, so the render and pack routes and the generation service's composition roots (the worker and
``gtm solution generate``) read the catalog the same way.
"""

from collections.abc import Collection
from typing import Any

import structlog

from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.render.model import OfficeTheme, RenderInput, Theme
from gtm_studio.render.powerpoint import slide_count
from gtm_studio.render.registry import REGISTRY
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.ports import SlideCounter

log = structlog.get_logger()


TEMPLATE_FORMATS = frozenset({"pptx"})
"""The formats whose renderer reads the deck template and the measuring fonts. DOCX does not: it takes
``office.fonts`` as names, and PDF prints the HTML page. Add a format here when its renderer starts to."""


def brand_theme(catalog: CatalogService, formats: Collection[str] | None = None) -> Theme:
    """The catalog's look for every renderer: colours, fonts, the logo (a catalog whose logo file has gone
    still renders, without it), the writer's icons and the Office theme.

    ``formats`` are the ones about to be rendered; the deck template and the fonts are loaded only when one
    of them is in ``TEMPLATE_FORMATS`` (S40c). ``None`` means any format. The loaded files are cached per
    catalog, so this decides whether the *first* request reads them, not whether later ones do."""
    branding = catalog.branding_view()
    logo = _logo(catalog) if branding.has_logo else None
    return Theme(
        colors=branding.colors,
        fonts=branding.fonts,
        logo=logo[0] if logo else None,
        logo_media_type=logo[1] if logo else None,
        icons=catalog.writer_icons(),
        office=office_theme(catalog, files=formats is None or not TEMPLATE_FORMATS.isdisjoint(formats)),
    )


def _logo(catalog: CatalogService) -> tuple[bytes, str] | None:
    try:
        file = catalog.logo_file()
    except NotFoundError:
        return None
    return file.content, file.media_type


def office_theme(catalog: CatalogService, *, files: bool = True) -> OfficeTheme:
    """``visual.yaml``'s ``office`` block with the template's and the fonts' bytes (``files=False`` leaves
    those two out)."""
    office = catalog.office_branding(with_files=files)
    return OfficeTheme(
        office.fonts, office.deck_template, office.layouts, office.theme_colors, office.font_files
    )


def slide_counter(catalog: CatalogService) -> SlideCounter:
    """A ``SlideCounter`` that asks the PPTX renderer how many slides a stored draft becomes, in the catalog
    as it is now. The count is advisory (the writer stores it as a warning), so a draft the renderer cannot
    count is logged and answered with None: a paid-for draft is never lost to a layout problem."""

    def count(family: str, content: dict[str, Any]) -> int | None:
        if (family, "pptx") not in REGISTRY:
            return None
        try:  # reading the template and fonts can fail too (a file removed or unreadable)
            item = RenderInput(
                asset_key="",
                asset_name="",
                family=family,
                version=0,
                created_at=utcnow(),
                tier_key=None,
                tier_labels={},
                content=content,
                rendered_md="",
                manifest=[],
                checks={},
                missing_inputs=[],
                snapshot_hash="",
                catalog_version_hash="",
                theme=Theme(colors={}, fonts={}, office=office_theme(catalog)),
            )
            return slide_count(item)
        except Exception as exc:  # advisory: see the docstring
            log.warning("slide count failed", family=family, error=type(exc).__name__)
            return None

    return count
