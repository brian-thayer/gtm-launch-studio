"""The family registry: ``(family, format)`` to a renderer. S39b, S40 and S40e register theirs here.

``NOT_YET`` in the render tests lists every format the real catalog offers that has no entry here.
"""

from collections.abc import Callable

from gtm_studio.domain.drafting import FAMILIES
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.render.html import render_html
from gtm_studio.render.markdown import render_json, render_md
from gtm_studio.render.model import Rendered, RenderInput
from gtm_studio.render.pdf import render_pdf
from gtm_studio.render.powerpoint import render_pptx
from gtm_studio.render.word import render_docx

Renderer = Callable[[RenderInput], Rendered]

REGISTRY: dict[tuple[str, str], Renderer] = {
    **{(family, "md"): render_md for family in FAMILIES},
    **{(family, "json"): render_json for family in FAMILIES},
    ("generic_doc", "html"): render_html,
    ("classification", "html"): render_html,
    ("deck", "html"): render_html,
    ("battlecard", "html"): render_html,
    **{(family, "pdf"): render_pdf for family in ("generic_doc", "classification", "deck", "battlecard")},
    **{(family, "docx"): render_docx for family in ("generic_doc", "classification", "deck")},
    **{(family, "pptx"): render_pptx for family in ("generic_doc", "battlecard", "deck")},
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
