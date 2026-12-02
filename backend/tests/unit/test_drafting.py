"""The writer's output schemas (``domain/drafting.py``), ported from the old POC's ``agents/schemas.py``:
the two supported families, ``iter_claims`` and the Markdown the viewer shows."""

import pytest
from pydantic import ValidationError

from gtm_studio.catalog.families import KNOWN_FAMILIES
from gtm_studio.domain.drafting import (
    FAMILIES,
    Claim,
    ConditionSuggestion,
    CriterionAssessment,
    GenericDraft,
    NeighbourTier,
    Section,
    TierRecommendation,
    iter_claims,
    iter_texts,
    render_markdown,
)
from gtm_studio.domain.llm import FACT_ID_PATTERN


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


def test_the_two_supported_families_are_known_families() -> None:
    assert set(FAMILIES) == {"generic_doc", "classification"}
    assert set(FAMILIES) <= KNOWN_FAMILIES
    assert FAMILIES["generic_doc"] is GenericDraft
    assert FAMILIES["classification"] is TierRecommendation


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
