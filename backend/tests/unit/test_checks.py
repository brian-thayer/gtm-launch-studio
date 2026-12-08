"""The deterministic draft checks (``domain/checks.py``): grounding against the snapshot's fact IDs, and the
brand lint over the catalog's terminology."""

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.catalog import PreferredTerm, ProductName, Terminology
from gtm_studio.domain.checks import (
    LengthResult,
    check_grounding,
    check_slides,
    check_structure,
    lint_brand,
    lint_draft,
    normalise_fact_id,
)
from gtm_studio.domain.drafting import (
    BattlecardDraft,
    Chart,
    ChartPoint,
    ChartSeries,
    Claim,
    Comparison,
    DeckDraft,
    Diagram,
    DiagramEdge,
    DiagramNode,
    GenericDraft,
    Section,
    Slide,
)
from gtm_studio.settings import REPO_ROOT

TERMS = Terminology(
    product_names=[ProductName(name="Widget Hub", never=["WidgetHub"])],
    preferred=[
        PreferredTerm(use="use", avoid=["utilize"]),
        PreferredTerm(use="for example", avoid=["e.g."]),
        PreferredTerm(use="to", avoid=["in order to"]),
    ],
    banned_external=["coming soon"],
)


def _draft(*claims: Claim) -> GenericDraft:
    return GenericDraft(title="T", sections=[Section(heading="H", claims=list(claims))], missing_inputs=[])


# ----------------------------------------------------------------- grounding
def test_fact_ids_are_compared_with_or_without_the_prefix() -> None:
    assert normalise_fact_id(" note.1 ") == "F:note.1" == normalise_fact_id("F:note.1")
    result = check_grounding(
        _draft(Claim(text="a", fact_ids=["note.1", "F:doc.2.x"])), ["F:note.1", "doc.2.x"]
    )
    assert result.ok
    assert result.cited == ["F:doc.2.x", "F:note.1"]


def test_an_unknown_fact_id_is_reported_with_its_claim() -> None:
    result = check_grounding(
        _draft(
            Claim(text="Real.", fact_ids=["F:note.1"]),
            Claim(text="Invented.", fact_ids=["F:note.1", "F:note.9"]),
        ),
        ["F:note.1"],
    )
    assert not result.ok
    assert [(u.fact_id, u.path, u.claim) for u in result.unknown_ids] == [
        ("F:note.9", "sections[0].claims[1]", "Invented.")
    ]
    assert result.cited == ["F:note.1"]
    assert result.uncited_claims == []


def test_an_uncited_claim_is_reported() -> None:
    # The schema refuses an empty list, so a blank ID is the way an uncited claim reaches the check.
    claim = Claim.model_construct(text="Nothing behind this.", fact_ids=[])
    blank = Claim(text="Blank.", fact_ids=["  "])
    result = check_grounding(_draft(claim, blank), ["F:note.1"])
    assert not result.ok
    assert [(u.path, u.claim) for u in result.uncited_claims] == [
        ("sections[0].claims[0]", "Nothing behind this."),
        ("sections[0].claims[1]", "Blank."),
    ]


# --------------------------------------------------------------------- brand
def test_a_banned_phrase_is_hard_in_an_external_asset_and_not_reported_in_an_internal_one() -> None:
    text = "The mobile app is Coming Soon."
    external = lint_brand(text, TERMS, "external")
    assert [(f.rule, f.matched, f.claim) for f in external.hard] == [("banned_external", "Coming Soon", text)]
    assert not external.ok
    internal = lint_brand(text, TERMS, "internal")
    assert internal.hard == [] and internal.soft == [] and internal.ok


def test_an_avoid_term_is_soft_and_gives_its_suggestion() -> None:
    result = lint_brand("Admins can Utilize it in order to save time, e.g. on Fridays.", TERMS, "external")
    assert result.hard == []
    assert [(f.rule, f.matched, f.suggestion) for f in result.soft] == [
        ("avoid", "Utilize", "use"),
        ("avoid", "e.g.", "for example"),
        ("avoid", "in order to", "to"),
    ]
    assert result.ok  # soft flags never fail a draft


def test_a_never_spelling_of_a_product_name_is_soft() -> None:
    result = lint_brand("Open WidgetHub.", TERMS, "internal")
    assert [(f.rule, f.matched, f.suggestion) for f in result.soft] == [
        ("product_name", "WidgetHub", "Widget Hub")
    ]


def test_matching_is_on_whole_words_only() -> None:
    assert (
        lint_brand("Its utilizes and reutilize show nothing; Widget Hub is right.", TERMS, "external").soft
        == []
    )
    assert lint_brand("comingsoon", TERMS, "external").hard == []
    # A phrase matches across any run of whitespace.
    assert len(lint_brand("in  order\nto", TERMS, "internal").soft) == 1


def test_lint_draft_reads_every_visible_string_with_its_path() -> None:
    draft = GenericDraft(
        title="Utilize the hub",
        sections=[
            Section(heading="Coming soon", claims=[Claim(text="See WidgetHub.", fact_ids=["F:note.1"])])
        ],
        missing_inputs=[],
    )
    result = lint_draft(draft, TERMS, "external")
    assert [(f.path, f.matched) for f in result.hard] == [("sections[0].heading", "Coming soon")]
    assert [(f.path, f.matched) for f in result.soft] == [
        ("title", "Utilize"),
        ("sections[0].claims[0].text", "WidgetHub"),
    ]


def test_the_real_catalog_terminology_lints_a_sample_paragraph() -> None:
    terms = load_catalog(REPO_ROOT / "gtm_catalog").brand.terminology
    assert terms.preferred  # the lint reads the catalog, not a word list in code
    preferred = terms.preferred[0]
    avoid = preferred.avoid[0]
    paragraph = f"Supervisors can now review calls. Teams that {avoid} it daily save time."
    result = lint_brand(paragraph, terms, "external")
    assert (avoid.lower(), preferred.use) in [(f.matched.lower(), f.suggestion) for f in result.soft]
    named = [p for p in terms.product_names if p.never]
    if named:
        wrong = named[0].never[0]
        assert any(f.rule == "product_name" for f in lint_brand(f"Try {wrong}.", terms, "internal").soft)
    assert lint_brand("Supervisors can now review calls.", terms, "external").soft == []


# ----------------------------------------------------------------- structure (S34b)
def _slide(title: str, **extra: object) -> Slide:
    fields: dict[str, object] = {
        "title": Claim(text=title, fact_ids=["F:note.1"]),
        "layout": "message",
        "body": [],
        "chart": None,
        "diagram": None,
        "speaker_notes": [],
    }
    return Slide.model_validate({**fields, **extra})


def _card(*comparisons: Comparison) -> BattlecardDraft:
    return BattlecardDraft(
        title="T",
        overview=[],
        competitors=[],
        where_we_win=list(comparisons),
        where_we_lose=[],
        objections=[],
        proof_points=[],
        talk_track=[],
        missing_inputs=[],
    )


def test_a_slide_whose_title_is_a_label_has_no_message() -> None:
    deck = DeckDraft(
        title="T",
        slides=[
            _slide("Overview"),
            _slide("Agents pause recordings now."),
            _slide("  "),
            _slide("Product name", layout="title"),  # a title slide may hold just the name
        ],
        missing_inputs=[],
    )
    result = check_structure(deck, [])
    assert not result.ok
    assert [(f.rule, f.path) for f in result.findings] == [
        ("slide_without_message", "slides[0].title"),
        ("slide_without_message", "slides[2].title"),
    ]


def test_a_comparison_needs_a_competitor_fact() -> None:
    sourced = Comparison(text="Faster set-up.", competitor="Acme", fact_ids=["F:note.1", "competitor.acme.x"])
    unsourced = Comparison(text="Simply better.", competitor="Acme", fact_ids=["F:note.1"])
    result = check_structure(_card(sourced, unsourced), ["F:competitor.acme.x"])
    assert [(f.rule, f.path, f.claim) for f in result.findings] == [
        ("comparison_without_competitor_fact", "where_we_win[1]", "Simply better.")
    ]
    assert check_structure(_card(sourced), ["competitor.acme.x"]).ok  # IDs compared with or without F:


def test_a_generic_draft_has_no_structure_findings() -> None:
    assert check_structure(_draft(Claim(text="a", fact_ids=["F:note.1"])), []).ok


def test_grounding_covers_chart_values_and_diagram_parts() -> None:
    chart = Chart(
        kind="line",
        title="Calls",
        unit="",
        series=[ChartSeries(name="S", points=[ChartPoint(label="May", value=3, fact_ids=["F:note.9"])])],
    )
    diagram = Diagram(
        kind="flow",
        title="D",
        nodes=[DiagramNode(id="a", label="Start", fact_ids=["F:note.1"])],
        edges=[DiagramEdge(source="a", target="a", label="loop", fact_ids=[" "])],
    )
    deck = DeckDraft(
        title="T", slides=[_slide("A real message here.", chart=chart, diagram=diagram)], missing_inputs=[]
    )
    result = check_grounding(deck, ["F:note.1"])
    assert [(u.fact_id, u.path, u.claim) for u in result.unknown_ids] == [
        ("F:note.9", "slides[0].chart.series[0].points[0]", "May 3.0")
    ]
    assert [u.path for u in result.uncited_claims] == ["slides[0].diagram.edges[0]"]
    assert result.cited == ["F:note.1"]


def test_a_deck_at_its_slide_limit_is_ok_and_one_over_it_is_not() -> None:
    assert check_slides(10, 10) == LengthResult(ok=True, slides=10, max_slides=10)
    assert check_slides(11, 10) == LengthResult(ok=False, slides=11, max_slides=10)
