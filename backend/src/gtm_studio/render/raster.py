"""SVG to PNG for Word and PowerPoint (S40), which can't be relied on to draw an SVG. resvg is a Rust library
with no system dependency; it uses the installed fonts, as the HTML page does."""

import resvg_py

_ZOOM = 2.0  # pixels per SVG unit: sharp at the size a slide or page shows it


def svg_to_png(svg: str, zoom: float = _ZOOM) -> bytes:
    return bytes(resvg_py.svg_to_bytes(svg_string=svg, zoom=zoom))
