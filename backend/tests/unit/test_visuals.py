"""Charts, diagrams and icons (S39b): SVG drawn by code, the visuals check, the icon list, the deck page."""
# ruff: noqa: S314  (the XML parsed here is this code's own output)

import os
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.catalog import Catalog, IconEntry
from gtm_studio.domain.catalog_rules import validate
from gtm_studio.domain.checks import check_visuals
from gtm_studio.domain.drafting import (
    Chart,
    ChartPoint,
    ChartSeries,
    Claim,
    DeckDraft,
    Diagram,
    DiagramEdge,
    DiagramNode,
    Slide,
)
from gtm_studio.domain.prompting import render_icons
from gtm_studio.render.html import render_html
from gtm_studio.render.model import RenderInput, Theme
from gtm_studio.render.style import color
from gtm_studio.render.svg import SERIES_ROLES, chart_svg, diagram_svg, icon_data_uri
from gtm_studio.settings import REPO_ROOT

COLORS = {
    "primary": "#871FFF",
    "accent": "#D6219C",
    "secondary": "#80C7F5",
    "dark": "#3D0049",
    "text": "#000000",
    "text_muted": "#54575E",
    "background": "#FFFFFF",
    "surface": "#E8EAEE",
    "border": "#D9DCE3",
    "warning": "#FA7554",
    "danger": "#9E1766",
}
ICON_SVG = (
    b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
    b'<defs><linearGradient id="g"><stop offset="0" stop-color="#881fff"/></linearGradient></defs>'
    b'<rect width="10" height="10" fill="url(#g)"/></svg>'
)
THEME = Theme(COLORS, {"heading": "Montserrat, Arial", "body": "Roboto, Arial"}, icons={"launch": ICON_SVG})
FACT = ["F:note.1"]


def _chart(kind: str = "bar") -> Chart:
    points = [
        ChartPoint(label="Jan", value=120, fact_ids=FACT),
        ChartPoint(label="Feb", value=180.5, fact_ids=FACT),
        ChartPoint(label="Mar", value=90, fact_ids=FACT),
    ]
    return Chart.model_validate(
        {
            "kind": kind,
            "title": "Calls handled per month",
            "unit": "calls",
            "series": [ChartSeries(name="2026", points=points)],
        }
    )


def _diagram(kind: str = "flow", icon: str = "") -> Diagram:
    nodes = [DiagramNode(id=i, label=f"Step {i} of the process", icon=icon, fact_ids=FACT) for i in "abcde"]
    edges = [
        DiagramEdge(source=s, target=t, label="then", fact_ids=FACT) for s, t in ("ab", "bc", "cd", "de")
    ]
    return Diagram.model_validate({"kind": kind, "title": "How a call flows", "nodes": nodes, "edges": edges})


def test_chart_colours_are_the_real_catalogs_and_series_colours_contrast_with_white() -> None:
    real = load_catalog(REPO_ROOT / "gtm_catalog").brand.visual
    theme = Theme(real.colors, real.fonts)
    svg = chart_svg(_chart("pie"), theme) + diagram_svg(_diagram(), theme)
    assert _colours_in(svg) <= {c.upper() for c in real.colors.values()}
    for index in range(4):  # the first series colours: 3:1 against white (WCAG 1.4.11)
        assert _contrast(color(theme, SERIES_ROLES[index]), color(theme, "background")) >= 3


def _colours_in(svg: str) -> set[str]:
    return {c.upper() for c in re.findall(r'(?:fill|stroke)="(#[0-9A-Fa-f]{6})"', svg)}


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
def test_a_chart_is_valid_svg_in_brand_colours_with_no_gradient(kind: str) -> None:
    svg = chart_svg(_chart(kind), THEME)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and root.get("role") == "img"
    assert "Calls handled per month" in svg and "<desc" in svg  # a text alternative
    assert "gradient" not in svg.lower()
    assert _colours_in(svg) <= {c.upper() for c in COLORS.values()}
    assert "120" in svg and "180.5" in svg  # values come from the facts, drawn as written


def test_chart_text_is_readable_on_the_background() -> None:
    assert _contrast(color(THEME, "text"), color(THEME, "background")) >= 4.5
    assert _contrast(color(THEME, "text_muted"), color(THEME, "background")) >= 4.5


def test_a_chart_escapes_every_text() -> None:
    chart = _chart().model_copy(update={"title": '<script>alert("x")</script>'})
    svg = chart_svg(chart, THEME)
    assert "<script" not in svg
    ET.fromstring(svg)


def test_a_chart_with_no_data_still_draws() -> None:
    ET.fromstring(chart_svg(Chart(kind="bar", title="Empty", unit="", series=[]), THEME))
    ET.fromstring(chart_svg(Chart(kind="pie", title="Empty", unit="", series=[]), THEME))


@pytest.mark.parametrize("kind", ["flow", "hierarchy", "cycle"])
def test_a_diagram_with_no_nodes_still_draws(kind: str) -> None:
    empty = Diagram.model_validate({"kind": kind, "title": "Empty", "nodes": [], "edges": []})
    ET.fromstring(diagram_svg(empty, THEME))


def test_the_chart_svg_matches_the_golden_file() -> None:
    golden = Path(__file__).parent.parent / "fixtures" / "golden" / "bar_chart.svg"
    svg = chart_svg(_chart(), THEME)
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(svg, encoding="utf-8", newline="\n")
    assert svg == golden.read_text(encoding="utf-8").replace("\r\n", "\n")


@pytest.mark.parametrize("kind", ["flow", "hierarchy", "cycle"])
def test_a_diagram_is_valid_svg_in_brand_colours(kind: str) -> None:
    svg = diagram_svg(_diagram(kind), THEME)
    ET.fromstring(svg)
    assert "gradient" not in svg.lower()
    assert _colours_in(svg) <= {c.upper() for c in COLORS.values()}
    assert "How a call flows" in svg


def test_a_diagram_embeds_a_known_icon_and_skips_an_unknown_one() -> None:
    with_icon = diagram_svg(_diagram(icon="launch"), THEME)
    assert with_icon.count("<image") == 5 and "data:image/svg+xml;base64," in with_icon
    ET.fromstring(with_icon)
    assert "<image" not in diagram_svg(_diagram(icon="missing"), THEME)


def test_an_icon_must_be_an_svg_or_a_png() -> None:
    assert icon_data_uri(ICON_SVG) is not None
    assert icon_data_uri(b"\x89PNG\r\n\x1a\n....") is not None
    assert icon_data_uri(b"<html><script>alert(1)</script>") is None
    assert icon_data_uri(b"") is None


# ------------------------------------------------------------------ the check
def _slide(**update: Any) -> Slide:
    base: dict[str, Any] = {
        "title": Claim(text="Calls are handled faster", fact_ids=FACT),
        "layout": "chart" if "chart" in update else "diagram" if "diagram" in update else "message",
        "body": [],
        "chart": None,
        "diagram": None,
        "speaker_notes": [],
    }
    return Slide.model_validate({**base, **update})


def test_the_visuals_check_passes_a_good_deck() -> None:
    deck = DeckDraft(
        title="Deck",
        slides=[_slide(icon="launch", chart=_chart()), _slide(diagram=_diagram(icon="launch"))],
        missing_inputs=[],
    )
    assert check_visuals(deck, ["launch"]).ok


def test_a_layout_must_match_its_slots() -> None:
    deck = DeckDraft(
        title="Deck",
        slides=[_slide(layout="chart"), _slide(layout="message", chart=_chart())],
        missing_inputs=[],
    )
    findings = check_visuals(deck, []).findings
    assert [(f.rule, f.path) for f in findings] == [
        ("layout_slot_mismatch", "slides[0]"),
        ("layout_slot_mismatch", "slides[1]"),
    ]
    assert findings[0].detail == "layout chart with no chart"


def test_an_icon_outside_the_list_fails_the_check() -> None:
    deck = DeckDraft(
        title="Deck",
        slides=[_slide(icon="invented", diagram=_diagram(icon="other"))],
        missing_inputs=[],
    )
    findings = check_visuals(deck, ["launch"]).findings
    assert {f.rule for f in findings} == {"unknown_icon"}
    assert findings[0].path == "slides[0].icon" and findings[0].detail == "invented"
    assert len(findings) == 6  # the slide and its five diagram nodes


def test_a_chart_value_with_a_blank_fact_id_fails_the_check() -> None:
    series = ChartSeries(name="s", points=[ChartPoint(label="Jan", value=5, fact_ids=["  "])])
    chart = _chart().model_copy(update={"series": [series]})
    deck = DeckDraft(title="Deck", slides=[_slide(chart=chart)], missing_inputs=[])
    assert [f.rule for f in check_visuals(deck, []).findings] == ["chart_value_without_fact"]


def test_a_diagram_edge_to_nowhere_and_a_repeated_node_id_fail_the_check() -> None:
    nodes = [
        DiagramNode(id="a", label="A", fact_ids=FACT),
        DiagramNode(id="a", label="Again", fact_ids=FACT),
    ]
    edges = [DiagramEdge(source="a", target="zz", label="", fact_ids=FACT)]
    diagram = Diagram(kind="flow", title="T", nodes=nodes, edges=edges)
    deck = DeckDraft(title="Deck", slides=[_slide(diagram=diagram)], missing_inputs=[])
    assert [f.rule for f in check_visuals(deck, []).findings] == ["duplicate_node", "unknown_node"]
    ET.fromstring(diagram_svg(diagram, THEME))  # still draws


# ------------------------------------------------------------- icon catalog
def test_the_prompt_lists_each_icon_key_with_its_tags() -> None:
    text = render_icons([IconEntry(key="launch", name="Launch", tags=["release", "ship"], file="a.svg")])
    assert "- launch: Launch (release, ship)" in text and "never invent one" in text


def test_a_repeated_or_malformed_icon_key_is_a_catalog_error(catalog_min: Catalog) -> None:
    icons = [
        IconEntry(key="a", name="A", file="x.svg"),
        IconEntry(key="a", name="A", file="x.svg"),
        IconEntry(key="Bad Key", name="B", file="../x.svg"),
    ]
    brand = catalog_min.brand.model_copy(update={"icons": icons})
    catalog = catalog_min.model_copy(update={"brand": brand})
    formats = {"md", "html", "docx", "pdf"}
    issues = validate(catalog, families={"generic_doc", "classification"}, formats=formats)
    errors = [i.message for i in issues if i.level == "error" and i.where.startswith("brand/icons.yaml")]
    assert any("listed twice" in m for m in errors)
    assert any("must match" in m for m in errors)
    assert any("relative path" in m for m in errors)


def test_every_icon_in_the_real_catalog_has_a_file_the_renderer_accepts() -> None:
    root = REPO_ROOT / "gtm_catalog"
    icons = load_catalog(root).brand.icons
    assert len(icons) >= 30
    assert len({i.key for i in icons}) == len(icons)
    for icon in icons:
        content = (root / icon.file).read_bytes()
        assert icon_data_uri(content) is not None, icon.key
        assert b"<script" not in content.lower(), icon.key


# ------------------------------------------------------------------ the page
def test_the_deck_page_embeds_the_same_svg_and_icons() -> None:
    deck = DeckDraft(
        title="Launch deck",
        slides=[
            _slide(icon="launch", chart=_chart()),
            _slide(layout="diagram", icon="launch", diagram=_diagram(icon="launch")),
        ],
        missing_inputs=["Who signs this off?"],
    )
    item = RenderInput(
        asset_key="pitch_deck",
        asset_name="Pitch deck",
        family="deck",
        version=1,
        created_at=datetime(2026, 12, 7, tzinfo=UTC),
        tier_key=None,
        tier_labels={},
        content=deck.model_dump(),
        rendered_md="",
        manifest=[],
        checks={},
        missing_inputs=[],
        snapshot_hash="s" * 12,
        catalog_version_hash="c" * 12,
        theme=THEME,
    )
    page = render_html(item).content.decode()
    assert chart_svg(_chart(), THEME, "slide1-chart") in page
    assert diagram_svg(_diagram(icon="launch"), THEME, "slide2-diagram") in page
    assert page.count('class="slide-icon"') == 2
    assert "Draft, not reviewed" in page and "Who signs this off?" in page


def test_only_a_deck_prompt_lists_the_icons() -> None:
    from gtm_studio.domain.prompting import assemble

    real = load_catalog(REPO_ROOT / "gtm_catalog")
    tier = next(t.key for t in real.tiers.tiers if "pitch_deck" in real.core_assets(t.key))
    deck = assemble(real, "pitch_deck", tier, [], "policy", max_context_chars=10_000)
    assert "<icons>" in deck.user and f"- {real.brand.icons[0].key}:" in deck.user
    assert "<icons>" not in "".join(
        block.text for block in deck.system_blocks
    )  # the cached prefix is untouched
    other = next(k for k, a in real.asset_types.items() if a.spec.family != "deck" and a.spec.decides is None)
    other_tier = next(t.key for t in real.tiers.tiers if other in real.core_assets(t.key))
    assert "<icons>" not in assemble(real, other, other_tier, [], "policy", max_context_chars=10_000).user
