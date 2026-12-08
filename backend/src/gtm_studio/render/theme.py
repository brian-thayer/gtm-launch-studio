"""Where the catalog meets the renderers (S40b): the Office theme, and the slide counter the writer is given.

The renderers themselves have no catalog IO: whoever calls them passes the theme in. These two helpers are
the shared glue, so the render route and the generation service's composition roots (the worker and
``gtm solution generate``) read the catalog the same way.
"""

from typing import Any

import structlog

from gtm_studio.domain.clock import utcnow
from gtm_studio.render.model import OfficeTheme, RenderInput, Theme
from gtm_studio.render.powerpoint import slide_count
from gtm_studio.render.registry import REGISTRY
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.ports import SlideCounter

log = structlog.get_logger()


def office_theme(catalog: CatalogService) -> OfficeTheme:
    """``visual.yaml``'s ``office`` block with the template's and the fonts' bytes."""
    office = catalog.office_branding()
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
