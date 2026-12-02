"""What the writer returns: one Pydantic output schema per supported family (S34, ADR-0007). Pure.

The schema is sent to the model as its structured output format, so every field description is an
instruction it reads. Every statement about the solution is a ``Claim`` with at least one fact ID
(invariant 5); the grounding check (``domain/checks.py``) then proves each ID exists in the snapshot. Only
``generic_doc`` and ``classification`` are drafted yet; the other families in ``catalog/families.py`` are
"not supported yet".

The descriptions hold no example fact ID: ``MockLLM`` and the grounding check find citations by
``FACT_ID_PATTERN``, so an example would read as a real citation.
"""

from collections.abc import Iterator, Mapping
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field

_CITE = (
    "The IDs of the context facts this statement rests on, copied exactly as they appear in square "
    "brackets in the context. At least one. Cite only a fact that states what the claim says, not a "
    "related one."
)


class _Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Claim(_Schema):
    text: str = Field(
        description=(
            "One assertion, in a sentence or short paragraph of Markdown. "
            "Start it with '- ' to make it a list item. Begin an inference no fact states with 'Inference:'."
        )
    )
    fact_ids: list[str] = Field(min_length=1, description=_CITE)


class Section(_Schema):
    heading: str = Field(
        description="The heading the asset's structure names for this part, in sentence case, without '#'."
    )
    claims: list[Claim] = Field(description="The section's content, in reading order.")


class GenericDraft(_Schema):
    """The ``generic_doc`` family: a titled document of sections."""

    title: str = Field(description="The capability or change, named as the terminology list names it.")
    sections: list[Section]
    missing_inputs: list[str] = Field(
        description=(
            "Facts this asset needs that the context does not give, and statements that need a team's "
            "approval, each phrased as a question for a person. These are about content that is NOT in the "
            "draft: when a statement needs approval, leave it out of the draft and ask here. Start the "
            "question with 'Needs review (team):' when a team must approve. Empty when nothing is missing."
        )
    )


class CriterionAssessment(_Schema):
    criterion: str = Field(description="The tier criterion's label, as the tier framework names it.")
    level: str = Field(
        description=(
            "The level the facts point to for this criterion, then a colon and at most 8 words of reason. "
            "Do not copy the tier's description."
        )
    )
    fits_tier: str = Field(description="The key of the tier that this level fits.")
    evidence: list[Claim] = Field(
        description="Two to four claims, one assertion each, that the assessment rests on."
    )


class NeighbourTier(_Schema):
    tier: str = Field(description="The key of a tier next to the recommended one.")
    why_not: Claim


class ConditionSuggestion(_Schema):
    condition: str = Field(
        description=(
            "The label of a when-needed condition, exactly as the framework gives it, that applies at the "
            "recommended tier."
        )
    )
    reason: Claim = Field(description="Why the facts suggest it, without the words 'suggested' or 'confirm'.")


class TierRecommendation(_Schema):
    """The ``classification`` family: a tier recommendation a person confirms. It never sets the tier."""

    recommended_tier: str = Field(
        description="The key of the recommended tier, exactly as the framework gives it."
    )
    summary: Claim = Field(description="One sentence under 35 words on why this tier.")
    confidence: Literal["high", "medium", "low"]
    confidence_reason: Claim = Field(
        description=(
            "What new information would change the recommended tier, and why the confidence is what it is."
        )
    )
    criteria: list[CriterionAssessment] = Field(description="One assessment for each tier criterion.")
    neighbours: list[NeighbourTier] = Field(description="Why not each tier next to the recommended one.")
    missing_inputs: list[str] = Field(
        description=(
            "At most four questions for a person, each one whose answer could change the tier or a "
            "suggested condition."
        )
    )
    conditions_suggested: list[ConditionSuggestion] = Field(
        description=(
            "The when-needed conditions the facts suggest, only those that apply at the recommended tier. "
            "A person confirms each one."
        )
    )


Draft = GenericDraft | TierRecommendation

FAMILIES: dict[str, type[GenericDraft] | type[TierRecommendation]] = {
    "generic_doc": GenericDraft,
    "classification": TierRecommendation,
}


def iter_claims(draft: BaseModel) -> Iterator[tuple[str, Claim]]:
    """Every ``Claim`` in ``draft``, depth first in field order, with its path (``sections[0].claims[1]``)."""
    yield from _walk(draft, "")


def _walk(node: object, path: str) -> Iterator[tuple[str, Claim]]:
    if isinstance(node, Claim):
        yield path, node
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            yield from _walk(getattr(node, name), f"{path}.{name}" if path else name)
    elif isinstance(node, list | tuple):
        for index, item in enumerate(cast(list[object], node)):
            yield from _walk(item, f"{path}[{index}]")


def iter_texts(draft: BaseModel) -> Iterator[tuple[str, str]]:
    """Every string in ``draft`` with its path: what a reader sees (and what the brand lint reads)."""
    yield from _walk_texts(draft, "")


def _walk_texts(node: object, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            if name != "fact_ids":
                yield from _walk_texts(getattr(node, name), f"{path}.{name}" if path else name)
    elif isinstance(node, list | tuple):
        for index, item in enumerate(cast(list[object], node)):
            yield from _walk_texts(item, f"{path}[{index}]")


# ------------------------------------------------------------------ markdown
def _is_list_item(text: str) -> bool:
    stripped = text.lstrip()
    return stripped.startswith(("- ", "* ")) or (stripped[:1].isdigit() and ". " in stripped[:4])


def _claims_md(claims: list[Claim]) -> str:
    """Claims in order: consecutive list items form one list, anything else is its own paragraph."""
    out = ""
    previous_item = False
    for claim in claims:
        text = claim.text.strip()
        if not text:
            continue
        item = _is_list_item(text)
        if out:
            out += "\n" if item and previous_item else "\n\n"
        out += text
        previous_item = item
    return out


def render_markdown(draft: Draft, tier_labels: Mapping[str, str] | None = None) -> str:
    """Plain Markdown for the viewer. Fact IDs stay in the stored JSON and never appear in the text.
    ``tier_labels`` (key to label, from the catalog) names the tiers of a recommendation; a key it lacks
    is shown as it is."""
    if isinstance(draft, GenericDraft):
        parts = [f"# {draft.title.strip()}"]
        for section in draft.sections:
            parts.append(f"## {section.heading.strip()}")
            if body := _claims_md(section.claims):
                parts.append(body)
        return "\n\n".join(parts) + "\n"

    labels = tier_labels or {}

    def tier(key: str) -> str:
        return labels.get(key.strip(), key.strip())

    parts = [
        f"# Tier recommendation: {tier(draft.recommended_tier)}",
        _claims_md([draft.summary]),
        f"**Confidence:** {draft.confidence}. {draft.confidence_reason.text.strip()}".rstrip(),
        "## Assessment against the criteria",
    ]
    for criterion in draft.criteria:
        parts.append(f"### {criterion.criterion.strip()}")
        parts.append(f"Level: {criterion.level.strip()}. Fits: {tier(criterion.fits_tier)}.")
        if body := _claims_md(criterion.evidence):
            parts.append(body)
    if draft.neighbours:
        parts.append("## Why not the neighboring tiers")
        parts += [f"- **{tier(n.tier)}**: {n.why_not.text.strip()}" for n in draft.neighbours]
    if draft.missing_inputs:
        parts.append("## Missing inputs")
        parts.append("\n".join(f"- {question.strip()}" for question in draft.missing_inputs))
    if draft.conditions_suggested:
        parts.append("## Conditions that may apply")
        parts.append("Suggestions from the facts, for a person to confirm.")
        parts.append(
            "\n".join(
                f"- **{c.condition.strip()}**: {c.reason.text.strip()}" for c in draft.conditions_suggested
            )
        )
    return "\n\n".join(part for part in parts if part) + "\n"
