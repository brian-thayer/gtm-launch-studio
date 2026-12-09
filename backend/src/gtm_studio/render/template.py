"""What a deck template holds, read for the catalog check (S40c).

``office.layouts`` in ``brand/visual.yaml`` names layouts of ``office.deck_template``. The PowerPoint
renderer looks each name up when it draws a slide (``powerpoint._layout``), so a wrong name used to surface
as a 422 on a download. ``catalog/source.py`` calls ``layout_names`` while the catalog loads, so it fails the
load instead.

It lives in ``render/`` because python-pptx may only be imported there and in ``adapters/`` (the import-linter
contract "Only adapters read document formats").
"""

from io import BytesIO

from pptx import Presentation


class TemplateUnreadable(Exception):
    """The bytes are not a PowerPoint file python-pptx can open. The message is the library's exception class
    only: it never quotes the file."""


def layout_names(data: bytes) -> list[str]:
    """The slide layouts of a deck template by name, in the template's order (a name can repeat: the
    renderer takes the first). Raises ``TemplateUnreadable`` for anything that is not a usable .pptx:
    python-pptx fails a damaged file with several unrelated exception types (a bad ZIP, a missing part,
    bad XML)."""
    try:
        deck = Presentation(BytesIO(data))
        return [layout.name for layout in deck.slide_layouts]
    except Exception as exc:
        raise TemplateUnreadable(type(exc).__name__) from exc
