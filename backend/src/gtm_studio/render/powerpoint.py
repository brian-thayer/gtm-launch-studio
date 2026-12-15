"""The PPTX renderer (S40): a draft as slides built on the catalog's deck template.

A deck draft is one slide per draft slide, on the layout its hint maps to (``office.layouts``); a
battlecard or document is a title slide, then one slide per section, continued on another slide when a
section is too long for one. The template's own theme colours are replaced by the catalog's
(``office.theme_colors``), and its theme fonts by ``office.fonts``. The template's master carries the logo
(python-pptx's plain master, used without a template, has none); the footer carries the status and number.
Placeholders are filled by position (the largest body holds the text, a comparison's columns go left to
right) and any left empty is removed. Speaker notes hold the draft's notes and the slide's fact IDs. A chart
or diagram is the S39b SVG as a PNG, drawn without its own title (the slide's title is the message); every
visual of a slide is drawn, and a comparison slide's visual goes below its two columns.

Text size and where a section continues come from measuring the text in the catalog's font files
(``office.font_files``, S40b); a family with no file is estimated from character counts. A deck over its
asset type's ``max_slides`` is flagged in the first slide's notes and never cut (a renderer drops nothing).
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
from gtm_studio.render.blocks import Blocks, Line, Part, clean, document_blocks, plain, spans
from gtm_studio.render.measure import GLYPH, FontFace, measure_text
from gtm_studio.render.model import Rendered, RenderInput, Theme
from gtm_studio.render.raster import svg_to_png
from gtm_studio.render.style import color
from gtm_studio.render.word import office_font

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
_MAX_LINES = 14  # measured text lines on one section slide before it continues on the next
_HEADING_GLYPH = 0.6  # the heading face is wider than the body's: the estimate's glyph width for a title
# What a text box takes besides its text (PowerPoint's defaults and what ``_write`` sets), in points.
_INSET_PT = 14.4  # left and right insets, 0.1 in each
_VINSET_PT = 7.2  # top and bottom insets, 0.05 in each
_BULLET_PT = 20  # a list item's hanging indent
_LEADING = 1.2  # a line's height in ems
_SPACE_AFTER_PT, _SPACE_BEFORE_PT = 6, 10  # between paragraphs, and before a sub-heading
_COLUMN_SHARE = (
    0.45  # a comparison slide with a visual: the most of the content box's height its columns take
)
_TEXT_SHARE = 0.3  # a slide with a wide visual (or several): the most of the box's height its text takes
_WIDE = 2.2  # a visual wider than this (a flow diagram) goes under the text, not beside it
_GAP = int(Inches(0.2))

Box = tuple[int, int, int, int]  # left, top, width, height, in EMU


@dataclass
class _Slide:
    layout: str
    title: str
    lines: list[Line]
    label: str = ""  # a second, smaller text: the asset's name on the title slide
    part: Part | None = None
    notes: list[str] = field(default_factory=list[str])
    size: float | None = None  # body text size; None keeps the layout's


@dataclass(frozen=True)
class _Faces:
    """The faces text is measured in. None for a family with no font file: its text is estimated."""

    heading: FontFace | None = None
    body: FontFace | None = None


def _faces(theme: Theme) -> _Faces:
    def load(role: str) -> FontFace | None:
        family = theme.office.fonts.get(role)
        data = theme.office.font_files.get(family) if family else None
        return FontFace.load(data) if data else None

    return _Faces(load("heading"), load("body"))


def _template(theme: Theme) -> PresentationObject:
    template = theme.office.deck_template
    return Presentation(BytesIO(template)) if template else Presentation()


def _open(theme: Theme) -> PresentationObject:
    deck = _template(theme)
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
            paragraph.space_after = Pt(_SPACE_AFTER_PT)
            if line.kind == "sub" and index:
                paragraph.space_before = Pt(_SPACE_BEFORE_PT)


def _no_bullet(paragraph: object) -> None:
    """No bullet on this paragraph: the master bullets every body paragraph, but a plain one is a sentence."""
    p_pr = paragraph._p.get_or_add_pPr()  # pyright: ignore[reportAttributeAccessIssue]
    p_pr.set("indent", "0")
    p_pr.set("marL", "0")
    p_pr.append(OxmlElement("a:buNone"))


def _line_counts(
    lines: list[Line], width: int, size: float, face: FontFace | None, glyph: float = GLYPH
) -> list[int]:
    """How many text lines each of ``lines`` takes in a box ``width`` EMU wide at ``size`` points, measured
    in ``face`` (estimated without one). A list item loses its hanging indent."""
    room = width / 12700 - _INSET_PT
    return [
        measure_text(
            plain(f"{line.lead} {line.text}".strip()),
            face,
            size,
            room - (_BULLET_PT if line.kind == "item" else 0),
            glyph=glyph,
        )
        for line in lines
    ]


def _height(lines: list[Line], width: int, size: float, face: FontFace | None) -> float:
    """The points of height ``lines`` take at ``size``: measured lines at ``_LEADING``, plus the spacing that
    ``_write`` puts between paragraphs."""
    total = sum(_line_counts(lines, width, size, face)) * size * _LEADING
    for index, line in enumerate(lines):
        total += _SPACE_AFTER_PT + (_SPACE_BEFORE_PT if line.kind == "sub" and index else 0)
    return total


def _need(lines: list[Line], width: int, size: float, face: FontFace | None) -> int:
    """The box height in EMU that ``lines`` take at ``size`` in a box ``width`` EMU wide."""
    return math.ceil((_height(lines, width, size, face) + _VINSET_PT) * 12700)  # up: never a box too short


def _fit(lines: list[Line], width: int, height: int, face: FontFace | None, base: float = 24) -> float:
    """The largest size up to ``base`` at which ``lines`` fit a box ``width`` by ``height`` EMU, never under
    ``_MIN_PT`` (a slide cannot grow: a deck is one slide per draft slide)."""
    size = base
    room = height / 12700 - _VINSET_PT
    while size > _MIN_PT and _height(lines, width, size, face) > room:
        size -= 2
    return size


def _bodies(slide: Slide) -> list[SlidePlaceholder]:
    return [ph for ph in slide.placeholders if ph.placeholder_format.type in _BODY_TYPES]  # pyright: ignore[reportReturnType]


def _content_box(deck: PresentationObject) -> Box:
    width, height = int(deck.slide_width or 0), int(deck.slide_height or 0)
    return int(Inches(0.5)), int(Inches(1.3)), width - int(Inches(1)), height - int(Inches(2.25))


def _picture(slide: Slide, png: bytes, box: Box) -> None:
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


def _title(title: BaseShape, text: str, theme: Theme, face: FontFace | None) -> int:
    """Write the title. A one-line header box (most layouts) shrinks the text to fit one line, down to
    ``_TITLE_MIN_PT``; returns how far a title that still wraps pushes the content down, in EMU."""
    frame = cast(SlidePlaceholder, title).text_frame
    width, height = int(title.width or 0), int(title.height or 0)
    if height >= int(Inches(0.6)):  # a title page's big box: the layout's own size
        _write(frame, [Line(text)], theme, None, body=False)
        return 0
    room = width / 12700 - _INSET_PT
    size = _TITLE_PT
    while size > _TITLE_MIN_PT and measure_text(text, face, size, room, glyph=_HEADING_GLYPH) > 1:
        size -= 2
    wrapped = measure_text(text, face, size, room, glyph=_HEADING_GLYPH)
    _write(frame, [Line(text)], theme, size, body=False)
    return (wrapped - 1) * int(size * _LEADING * 12700)


def _resize(shape: BaseShape, *, down: int = 0, height: int | None = None) -> None:
    """Move ``shape`` down and/or set its height. A placeholder inherits its box, so all four are written."""
    left, top, width, tall = (int(v or 0) for v in (shape.left, shape.top, shape.width, shape.height))
    shape.left, shape.top, shape.width = Emu(left), Emu(top + down), Emu(width)
    shape.height = Emu(tall if height is None else height)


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


def _cells(box: Box, aspects: list[float]) -> list[Box]:
    """Where each visual goes in ``box``. One fills it (the picture is fitted and centred there). Several go
    side by side or stacked, whichever leaves the pictures larger for their shapes, so a chart and a
    diagram both show and never overlap."""
    if len(aspects) <= 1:
        return [box] * len(aspects)
    left, top, width, height = box
    gaps = _GAP * (len(aspects) - 1)
    row_h = max(min(height, (width - gaps) / sum(aspects)), 1.0)  # side by side: one height, widths by shape
    col_w = max(min(width, (height - gaps) / sum(1 / a for a in aspects)), 1.0)  # stacked: one width
    cells: list[Box] = []
    if row_h * row_h * sum(aspects) >= col_w * col_w * sum(1 / a for a in aspects):
        x = left + (width - (row_h * sum(aspects) + gaps)) / 2
        y = top + (height - row_h) / 2
        for aspect in aspects:
            cells.append((int(x), int(y), int(row_h * aspect), int(row_h)))
            x += row_h * aspect + _GAP
    else:
        y = top + (height - (col_w * sum(1 / a for a in aspects) + gaps)) / 2
        x = left + (width - col_w) / 2
        for aspect in aspects:
            cells.append((int(x), int(y), int(col_w), int(col_w / aspect)))
            y += col_w / aspect + _GAP
    return cells


def _text_box(
    slide: Slide, spec: _Slide, theme: Theme, box: Box, svgs: list[str], face: FontFace | None
) -> Box:
    """The text in its own box; returns the box left for the visuals: beside the text, or under it when
    there are several or the visual is wide (a flow diagram), so each keeps its size. Under the visuals'
    text takes only the height it needs, up to 30% of the box, and the visuals get the rest."""
    left, top, width, height = box
    wide = len(svgs) > 1 or (len(svgs) == 1 and _aspect(svgs[0]) > _WIDE)
    if not svgs:
        text = box
    elif wide:
        text = (left, top, width, int(height * _TEXT_SHARE))
    else:
        text = (left, top, int(width * 0.36), height)
    size = spec.size or _fit(spec.lines, text[2], text[3], face, 20)
    if wide:
        text = (*text[:3], min(text[3], _need(spec.lines, text[2], size, face)))
    frame = slide.shapes.add_textbox(*(Emu(v) for v in text)).text_frame
    _write(frame, spec.lines, theme, size)
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            run.font.name = run.font.name or office_font(theme, "body")
    if not svgs:
        return box
    if wide:
        return (left, top + text[3] + _GAP, width, height - text[3] - _GAP)
    return (left + text[2] + _GAP, top, width - text[2] - _GAP, height)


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


def _add(deck: PresentationObject, spec: _Slide, item: RenderInput, number: int, faces: _Faces) -> None:
    theme = item.theme
    layout = _layout(deck, theme, spec.layout)
    slide = deck.slides.add_slide(layout)
    title = slide.shapes.title
    has_icon = _icon(slide, deck, theme, spec.part.icon if spec.part else None)
    extra = 0
    if title is not None:
        if has_icon:
            _narrow(title, int(deck.slide_width or 0) - int(Inches(1.4)))
        extra = _title(title, spec.title, theme, faces.heading)
    bodies = sorted(_bodies(slide), key=lambda ph: int(ph.width or 0) * int(ph.height or 0), reverse=True)
    for body in bodies if extra else []:
        _resize(body, down=extra)
    visuals = spec.part.visuals if spec.part else []
    svgs = [visual.slide_svg or visual.svg for visual in visuals]  # the slide's title is the message
    left, top, width, height = _content_box(deck)
    box = (left, top + extra, width, height - extra)
    region = box  # what is left for the visuals
    if spec.layout == "comparison" and len(bodies) >= 2 and spec.lines:
        columns = sorted(bodies[:2], key=lambda ph: int(ph.left or 0))
        half = math.ceil(len(spec.lines) / 2)
        halves = (spec.lines[:half], spec.lines[half:])
        widths = [int(column.width or 0) for column in columns]
        room = int(box[3] * _COLUMN_SHARE) if svgs else box[3] - int(Inches(0.2))
        sizes = [
            spec.size or _fit(lines, w, room, faces.body) for lines, w in zip(halves, widths, strict=True)
        ]
        if svgs:
            # The columns shrink to what the taller one's text needs (at most their share); the visuals take
            # the rest. The taller, not the shorter: both columns share one height.
            needs = [
                _need(lines, w, s, faces.body) for lines, w, s in zip(halves, widths, sizes, strict=True)
            ]
            room = min(room, max(needs))
            for column in columns:
                _resize(column, height=room)
            below = max(int(column.top or 0) for column in columns) + room + _GAP
            region = (box[0], below, box[2], max(box[1] + box[3] - below, 1))
        for column, lines, size in zip(columns, halves, sizes, strict=True):
            _write(column.text_frame, lines, theme, size)
    elif bodies and spec.lines and not svgs:
        body = bodies[0]
        room = box[1] + box[3] - int(body.top or 0)
        size = spec.size or _fit(spec.lines, int(body.width or 0), room, faces.body)
        _write(body.text_frame, spec.lines, theme, size)
    elif spec.lines:  # no body to hold the text, or visuals with it: a text box
        region = _text_box(slide, spec, theme, box, svgs, faces.body)
    if spec.label and len(bodies) >= 2:
        _write(bodies[1].text_frame, [Line(spec.label)], theme, None, body=False)
    for cell, svg in zip(_cells(region, [_aspect(svg) for svg in svgs]), svgs, strict=True):
        _picture(slide, svg_to_png(svg), cell)
    _footer(slide, layout, f"{item.asset_name}. {clean(item.status_label)}", number)  # a name (S36)
    _drop_empty(slide)
    cited = spec.part.cited() if spec.part else []
    notes = [*spec.notes]
    if cited:
        notes.append("Sources: " + ", ".join(cited))
    if notes:
        slide.notes_slide.notes_text_frame.text = "\n\n".join(notes)  # pyright: ignore[reportOptionalMemberAccess]


def _chunks(lines: list[Line], width: int, face: FontFace | None) -> list[list[Line]]:
    """``lines`` cut into slide-sized runs. A sub-heading never ends a chunk."""
    chunks: list[list[Line]] = [[]]
    for line in lines:
        current = chunks[-1]
        if current and sum(_line_counts([*current, line], width, _SECTION_PT, face)) > _MAX_LINES:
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


def _section_slides(blocks: Blocks, item: RenderInput, width: int, face: FontFace | None) -> list[_Slide]:
    slides = [_Slide("title", blocks.title, [], label=item.asset_name)]
    parts = [*blocks.parts]
    if blocks.missing:
        parts.append(Part("Missing inputs", blocks.missing))
    for part in parts:
        chunks = _chunks(part.lines, width, face)
        for index, chunk in enumerate(chunks):
            heading = part.heading if index == 0 else f"{part.heading} (continued)"
            piece = Part(heading, chunk, fact_ids=part.fact_ids if index == 0 else ())
            slides.append(_Slide("section", heading, chunk, part=piece, size=_SECTION_PT))
    return slides


def _slides(deck: PresentationObject, blocks: Blocks, item: RenderInput, faces: _Faces) -> list[_Slide]:
    """The slides the draft becomes, before anything is drawn: one per draft slide for a deck, a title slide
    and the sections (continued where one is too long) for any other family."""
    if item.family == "deck":
        return _deck_slides(blocks, item)
    return _section_slides(blocks, item, _content_box(deck)[2], faces.body)


def slide_count(item: RenderInput) -> int:
    """How many slides ``render_pptx`` makes for ``item``, without drawing any. The same planning code
    runs, so the answer matches the file; ``InvalidInputError`` for a draft the family cannot read."""
    return len(_slides(_template(item.theme), document_blocks(item), item, _faces(item.theme)))


def render_pptx(item: RenderInput) -> Rendered:
    blocks = document_blocks(item)
    deck = _open(item.theme)
    faces = _faces(item.theme)
    specs = _slides(deck, blocks, item, faces)
    if item.max_slides is not None and len(specs) > item.max_slides:
        specs[0].notes.append(
            f"Length: this file has {len(specs)} slides, over the limit of {item.max_slides} for this asset. "
            "Nothing was cut: shorten the draft, or raise the limit in the catalog."
        )
    for number, spec in enumerate(specs, start=1):
        _add(deck, spec, item, number, faces)
    deck.core_properties.title = blocks.title
    deck.core_properties.author = deck.core_properties.last_modified_by = ""
    out = BytesIO()
    deck.save(out)
    return Rendered(out.getvalue(), PPTX_TYPE, f"{item.asset_key}-v{item.version}.pptx")
