"""Charts, diagrams and icons as on-brand SVG (S39b). Pure: structured data in, markup out.

The writer only supplies data (``Chart``, ``Diagram``, an icon key); everything here is drawn by code from
the catalog's colours and font stacks, so the brand is applied the same way in every format. Rules:

- Solid colours only, never a gradient, and only the theme's palette (guide p.17). A pictogram is the one
  exception: it is embedded as an image with its own gradient style, as the guide allows (p.29).
- Every SVG has a title and a description that state the data, so it is readable without seeing it.
- Every text is escaped; numbers are formatted by code; an icon is a data-URI ``<image>``, which a
  browser never lets run script, and only an SVG or PNG file is accepted.
- Output is deterministic (no random IDs), so a golden file can pin it.
"""

import base64
import math
from collections.abc import Callable
from html import escape

from gtm_studio.domain.drafting import Chart, Diagram, DiagramNode
from gtm_studio.render.model import Theme
from gtm_studio.render.style import color, font

# Palette roles in the order series and slices take them. Peach is never here (gradients only).
SERIES_ROLES = ("primary", "accent", "dark", "danger", "warning", "secondary")
YScale = Callable[[float], float]
WIDTH = 640
HEIGHT = 360
_MAX_LABEL = 22
HEAD_BAND = 40  # the height of the title's band; a visual drawn for a slide leaves it out (S40b)


def _fmt(value: float) -> str:
    return f"{value:g}"


def _short(text: str, limit: int = _MAX_LABEL) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _wrap(text: str, width: int = 16, lines: int = 3) -> list[str]:
    """Greedy word wrap; the last line is cut with an ellipsis when the text does not fit."""
    words = text.split()
    out: list[str] = []
    current = ""
    for word in words:
        if current and len(current) + 1 + len(word) > width:
            out.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        out.append(current)
    if len(out) > lines:
        out = [*out[: lines - 1], _short(" ".join(out[lines - 1 :]), width)]
    return out or [""]


def icon_data_uri(content: bytes) -> str | None:
    """A ``data:`` URI for an icon file, or None when it is neither an SVG nor a PNG."""
    head = content.lstrip()[:64].lower()
    if head.startswith(b"\x89png") or content.startswith(b"\x89PNG"):
        media = "image/png"
    elif head.startswith((b"<?xml", b"<svg")) and b"<svg" in content[:2000].lower():
        media = "image/svg+xml"
    else:
        return None
    return f"data:{media};base64,{base64.b64encode(content).decode('ascii')}"


def icon_image(theme: Theme, key: str, x: float, y: float, size: float) -> str:
    """The ``<image>`` element for icon ``key``, or an empty string when the theme has no such icon."""
    content = theme.icons.get(key)
    uri = icon_data_uri(content) if content else None
    if uri is None:
        return ""
    return f'<image x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(size)}" height="{_fmt(size)}" href="{uri}"/>'


def _open(theme: Theme, width: float, height: float, title: str, description: str, uid: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_fmt(width)} {_fmt(height)}" '
        f'width="{_fmt(width)}" height="{_fmt(height)}" role="img" '
        f'aria-labelledby="{uid}-t {uid}-d" font-family="{font(theme, "body")}">'
        f'<title id="{uid}-t">{escape(title)}</title><desc id="{uid}-d">{escape(description)}</desc>'
        f'<rect width="{_fmt(width)}" height="{_fmt(height)}" fill="{color(theme, "background")}"/>'
    )


def _series_color(theme: Theme, index: int) -> str:
    return color(theme, SERIES_ROLES[index % len(SERIES_ROLES)])


def _chart_description(chart: Chart) -> str:
    unit = f" {chart.unit.strip()}" if chart.unit.strip() else ""
    parts = [
        f"{series.name.strip()}: "
        + ", ".join(f"{p.label.strip()} {_fmt(p.value)}{unit}" for p in series.points)
        for series in chart.series
    ]
    return f"{chart.kind} chart. " + ". ".join(parts)


def chart_svg(chart: Chart, theme: Theme, uid: str = "chart", *, heading: bool = True) -> str:
    """A bar, line or pie chart. A pie shows the first series only and skips values at or below zero.
    ``heading=False`` leaves out the visible title and its band, for a slide whose own title is the message
    (the SVG's ``<title>`` and ``<desc>`` stay)."""
    title = chart.title.strip() or "Chart"
    head = _open(theme, WIDTH, HEIGHT - (0 if heading else HEAD_BAND), title, _chart_description(chart), uid)
    body = _pie(chart, theme) if chart.kind == "pie" else _axes_chart(chart, theme)
    if not heading:
        return f'{head}<g transform="translate(0,-{HEAD_BAND})">{body}</g></svg>'
    text = color(theme, "text")
    visible = (
        f'<text x="24" y="30" font-size="18" font-weight="500" fill="{text}" '
        f'font-family="{font(theme, "heading")}">{escape(_short(title, 70))}</text>'
    )
    return f"{head}{visible}{body}</svg>"


def _legend(chart: Chart, theme: Theme, x: float, y: float) -> str:
    out: list[str] = []
    left = x
    for index, series in enumerate(chart.series):
        name = _short(series.name, 18)
        out.append(
            f'<rect x="{_fmt(left)}" y="{_fmt(y)}" width="12" height="12" '
            f'fill="{_series_color(theme, index)}"/>'
            f'<text x="{_fmt(left + 18)}" y="{_fmt(y + 11)}" font-size="12" '
            f'fill="{color(theme, "text")}">{escape(name)}</text>'
        )
        left += 36 + len(name) * 7
    return "".join(out)


def _axes_chart(chart: Chart, theme: Theme) -> str:
    labels: list[str] = []
    for series in chart.series:
        for point in series.points:
            if point.label not in labels:
                labels.append(point.label)
    values = [p.value for s in chart.series for p in s.points]
    if not labels or not values:
        return ""
    low, high = min(0.0, *values), max(0.0, *values)
    if high == low:
        high = low + 1
    left, right, top, bottom = 56.0, WIDTH - 24.0, 56.0, HEIGHT - 70.0
    if len(chart.series) > 1:
        bottom -= 4

    def y_of(value: float) -> float:
        return bottom - (value - low) / (high - low) * (bottom - top)

    muted = color(theme, "text_muted")
    border = color(theme, "border")
    text = color(theme, "text")
    zero = y_of(0)
    out = [
        f'<line x1="{_fmt(left)}" y1="{_fmt(zero)}" x2="{_fmt(right)}" y2="{_fmt(zero)}" stroke="{muted}"/>'
    ]
    for tick in (low, high) if low < 0 else (high,):
        out.append(
            f'<line x1="{_fmt(left)}" y1="{_fmt(y_of(tick))}" x2="{_fmt(right)}" y2="{_fmt(y_of(tick))}" '
            f'stroke="{border}" stroke-dasharray="4 4"/>'
            f'<text x="{_fmt(left - 6)}" y="{_fmt(y_of(tick) + 4)}" font-size="11" text-anchor="end" '
            f'fill="{muted}">{_fmt(tick)}</text>'
        )
    slot = (right - left) / len(labels)
    for column, label in enumerate(labels):
        center = left + slot * (column + 0.5)
        out.append(
            f'<text x="{_fmt(center)}" y="{_fmt(bottom + 36 if zero >= bottom - 1 else zero + 18)}" '
            f'font-size="12" text-anchor="middle" fill="{text}">{escape(_short(label, 14))}</text>'
        )
    if chart.kind == "bar":
        out += _bars(chart, theme, labels, left, slot, y_of, zero)
    else:
        out += _lines(chart, theme, labels, left, slot, y_of)
    out.append(_legend(chart, theme, left, HEIGHT - 26) if len(chart.series) > 1 else "")
    if chart.unit.strip():
        out.append(
            f'<text x="{_fmt(right)}" y="{_fmt(HEIGHT - 17)}" font-size="11" text-anchor="end" '
            f'fill="{muted}">{escape(_short(chart.unit.strip(), 30))}</text>'
        )
    return "".join(out)


def _bars(
    chart: Chart, theme: Theme, labels: list[str], left: float, slot: float, y_of: YScale, zero: float
) -> list[str]:
    out: list[str] = []
    count = len(chart.series)
    group = slot * 0.7
    width = group / count
    text = color(theme, "text")
    for s_index, series in enumerate(chart.series):
        for point in series.points:
            column = labels.index(point.label)
            x = left + slot * column + (slot - group) / 2 + width * s_index
            y = y_of(point.value)
            top, height = (y, zero - y) if point.value >= 0 else (zero, y - zero)
            out.append(
                f'<rect x="{_fmt(round(x, 2))}" y="{_fmt(round(top, 2))}" '
                f'width="{_fmt(round(width - 2, 2))}" '
                f'height="{_fmt(round(max(height, 0.5), 2))}" fill="{_series_color(theme, s_index)}"/>'
                f'<text x="{_fmt(round(x + (width - 2) / 2, 2))}" '
                f'y="{_fmt(round(top - 5 if point.value >= 0 else top + height + 13, 2))}" font-size="11" '
                f'text-anchor="middle" fill="{text}">{_fmt(point.value)}</text>'
            )
    return out


def _lines(
    chart: Chart, theme: Theme, labels: list[str], left: float, slot: float, y_of: YScale
) -> list[str]:
    out: list[str] = []
    text = color(theme, "text")
    for s_index, series in enumerate(chart.series):
        stroke = _series_color(theme, s_index)
        points = [(left + slot * (labels.index(p.label) + 0.5), y_of(p.value), p) for p in series.points]
        if len(points) > 1:
            path = " ".join(f"{_fmt(round(x, 2))},{_fmt(round(y, 2))}" for x, y, _ in points)
            out.append(f'<polyline points="{path}" fill="none" stroke="{stroke}" stroke-width="3"/>')
        for x, y, point in points:
            out.append(
                f'<circle cx="{_fmt(round(x, 2))}" cy="{_fmt(round(y, 2))}" r="5" fill="{stroke}"/>'
                f'<text x="{_fmt(round(x, 2))}" y="{_fmt(round(y - 10, 2))}" font-size="11" '
                f'text-anchor="middle" fill="{text}">{_fmt(point.value)}</text>'
            )
    return out


def _pie(chart: Chart, theme: Theme) -> str:
    series = chart.series[0] if chart.series else None
    points = [p for p in (series.points if series else []) if p.value > 0]
    total = sum(p.value for p in points)
    if total <= 0:
        return ""
    cx, cy, radius, hole = 190.0, 205.0, 125.0, 60.0
    out: list[str] = []
    angle = -math.pi / 2
    for index, point in enumerate(points):
        sweep = point.value / total * 2 * math.pi
        end = angle + (sweep if sweep < 2 * math.pi else 2 * math.pi - 1e-4)
        large = 1 if end - angle > math.pi else 0
        ox0, oy0 = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
        ox1, oy1 = cx + radius * math.cos(end), cy + radius * math.sin(end)
        ix1, iy1 = cx + hole * math.cos(end), cy + hole * math.sin(end)
        ix0, iy0 = cx + hole * math.cos(angle), cy + hole * math.sin(angle)
        path = (
            f"M{ox0:.2f},{oy0:.2f} A{radius:g},{radius:g} 0 {large} 1 {ox1:.2f},{oy1:.2f} "
            f"L{ix1:.2f},{iy1:.2f} A{hole:g},{hole:g} 0 {large} 0 {ix0:.2f},{iy0:.2f} Z"
        )
        out.append(
            f'<path d="{path}" fill="{_series_color(theme, index)}" '
            f'stroke="{color(theme, "background")}" stroke-width="2"/>'
        )
        angle += sweep
    text = color(theme, "text")
    unit = f" {chart.unit.strip()}" if chart.unit.strip() else ""
    for index, point in enumerate(points):
        top = 70 + index * 24
        share = point.value / total * 100
        out.append(
            f'<rect x="360" y="{top}" width="14" height="14" fill="{_series_color(theme, index)}"/>'
            f'<text x="382" y="{top + 12}" font-size="13" fill="{text}">'
            f"{escape(_short(point.label, 26))}: {_fmt(point.value)}{escape(unit)} ({share:.0f}%)</text>"
        )
    return "".join(out)


# ------------------------------------------------------------------ diagrams
BOX_W = 132.0
BOX_H = 64.0


def _positions(diagram: Diagram) -> tuple[dict[str, tuple[float, float]], float, float]:
    """Box centres by node ID, and the canvas size."""
    nodes = diagram.nodes
    ids = [n.id for n in nodes]
    if diagram.kind == "cycle" and len(nodes) > 2:
        radius = max(110.0, len(nodes) * 28.0)
        size = 2 * radius + BOX_W + 48
        centre = size / 2
        spots = {
            node.id: (
                round(centre + radius * math.cos(-math.pi / 2 + 2 * math.pi * i / len(nodes)), 2),
                round(centre + radius * math.sin(-math.pi / 2 + 2 * math.pi * i / len(nodes)), 2),
            )
            for i, node in enumerate(nodes)
        }
        return spots, size, size - 40
    if diagram.kind == "hierarchy":
        depth = {node_id: 0 for node_id in ids}
        for _ in ids:  # relax: a child sits one below its parent
            for edge in diagram.edges:
                if edge.source in depth and edge.target in depth and depth[edge.target] <= depth[edge.source]:
                    depth[edge.target] = min(depth[edge.source] + 1, len(ids))
        rows: dict[int, list[str]] = {}
        for node_id in ids:
            rows.setdefault(depth[node_id], []).append(node_id)
        widest = max(len(row) for row in rows.values()) if rows else 1
        width = max(widest * (BOX_W + 28) + 20, WIDTH)
        spots = {}
        for level, row in rows.items():
            for i, node_id in enumerate(row):
                spots[node_id] = (round(width * (i + 0.5) / len(row), 2), 96.0 + level * (BOX_H + 56))
        return spots, width, 96.0 + max(rows, default=0) * (BOX_H + 56) + BOX_H
    per_row = 4
    cols = min(per_row, max(len(nodes), 1))
    spots = {
        node.id: (
            44 + BOX_W / 2 + (i % per_row) * (BOX_W + 52),
            96.0 + (i // per_row) * (BOX_H + 56),
        )
        for i, node in enumerate(nodes)
    }
    rows_count = (len(nodes) + per_row - 1) // per_row
    return spots, 88 + cols * BOX_W + (cols - 1) * 52, 96.0 + (rows_count - 1) * (BOX_H + 56) + BOX_H


def _clip(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    """Where the line from centre ``a`` towards ``b`` leaves a box centred on ``a``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0 and dy == 0:
        return a
    scale = min((BOX_W / 2 + 3) / abs(dx) if dx else math.inf, (BOX_H / 2 + 3) / abs(dy) if dy else math.inf)
    return a[0] + dx * scale, a[1] + dy * scale


def _node(theme: Theme, node: DiagramNode, centre: tuple[float, float]) -> str:
    x, y = centre[0] - BOX_W / 2, centre[1] - BOX_H / 2
    has_icon = bool(node.icon and node.icon in theme.icons)
    lines = _wrap(node.label.strip(), 12 if has_icon else 16)
    tx = centre[0] + (12 if has_icon else 0)
    first = centre[1] - (len(lines) - 1) * 7 + 4
    spans = "".join(
        f'<text x="{_fmt(round(tx, 2))}" y="{_fmt(round(first + i * 14, 2))}" font-size="12" '
        f'text-anchor="middle" fill="{color(theme, "text")}">{escape(line)}</text>'
        for i, line in enumerate(lines)
    )
    box = (
        f'<rect x="{_fmt(round(x, 2))}" y="{_fmt(round(y, 2))}" width="{_fmt(BOX_W)}" height="{_fmt(BOX_H)}" '
        f'rx="8" fill="{color(theme, "surface")}" stroke="{color(theme, "primary")}" stroke-width="2"/>'
    )
    icon = icon_image(theme, node.icon, x + 6, centre[1] - 14, 28) if has_icon else ""
    return box + icon + spans


def diagram_svg(diagram: Diagram, theme: Theme, uid: str = "diagram", *, heading: bool = True) -> str:
    """A flow, hierarchy or cycle: boxes and arrows laid out by code. Nodes or edges that refer to an
    unknown node are skipped (the visuals check reports them). ``heading=False`` leaves out the visible
    title and its band, as in ``chart_svg``."""
    title = diagram.title.strip() or "Diagram"
    spots, width, height = _positions(diagram)
    names = {n.id: n.label.strip() for n in diagram.nodes}
    links = [e for e in diagram.edges if e.source in spots and e.target in spots]
    description = f"{diagram.kind} diagram. Parts: {', '.join(names.values())}." + "".join(
        f" {names[e.source]} to {names[e.target]}"
        + (f" ({e.label.strip()})" if e.label.strip() else "")
        + "."
        for e in links
    )
    height = max(height + 30, 140) - (0 if heading else HEAD_BAND)
    marker = f"{uid}-arrow"
    muted = color(theme, "text_muted")
    out = [
        _open(theme, width, height, title, description, uid),
        f'<defs><marker id="{marker}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" '
        f'orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{muted}"/></marker></defs>',
    ]
    if heading:
        out.append(
            f'<text x="24" y="30" font-size="18" font-weight="500" fill="{color(theme, "text")}" '
            f'font-family="{font(theme, "heading")}">{escape(_short(title, 70))}</text>'
        )
    else:
        out.append(f'<g transform="translate(0,-{HEAD_BAND})">')
    for edge in links:
        start, end = spots[edge.source], spots[edge.target]
        if start == end:
            continue
        a, b = _clip(start, end), _clip(end, start)
        out.append(
            f'<line x1="{_fmt(round(a[0], 2))}" y1="{_fmt(round(a[1], 2))}" x2="{_fmt(round(b[0], 2))}" '
            f'y2="{_fmt(round(b[1], 2))}" stroke="{muted}" stroke-width="2" marker-end="url(#{marker})"/>'
        )
        if edge.label.strip():
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            out.append(
                f'<text x="{_fmt(round(mx, 2))}" y="{_fmt(round(my - 6, 2))}" font-size="11" '
                f'text-anchor="middle" fill="{muted}" stroke="{color(theme, "background")}" '
                f'stroke-width="3" paint-order="stroke">{escape(_short(edge.label, 20))}</text>'
            )
    out += [_node(theme, node, spots[node.id]) for node in diagram.nodes if node.id in spots]
    if not heading:
        out.append("</g>")
    out.append("</svg>")
    return "".join(out)
