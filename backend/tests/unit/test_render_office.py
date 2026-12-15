"""The DOCX, PPTX and PDF renderers (S40). Each file is opened again with python-docx, python-pptx or pypdf
and checked: one slide per draft slide, speaker notes, no empty placeholders, the catalog's fonts and colours.
The theme is read from the real catalog, as the route does, so the real deck template is what is tested."""

import json
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from pptx import Presentation
from pypdf import PdfReader

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.drafting import (
    BattlecardDraft,
    Chart,
    ChartPoint,
    ChartSeries,
    Claim,
    Comparison,
    CompetitorBlock,
    ConditionSuggestion,
    CriterionAssessment,
    DeckDraft,
    Diagram,
    DiagramEdge,
    DiagramNode,
    GenericDraft,
    NeighbourTier,
    Objection,
    Section,
    Slide,
    TalkTrackQuestion,
    TierRecommendation,
)
from gtm_studio.domain.errors import InvalidInputError, UnavailableError
from gtm_studio.domain.review import ReviewStamp, ReviewState
from gtm_studio.render import pdf, powerpoint, word
from gtm_studio.render.blocks import spans
from gtm_studio.render.measure import FontFace, measure_text
from gtm_studio.render.model import OfficeTheme, RenderInput, Theme
from gtm_studio.render.pdf import render_pdf
from gtm_studio.render.powerpoint import render_pptx, slide_count
from gtm_studio.render.registry import REGISTRY
from gtm_studio.render.word import render_docx
from gtm_studio.settings import REPO_ROOT

ROOT = REPO_ROOT / "gtm_catalog"
F, G = "F:aha.description", "F:doc.2.benefits"


@pytest.fixture(scope="module")
def real() -> Catalog:
    return load_catalog(ROOT)


@pytest.fixture(scope="module")
def theme(real: Catalog) -> Theme:
    visual = real.brand.visual
    office = visual.office
    assert office.deck_template, "the real catalog names a deck template"
    return Theme(
        dict(visual.colors),
        dict(visual.fonts),
        (ROOT / visual.logo).read_bytes() if visual.logo else None,
        "image/svg+xml",
        {icon.key: (ROOT / icon.file).read_bytes() for icon in real.brand.icons},
        OfficeTheme(
            dict(office.fonts),
            (ROOT / office.deck_template).read_bytes(),
            dict(office.layouts),
            dict(office.theme_colors),
            {family: (ROOT / path).read_bytes() for family, path in office.font_files.items()},
        ),
    )


def _c(text: str, *ids: str) -> Claim:
    return Claim(text=text, fact_ids=list(ids or (F,)))


def _item(draft: Any, family: str, theme: Theme, key: str = "pitch_deck") -> RenderInput:
    return RenderInput(
        asset_key=key,
        asset_name="Pitch deck",
        family=family,
        version=3,
        created_at=datetime(2026, 12, 7, tzinfo=UTC),
        tier_key="t1",
        tier_labels={},
        content=draft.model_dump(),
        rendered_md="# Draft\n\nA claim. [F:aha.description]\n",
        manifest=[],
        checks={},
        missing_inputs=[],
        snapshot_hash="s" * 12,
        catalog_version_hash="c" * 12,
        theme=theme,
    )


def _slide(title: str, layout: str, body: list[str], **kw: Any) -> Slide:
    notes = [_c(f"Say: {title}.", G)]
    return Slide.model_validate(
        {"title": _c(title), "layout": layout, "body": [_c(b) for b in body], "speaker_notes": notes}
        | {"chart": None, "diagram": None, "icon": ""}
        | kw
    )


def _deck() -> DeckDraft:
    chart = Chart(
        kind="bar",
        title="Calls handled",
        unit="calls",
        series=[ChartSeries(name="2026", points=[ChartPoint(label="Jan", value=240, fact_ids=[G])])],
    )
    nodes = [DiagramNode(id=i, label=i.upper(), icon="", fact_ids=[F]) for i in ("a", "b")]
    diagram = Diagram(
        kind="flow",
        title="Flow",
        nodes=nodes,
        edges=[DiagramEdge(source="a", target="b", label="", fact_ids=[F])],
    )
    return DeckDraft(
        title="Proactive outreach",
        slides=[
            _slide("Proactive outreach", "title", ["Reach customers first"]),
            _slide(
                "Customers call when something has gone wrong", "message", ["Most calls are known issues."]
            ),
            _slide("What it does", "bullets", ["- Detects an event", "- Sends a message"], icon="ai"),
            _slide("Before and after", "comparison", ["Before: they call", "After: they hear first"]),
            _slide("Calls handled doubled", "chart", [], chart=chart),
            _slide("A call moves to an agent", "diagram", ["The AI hands over."], diagram=diagram),
            _slide("Talk to us about a pilot", "closing", ["Pilot in selected regions"]),
        ],
        missing_inputs=["Which regions the pilot covers"],
    )


def _open_pptx(content: bytes) -> Any:
    return Presentation(BytesIO(content))


def _theme_xml(content: bytes) -> str:
    with zipfile.ZipFile(BytesIO(content)) as package:
        return package.read("ppt/theme/theme1.xml").decode("utf-8")


# --------------------------------------------------------------------- PPTX
def test_a_pitch_deck_is_one_slide_per_draft_slide_with_notes_on_the_template(theme: Theme) -> None:
    draft = _deck()
    rendered = render_pptx(_item(draft, "deck", theme))
    deck = _open_pptx(rendered.content)

    assert rendered.file_name == "pitch_deck-v3.pptx"
    assert len(deck.slides) == len(draft.slides)
    for slide, source in zip(deck.slides, draft.slides, strict=True):
        assert slide.slide_layout.name == theme.office.layouts[source.layout]
        assert slide.shapes.title.text_frame.text == source.title.text
        notes = slide.notes_slide.notes_text_frame.text
        assert f"Say: {source.title.text}." in notes and "Sources: " in notes and F in notes
        for shape in slide.placeholders:  # nothing the layout offers is left empty
            assert shape.text_frame.text.strip(), f"empty placeholder on {source.layout}"
    assert "Missing inputs" in deck.slides[0].notes_slide.notes_text_frame.text
    pictures = [s for s in deck.slides[4].shapes if s.shape_type == 13]  # the chart, as a picture
    assert pictures and [s for s in deck.slides[5].shapes if s.shape_type == 13]
    assert len([s for s in deck.slides[2].shapes if s.shape_type == 13]) == 1  # the slide's icon
    texts = [s.text_frame.text for s in deck.slides[3].placeholders]
    assert "Before: they call" in texts and "After: they hear first" in texts  # the two columns
    assert "Draft, not approved" in " ".join(s.text_frame.text for s in deck.slides[1].placeholders)


def test_the_deck_wears_the_catalog_colours_and_fonts(real: Catalog, theme: Theme) -> None:
    xml = _theme_xml(render_pptx(_item(_deck(), "deck", theme)).content)
    colors, office = real.brand.visual.colors, real.brand.visual.office
    for slot, role in office.theme_colors.items():
        assert f'<a:{slot}><a:srgbClr val="{colors[role].lstrip("#").upper()}"/></a:{slot}>' in xml
    assert "CE3492" not in xml  # the template's own pre-2026 accent is gone
    # The template's theme fonts are the catalog's Office fonts: the type matches the brand's choice.
    assert f'<a:majorFont><a:latin typeface="{office.fonts["heading"]}"' in xml
    assert f'<a:minorFont><a:latin typeface="{office.fonts["body"]}"' in xml


def test_a_battlecard_is_one_slide_per_section(theme: Theme) -> None:
    draft = BattlecardDraft(
        title="Proactive outreach",
        overview=[_c("It reaches customers first.")],
        competitors=[
            CompetitorBlock(name="Rival", compared_on=_c("Messaging"), profile=[_c("Strong in SMS")])
        ],
        where_we_win=[Comparison(text="We hand over to an agent.", competitor="Rival", fact_ids=[F])],
        where_we_lose=[],
        objections=[
            Objection(objection="We send alerts.", answer=[_c("Alerts can't be answered.")], check_with="")
        ],
        proof_points=[_c("A pilot cut repeat calls.", G)],
        talk_track=[
            TalkTrackQuestion(question="What if they reply?", tests=_c("Whether replies reach someone."))
        ],
        missing_inputs=["Win-loss data"],
    )
    deck = _open_pptx(render_pptx(_item(draft, "battlecard", theme, "battlecard")).content)
    titles = [slide.shapes.title.text_frame.text for slide in deck.slides]

    assert titles == [
        "Proactive outreach",
        "At a glance",
        "The competitors",
        "Where we differ",  # "Where they may win" is empty, so it has no slide
        "Objections and answers",
        "Proof points",
        "Questions to ask the customer",
        "Missing inputs",
    ]
    competitors = " ".join(s.text_frame.text for s in deck.slides[2].placeholders)
    assert "Rival" in competitors and "Compared on: Messaging" in competitors
    assert G in deck.slides[5].notes_slide.notes_text_frame.text


def test_a_long_section_continues_on_the_next_slide(theme: Theme) -> None:
    long = [
        _c(f"Point {n}: a sentence long enough to wrap across most of the slide's width, twice over.")
        for n in range(30)
    ]
    draft = GenericDraft(
        title="Brief", sections=[Section(heading="Who it is for", claims=long)], missing_inputs=[]
    )
    deck = _open_pptx(render_pptx(_item(draft, "generic_doc", theme, "customer_value_positioning")).content)
    titles = [slide.shapes.title.text_frame.text for slide in deck.slides]

    assert titles[1] == "Who it is for" and len(titles) > 3
    assert all(title == "Who it is for (continued)" for title in titles[2:])
    text = "\n".join(s.text_frame.text for slide in list(deck.slides)[1:] for s in slide.placeholders)
    assert all(f"Point {n}:" in text for n in range(30))  # nothing is dropped


def test_without_a_template_the_plain_master_wears_the_catalog_fonts(theme: Theme) -> None:
    office = OfficeTheme(theme.office.fonts, None, {}, theme.office.theme_colors)
    rendered = render_pptx(_item(_deck(), "deck", Theme(theme.colors, theme.fonts, office=office)))
    deck = _open_pptx(rendered.content)
    assert len(deck.slides) == len(_deck().slides)
    assert deck.slides[0].slide_layout.name == "Title Slide"
    xml = _theme_xml(rendered.content)
    assert f'<a:majorFont><a:latin typeface="{office.fonts["heading"]}"' in xml
    assert f'<a:minorFont><a:latin typeface="{office.fonts["body"]}"' in xml


def test_a_layout_the_template_lacks_is_a_typed_error(theme: Theme) -> None:
    office = theme.office
    broken = OfficeTheme(office.fonts, office.deck_template, {**office.layouts, "bullets": "No such"}, {})
    item = _item(_deck(), "deck", Theme(theme.colors, theme.fonts, office=broken))
    with pytest.raises(InvalidInputError, match="no layout named 'No such'"):
        render_pptx(item)


# --------------------------------------------------------------------- DOCX
def _generic() -> GenericDraft:
    return GenericDraft(
        title="Proactive outreach",
        sections=[
            Section(heading="The problem", claims=[_c("Customers call about **known** issues.")]),
            Section(heading="What changes", claims=[_c("- A message goes out.", F, G)]),
        ],
        missing_inputs=["Pricing for the pilot"],
    )


def test_a_positioning_brief_renders_to_docx_with_brand_styles(real: Catalog, theme: Theme) -> None:
    rendered = render_docx(_item(_generic(), "generic_doc", theme, "customer_value_positioning"))
    doc = Document(BytesIO(rendered.content))
    colors, fonts = real.brand.visual.colors, real.brand.visual.office.fonts

    assert rendered.file_name == "customer_value_positioning-v3.docx"
    styles: Any = doc.styles  # python-docx types a style lookup as BaseStyle, which has no font
    assert styles["Normal"].font.name == fonts["body"]
    assert styles["Heading 1"].font.name == fonts["heading"]
    assert str(styles["Title"].font.color.rgb) == colors["primary"].lstrip("#").upper()
    texts = [p.text for p in doc.paragraphs]
    assert texts[:2] == ["Proactive outreach", "Draft, not approved"]
    assert "The problem" in texts and "Missing inputs" in texts and "Pricing for the pilot" in texts
    problem = next(p for p in doc.paragraphs if p.text.startswith("Customers call"))
    assert [r.text for r in problem.runs if r.bold] == ["known"]
    assert problem.runs[-1].font.superscript and problem.runs[-1].text == "[1]"
    bullet = next(p for p in doc.paragraphs if p.text.startswith("A message"))
    assert bullet.style is not None and bullet.style.name == "List Bullet"
    assert bullet.runs[-1].text == "[1, 2]"
    sources = doc.tables[-1]
    assert [[c.text for c in row.cells] for row in sources.rows] == [["#", "Fact ID"], ["1", F], ["2", G]]
    section = doc.sections[0]
    assert section.header.paragraphs[0].runs and "graphicData" in section.header._element.xml  # the logo
    footer = section.footer._element.xml
    assert 'w:instr="PAGE"' in footer and "Draft, not approved" in section.footer.paragraphs[0].text


def test_a_deck_as_docx_embeds_its_chart_and_diagram_as_pictures(theme: Theme) -> None:
    doc = Document(BytesIO(render_docx(_item(_deck(), "deck", theme)).content))
    assert len(doc.inline_shapes) == 2
    assert "Speaker notes" in [p.text for p in doc.paragraphs]


def test_hostile_text_stays_text_in_both_office_formats(theme: Theme) -> None:
    hostile = 'Wins </w:t><w:t>x & <script>alert(1)</script> "quoted"\x0b\x00 end'
    draft = GenericDraft(title="T", sections=[Section(heading="H", claims=[_c(hostile)])], missing_inputs=[])
    doc = Document(BytesIO(render_docx(_item(draft, "generic_doc", theme)).content))
    expected = 'Wins </w:t><w:t>x & <script>alert(1)</script> "quoted" end'
    assert any(p.text.startswith(expected) for p in doc.paragraphs)
    deck = _open_pptx(render_pptx(_item(draft, "generic_doc", theme)).content)
    assert expected in " ".join(s.text_frame.text for s in deck.slides[1].placeholders)


def test_an_approvers_name_with_control_characters_cannot_make_an_office_file_unreadable(
    theme: Theme,
) -> None:
    """S36: "Approved by <name>" puts a person's display name (from the IdP) in the DOCX footer and body and
    the PPTX footer. XML 1.0 forbids control characters, and Word refuses such a file: they are stripped."""
    stamp = ReviewStamp(
        ReviewState.APPROVED, "u1", "Priya\x07 Mar\x00keting", datetime(2026, 12, 10, tzinfo=UTC)
    )
    draft = GenericDraft(
        title="T", sections=[Section(heading="H", claims=[_c("A claim.")])], missing_inputs=[]
    )
    item = replace(_item(draft, "generic_doc", theme), review=stamp)

    doc = Document(BytesIO(render_docx(item).content))
    deck = _open_pptx(render_pptx(item).content)

    words = "Approved by Priya Marketing, 10 Dec 2026"
    assert any(words in p.text for p in doc.paragraphs)
    assert any(words in p.text for p in doc.sections[0].footer.paragraphs)
    footers = [
        s.text_frame.text for slide in deck.slides for s in slide.placeholders if words in s.text_frame.text
    ]
    assert footers


def test_spans_split_only_the_three_inline_marks() -> None:
    assert [(s.text, s.bold, s.italic, s.code) for s in spans("a **b** *c* `d` 2*3")] == [
        ("a ", False, False, False),
        ("b", True, False, False),
        (" ", False, False, False),
        ("c", False, True, False),
        (" ", False, False, False),
        ("d", False, False, True),
        (" 2*3", False, False, False),
    ]


# ---------------------------------------------------------------------- PDF
def test_without_edge_a_pdf_is_a_typed_error(theme: Theme, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf, "EDGE_NAMES", ())
    monkeypatch.setattr(pdf, "EDGE_PATHS", (Path("Z:/no/such/msedge.exe"),))
    with pytest.raises(UnavailableError, match="Microsoft Edge"):
        render_pdf(_item(_generic(), "generic_doc", theme, "release_notes"))


@pytest.mark.slow
def test_a_release_note_prints_to_pdf_through_edge(theme: Theme) -> None:
    try:
        pdf.find_edge()
    except UnavailableError:
        pytest.skip("Microsoft Edge is not installed here")
    rendered = render_pdf(_item(_generic(), "generic_doc", theme, "release_notes"))
    reader = PdfReader(BytesIO(rendered.content))

    assert rendered.media_type == "application/pdf" and rendered.file_name == "release_notes-v3.pdf"
    assert len(reader.pages) >= 1
    text = " ".join(page.extract_text() for page in reader.pages)
    assert "Proactive outreach" in text and "Draft, not approved" in text and F in text


@pytest.mark.slow
def test_a_battlecard_pdf_never_splits_an_objection_across_pages(theme: Theme) -> None:
    """S40e: an objection's question and the last words of its answer are on one page, for every objection."""
    try:
        pdf.find_edge()
    except UnavailableError:
        pytest.skip("Microsoft Edge is not installed here")
    count = 24
    objections = [
        Objection(
            objection=f"Objection number {n:02d}?",
            answer=[
                _c(f"Answer {n:02d} begins here. " + "A sentence about the customer. " * 12),
                _c(f"Answer {n:02d} ends here."),
            ],
            check_with="",
        )
        for n in range(1, count + 1)
    ]
    draft = BattlecardDraft(
        title="Proactive outreach",
        overview=[_c("It reaches customers first.")],
        competitors=[],
        where_we_win=[],
        where_we_lose=[],
        objections=objections,
        proof_points=[],
        talk_track=[],
        missing_inputs=[],
    )
    reader = PdfReader(BytesIO(render_pdf(_item(draft, "battlecard", theme, "battlecard")).content))
    pages = [" ".join(page.extract_text().split()) for page in reader.pages]

    assert len(pages) >= 3
    for n in range(1, count + 1):
        asked = [i for i, text in enumerate(pages) if f"Objection number {n:02d}?" in text]
        ended = [i for i, text in enumerate(pages) if f"Answer {n:02d} ends here." in text]
        assert asked and asked == ended, f"objection {n} is split across pages {asked} and {ended}"


# ------------------------------------------------------- every registered pair
def _tier() -> TierRecommendation:
    return TierRecommendation(
        recommended_tier="t2",
        summary=_c("A change for one segment."),
        confidence="medium",
        confidence_reason=_c("Reach is known, revenue is not."),
        criteria=[
            CriterionAssessment(
                criterion="Reach", level="Some", fits_tier="t2", evidence=[_c("One segment.", G)]
            )
        ],
        neighbours=[NeighbourTier(tier="t1", why_not=_c("No new revenue line."))],
        missing_inputs=["Expected revenue"],
        conditions_suggested=[
            ConditionSuggestion(condition="Partner involved", reason=_c("A partner resells it."))
        ],
    )


def _battlecard() -> BattlecardDraft:
    return BattlecardDraft(
        title="Proactive outreach",
        overview=[_c("It reaches customers first.")],
        competitors=[CompetitorBlock(name="Rival", compared_on=_c("Messaging"), profile=[_c("SMS")])],
        where_we_win=[Comparison(text="We hand over.", competitor="Rival", fact_ids=[F])],
        where_we_lose=[Comparison(text="More templates.", competitor="Rival", fact_ids=[G])],
        objections=[Objection(objection="We send alerts.", answer=[], check_with="Product marketing")],
        proof_points=[_c("A pilot cut repeat calls.", G)],
        talk_track=[TalkTrackQuestion(question="What if they reply?", tests=_c("Replies reach someone."))],
        missing_inputs=["Win-loss data"],
    )


DRAFTS: dict[str, Any] = {
    "generic_doc": _generic,
    "classification": _tier,
    "battlecard": _battlecard,
    "deck": _deck,
}


@pytest.mark.parametrize(("family", "fmt"), sorted(REGISTRY))
def test_every_registered_pair_renders_a_file_its_reader_opens(family: str, fmt: str, theme: Theme) -> None:
    """Acceptance criterion 1 outright: each (family, format) the registry offers makes a file that opens."""
    if fmt == "pdf":
        try:
            pdf.find_edge()
        except UnavailableError:
            pytest.skip("Microsoft Edge is not installed here")
    rendered = REGISTRY[(family, fmt)](_item(DRAFTS[family](), family, theme, "asset"))
    content = rendered.content
    assert rendered.file_name == f"asset-v3.{fmt}" and content
    if fmt == "docx":
        assert Document(BytesIO(content)).paragraphs
    elif fmt == "pptx":
        assert len(_open_pptx(content).slides) >= 1
    elif fmt == "pdf":
        assert len(PdfReader(BytesIO(content)).pages) >= 1
    elif fmt == "json":
        assert json.loads(content)
    else:
        assert content.decode("utf-8").strip()


def test_a_tier_recommendation_renders_to_docx(theme: Theme) -> None:
    item = _item(_tier(), "classification", theme, "tier_classification")
    labels = {"t1": "Tier 1", "t2": "Tier 2"}
    doc = Document(BytesIO(render_docx(replace(item, tier_labels=labels)).content))
    texts = [p.text for p in doc.paragraphs]

    assert texts[0] == "Tier recommendation: Tier 2"
    assert "Assessment against the criteria" in texts and "Reach" in texts
    assert "Level: Some. Fits: Tier 2." in texts
    assert any(t.startswith("Confidence: medium. Reach is known") for t in texts)
    assert any(t.startswith("Tier 1: No new revenue line.") for t in texts)
    assert any(t.startswith("Partner involved: A partner resells it.") for t in texts)
    assert "Expected revenue" in texts
    assert [row.cells[1].text for row in doc.tables[-1].rows] == ["Fact ID", F, G]


# ------------------------------------------- PPTX layout and measured text (S40b)
def _chart() -> Chart:
    points = [
        ChartPoint(label=month, value=value, fact_ids=[G]) for month, value in (("Jan", 240), ("Feb", 310))
    ]
    return Chart(
        kind="bar", title="Calls handled", unit="calls", series=[ChartSeries(name="2026", points=points)]
    )


def _flow() -> Diagram:
    nodes = [DiagramNode(id=i, label=i.upper(), icon="", fact_ids=[F]) for i in ("a", "b", "c")]
    edges = [DiagramEdge(source=a, target=b, label="", fact_ids=[F]) for a, b in (("a", "b"), ("b", "c"))]
    return Diagram(kind="flow", title="Flow", nodes=nodes, edges=edges)


def _pictures(slide: Any) -> list[Any]:
    return [shape for shape in slide.shapes if shape.shape_type == 13]


def _overlaps(slide: Any) -> list[tuple[str, str]]:
    """Every pair of shapes on ``slide`` whose boxes share some area."""
    boxes = [
        (s.name, int(s.left), int(s.top), int(s.left) + int(s.width), int(s.top) + int(s.height))
        for s in slide.shapes
    ]
    return [
        (a[0], b[0])
        for index, a in enumerate(boxes)
        for b in boxes[index + 1 :]
        if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]
    ]


def _render_slides(theme: Theme, *slides: Slide) -> Any:
    draft = DeckDraft(title="Deck", slides=list(slides), missing_inputs=[])
    return _open_pptx(render_pptx(_item(draft, "deck", theme)).content)


def test_a_slide_with_a_chart_and_a_diagram_draws_both_without_overlap(theme: Theme) -> None:
    both = _slide(
        "Calls move to an agent", "diagram", ["The AI hands over."], chart=_chart(), diagram=_flow()
    )
    slide = _render_slides(theme, both).slides[0]

    assert len(_pictures(slide)) == 2
    assert _overlaps(slide) == []


@pytest.mark.parametrize(
    "visuals", [{"chart": _chart()}, {"diagram": _flow()}, {"chart": _chart(), "diagram": _flow()}]
)
def test_a_comparison_slide_keeps_its_visuals_clear_of_the_two_columns(
    theme: Theme, visuals: dict[str, Any]
) -> None:
    slide = _render_slides(
        theme,
        _slide("Before and after", "comparison", ["Before: they call", "After: they hear first"], **visuals),
    ).slides[0]
    columns = [s for s in slide.placeholders if s.text_frame.text.startswith(("Before:", "After:"))]

    assert len(columns) == 2 and len(_pictures(slide)) == len(visuals)
    assert _overlaps(slide) == []
    columns_end = max(int(c.top) + int(c.height) for c in columns)
    assert all(int(p.top) >= columns_end for p in _pictures(slide))  # the visuals sit below the columns


def test_a_chart_slide_shows_the_charts_title_once_and_a_document_keeps_it(
    theme: Theme, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, list[str]] = {"pptx": [], "docx": []}
    for name, module in (("pptx", powerpoint), ("docx", word)):
        original = module.svg_to_png

        def record(svg: str, *, key: str = name, real: Any = original, **kwargs: Any) -> bytes:
            seen[key].append(svg)
            return real(svg, **kwargs)  # type: ignore[no-any-return]

        monkeypatch.setattr(module, "svg_to_png", record)
    chart_slide = _slide("Calls handled doubled", "chart", [], chart=_chart())
    item = _item(DeckDraft(title="Deck", slides=[chart_slide], missing_inputs=[]), "deck", theme)
    render_pptx(item)
    render_docx(item)

    visible = ">Calls handled</text>"  # the chart's own heading, as drawn on the picture
    pptx = [svg for svg in seen["pptx"] if "Calls handled" in svg]  # (the DOCX header also draws the logo)
    docx = [svg for svg in seen["docx"] if "Calls handled" in svg]
    assert len(pptx) == 1 and visible not in pptx[0]
    assert "<title" in pptx[0]  # the accessible name stays
    assert len(docx) == 1 and visible in docx[0]  # a document has no slide title


def _body_sizes(slide: Any, starts: str) -> set[float]:
    return {
        run.font.size.pt
        for shape in slide.placeholders
        if shape.text_frame.text.startswith(starts)
        for paragraph in shape.text_frame.paragraphs
        for run in paragraph.runs
        if run.font.size
    }


def _without_fonts(theme: Theme) -> Theme:
    office = replace(theme.office, font_files={})
    return replace(theme, office=office)


def test_text_the_estimate_called_fitting_shrinks_once_it_is_measured(theme: Theme) -> None:
    wide = " ".join(["WWWWWWW MMMMMM"] * 6)  # capitals are about twice the glyph width the estimate assumes
    slide = _slide("Wide words", "bullets", [wide] * 5)
    measured = _body_sizes(_render_slides(theme, slide).slides[0], "WWWW")
    estimated = _body_sizes(_render_slides(_without_fonts(theme), slide).slides[0], "WWWW")

    assert measured and estimated
    assert max(measured) < max(estimated)


def test_a_section_the_estimate_called_fitting_continues_once_it_is_measured(theme: Theme) -> None:
    claims = [_c(f"Point {n}: " + " ".join(["WWWWWWW MMMMMM"] * 5)) for n in range(14)]
    draft = GenericDraft(title="Brief", sections=[Section(heading="Who", claims=claims)], missing_inputs=[])
    measured = _item(draft, "generic_doc", theme, "customer_value_positioning")
    estimated = _item(draft, "generic_doc", _without_fonts(theme), "customer_value_positioning")

    assert slide_count(measured) > slide_count(estimated)
    text = "\n".join(
        s.text_frame.text
        for slide in list(_open_pptx(render_pptx(measured).content).slides)[1:]
        for s in slide.placeholders
    )
    assert all(f"Point {n}:" in text for n in range(14))  # continued, never cut


def test_a_deck_over_its_slide_limit_is_flagged_in_the_notes_and_nothing_is_cut(theme: Theme) -> None:
    item = replace(_item(_deck(), "deck", theme), max_slides=3)
    deck = _open_pptx(render_pptx(item).content)

    assert len(deck.slides) == len(_deck().slides) == 7
    first = deck.slides[0].notes_slide.notes_text_frame.text
    assert "7 slides, over the limit of 3" in first and "Missing inputs" in first
    assert all("over the limit" not in s.notes_slide.notes_text_frame.text for s in list(deck.slides)[1:])


@pytest.mark.parametrize("limit", [None, 7, 20])
def test_a_deck_within_its_limit_has_no_warning(theme: Theme, limit: int | None) -> None:
    deck = _open_pptx(render_pptx(replace(_item(_deck(), "deck", theme), max_slides=limit)).content)
    assert all("over the limit" not in s.notes_slide.notes_text_frame.text for s in deck.slides)


def test_the_slide_count_is_the_number_of_slides_the_file_has(theme: Theme) -> None:
    long = [
        _c(f"Point {n}: a sentence long enough to wrap across most of the slide, twice over.")
        for n in range(30)
    ]
    cases = [
        _item(_deck(), "deck", theme),
        _item(_generic(), "generic_doc", theme, "customer_value_positioning"),
        _item(
            GenericDraft(title="B", sections=[Section(heading="Long", claims=long)], missing_inputs=["Q?"]),
            "generic_doc",
            theme,
            "customer_value_positioning",
        ),
    ]
    for item in cases:
        assert slide_count(item) == len(_open_pptx(render_pptx(item).content).slides)
    assert slide_count(cases[2]) > 4  # the long section continues


def test_a_comparison_column_with_more_text_stays_inside_its_box_above_the_visual(theme: Theme) -> None:
    """Both columns share one height, so it must be the taller column's, not the shorter's."""
    long = "Before: the customer finds the problem and has to call, then explains it again. " * 2
    lines = [long, long, "After: they hear first"]  # three lines split two and one
    slide = _render_slides(theme, _slide("Before and after", "comparison", lines, chart=_chart())).slides[0]
    columns = [s for s in slide.placeholders if s.text_frame.text.startswith(("Before:", "After:"))]
    face = FontFace.load(theme.office.font_files[theme.office.fonts["body"]])
    assert face is not None and len(columns) == 2

    for column in columns:  # the box holds its own text, measured from what the file says
        needed = 7.2  # the vertical insets
        for paragraph in column.text_frame.paragraphs:
            size = paragraph.runs[0].font.size.pt
            wrapped = measure_text(paragraph.text, face, size, int(column.width) / 12700 - 14.4)
            needed += wrapped * size * 1.2 + 6
        assert int(column.height) / 12700 >= needed, column.text_frame.text[:20]
    assert _overlaps(slide) == []
    columns_end = max(int(c.top) + int(c.height) for c in columns)
    assert all(int(p.top) >= columns_end for p in _pictures(slide))
