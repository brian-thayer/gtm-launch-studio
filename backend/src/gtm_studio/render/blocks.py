"""A draft as plain blocks for the Office renderers (S40): a title, then parts with a heading and lines.

DOCX and PPTX both read these, so each family's structure is walked once here and not twice in the
renderers. Text keeps the writer's three inline marks (bold, italic, code); ``spans`` splits them for a
renderer that sets runs. A chart or diagram is carried as its SVG, which the renderer turns into a PNG.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from pydantic import ValidationError

from gtm_studio.domain.drafting import (
    BattlecardDraft,
    Claim,
    Comparison,
    DeckDraft,
    GenericDraft,
    SlideLayout,
    TierRecommendation,
)
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.render.model import RenderInput, Theme
from gtm_studio.render.svg import chart_svg, diagram_svg

LineKind = Literal["p", "item", "sub"]


@dataclass(frozen=True)
class Line:
    """A paragraph, a list item or a sub-heading. ``lead`` is a bold lead-in before the text."""

    text: str
    fact_ids: tuple[str, ...] = ()
    kind: LineKind = "p"
    lead: str = ""


@dataclass(frozen=True)
class Visual:
    """A chart or diagram. ``svg`` has its own title (a DOCX has no slide title to carry it); ``slide_svg`` is
    the same drawing without it, for a slide whose title is the message (S40b)."""

    svg: str
    title: str
    fact_ids: tuple[str, ...]
    slide_svg: str = ""


@dataclass(frozen=True)
class Part:
    heading: str
    lines: list[Line]
    layout: SlideLayout | Literal["section"] = "section"  # the slide layout hint, for PPTX
    visuals: list[Visual] = field(default_factory=list[Visual])
    notes: list[Line] = field(default_factory=list[Line])  # speaker notes
    icon: str | None = None
    fact_ids: tuple[str, ...] = ()  # what the heading itself cites (a slide's message)

    def cited(self) -> list[str]:
        """Every fact the part cites, in first-cited order: heading, lines, visuals, notes."""
        ids = [*self.fact_ids, *(i for line in self.lines for i in line.fact_ids)]
        ids += [i for visual in self.visuals for i in visual.fact_ids]
        ids += [i for line in self.notes for i in line.fact_ids]
        return list(dict.fromkeys(ids))


@dataclass(frozen=True)
class Blocks:
    title: str
    parts: list[Part]
    missing: list[Line] = field(default_factory=list[Line])  # the draft's missing inputs, as items


_MARKS = re.compile(r"(\*\*[^*]+\*\*|(?<![\w*])\*(?!\s)[^*]+(?<!\s)\*(?![\w*])|`[^`]+`)")


@dataclass(frozen=True)
class Span:
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False


def spans(text: str) -> list[Span]:
    """``text`` cut at the writer's inline marks. Anything else stays plain text: no markup gets through."""
    out: list[Span] = []
    for piece in _MARKS.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            out.append(Span(piece[2:-2], bold=True))
        elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            out.append(Span(piece[1:-1], code=True))
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            out.append(Span(piece[1:-1], italic=True))
        else:
            out.append(Span(piece))
    return out


def plain(text: str) -> str:
    return "".join(span.text for span in spans(text))


def strip_item(text: str) -> str:
    text = text.strip()
    return text[2:].lstrip() if text.startswith(("- ", "* ")) else text


def claim_lines(claims: list[Claim], *, items: bool = False) -> list[Line]:
    """One line per claim with text; a claim the writer started with ``- `` (or every claim, with
    ``items``) is a list item."""
    lines: list[Line] = []
    for claim in claims:
        text = claim.text.strip()
        if not text:
            continue
        is_item = items or text.startswith(("- ", "* "))
        lines.append(Line(strip_item(text), tuple(claim.fact_ids), "item" if is_item else "p"))
    return lines


def _missing(questions: list[str]) -> list[Line]:
    return [Line(q.strip(), kind="item") for q in questions if q.strip()]


def _generic(draft: GenericDraft) -> Blocks:
    parts = [Part(s.heading.strip(), claim_lines(s.claims)) for s in draft.sections]
    return Blocks(draft.title.strip(), parts, _missing(draft.missing_inputs))


def _classification(draft: TierRecommendation, labels: dict[str, str]) -> Blocks:
    def tier(key: str) -> str:
        return labels.get(key.strip(), key.strip())

    reason = draft.confidence_reason
    summary = [
        *claim_lines([draft.summary]),
        Line(strip_item(reason.text), tuple(reason.fact_ids), lead=f"Confidence: {draft.confidence}."),
    ]
    criteria: list[Line] = []
    for c in draft.criteria:
        criteria.append(Line(c.criterion.strip(), kind="sub"))
        criteria.append(Line(f"Level: {c.level.strip()}. Fits: {tier(c.fits_tier)}."))
        criteria.extend(claim_lines(c.evidence))
    parts = [Part("Summary", summary), Part("Assessment against the criteria", criteria)]
    if draft.neighbours:
        lines = [
            Line(strip_item(n.why_not.text), tuple(n.why_not.fact_ids), "item", f"{tier(n.tier)}:")
            for n in draft.neighbours
        ]
        parts.append(Part("Why not the neighboring tiers", lines))
    if draft.conditions_suggested:
        lines = [Line("Suggestions from the facts, for a person to confirm.")]
        lines += [
            Line(strip_item(c.reason.text), tuple(c.reason.fact_ids), "item", f"{c.condition.strip()}:")
            for c in draft.conditions_suggested
        ]
        parts.append(Part("Conditions that may apply", lines))
    recommended = draft.recommended_tier.strip()
    title = f"Tier recommendation: {labels.get(recommended, recommended)}"
    return Blocks(title, parts, _missing(draft.missing_inputs))


def _battlecard(draft: BattlecardDraft) -> Blocks:
    """The Markdown's sections, headings and order (``domain.drafting``). Empty ones are left out."""
    competitors: list[Line] = []
    for block in draft.competitors:
        competitors.append(Line(block.name.strip(), kind="sub"))
        competitors.append(
            Line(strip_item(block.compared_on.text), tuple(block.compared_on.fact_ids), lead="Compared on:")
        )
        competitors.extend(claim_lines(block.profile, items=True))

    def compared(items: list[Comparison]) -> list[Line]:
        return [
            Line(strip_item(c.text), tuple(c.fact_ids), "item", f"Against {c.competitor.strip()}:")
            for c in items
        ]

    objections: list[Line] = []
    for objection in draft.objections:
        objections.append(Line(objection.objection.strip(), kind="sub"))
        answer = claim_lines(objection.answer)
        if not answer and objection.check_with.strip():
            answer = [Line(f"Check with {objection.check_with.strip()}.")]
        objections.extend(answer)
    talk = [
        Line(f"{q.question.strip()} *Tests:* {strip_item(q.tests.text)}", tuple(q.tests.fact_ids), "item")
        for q in draft.talk_track
    ]
    parts = [
        Part("At a glance", claim_lines(draft.overview)),
        Part("The competitors", competitors),
        Part("Where we differ", compared(draft.where_we_win)),
        Part("Where they may win", compared(draft.where_we_lose)),
        Part("Objections and answers", objections),
        Part("Proof points", claim_lines(draft.proof_points, items=True)),
        Part("Questions to ask the customer", talk),
    ]
    kept = [part for part in parts if part.lines]
    return Blocks(draft.title.strip(), kept, _missing(draft.missing_inputs))


def _deck(draft: DeckDraft, theme: Theme) -> Blocks:
    """One part per slide, in order; the heading is the slide's message and cites its facts."""
    parts: list[Part] = []
    for number, slide in enumerate(draft.slides, start=1):
        visuals: list[Visual] = []
        if (chart := slide.chart) is not None:
            ids = (i for s in chart.series for p in s.points for i in p.fact_ids)
            svg = chart_svg(chart, theme, f"slide{number}-chart")
            bare = chart_svg(chart, theme, f"slide{number}-chart", heading=False)
            visuals.append(Visual(svg, chart.title.strip(), tuple(dict.fromkeys(ids)), bare))
        if (diagram := slide.diagram) is not None:
            ids = [i for n in diagram.nodes for i in n.fact_ids]
            ids += [i for e in diagram.edges for i in e.fact_ids]
            svg = diagram_svg(diagram, theme, f"slide{number}-diagram")
            bare = diagram_svg(diagram, theme, f"slide{number}-diagram", heading=False)
            visuals.append(Visual(svg, diagram.title.strip(), tuple(dict.fromkeys(ids)), bare))
        notes = claim_lines(slide.speaker_notes)
        title = slide.title
        parts.append(
            Part(
                strip_item(title.text),
                claim_lines(slide.body),
                slide.layout,
                visuals,
                notes,
                slide.icon or None,
                tuple(title.fact_ids),
            )
        )
    return Blocks(draft.title.strip(), parts, _missing(draft.missing_inputs))


_BUILDERS: dict[str, Callable[[Any, RenderInput], Blocks]] = {
    "generic_doc": lambda content, _: _generic(GenericDraft.model_validate(content)),
    "classification": lambda content, item: _classification(
        TierRecommendation.model_validate(content), item.tier_labels
    ),
    "battlecard": lambda content, _: _battlecard(BattlecardDraft.model_validate(content)),
    "deck": lambda content, item: _deck(DeckDraft.model_validate(content), item.theme),
}
# Characters XML 1.0 forbids: Word and PowerPoint refuse a file that holds one, and model output can.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clean(value: Any) -> Any:
    """``value`` with every string stripped of the characters XML can't hold, recursively."""
    if isinstance(value, str):
        return _CONTROL.sub("", value)
    if isinstance(value, list):
        return [clean(v) for v in cast(list[Any], value)]
    if isinstance(value, dict):
        return {k: clean(v) for k, v in cast(dict[str, Any], value).items()}
    return value


def document_blocks(item: RenderInput) -> Blocks:
    builder = _BUILDERS.get(item.family)
    if builder is None:
        raise InvalidInputError(f"the {item.family!r} family has no document renderer yet")
    try:
        return builder(clean(item.content), item)
    except ValidationError as error:
        raise InvalidInputError(
            "this draft was stored under an older schema and cannot be rendered"
        ) from error
