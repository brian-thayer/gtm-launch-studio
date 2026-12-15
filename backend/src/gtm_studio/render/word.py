"""The DOCX renderer (S40): a draft as a Word document in the brand's fonts and colours.

Styles come from the catalog (``office.fonts``, else the first family of each CSS stack, and the ``colors``
roles), the logo sits in the page header, every citation is a superscript number with a "Sources" table of
fact IDs at the end, and the footer carries the status and page numbers. A chart or diagram is the S39b
SVG turned into a PNG. Text goes in as runs, never as markup, so a draft cannot inject anything.
"""

from io import BytesIO

from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.text.paragraph import Paragraph

from gtm_studio.render.blocks import Blocks, Line, clean, document_blocks, spans
from gtm_studio.render.model import Rendered, RenderInput, Theme
from gtm_studio.render.raster import svg_to_png
from gtm_studio.render.style import color, font

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def office_font(theme: Theme, role: str) -> str:
    """One family for Office: ``office.fonts`` if set, else the first family of the CSS stack."""
    return theme.office.fonts.get(role) or font(theme, role).split(",")[0].strip().strip("'\"")


def rgb(theme: Theme, role: str) -> RGBColor:
    return RGBColor.from_string(color(theme, role).lstrip("#"))


class _Sources:
    """Fact IDs in the order they are first cited; each gets one number."""

    def __init__(self) -> None:
        self.numbers: dict[str, int] = {}

    def mark(self, fact_ids: tuple[str, ...] | list[str]) -> str:
        numbers = [str(self.numbers.setdefault(i, len(self.numbers) + 1)) for i in fact_ids]
        return f"[{', '.join(numbers)}]" if numbers else ""


def _styles(doc: DocumentObject, theme: Theme) -> None:
    def set_font(style_name: str, role: str, size: float, colour: str) -> None:
        style = doc.styles[style_name]
        style.font.name = office_font(theme, role)  # pyright: ignore[reportAttributeAccessIssue]
        style.font.size = Pt(size)  # pyright: ignore[reportAttributeAccessIssue]
        style.font.color.rgb = rgb(theme, colour)  # pyright: ignore[reportAttributeAccessIssue]
        r_pr = style.element.get_or_add_rPr()
        r_fonts = r_pr.get_or_add_rFonts()
        r_fonts.set(qn("w:eastAsia"), office_font(theme, role))
        for attribute in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            r_fonts.attrib.pop(qn(attribute), None)  # a theme font would override the name above
        if role == "heading":
            style.font.bold = False  # pyright: ignore[reportAttributeAccessIssue]  # the face is Medium already
        p_pr = style.element.pPr
        borders = p_pr.find(qn("w:pBdr")) if p_pr is not None else None
        if p_pr is not None and borders is not None:  # the default Title's rule is in an Office colour
            p_pr.remove(borders)

    set_font("Normal", "body", 10.5, "text")
    set_font("Title", "heading", 26, "primary")
    set_font("Heading 1", "heading", 16, "dark")
    set_font("Heading 2", "heading", 12.5, "text")
    set_font("List Bullet", "body", 10.5, "text")


def _runs(paragraph: Paragraph, text: str, theme: Theme) -> None:
    for span in spans(text):
        run = paragraph.add_run(span.text)
        run.bold = span.bold or None
        run.italic = span.italic or None
        if span.code:
            run.font.name = office_font(theme, "mono")


def _cite(paragraph: Paragraph, mark: str, theme: Theme) -> None:
    if mark:
        run = paragraph.add_run(mark)
        run.font.superscript = True
        run.font.color.rgb = rgb(theme, "text_muted")


def _line(doc: DocumentObject, line: Line, sources: _Sources, theme: Theme) -> None:
    if line.kind == "sub":
        paragraph = doc.add_heading(level=2)
    elif line.kind == "item":
        paragraph = doc.add_paragraph(style="List Bullet")
    else:
        paragraph = doc.add_paragraph()
    if line.lead:
        paragraph.add_run(f"{line.lead} ").bold = True
    _runs(paragraph, line.text, theme)
    _cite(paragraph, sources.mark(line.fact_ids), theme)


def _field(paragraph: Paragraph, instruction: str) -> None:
    """A Word field (``PAGE``, ``NUMPAGES``) that Word fills in when it lays the page out."""
    simple = OxmlElement("w:fldSimple")
    simple.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    simple.append(run)
    paragraph._p.append(simple)  # pyright: ignore[reportPrivateUsage]


def _logo_png(theme: Theme) -> bytes | None:
    if not theme.logo:
        return None
    if theme.logo_media_type == "image/png":
        return theme.logo
    if theme.logo_media_type == "image/svg+xml":
        return svg_to_png(theme.logo.decode("utf-8"), zoom=4)
    return None


def _header_footer(doc: DocumentObject, item: RenderInput) -> None:
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(1)
    logo = _logo_png(item.theme)
    if logo:
        # Clearspace is a third of the logo's height (brand guide): the header distance gives it room.
        section.header_distance = Inches(0.5)
        section.top_margin = Inches(1.5)
        section.header.paragraphs[0].add_run().add_picture(BytesIO(logo), height=Inches(0.6))
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run(f"{item.asset_name}, version {item.version}. {clean(item.status_label)}. Page ")
    _field(footer, "PAGE")
    footer.add_run(" of ")
    _field(footer, "NUMPAGES")
    for run in footer.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = rgb(item.theme, "text_muted")


def _body(doc: DocumentObject, blocks: Blocks, theme: Theme, status_label: str) -> _Sources:
    sources = _Sources()
    doc.add_paragraph(blocks.title, style="Title")
    status = doc.add_paragraph()
    status_run = status.add_run(status_label)
    status_run.bold = True
    status_run.font.name = office_font(theme, "mono")
    for part in blocks.parts:
        heading = doc.add_heading(level=1)
        _runs(heading, part.heading, theme)
        _cite(heading, sources.mark(part.fact_ids), theme)
        for line in part.lines:
            _line(doc, line, sources, theme)
        for visual in part.visuals:
            doc.add_picture(BytesIO(svg_to_png(visual.svg)), width=Inches(6))
            caption = doc.add_paragraph()
            caption.add_run(visual.title).italic = True
            _cite(caption, sources.mark(visual.fact_ids), theme)
        if part.notes:
            notes = doc.add_paragraph()
            notes.add_run("Speaker notes").bold = True
            for line in part.notes:
                _line(doc, line, sources, theme)
    if blocks.missing:
        doc.add_heading("Missing inputs", level=1)
        for line in blocks.missing:
            _line(doc, line, sources, theme)
    return sources


def _sources_table(doc: DocumentObject, sources: _Sources) -> None:
    if not sources.numbers:
        return
    doc.add_heading("Sources", level=1)
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "#", "Fact ID"
    for fact_id, number in sources.numbers.items():
        cells = table.add_row().cells
        cells[0].text, cells[1].text = str(number), fact_id
    table.autofit = False
    for row in table.rows:
        row.cells[0].width, row.cells[1].width = Inches(0.5), Inches(6)


def render_docx(item: RenderInput) -> Rendered:
    blocks = document_blocks(item)
    doc = Document()
    _styles(doc, item.theme)
    _header_footer(doc, item)
    sources = _body(doc, blocks, item.theme, clean(item.status_label))  # holds a person's name (S36)
    _sources_table(doc, sources)
    doc.core_properties.title = blocks.title
    doc.core_properties.author = ""
    out = BytesIO()
    doc.save(out)
    return Rendered(out.getvalue(), DOCX_TYPE, f"{item.asset_key}-v{item.version}.docx")
