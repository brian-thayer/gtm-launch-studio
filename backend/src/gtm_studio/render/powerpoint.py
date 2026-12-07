"""The PPTX renderer (S40): a draft as slides built on the catalog's deck template.

A deck draft is one slide per draft slide, on the layout its hint maps to (``office.layouts``); a
battlecard or document is a title slide, then one slide per section, continued on another slide when a
section is too long for one. The template's own theme colours are replaced by the catalog's
(``office.theme_colors``), and its theme fonts by ``office.fonts``. The template's master carries the logo
(python-pptx's plain master, used without a template, has none); the footer carries the status and number.
Placeholders are filled by position (the largest body holds the text, a comparison's columns go left to
right) and any left empty is removed. Speaker notes hold the draft's notes and the slide's fact IDs. A chart
or diagram is the S39b SVG as a PNG. Text goes in as runs, never as markup.
"""

import math
import re
from dataclasses import dataclass, field
from io import BytesIO
from typing import cast

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.oxml import serialize_part_xml
from pptx.oxml import parse_xml
from pptx.oxml.xmlchemy import OxmlElement
from pptx.presentation import Presentation as PresentationObject
from pptx.shapes.base import BaseShape
from pptx.shapes.placeholder import SlidePlaceholder
from pptx.slide import Slide, SlideLayout
from pptx.text.text import TextFrame
from pptx.util import Emu, Inches, Pt

from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.render.blocks import Blocks, Line, Part, document_blocks, plain, spans
from gtm_studio.render.model import Rendered, RenderInput, Theme
from gtm_studio.render.raster import svg_to_png
from gtm_studio.render.style import color
from gtm_studio.render.word import STATUS, office_font

PPTX_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"

# python-pptx's own default master, for a catalog with no deck template. Its layout names, not taxonomy.
_DEFAULT_LAYOUTS = {
    "title": "Title Slide",
    "message": "Title and Content",
    "bullets": "Title and Content",
    "comparison": "Two Content",
    "chart": "Title Only",
    "diagram": "Title Only",
    "closing": "Title Slide",
    "section": "Title and Content",
}
_VIEWBOX = re.compile(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+) ([\d.]+)"')
_BODY_TYPES = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.SUBTITLE, PP_PLACEHOLDER.OBJECT}
_SECTION_PT = 18  # a document or battlecard section: denser than a pitch slide
_MIN_PT = 12
_TITLE_PT, _TITLE_MIN_PT = 32, 24  # the template's header size, and how far a long one may shrink
_MAX_LINES = 14  # estimated text lines on one section slide before it continues on the next


@dataclass
class _Slide:
    layout: str
    title: str
    lines: list[Line]
    label: str = ""  # a second, smaller text: the asset's name on the title slide
    part: Part | None = None
    notes: list[str] = field(default_factory=list[str])
    size: float | None = None  # body text size; None keeps the layout's


def _open(theme: Theme) -> PresentationObject:
    template = theme.office.deck_template
    deck = Presentation(BytesIO(template)) if template else Presentation()
    _theme_colours(deck, theme)
    return deck


def _theme_colours(deck: PresentationObject, theme: Theme) -> None:
    """Point each theme slot the catalog maps at the catalog's colour, and the theme's heading and body
    fonts at ``office.fonts``, so every theme-styled shape in the template follows the brand."""
    part = deck.slide_master.part.part_related_by(RT.THEME)
    root = parse_xml(part.blob)
    for role, kind in (("heading", "majorFont"), ("body", "minorFont")):
        latin = root.find(f".//{{{_A}}}{kind}/{{{_A}}}latin")
        family = theme.office.fonts.get(role)
        if latin is not None and family:
            latin.set("typeface", family)
    scheme = root.find(f".//{{{_A}}}clrScheme")
    for slot, role in theme.office.theme_colors.items():
        element = scheme.find(f"{{{_A}}}{slot}") if scheme is not None else None
        if element is None:
            continue
        for child in list(element):
            element.remove(child)
        srgb = OxmlElement("a:srgbClr")
        srgb.set("val", color(theme, role).lstrip("#").upper())
        element.append(srgb)
    part.blob = serialize_part_xml(root)  # pyright: ignore[reportAttributeAccessIssue]


def _layout(deck: PresentationObject, theme: Theme, key: str) -> SlideLayout:
    name = theme.office.layouts.get(key) if theme.office.deck_template else None
    name = name or _DEFAULT_LAYOUTS[key]
    layout = deck.slide_layouts.get_by_name(name)
    if layout is None:
        raise InvalidInputError(f"the deck template has no layout named {name!r}")
    return layout


def _write(frame: TextFrame, lines: list[Line], theme: Theme, size: float | None, body: bool = True) -> None:
    frame.word_wrap = True
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        if line.kind != "item":
            _no_bullet(paragraph)
        if line.lead or line.kind == "sub":
            lead = paragraph.add_run()
            lead.text = f"{line.lead} " if line.lead else ""
            lead.font.bold = True
        for span in spans(line.text):
            run = paragraph.add_run()
            run.text = span.text
            run.font.bold = True if (span.bold or line.kind == "sub") else None
            run.font.italic = True if span.italic else None
            if span.code:
                run.font.name = office_font(theme, "mono")
        if size:
            for run in paragraph.runs:
                run.font.size = Pt(size)
        if body:
            paragraph.space_after = Pt(6)
            if line.kind == "sub" and index:
                paragraph.space_before = Pt(10)


def _no_bullet(paragraph: object) -> None:
    """No bullet on this paragraph: the master bullets every body paragraph, but a plain one is a sentence."""
    p_pr = paragraph._p.get_or_add_pPr()  # pyright: ignore[reportAttributeAccessIssue]
    p_pr.set("indent", "0")
    p_pr.set("marL", "0")
    p_pr.append(OxmlElement("a:buNone"))


def _estimate(lines: list[Line], width: int, size: float, glyph: float = 0.5) -> int:
    """Roughly how many text lines ``lines`` take in a box ``width`` EMU wide at ``size`` points. An average
    body glyph is about half an em wide; the heading face is wider (``glyph`` 0.6)."""
    per_line = max(int(width / 12700 / (size * glyph)), 10)
    return sum(max(1, math.ceil(len(plain(f"{line.lead} {line.text}")) / per_line)) for line in lines)


def _fit(lines: list[Line], width: int, height: int, base: float = 24) -> float:
    """The largest size up to ``base`` at which ``lines`` fit the box, never under ``_MIN_PT``."""
    size = base
    while size > _MIN_PT and _estimate(lines, width, size) * size * 1.25 * 12700 > height:
        size -= 2
    return size


def _bodies(slide: Slide) -> list[SlidePlaceholder]:
    return [ph for ph in slide.placeholders if ph.placeholder_format.type in _BODY_TYPES]  # pyright: ignore[reportReturnType]


def _content_box(deck: PresentationObject) -> tuple[int, int, int, int]:
    width, height = int(deck.slide_width or 0), int(deck.slide_height or 0)
    return int(Inches(0.5)), int(Inches(1.3)), width - int(Inches(1)), height - int(Inches(2.25))


def _picture(slide: Slide, png: bytes, box: tuple[int, int, int, int]) -> None:
    left, top, width, height = box
    px_w, px_h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")  # the PNG IHDR
    scale = min(width / px_w, height / px_h)
    w, h = int(px_w * scale), int(px_h * scale)
    slide.shapes.add_picture(
        BytesIO(png), Emu(left + (width - w) // 2), Emu(top + (height - h) // 2), Emu(w), Emu(h)
    )


def _icon(slide: Slide, deck: PresentationObject, theme: Theme, key: str | None) -> bool:
    """The slide's pictogram at the top right. False when it has none, or the library lacks the key."""
    content = theme.icons.get(key or "")
    if not content:
        return False
    png = content if content.startswith(b"\x89PNG") else svg_to_png(content.decode("utf-8"))
    size = int(Inches(0.6))
    _picture(
        slide, png, (int(deck.slide_width or 0) - size - int(Inches(0.5)), int(Inches(0.35)), size, size)
    )
    return True


def _title(title: BaseShape, text: str, theme: Theme) -> int:
    """Write the title. A one-line header box (most layouts) shrinks the text to fit one line, down to
    ``_TITLE_MIN_PT``; returns how far a title that still wraps pushes the content down, in EMU."""
    frame = cast(SlidePlaceholder, title).text_frame
    width, height = int(title.width or 0), int(title.height or 0)
    if height >= int(Inches(0.6)):  # a title page's big box: the layout's own size
        _write(frame, [Line(text)], theme, None, body=False)
        return 0
    size, lines = _TITLE_PT, [Line(text)]
    while size > _TITLE_MIN_PT and _estimate(lines, width, size, 0.6) > 1:
        size -= 2
    _write(frame, lines, theme, size, body=False)
    return (_estimate(lines, width, size, 0.6) - 1) * int(size * 1.2 * 12700)


def _move(shape: BaseShape, down: int) -> None:
    left, top, width, height = (int(v or 0) for v in (shape.left, shape.top, shape.width, shape.height))
    shape.left, shape.top, shape.width, shape.height = Emu(left), Emu(top + down), Emu(width), Emu(height)


def _narrow(shape: BaseShape, right: int) -> None:
    """Make ``shape`` end at ``right``. A placeholder inherits its box, so all four values are set at once."""
    left, top, width, height = (int(v or 0) for v in (shape.left, shape.top, shape.width, shape.height))
    if left + width > right:
        shape.left, shape.top, shape.width, shape.height = Emu(left), Emu(top), Emu(right - left), Emu(height)


def _aspect(svg: str) -> float:
    """Width over height from the SVG's ``viewBox``; 1 when it has none."""
    match = _VIEWBOX.search(svg)
    width, height = (float(match.group(1)), float(match.group(2))) if match else (1.0, 1.0)
    return width / height if height else 1.0


def _text_box(
    slide: Slide, spec: _Slide, theme: Theme, box: tuple[int, int, int, int], svg: str | None
) -> tuple[int, int, int, int]:
    """The text in its own box; returns the box left for the visual: beside the text, or under it when the
    visual is wide (a flow diagram), so it keeps its size."""
    left, top, width, height = box
    wide = svg is not None and _aspect(svg) > 2.2
    if svg is None:
        text = box
    elif wide:
        text = (left, top, width, int(height * 0.3))
    else:
        text = (left, top, int(width * 0.36), height)
    frame = slide.shapes.add_textbox(*(Emu(v) for v in text)).text_frame
    _write(frame, spec.lines, theme, spec.size or _fit(spec.lines, text[2], text[3], 20))
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            run.font.name = run.font.name or office_font(theme, "body")
    gap = int(Inches(0.3))
    if svg is None:
        return box
    if wide:
        return (left, top + text[3] + gap, width, height - text[3] - gap)
    return (left + text[2] + gap, top, width - text[2] - gap, height)


def _footer(slide: Slide, layout: SlideLayout, text: str, number: int) -> None:
    for ph in layout.placeholders:
        kind = ph.placeholder_format.type
        if kind not in (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER):
            continue
        slide.shapes.clone_placeholder(ph)  # pyright: ignore[reportArgumentType]
        idx = ph.placeholder_format.idx
        clone = cast(SlidePlaceholder, next(p for p in slide.placeholders if p.placeholder_format.idx == idx))
        paragraph = clone.text_frame.paragraphs[0]
        if kind == PP_PLACEHOLDER.FOOTER:
            paragraph.add_run().text = text
            continue
        field_ = OxmlElement("a:fld")
        field_.set("id", "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}")
        field_.set("type", "slidenum")
        value = OxmlElement("a:t")
        value.text = str(number)
        field_.append(value)
        paragraph._p.append(field_)  # pyright: ignore[reportPrivateUsage]


def _drop_empty(slide: Slide) -> None:
    for ph in list(slide.placeholders):
        if not ph.has_text_frame or not cast(SlidePlaceholder, ph).text_frame.text.strip():
            element = ph._element
            element.getparent().remove(element)


def _add(deck: PresentationObject, spec: _Slide, item: RenderInput, number: int) -> None:
    theme = item.theme
    layout = _layout(deck, theme, spec.layout)
    slide = deck.slides.add_slide(layout)
    title = slide.shapes.title
    has_icon = _icon(slide, deck, theme, spec.part.icon if spec.part else None)
    extra = 0
    if title is not None:
        if has_icon:
            _narrow(title, int(deck.slide_width or 0) - int(Inches(1.4)))
        extra = _title(title, spec.title, theme)
    bodies = sorted(_bodies(slide), key=lambda ph: int(ph.width or 0) * int(ph.height or 0), reverse=True)
    for body in bodies if extra else []:
        _move(body, extra)
    visuals = spec.part.visuals if spec.part else []
    left, top, width, height = _content_box(deck)
    box = (left, top + extra, width, height - extra)
    if spec.layout == "comparison" and len(bodies) >= 2 and spec.lines:
        columns = sorted(bodies[:2], key=lambda ph: int(ph.left or 0))
        half = math.ceil(len(spec.lines) / 2)
        for column, lines in zip(columns, (spec.lines[:half], spec.lines[half:]), strict=True):
            size = spec.size or _fit(lines, int(column.width or 0), box[3] - int(Inches(0.2)))
            _write(column.text_frame, lines, theme, size)
    elif bodies and spec.lines and not visuals:
        body = bodies[0]
        size = spec.size or _fit(spec.lines, int(body.width or 0), box[1] + box[3] - int(body.top or 0))
        _write(body.text_frame, spec.lines, theme, size)
    elif spec.lines:  # no body to hold the text, or a visual with it: a text box
        box = _text_box(slide, spec, theme, box, visuals[0].svg if visuals else None)
    if spec.label and len(bodies) >= 2:
        _write(bodies[1].text_frame, [Line(spec.label)], theme, None, body=False)
    for visual in visuals[:1]:
        _picture(slide, svg_to_png(visual.svg), box)
    _footer(slide, layout, f"{item.asset_name}. {STATUS}", number)
    _drop_empty(slide)
    cited = spec.part.cited() if spec.part else []
    notes = [*spec.notes]
    if cited:
        notes.append("Sources: " + ", ".join(cited))
    if notes:
        slide.notes_slide.notes_text_frame.text = "\n\n".join(notes)  # pyright: ignore[reportOptionalMemberAccess]


def _chunks(lines: list[Line], width: int) -> list[list[Line]]:
    """``lines`` cut into slide-sized runs. A sub-heading never ends a chunk."""
    chunks: list[list[Line]] = [[]]
    for line in lines:
        current = chunks[-1]
        if current and _estimate([*current, line], width, _SECTION_PT) > _MAX_LINES:
            carry = [current.pop()] if current[-1].kind == "sub" else []
            chunks.append([*carry, line])
        else:
            current.append(line)
    return [chunk for chunk in chunks if chunk]


def _deck_slides(blocks: Blocks, item: RenderInput) -> list[_Slide]:
    slides = [
        _Slide(part.layout, part.heading, part.lines, part=part, notes=[plain(n.text) for n in part.notes])
        for part in blocks.parts
    ]
    if slides and blocks.missing:
        questions = "\n".join(f"- {plain(line.text)}" for line in blocks.missing)
        slides[0].notes.append(f"Missing inputs, to settle before this deck is used:\n{questions}")
    if slides and slides[0].layout == "title":
        slides[0].label = item.asset_name
    return slides


def _section_slides(blocks: Blocks, item: RenderInput, width: int) -> list[_Slide]:
    slides = [_Slide("title", blocks.title, [], label=item.asset_name)]
    parts = [*blocks.parts]
    if blocks.missing:
        parts.append(Part("Missing inputs", blocks.missing))
    for part in parts:
        chunks = _chunks(part.lines, width)
        for index, chunk in enumerate(chunks):
            heading = part.heading if index == 0 else f"{part.heading} (continued)"
            piece = Part(heading, chunk, fact_ids=part.fact_ids if index == 0 else ())
            slides.append(_Slide("section", heading, chunk, part=piece, size=_SECTION_PT))
    return slides


def render_pptx(item: RenderInput) -> Rendered:
    blocks = document_blocks(item)
    deck = _open(item.theme)
    if item.family == "deck":
        specs = _deck_slides(blocks, item)
    else:
        specs = _section_slides(blocks, item, _content_box(deck)[2])
    for number, spec in enumerate(specs, start=1):
        _add(deck, spec, item, number)
    deck.core_properties.title = blocks.title
    deck.core_properties.author = deck.core_properties.last_modified_by = ""
    out = BytesIO()
    deck.save(out)
    return Rendered(out.getvalue(), PPTX_TYPE, f"{item.asset_key}-v{item.version}.pptx")
