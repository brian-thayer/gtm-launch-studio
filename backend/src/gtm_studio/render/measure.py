"""Text measurement from font files (S40b). Pure: font bytes and numbers in, a line count out. No Office.

A PowerPoint text box does not shrink or grow by itself in a file python-pptx writes, so the renderer has to
know how many lines a text takes before it picks a size or cuts a section into slides. ``FontFace`` loads one
font file with Pillow; ``measure_text`` wraps words greedily at a width. Without a font file it estimates
from character counts, which is what the renderer did before S40b.
"""

import math
from collections.abc import Callable
from io import BytesIO

from PIL import ImageFont

_EM = 100  # the size a font is loaded at: advance widths scale linearly to any point size
GLYPH = 0.5  # the estimate's average glyph width, in ems (a heading face is wider: about 0.6)
WIDTH_MARGIN = 1.05  # PowerPoint sets text a little wider than a sum of advances (bold lead-ins, kerning)


class FontFace:
    """One font file, loaded once. ``width(text, size)`` is the advance width of ``text`` set at ``size``."""

    def __init__(self, font: ImageFont.FreeTypeFont) -> None:
        self._font = font

    @classmethod
    def load(cls, data: bytes) -> "FontFace | None":
        """The face in ``data`` (a TrueType or OpenType file), or None when Pillow cannot read it. The basic
        layout engine is used so the result does not depend on whether raqm is installed."""
        try:
            return cls(ImageFont.truetype(BytesIO(data), _EM, layout_engine=ImageFont.Layout.BASIC))
        except (OSError, ValueError):
            return None

    def width(self, text: str, size: float) -> float:
        return self._font.getlength(text) * size / _EM


def measure_text(
    text: str, font: FontFace | None, size_pt: float, width_pt: float, *, glyph: float = GLYPH
) -> int:
    """How many lines ``text`` needs at ``size_pt`` in a box ``width_pt`` wide: words wrap greedily, each
    newline starts a paragraph, and a word wider than the box breaks over lines. With no ``font`` the width
    of a word is its character count times ``glyph`` ems. Always at least one line."""
    if size_pt <= 0 or width_pt <= 0:
        return 1
    width_of: Callable[[str], float] = (
        (lambda word: font.width(word, size_pt)) if font else (lambda word: len(word) * size_pt * glyph)
    )
    space = width_of(" ") * WIDTH_MARGIN
    total = 0
    for paragraph in text.split("\n"):
        lines, used = 1, 0.0
        for word in paragraph.split():
            size = width_of(word) * WIDTH_MARGIN
            gap = space if used else 0.0
            if used and used + gap + size > width_pt:
                lines, used, gap = lines + 1, 0.0, 0.0
            if size > width_pt:
                broken = math.ceil(size / width_pt) - 1
                lines += broken
                used = size - broken * width_pt
            else:
                used += gap + size
        total += lines
    return max(total, 1)
