"""What the writer returns: one Pydantic output schema per supported family (S34, ADR-0007). Pure.

The schema is sent to the model as its structured output format, so every field description is an
instruction it reads. Every statement about the solution is a ``Claim`` with at least one fact ID
(invariant 5), and so is every other part that carries ``fact_ids`` (a comparison, a chart value, a diagram
node or edge); the grounding check (``domain/checks.py``) then proves each ID exists in the snapshot.
``generic_doc`` and ``classification`` came with S34, ``battlecard`` and ``deck`` with S34b; the other
families in ``catalog/families.py`` are "not supported yet". A deck's ``layout`` hint is the only
presentational field: charts and diagrams are structured data that S39b draws, and S40 renders the PPTX.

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


# ------------------------------------------------------------- battlecard (S34b)
_MISSING = (
    "What the card cannot say yet: comparisons or claims the facts do not support, and facts that are "
    "missing, each phrased as a question for a person. Start the question with 'Needs review (team):' when "
    "a team must approve. Empty when nothing is missing."
)


class Comparison(_Schema):
    """A point set against one competitor or alternative. The structure check requires that at least one
    of its facts is about a competitor."""

    text: str = Field(
        description="One difference, stated as an outcome for the customer and tied to a capability."
    )
    competitor: str = Field(
        description=(
            "The name of the competitor or alternative this point is set against, as the facts name it."
        )
    )
    fact_ids: list[str] = Field(
        min_length=1,
        description=_CITE + " At least one of them must be a fact about that competitor.",
    )


class CompetitorBlock(_Schema):
    name: str = Field(description="The competitor or alternative, as the facts name it.")
    compared_on: Claim = Field(description="What the customer is likely comparing with this competitor.")
    profile: list[Claim] = Field(
        description=(
            "What the facts say about this competitor, one statement each. Nothing the facts do not state."
        )
    )


class Objection(_Schema):
    objection: str = Field(description="The objection, in the customer's words.")
    answer: list[Claim] = Field(
        description="A short answer from the facts, the answer first. Empty when the facts give no answer."
    )
    check_with: str = Field(
        description="When the answer is empty, the role to check with. Otherwise an empty string."
    )


class TalkTrackQuestion(_Schema):
    question: str = Field(description="A question a seller asks the customer.")
    tests: Claim = Field(description="The difference the question brings out, as the facts support it.")


class BattlecardDraft(_Schema):
    """The ``battlecard`` family: an internal card a seller uses in a competitive conversation."""

    title: str = Field(description="The capability or change, named as the terminology list names it.")
    overview: list[Claim] = Field(
        description="At a glance: what the solution is, who it is for and the one reason it wins."
    )
    competitors: list[CompetitorBlock] = Field(
        description="One block for each competitor or alternative the facts name."
    )
    where_we_win: list[Comparison] = Field(description="Where this solution differs, one point each.")
    where_we_lose: list[Comparison] = Field(
        description=(
            "Where a competitor may win, as the facts state it. Empty when the facts give none: then ask in "
            "missing_inputs."
        )
    )
    objections: list[Objection] = Field(description="Each likely objection with its answer.")
    proof_points: list[Claim] = Field(
        description="Proof the facts give (results, references, evidence). Empty when the facts give none."
    )
    talk_track: list[TalkTrackQuestion] = Field(
        description="Two to four questions to ask the customer, each tied to a difference it tests."
    )
    missing_inputs: list[str] = Field(description=_MISSING)


# ------------------------------------------------------------------- deck (S34b)
SlideLayout = Literal["title", "message", "bullets", "comparison", "chart", "diagram", "closing"]


class ChartPoint(_Schema):
    label: str = Field(description="The category or period this value is for.")
    value: float = Field(description="The value exactly as a fact states it. Never estimated.")
    fact_ids: list[str] = Field(min_length=1, description=_CITE)


class ChartSeries(_Schema):
    name: str
    points: list[ChartPoint]


class Chart(_Schema):
    """Structured data for a chart, never an image: S39b draws it."""

    kind: Literal["bar", "line", "pie"]
    title: str = Field(description="What the chart shows, as a message.")
    unit: str = Field(description="The unit of the values, or an empty string.")
    series: list[ChartSeries]


class DiagramNode(_Schema):
    id: str = Field(description="A short identifier, unique in this diagram, that the edges refer to.")
    label: str = Field(description="A few words for the box.")
    icon: str = Field(
        default="",
        description=(
            "The key of one pictogram from the icon list in the asset's instructions, copied exactly, "
            "or an empty string. Decorative: use it only when it helps the reader."
        ),
    )
    fact_ids: list[str] = Field(min_length=1, description=_CITE)


class DiagramEdge(_Schema):
    source: str = Field(description="The id of the node the arrow starts at.")
    target: str = Field(description="The id of the node the arrow points to.")
    label: str = Field(description="A few words for the arrow, or an empty string.")
    fact_ids: list[str] = Field(min_length=1, description=_CITE)


class Diagram(_Schema):
    """Structured nodes and edges, never an image: S39b draws it. Only what the facts describe."""

    kind: Literal["flow", "hierarchy", "cycle"]
    title: str = Field(description="What the diagram shows, as a message.")
    nodes: list[DiagramNode]
    edges: list[DiagramEdge]


class Slide(_Schema):
    title: Claim = Field(
        description="The slide's one message, as a short sentence. Not a label such as 'Overview'."
    )
    layout: SlideLayout = Field(description="The kind of slide. The only presentational choice.")
    icon: str = Field(
        default="",
        description=(
            "The key of one pictogram from the icon list in the asset's instructions, copied exactly, "
            "or an empty string. Decorative: use at most one per slide, and only when it fits."
        ),
    )
    body: list[Claim] = Field(description="A few short lines of on-slide text.")
    chart: Chart | None = Field(
        description="A chart when the layout is 'chart' and the facts give numbers; else null."
    )
    diagram: Diagram | None = Field(
        description="A diagram when the layout is 'diagram' and the facts describe the parts; else null."
    )
    speaker_notes: list[Claim] = Field(
        description=(
            "What the seller says, in words they can say aloud. Adds detail; does not repeat the slide."
        )
    )


class DeckDraft(_Schema):
    """The ``deck`` family: ordered slides with speaker notes."""

    title: str = Field(description="The capability or change, named as the terminology list names it.")
    slides: list[Slide] = Field(description="The slides, in the order the asset's structure gives.")
    missing_inputs: list[str] = Field(
        description=(
            "Facts this deck needs that the context does not give, and statements that need a team's "
            "approval, each phrased as a question for a person. Start the question with 'Needs review "
            "(team):' when a team must approve. Empty when nothing is missing."
        )
    )


Draft = GenericDraft | TierRecommendation | BattlecardDraft | DeckDraft

FAMILIES: dict[str, type[Draft]] = {
    "generic_doc": GenericDraft,
    "classification": TierRecommendation,
    "battlecard": BattlecardDraft,
    "deck": DeckDraft,
}


def iter_claims(draft: BaseModel) -> Iterator[tuple[str, Claim]]:
    """Every ``Claim`` in ``draft``, depth first in field order, with its path (``sections[0].claims[1]``)."""
    for path, node in iter_cited(draft):
        if isinstance(node, Claim):
            yield path, node


def iter_cited(draft: BaseModel) -> Iterator[tuple[str, BaseModel]]:
    """Every part of ``draft`` that carries ``fact_ids`` (a claim, a comparison, a chart value, a diagram
    node or edge), depth first in field order, with its path. Grounding checks all of them."""
    yield from _walk(draft, "")


def cited_fact_ids(node: BaseModel) -> list[str]:
    return list(cast(list[str], getattr(node, "fact_ids", [])))


def cited_text(node: BaseModel) -> str:
    """What a cited part says, for a check's message: a claim's text, else its other fields joined."""
    if isinstance(node, Claim | Comparison):
        return node.text
    return " ".join(
        str(getattr(node, name)) for name in type(node).model_fields if name not in ("fact_ids", "id")
    )


def _walk(node: object, path: str) -> Iterator[tuple[str, BaseModel]]:
    if isinstance(node, BaseModel):
        if "fact_ids" in type(node).model_fields:
            yield path, node
            return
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
    if isinstance(draft, BattlecardDraft):
        return _battlecard_md(draft)
    if isinstance(draft, DeckDraft):
        return _deck_md(draft)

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


def _inline(text: str) -> str:
    """A claim's text inside a line of its own: without the list marker the model may start it with."""
    text = text.strip()
    return text[2:].lstrip() if text.startswith(("- ", "* ")) else text


def _items_md(claims: list[Claim]) -> str:
    """Claims as one bullet list, whether or not the model started them with '- '."""
    lines = [claim.text.strip() for claim in claims if claim.text.strip()]
    return "\n".join(line if _is_list_item(line) else f"- {line}" for line in lines)


def _battlecard_md(draft: BattlecardDraft) -> str:
    parts = [f"# {draft.title.strip()}"]

    def section(heading: str, body: str) -> None:
        if body:
            parts.extend([f"## {heading}", body])

    section("At a glance", _claims_md(draft.overview))
    blocks: list[str] = []
    for block in draft.competitors:
        lines = [f"### {block.name.strip()}", f"**Compared on:** {_inline(block.compared_on.text)}"]
        if body := _items_md(block.profile):
            lines.append(body)
        blocks.append("\n\n".join(lines))
    section("The competitors", "\n\n".join(blocks))

    def comparisons(items: list[Comparison]) -> str:
        return "\n".join(f"- **Against {c.competitor.strip()}:** {_inline(c.text)}" for c in items)

    section("Where we differ", comparisons(draft.where_we_win))
    section("Where they may win", comparisons(draft.where_we_lose))
    answers: list[str] = []
    for objection in draft.objections:
        answer = _claims_md(objection.answer)
        if not answer:
            answer = f"Check with {objection.check_with.strip()}." if objection.check_with.strip() else ""
        answers.append(f"**{objection.objection.strip()}**\n\n{answer}".rstrip())
    section("Objections and answers", "\n\n".join(answers))
    section("Proof points", _items_md(draft.proof_points))
    section(
        "Questions to ask the customer",
        "\n".join(f"- {q.question.strip()} *Tests:* {_inline(q.tests.text)}" for q in draft.talk_track),
    )
    return "\n\n".join(parts) + "\n"


def _chart_md(chart: Chart) -> str:
    unit = f" ({chart.unit.strip()})" if chart.unit.strip() else ""
    lines = [f"*{chart.kind.capitalize()} chart: {chart.title.strip()}{unit}*"]
    for series in chart.series:
        values = ", ".join(f"{point.label.strip()} {point.value:g}" for point in series.points)
        lines.append(f"- {series.name.strip()}: {values}")
    return "\n".join(lines)


def _diagram_md(diagram: Diagram) -> str:
    names = {node.id: node.label.strip() for node in diagram.nodes}
    lines = [f"*{diagram.kind.capitalize()} diagram: {diagram.title.strip()}*"]
    lines += [f"- {node.label.strip()}" for node in diagram.nodes]
    for edge in diagram.edges:
        label = f" ({edge.label.strip()})" if edge.label.strip() else ""
        lines.append(
            f"- {names.get(edge.source, edge.source)} -> {names.get(edge.target, edge.target)}{label}"
        )
    return "\n".join(lines)


def _deck_md(draft: DeckDraft) -> str:
    parts = [f"# {draft.title.strip()}"]
    for number, slide in enumerate(draft.slides, start=1):
        parts.append(f"## Slide {number}: {_inline(slide.title.text)}")
        parts.append(f"*Layout: {slide.layout}*")
        if body := _claims_md(slide.body):
            parts.append(body)
        if slide.chart is not None:
            parts.append(_chart_md(slide.chart))
        if slide.diagram is not None:
            parts.append(_diagram_md(slide.diagram))
        if notes := " ".join(_inline(claim.text) for claim in slide.speaker_notes if claim.text.strip()):
            parts.append(f"> **Speaker notes:** {notes}")
    return "\n\n".join(parts) + "\n"
