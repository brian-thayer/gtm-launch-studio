"""The renderers (``gtm_studio.render``, S39): the HTML page, Markdown, JSON and the family registry."""

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from gtm_studio.catalog.families import KNOWN_FORMATS
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.drafting import (
    FAMILIES,
    BattlecardDraft,
    Claim,
    Comparison,
    CompetitorBlock,
    ConditionSuggestion,
    CriterionAssessment,
    GenericDraft,
    NeighbourTier,
    Objection,
    Section,
    TalkTrackQuestion,
    TierRecommendation,
    render_markdown,
)
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.render.html import inline, render_html
from gtm_studio.render.markdown import render_json, render_md
from gtm_studio.render.model import RenderInput, Theme
from gtm_studio.render.registry import REGISTRY, render, renderable_formats
from gtm_studio.settings import REPO_ROOT

THEME = Theme(
    colors={"primary": "#871FFF", "text": "#000000", "warning": "#FA7554", "surface": "#E8EAEE"},
    fonts={
        "heading": "Spezia Wide, Montserrat, Arial, sans-serif",
        "body": "Spezia, Roboto, Arial, sans-serif",
    },
    logo=b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
    logo_media_type="image/svg+xml",
)


def _claim(text: str, *fact_ids: str) -> Claim:
    return Claim(text=text, fact_ids=list(fact_ids))


def _item(draft: Any, family: str, *, theme: Theme = THEME, md: str = "# Title\n") -> RenderInput:
    return RenderInput(
        asset_key="release_notes",
        asset_name="Release notes",
        family=family,
        version=2,
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        tier_key="tier_big",
        tier_labels={"tier_big": "Tier 1"},
        content=draft.model_dump(),
        rendered_md=md,
        manifest=[["F:note.1", "abc"]],
        checks={"grounding": {"ok": True}},
        missing_inputs=["Who approves this?"],
        snapshot_hash="s" * 12,
        catalog_version_hash="c" * 12,
        theme=theme,
    )


def _generic(title: str = "Pause recording", text: str = "Agents can pause.") -> GenericDraft:
    return GenericDraft(
        title=title,
        sections=[
            Section(
                heading="What changed",
                claims=[
                    _claim(text, "F:note.1"),
                    _claim("- First **bold** point", "F:note.1", "F:note.2"),
                    _claim("- Second `code` point", "F:note.2"),
                    _claim("A closing paragraph.", "F:note.3"),
                ],
            )
        ],
        missing_inputs=["When does it ship?"],
    )


def test_the_html_page_uses_the_catalog_colours_fonts_and_logo() -> None:
    page = render_html(_item(_generic(), "generic_doc")).content.decode()

    assert "#871FFF" in page and "#FA7554" in page
    assert "Spezia Wide, Montserrat, Arial, sans-serif" in page
    assert 'class="logo"' in page and "data:image/svg+xml;base64," in page
    assert "min-width: 65px" in page and "@media print" in page
    # Clearspace is on the wrapper: padding on the border-box image would shrink the logo itself.
    assert ".logo {" in page and "height: 4rem; min-width: 65px; }" in page
    assert 'class="logo-space"><img class="logo"' in page
    # The draft call-out sits at the top right of the header, opposite the logo.
    assert "justify-content: space-between" in page and "margin: 0 0 0 auto" in page
    assert "Draft, not reviewed" in page
    assert "<h1>Pause recording</h1>" in page and "<h2>What changed</h2>" in page


def test_citations_are_numbered_footnotes_and_sources_list_each_fact_id_once() -> None:
    page = render_html(_item(_generic(), "generic_doc")).content.decode()

    assert '<a href="#source-1">1</a>' in page
    assert '<a href="#source-1">1</a>, <a href="#source-2">2</a>' in page
    for number, fact_id in enumerate(["F:note.1", "F:note.2", "F:note.3"], start=1):
        assert f'<li id="source-{number}"><code>{fact_id}</code></li>' in page
    assert page.count('id="source-1"') == 1
    assert "<ul>" in page and "<li>First <strong>bold</strong> point" in page
    assert "<h2>Missing inputs</h2>" in page and "When does it ship?" in page


def test_hostile_text_never_injects_markup() -> None:
    evil = '<script>alert(1)</script> <img src=x onerror=alert(2)> "quoted" **<b>x</b>**'
    draft = _generic(title="<i>Title</i>", text=evil)
    hostile_theme = Theme(
        colors={"primary": "red;} </style><script>alert(3)</script>"},
        fonts={"body": "x}</style><script>alert(4)</script>"},
    )
    bad_fact = GenericDraft(
        title="t",
        sections=[Section(heading="<u>h</u>", claims=[_claim("ok", "F:<script>alert(5)</script>")])],
        missing_inputs=["<script>alert(6)</script>"],
    )

    for item in (
        _item(draft, "generic_doc"),
        _item(draft, "generic_doc", theme=hostile_theme),
        _item(bad_fact, "generic_doc"),
    ):
        page = render_html(item).content.decode()
        assert "<script" not in page and "<img src=x" not in page and "<i>" not in page and "<u>" not in page
        assert "onerror=alert" not in page.replace("&lt;img src=x onerror=alert(2)&gt;", "")


def test_inline_marks_only_produce_the_tags_it_writes() -> None:
    assert inline("a **b** *c* `d`") == "a <strong>b</strong> <em>c</em> <code>d</code>"
    assert inline("<b>&</b>") == "&lt;b&gt;&amp;&lt;/b&gt;"


def test_a_classification_renders_with_tier_labels() -> None:
    draft = TierRecommendation(
        recommended_tier="tier_big",
        summary=_claim("It changes pricing.", "F:note.1"),
        confidence="high",
        confidence_reason=_claim("Two facts agree.", "F:note.2"),
        criteria=[
            CriterionAssessment(
                criterion="Reach", level="High", fits_tier="tier_big", evidence=[_claim("Wide.", "F:note.3")]
            )
        ],
        neighbours=[NeighbourTier(tier="tier_small", why_not=_claim("Too wide.", "F:note.4"))],
        missing_inputs=["Is there a price change?"],
        conditions_suggested=[
            ConditionSuggestion(condition="Pricing", reason=_claim("A price appears.", "F:note.5"))
        ],
    )
    page = render_html(_item(draft, "classification")).content.decode()

    assert "<h1>Tier recommendation: Tier 1</h1>" in page
    assert "<h3>Reach</h3>" in page and "Fits: Tier 1." in page
    assert "<strong>tier_small</strong>" in page  # a key the catalog lacks is shown as it is
    assert "Conditions that may apply" in page and page.count('id="source-') == 5


# ------------------------------------------------------------ the battlecard page (S40e)
RIVAL = "F:competitor.rival_a.strengths"
BATTLECARD_FACTS = {
    "F:note.1",
    "F:note.2",
    "F:note.3",
    "F:note.4",
    RIVAL,
    "F:competitor.rival_a.positioning",
}


def _battlecard() -> BattlecardDraft:
    return BattlecardDraft(
        title="Proactive outreach",
        overview=[_claim("It reaches customers before they call.", "F:note.1")],
        competitors=[
            CompetitorBlock(
                name="Rival A",
                compared_on=_claim("Outbound messaging.", "F:competitor.rival_a.positioning"),
                profile=[_claim("Strong in SMS.", RIVAL), _claim("- No agent hand-off.", RIVAL)],
            )
        ],
        where_we_win=[
            Comparison(
                text="We hand the chat to an agent.", competitor="Rival A", fact_ids=["F:note.2", RIVAL]
            )
        ],
        where_we_lose=[Comparison(text="They ship more templates.", competitor="Rival A", fact_ids=[RIVAL])],
        objections=[
            Objection(
                objection="We already send SMS alerts.",
                answer=[_claim("Alerts do not reach an agent.", "F:note.3")],
                check_with="",
            ),
            Objection(objection="Is it compliant?", answer=[], check_with="Legal"),
        ],
        proof_points=[_claim("A pilot cut repeat calls.", "F:note.4")],
        talk_track=[
            TalkTrackQuestion(
                question="What happens when a customer replies?",
                tests=_claim("Replies reach an agent.", "F:note.2"),
            )
        ],
        missing_inputs=["Win-loss data"],
    )


def _battlecard_page(draft: BattlecardDraft | None = None) -> str:
    draft = draft or _battlecard()
    return render_html(_item(draft, "battlecard", md=render_markdown(draft))).content.decode()


def test_a_battlecard_page_has_the_markdowns_sections_in_the_markdowns_order() -> None:
    draft = _battlecard()
    page = _battlecard_page(draft)

    markdown_headings = re.findall(r"^## (.+)$", render_markdown(draft), flags=re.MULTILINE)
    assert len(markdown_headings) == 7
    assert re.findall(r"<h2>(.+?)</h2>", page) == [*markdown_headings, "Missing inputs", "Sources"]
    assert "Draft, not reviewed" in page and "<h1>Proactive outreach</h1>" in page
    assert page.count('<article class="competitor">') == 1 and "<h3>Rival A</h3>" in page
    assert "<strong>Compared on:</strong> Outbound messaging." in page
    # The profile is a list whatever the writer put in front of each line.
    assert "<li>Strong in SMS.<sup" in page and "<li>No agent hand-off.<sup" in page
    assert "<strong>Against Rival A:</strong> We hand the chat to an agent." in page
    assert "What happens when a customer replies? <em>Tests:</em> Replies reach an agent." in page


def test_the_two_comparison_sections_share_one_responsive_grid() -> None:
    page = _battlecard_page()

    grid = re.search(r'<div class="compare">(.*?)</div>', page, flags=re.DOTALL)
    assert grid is not None
    assert re.findall(r"<h2>(.+?)</h2>", grid.group(1)) == ["Where we differ", "Where they may win"]
    assert "repeat(auto-fit, minmax(18rem, 1fr))" in page


def test_every_cited_fact_has_a_footnote_anchor_in_the_sources_list() -> None:
    page = _battlecard_page()

    linked = {int(n) for n in re.findall(r'href="#source-(\d+)"', page)}
    listed = {int(n): fact for n, fact in re.findall(r'<li id="source-(\d+)"><code>(.+?)</code></li>', page)}
    assert set(listed.values()) == BATTLECARD_FACTS
    assert linked == set(listed) == set(range(1, len(BATTLECARD_FACTS) + 1))
    # Numbers follow the page: the overview's fact is cited first.
    assert listed[1] == "F:note.1"


def test_an_empty_battlecard_section_is_left_out() -> None:
    draft = _battlecard().model_copy(
        update={"where_we_lose": [], "proof_points": [], "competitors": [], "missing_inputs": []}
    )
    page = _battlecard_page(draft)
    headings = re.findall(r"<h2>(.+?)</h2>", page)

    for left_out in ("The competitors", "Where they may win", "Proof points", "Missing inputs"):
        assert left_out not in headings
    assert "Where we differ" in headings and "Objections and answers" in headings
    grid = re.search(r'<div class="compare">(.*?)</div>', page, flags=re.DOTALL)
    assert grid is not None and grid.group(1).count("<section>") == 1

    nothing = draft.model_copy(update={"where_we_win": []})
    assert 'class="compare"' not in _battlecard_page(nothing)


def test_an_objection_is_a_question_and_its_answer_or_who_to_check_with() -> None:
    page = _battlecard_page()

    assert page.count('<article class="objection">') == 2
    assert "<h3>We already send SMS alerts.</h3>\n<p>Alerts do not reach an agent.<sup" in page
    assert "<h3>Is it compliant?</h3>\n<p>Check with Legal.</p>" in page


def test_a_blank_competitor_is_left_out_and_a_row_with_a_blank_question_keeps_its_content() -> None:
    """Odd writer output must neither draw an empty box nor lose a cited claim (the Markdown keeps both)."""
    blank = CompetitorBlock(name=" ", compared_on=_claim(" ", "F:note.1"), profile=[])
    draft = _battlecard().model_copy(
        update={
            "competitors": [blank],
            "objections": [
                Objection(
                    objection=" ", answer=[_claim("An answer with no question.", "F:note.3")], check_with=""
                ),
                Objection(objection=" ", answer=[], check_with=""),
            ],
            "talk_track": [
                TalkTrackQuestion(question=" ", tests=_claim("Only what it tests.", "F:note.2")),
                TalkTrackQuestion(question="Only a question?", tests=_claim(" ", "F:note.2")),
                TalkTrackQuestion(question=" ", tests=_claim(" ", "F:note.2")),
            ],
        }
    )
    page = _battlecard_page(draft)

    assert 'class="competitor"' not in page and "The competitors" not in page
    assert page.count('<article class="objection">') == 1
    assert '<article class="objection">\n<p>An answer with no question.<sup' in page
    assert "<li><em>Tests:</em> Only what it tests.<sup" in page
    assert "<li>Only a question?</li>" in page
    assert "<li></li>" not in page  # the row with neither a question nor a test is gone


def test_the_print_css_keeps_an_objection_and_a_competitor_block_on_one_page() -> None:
    page = _battlecard_page()

    print_css = page[page.index("@media print") :]
    assert ".objection, .competitor { break-inside: avoid; }" in print_css


def test_hostile_battlecard_text_stays_text() -> None:
    evil = "<script>alert(1)</script><img src=x onerror=alert(2)>"
    draft = BattlecardDraft(
        title=evil,
        overview=[_claim(evil, "F:<script>alert(3)</script>")],
        competitors=[
            CompetitorBlock(
                name=evil, compared_on=_claim(evil, "F:note.1"), profile=[_claim(evil, "F:note.1")]
            )
        ],
        where_we_win=[Comparison(text=evil, competitor=evil, fact_ids=["F:note.1"])],
        where_we_lose=[Comparison(text=evil, competitor=evil, fact_ids=["F:note.1"])],
        objections=[Objection(objection=evil, answer=[], check_with=evil)],
        proof_points=[_claim(evil, "F:note.1")],
        talk_track=[TalkTrackQuestion(question=evil, tests=_claim(evil, "F:note.1"))],
        missing_inputs=[evil],
    )
    page = _battlecard_page(draft)

    assert "<script" not in page and "<img src=x" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_a_battlecard_stored_under_another_schema_is_refused_in_plain_words() -> None:
    with pytest.raises(InvalidInputError, match="older schema"):
        render_html(_item(_generic(), "battlecard"))


def test_the_real_battlecard_offers_html_and_pdf_for_download() -> None:
    spec = load_catalog(REPO_ROOT / "gtm_catalog").asset_types["battlecard"].spec

    assert {"html", "pdf"} <= set(spec.formats)
    assert {"html", "pdf"} <= set(renderable_formats(spec.family, spec.formats))
    assert spec.primary_format == "pptx"  # the deliverable is unchanged


def test_a_draft_without_the_theme_still_renders_with_neutral_values() -> None:
    page = render_html(_item(_generic(), "generic_doc", theme=Theme({}, {}))).content.decode()
    assert "#333333" in page and 'class="logo"' not in page


def test_markdown_is_the_stored_text_and_json_is_the_draft_with_its_manifest() -> None:
    item = _item(_generic(), "generic_doc", md="# Stored\n")
    md, js = render_md(item), render_json(item)

    assert md.content == b"# Stored\n" and md.file_name == "release_notes-v2.md"
    document = json.loads(js.content)
    assert js.media_type == "application/json" and js.file_name == "release_notes-v2.json"
    assert document["status"] == "draft_not_reviewed" and document["version"] == 2
    assert document["draft"]["title"] == "Pause recording"
    assert document["manifest"] == [["F:note.1", "abc"]] and document["missing_inputs"] == [
        "Who approves this?"
    ]


def test_the_registry_refuses_a_format_the_spec_lacks_or_nobody_renders_yet() -> None:
    item = _item(_generic(), "generic_doc")

    assert render(item, "html", ["html", "md"]).media_type.startswith("text/html")
    with pytest.raises(InvalidInputError, match="not offered as pdf"):
        render(item, "pdf", ["html", "md"])
    with pytest.raises(InvalidInputError, match="not available yet"):
        render(item, "mp4", ["html", "mp4"])
    with pytest.raises(InvalidInputError, match="no HTML renderer"):
        render_html(_item(_generic(), "launch_video"))
    assert renderable_formats("generic_doc", ["mp4", "html", "md"]) == ["html", "md"]
    assert renderable_formats(None, ["md"]) == []


def test_every_registered_pair_is_a_known_family_and_format() -> None:
    for family, fmt in REGISTRY:
        assert family in FAMILIES and fmt in KNOWN_FORMATS


# What the real catalog offers that no renderer makes yet. S39b and S40 shrink this: they must edit it as each
# format lands, so the gap is always listed here.
NOT_YET = {
    "internal_launch_video": ["mp4", "srt", "pptx", "html", "md", "json"],  # the launch_video family (S42)
}


def test_formats_the_real_catalog_offers_without_a_renderer_yet() -> None:
    real = load_catalog(REPO_ROOT / "gtm_catalog")
    not_yet = {
        key: missing
        for key, asset in real.asset_types.items()
        if (missing := [f for f in asset.spec.formats if (asset.spec.family, f) not in REGISTRY])
    }
    assert not_yet == NOT_YET


NL = chr(10)
CRLF = chr(13) + chr(10)
GOLDEN = Path(__file__).parent.parent / "fixtures" / "golden" / "release_notes_demo.html"


def test_the_html_for_the_demo_catalog_matches_the_golden_file() -> None:
    """The theme is read from the demo catalog's ``visual.yaml``, as the route does, so a change to how
    colours, fonts or the logo reach the page shows up here. Set ``UPDATE_GOLDEN=1`` to rewrite the file."""
    demo = REPO_ROOT / "fixtures" / "demo" / "catalog"
    visual = load_catalog(demo).brand.visual
    logo = (demo / visual.logo).read_bytes() if visual.logo else None
    theme = Theme(visual.colors, visual.fonts, logo, "image/svg+xml" if logo else None)
    page = render_html(_item(_generic(), "generic_doc", theme=theme)).content.decode()

    assert visual.colors["primary"] in page and visual.fonts["body"] in page
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(page, encoding="utf-8", newline=NL)
    assert page == GOLDEN.read_text(encoding="utf-8").replace(CRLF, NL)
