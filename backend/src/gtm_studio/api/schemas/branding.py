"""Response model for ``GET /api/branding`` (ADR-0008)."""

from typing import Self

from pydantic import BaseModel

from gtm_studio.services.catalog import BrandingView

BRANDING_PREFIX = "/api/branding"


class BrandingResponse(BaseModel):
    colors: dict[str, str]  # #RRGGBB values keyed by the catalog's colour names
    gradient: list[str]  # hex values, empty when the catalog names none
    fonts: dict[str, str]  # CSS font stacks keyed by role (heading, body, mono)
    logo_url: str | None
    icons: dict[str, str]  # UI slot -> URL

    @classmethod
    def from_view(cls, view: BrandingView) -> Self:
        query = f"?v={view.version}" if view.version else ""
        return cls(
            colors=view.colors,
            gradient=view.gradient,
            fonts=view.fonts,
            logo_url=f"{BRANDING_PREFIX}/logo{query}" if view.has_logo else None,
            icons={slot: f"{BRANDING_PREFIX}/icons/{slot}{query}" for slot in view.icon_slots},
        )
