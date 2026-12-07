"""The family registry: ``(family, format)`` to a renderer. S39b and S40 register theirs here."""

from collections.abc import Callable

from gtm_studio.domain.drafting import FAMILIES
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.render.html import render_html
from gtm_studio.render.markdown import render_json, render_md
from gtm_studio.render.model import Rendered, RenderInput

Renderer = Callable[[RenderInput], Rendered]

REGISTRY: dict[tuple[str, str], Renderer] = {
    **{(family, "md"): render_md for family in FAMILIES},
    **{(family, "json"): render_json for family in FAMILIES},
    ("generic_doc", "html"): render_html,
    ("classification", "html"): render_html,
    ("deck", "html"): render_html,
}


def renderable_formats(family: str | None, formats: list[str]) -> list[str]:
    """The formats of ``formats`` that have a renderer for ``family``, in the same order."""
    return [fmt for fmt in formats if family is not None and (family, fmt) in REGISTRY]


def render(item: RenderInput, fmt: str, allowed: list[str]) -> Rendered:
    """``InvalidInputError`` for a format the asset type's spec does not list, or one with no renderer yet."""
    if fmt not in allowed:
        raise InvalidInputError(f"{item.asset_name} is not offered as {fmt}")
    renderer = REGISTRY.get((item.family, fmt))
    if renderer is None:
        raise InvalidInputError(f"{fmt} is not available yet for {item.asset_name}")
    return renderer(item)
