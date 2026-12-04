"""The writer's output schemas (``domain/drafting.py``), ported from the old POC's ``agents/schemas.py``:
the supported families (S34; ``battlecard`` and ``deck`` from S34b), ``iter_claims``, ``iter_cited`` and the
Markdown the viewer shows."""

import json
from collections.abc import Callable

import pytest
from pydantic import BaseModel, ValidationError

from gtm_studio.catalog.families import KNOWN_FAMILIES
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.checks import lint_brand
from gtm_studio.domain.drafting import (
    FAMILIES,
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
    iter_cited,
    iter_claims,
    iter_texts,
    render_markdown,
)
from gtm_studio.domain.llm import FACT_ID_PATTERN
from gtm_studio.settings import REPO_ROOT


def _generic() -> GenericDraft:
    return GenericDraft(
        title="What's new",
        sections=[
            Section(
                heading="Overview",
                claims=[
                    Claim(text="Agents can now pause a recording.", fact_ids=["F:note.1"]),
                    Claim(text="- Works in every region", fact_ids=["F:note.1", "F:doc.2.regions"]),
                    Claim(text="- Needs no setup", fact_ids=["F:note.3"]),
                ],
            ),
            Section(heading="Availability", claims=[Claim(text="Available now.", fact_ids=["F:aha.status"])]),
        ],
        missing_inputs=["Which plans include it?"],
    )


def _tier() -> TierRecommendation:
    return TierRecommendation(
        recommended_tier="tier_small",
        summary=Claim(text="A small change for one team.", fact_ids=["F:note.1"]),
        confidence="medium",
        confidence_reason=Claim(text="The audience size is not given.", fact_ids=["F:note.1"]),
        criteria=[
            CriterionAssessment(
                criterion="Customer impact",
                level="low",
                fits_tier="tier_small",
                evidence=[Claim(text="Only admins see it.", fact_ids=["F:note.2"])],
            )
        ],
        neighbours=[
            NeighbourTier(tier="tier_big", why_not=Claim(text="No campaign needed.", fact_ids=["F:note.1"]))
        ],
        missing_inputs=["How many customers use it?"],
        conditions_suggested=[
            ConditionSuggestion(
                condition="Pricing change", reason=Claim(text="The price changes.", fact_ids=["F:note.3"])
            )
        ],
    )


def test_the_supported_families_are_known_families() -> None:
    assert set(FAMILIES) == {"generic_doc", "classification", "battlecard", "deck"}
    assert set(FAMILIES) <= KNOWN_FAMILIES
    assert FAMILIES["generic_doc"] is GenericDraft
    assert FAMILIES["classification"] is TierRecommendation
    assert FAMILIES["battlecard"] is BattlecardDraft
    assert FAMILIES["deck"] is DeckDraft


def test_a_claim_with_no_fact_ids_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Claim(text="Unsupported.", fact_ids=[])
    with pytest.raises(ValidationError):
        Claim.model_validate({"text": "Unsupported."})


def test_a_generic_draft_round_trips_through_json() -> None:
    draft = _generic()
    assert GenericDraft.model_validate_json(draft.model_dump_json()) == draft


def test_a_tier_recommendation_round_trips_and_only_takes_a_known_confidence() -> None:
    draft = _tier()
    assert TierRecommendation.model_validate_json(draft.model_dump_json()) == draft
    with pytest.raises(ValidationError):
        TierRecommendation.model_validate({**draft.model_dump(), "confidence": "certain"})


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        GenericDraft.model_validate({**_generic().model_dump(), "status": "approved"})


def test_iter_claims_finds_every_claim_with_its_path() -> None:
    paths = [path for path, _ in iter_claims(_generic())]
    assert paths == [
        "sections[0].claims[0]",
        "sections[0].claims[1]",
        "sections[0].claims[2]",
        "sections[1].claims[0]",
    ]

    tier_claims = dict(iter_claims(_tier()))
    assert set(tier_claims) == {
        "summary",
        "confidence_reason",
        "criteria[0].evidence[0]",
        "neighbours[0].why_not",
        "conditions_suggested[0].reason",
    }
    assert tier_claims["criteria[0].evidence[0]"].fact_ids == ["F:note.2"]


def test_iter_texts_skips_fact_ids() -> None:
    texts = dict(iter_texts(_generic()))
    assert texts["title"] == "What's new"
    assert texts["sections[1].heading"] == "Availability"
    assert not any(FACT_ID_PATTERN.search(text) for text in texts.values())


def test_generic_markdown_has_headings_lists_and_no_fact_ids() -> None:
    markdown = render_markdown(_generic())
    assert markdown == (
        "# What's new\n\n"
        "## Overview\n\n"
        "Agents can now pause a recording.\n\n"
        "- Works in every region\n"
        "- Needs no setup\n\n"
        "## Availability\n\n"
        "Available now.\n"
    )
    assert "Which plans" not in markdown  # missing inputs are for the reviewer, not the asset


def test_tier_markdown_leads_with_the_recommendation_and_has_no_fact_ids() -> None:
    markdown = render_markdown(_tier())
    assert markdown.startswith("# Tier recommendation: tier_small\n\nA small change for one team.")
    for part in (
        "**Confidence:** medium.",
        "### Customer impact",
        "- **tier_big**: No campaign needed.",
        "## Missing inputs",
        "- **Pricing change**: The price changes.",
    ):
        assert part in markdown
    assert FACT_ID_PATTERN.search(markdown) is None


def test_tier_markdown_names_tiers_by_their_labels_when_given() -> None:
    markdown = render_markdown(_tier(), {"tier_small": "Small launch", "tier_big": "Big launch"})
    assert markdown.startswith("# Tier recommendation: Small launch\n")
    assert "Fits: Small launch." in markdown
    assert "## Why not the neighboring tiers\n\n- **Big launch**: No campaign needed." in markdown


# ------------------------------------------------------------ S34b families
def _c(text: str, *ids: str) -> Claim:
    return Claim(text=text, fact_ids=list(ids) or ["F:note.1"])


def _battlecard() -> BattlecardDraft:
    return BattlecardDraft(
        title="Recording pause",
        overview=[_c("Agents pause a recording during a payment.")],
        competitors=[
            CompetitorBlock(
                name="Acme",
                compared_on=_c("Call recording controls.", "F:competitor.acme.summary"),
                profile=[_c("Acme records every call.", "F:competitor.acme.summary")],
            )
        ],
        where_we_win=[
            Comparison(
                text="Your agents stay compliant without a supervisor.",
                competitor="Acme",
                fact_ids=["F:note.1", "F:competitor.acme.weaknesses"],
            )
        ],
        where_we_lose=[],
        objections=[
            Objection(objection="Is it secure?", answer=[], check_with="Security"),
            Objection(
                objection="Does it cost more?", answer=[_c("It is in every plan.", "F:note.2")], check_with=""
            ),
        ],
        proof_points=[],
        talk_track=[TalkTrackQuestion(question="Who pauses recordings today?", tests=_c("Agents pause it."))],
        missing_inputs=["Where does Acme win?"],
    )


def _deck() -> DeckDraft:
    chart = Chart(
        kind="bar",
        title="Redactions per month",
        unit="calls",
        series=[
            ChartSeries(name="Before", points=[ChartPoint(label="May", value=120, fact_ids=["F:doc.1.x"])])
        ],
    )
    diagram = Diagram(
        kind="flow",
        title="How a pause works",
        nodes=[
            DiagramNode(id="a", label="Agent pauses", fact_ids=["F:note.1"]),
            DiagramNode(id="b", label="Recording stops", fact_ids=["F:note.1"]),
        ],
        edges=[DiagramEdge(source="a", target="b", label="", fact_ids=["F:note.1"])],
    )
    return DeckDraft(
        title="Recording pause",
        slides=[
            Slide(
                title=_c("Agents keep payments out of recordings."),
                layout="title",
                body=[_c("For contact center supervisors.", "F:note.2")],
                chart=None,
                diagram=None,
                speaker_notes=[_c("Open with the problem.")],
            ),
            Slide(
                title=_c("Fewer recordings need redacting."),
                layout="chart",
                body=[],
                chart=chart,
                diagram=diagram,
                speaker_notes=[],
            ),
        ],
        missing_inputs=[],
    )


@pytest.mark.parametrize("make", [_battlecard, _deck])
def test_the_new_families_round_trip_and_refuse_unknown_fields(make: Callable[[], BaseModel]) -> None:
    draft = make()
    model = type(draft)
    assert model.model_validate_json(draft.model_dump_json()) == draft
    with pytest.raises(ValidationError):
        model.model_validate({**draft.model_dump(), "status": "approved"})


def test_every_cited_part_needs_a_fact_id() -> None:
    with pytest.raises(ValidationError):
        Comparison(text="Better.", competitor="Acme", fact_ids=[])
    with pytest.raises(ValidationError):
        ChartPoint(label="May", value=1, fact_ids=[])
    with pytest.raises(ValidationError):
        DiagramNode(id="a", label="A", fact_ids=[])
    with pytest.raises(ValidationError):
        DiagramEdge(source="a", target="b", label="", fact_ids=[])


def test_a_slide_layout_is_one_of_a_closed_set() -> None:
    slide = _deck().slides[0].model_dump()
    with pytest.raises(ValidationError):
        Slide.model_validate({**slide, "layout": "two_columns_blue"})


def test_iter_cited_finds_chart_values_diagram_parts_and_comparisons() -> None:
    paths = dict(iter_cited(_deck()))
    assert "slides[1].chart.series[0].points[0]" in paths
    assert {"slides[1].diagram.nodes[1]", "slides[1].diagram.edges[0]", "slides[0].title"} <= paths.keys()
    card = dict(iter_cited(_battlecard()))
    assert isinstance(card["where_we_win[0]"], Comparison)
    assert "where_we_win[0]" not in dict(iter_claims(_battlecard()))  # a comparison is not a plain claim


def test_battlecard_markdown_is_readable_and_has_no_fact_ids() -> None:
    markdown = render_markdown(_battlecard())
    assert markdown.startswith("# Recording pause\n\n## At a glance\n\nAgents pause")
    for part in (
        "## The competitors\n\n### Acme\n\n**Compared on:** Call recording controls.\n\n- Acme records",
        "## Where we differ\n\n- **Against Acme:** Your agents stay compliant",
        "**Is it secure?**\n\nCheck with Security.",
        "**Does it cost more?**\n\nIt is in every plan.",
        "## Questions to ask the customer\n\n- Who pauses recordings today? *Tests:* Agents pause it.",
    ):
        assert part in markdown
    assert "Where they may win" not in markdown and "Proof points" not in markdown  # empty sections
    assert "Where does Acme win" not in markdown  # missing inputs are for the reviewer
    assert FACT_ID_PATTERN.search(markdown) is None


def test_a_claim_written_as_a_list_item_reads_well_inside_a_line() -> None:
    """The real model starts many claims with '- ' (the Claim description allows it). Inside a line of its
    own (compared on, tests, a slide title, speaker notes) the marker is dropped; several answer claims
    become a list, not one run-on line."""
    card = _battlecard().model_copy(
        update={
            "competitors": [
                CompetitorBlock(name="Acme", compared_on=_c("- Price."), profile=[_c("- Acme is big.")])
            ],
            "objections": [Objection(objection="Q?", answer=[_c("- One."), _c("- Two.")], check_with="")],
            "talk_track": [TalkTrackQuestion(question="Why?", tests=_c("- Tests fit."))],
        }
    )
    markdown = render_markdown(card)
    assert "**Compared on:** Price.\n\n- Acme is big." in markdown
    assert "**Q?**\n\n- One.\n- Two." in markdown
    assert "- Why? *Tests:* Tests fit." in markdown
    slide = (
        _deck()
        .slides[0]
        .model_copy(
            update={
                "title": _c("- A message for the slide."),
                "speaker_notes": [_c("- Say this."), _c("Then that.")],
            }
        )
    )
    deck = render_markdown(_deck().model_copy(update={"slides": [slide]}))
    assert "## Slide 1: A message for the slide." in deck
    assert "> **Speaker notes:** Say this. Then that." in deck


def test_deck_markdown_numbers_slides_and_shows_notes_charts_and_diagrams() -> None:
    markdown = render_markdown(_deck())
    for part in (
        "## Slide 1: Agents keep payments out of recordings.\n\n*Layout: title*",
        "> **Speaker notes:** Open with the problem.",
        "*Bar chart: Redactions per month (calls)*\n- Before: May 120",
        "*Flow diagram: How a pause works*\n- Agent pauses\n- Recording stops\n"
        "- Agent pauses -> Recording stops",
    ):
        assert part in markdown
    assert FACT_ID_PATTERN.search(markdown) is None


def test_the_schemas_hold_no_company_product_competitor_or_brand_terms() -> None:
    """Invariant 7: what the model is told about each family's shape names nobody. Checked against the real
    catalog's product names and their wrong spellings, the competitors, and the terminology lint."""
    real = load_catalog(REPO_ROOT / "gtm_catalog")
    terminology = real.brand.terminology
    names = [p.name for p in terminology.product_names]
    names += [wrong for p in terminology.product_names for wrong in p.never]
    names += [c.name for c in real.competitors.competitors]
    for model in FAMILIES.values():
        text = json.dumps(model.model_json_schema())
        for name in names:
            assert name.casefold() not in text.casefold(), (model.__name__, name)
        result = lint_brand(text, terminology, "external")
        assert not result.hard and not result.soft, (model.__name__, result)
