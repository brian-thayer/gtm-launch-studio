"""The deterministic checks every draft gets before a person reads it (S34, ADR-0007). Pure.

- **Grounding** (invariant 5): every cited ID exists in the snapshot the draft was written from, and every
  claim (and every other part with ``fact_ids``: a comparison, a chart value, a diagram node or edge) cites
  something.
- **Structure** (S34b): a deck slide's title is a message, and a comparison cites a competitor fact.
- **Brand lint** over the catalog's ``terminology.yaml`` (invariant 7: no word list in code). As that file
  says, only ``banned_external`` in an external asset is a hard failure; an avoid-term and a ``never``
  spelling of a product name are soft flags. First-use full-name rules are prose, left to the judges (S35).
- **US spelling** (S40f) over the catalog's ``brand/spelling.yaml``: a UK stem, alone or with a common ending,
  is a soft flag that suggests the US word. It leaves alone a product name, a fact ID, a quotation and any
  word a terminology flag already covers.

Matching is case-insensitive on whole words: a term is never found inside a longer word.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from pydantic import BaseModel

from gtm_studio.domain.catalog import SpellingPair, Terminology
from gtm_studio.domain.drafting import (
    ChartPoint,
    Comparison,
    DeckDraft,
    Diagram,
    DiagramNode,
    Slide,
    cited_fact_ids,
    cited_text,
    iter_cited,
    iter_texts,
)
from gtm_studio.domain.llm import FACT_ID_PATTERN
from gtm_studio.domain.solution import FACT_ID_PREFIX

EXCERPT_MAX_CHARS = 300

BrandRule = Literal["banned_external", "avoid", "product_name", "spelling"]


def normalise_fact_id(fact_id: str) -> str:
    """``F:<keypath>`` whether the ID was written with or without the prefix, without surrounding space."""
    text = fact_id.strip()
    return text if text.startswith(FACT_ID_PREFIX) else f"{FACT_ID_PREFIX}{text}"


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT_MAX_CHARS else text[: EXCERPT_MAX_CHARS - 1] + "…"


# ----------------------------------------------------------------- grounding
@dataclass(frozen=True)
class UnknownCitation:
    fact_id: str  # as the draft wrote it
    path: str
    claim: str


@dataclass(frozen=True)
class UncitedClaim:
    path: str
    claim: str


@dataclass(frozen=True)
class GroundingResult:
    ok: bool
    unknown_ids: list[UnknownCitation]
    uncited_claims: list[UncitedClaim]
    cited: list[str]  # the normalised IDs the draft cited that exist in the snapshot, sorted, once each


def check_grounding(draft: BaseModel, snapshot_fact_ids: Iterable[str]) -> GroundingResult:
    """Compare every claim's ``fact_ids`` with the snapshot's. Both sides are normalised to ``F:<keypath>``
    first. A claim whose IDs are all blank counts as uncited (the schema already refuses an empty list)."""
    known = {normalise_fact_id(fact_id) for fact_id in snapshot_fact_ids}
    unknown: list[UnknownCitation] = []
    uncited: list[UncitedClaim] = []
    cited: set[str] = set()
    for path, node in iter_cited(draft):
        text = cited_text(node)
        ids = [fact_id for fact_id in cited_fact_ids(node) if fact_id.strip()]
        if not ids:
            uncited.append(UncitedClaim(path, _excerpt(text)))
        for fact_id in ids:
            normal = normalise_fact_id(fact_id)
            if normal in known:
                cited.add(normal)
            else:
                unknown.append(UnknownCitation(fact_id, path, _excerpt(text)))
    return GroundingResult(not unknown and not uncited, unknown, uncited, sorted(cited))


# ----------------------------------------------------------------- structure
StructureRule = Literal["slide_without_message", "comparison_without_competitor_fact"]
MIN_MESSAGE_WORDS = 3  # a slide title shorter than this is a label ("Overview"), not a message


@dataclass(frozen=True)
class StructureFinding:
    rule: StructureRule
    path: str
    claim: str


@dataclass(frozen=True)
class StructureResult:
    findings: list[StructureFinding]

    @property
    def ok(self) -> bool:
        return not self.findings


def check_structure(draft: BaseModel, competitor_fact_ids: Iterable[str]) -> StructureResult:
    """The family rules (S34b): every deck slide but the title slide has a message for a title, and every
    comparison cites at least one fact about a competitor. ``competitor_fact_ids`` are the snapshot's
    competitor facts (the service decides which those are). Other families have nothing to check here."""
    competitor = {normalise_fact_id(fact_id) for fact_id in competitor_fact_ids}
    findings: list[StructureFinding] = []
    if isinstance(draft, DeckDraft):
        for index, slide in enumerate(draft.slides):
            # The title slide may carry only the solution's name (the deck prompt allows it).
            if slide.layout != "title" and len(slide.title.text.split()) < MIN_MESSAGE_WORDS:
                findings.append(
                    StructureFinding(
                        "slide_without_message", f"slides[{index}].title", _excerpt(slide.title.text)
                    )
                )
    for path, node in iter_cited(draft):
        if isinstance(node, Comparison) and not any(
            normalise_fact_id(fact_id) in competitor for fact_id in node.fact_ids
        ):
            findings.append(StructureFinding("comparison_without_competitor_fact", path, _excerpt(node.text)))
    return StructureResult(findings)


# -------------------------------------------------------------------- length
@dataclass(frozen=True)
class LengthResult:
    """``ok`` is False when the rendered file runs past its asset type's ``length.max_slides``. It is a
    warning for a person, never a reason to fail the draft or to cut anything."""

    ok: bool
    slides: int
    max_slides: int


def check_slides(slides: int, max_slides: int) -> LengthResult:
    """Compare the slides a draft renders to (S40b, counted by the PPTX renderer: a section that is too long
    continues on another slide, so the count is not the number of sections) with the asset type's limit."""
    return LengthResult(slides <= max_slides, slides, max_slides)


# ------------------------------------------------------------------- visuals
VisualsRule = Literal[
    "unknown_icon", "unknown_node", "duplicate_node", "chart_value_without_fact", "layout_slot_mismatch"
]


@dataclass(frozen=True)
class VisualFinding:
    rule: VisualsRule
    path: str
    detail: str


@dataclass(frozen=True)
class VisualsResult:
    findings: list[VisualFinding]

    @property
    def ok(self) -> bool:
        return not self.findings


def check_visuals(draft: BaseModel, icon_keys: Iterable[str]) -> VisualsResult:
    """What S39b draws must be drawable and grounded: an icon key is in the catalog's list (never a silent
    fallback), a chart value cites a fact, node IDs are unique and every edge joins two nodes."""
    known = set(icon_keys)
    findings: list[VisualFinding] = []
    for path, node in _walk_models(draft, ""):
        icon = getattr(node, "icon", "")
        if isinstance(node, Slide | DiagramNode) and icon and icon not in known:
            findings.append(VisualFinding("unknown_icon", f"{path}.icon", icon))
        if isinstance(node, ChartPoint) and not any(fact_id.strip() for fact_id in node.fact_ids):
            point = _excerpt(f"{node.label} {node.value:g}")
            findings.append(VisualFinding("chart_value_without_fact", path, point))
        if isinstance(node, Slide):
            for slot, layout in (("chart", "chart"), ("diagram", "diagram")):
                has = getattr(node, slot) is not None
                if has != (node.layout == layout):
                    detail = f"layout {node.layout} with {'a' if has else 'no'} {slot}"
                    findings.append(VisualFinding("layout_slot_mismatch", path, detail))
        if isinstance(node, Diagram):
            ids = [n.id for n in node.nodes]
            for index, node_id in enumerate(ids):
                if node_id in ids[:index]:
                    findings.append(VisualFinding("duplicate_node", f"{path}.nodes[{index}]", node_id))
            for index, edge in enumerate(node.edges):
                for end in (edge.source, edge.target):
                    if end not in ids:
                        findings.append(VisualFinding("unknown_node", f"{path}.edges[{index}]", end))
    return VisualsResult(findings)


def _walk_models(node: object, path: str) -> Iterator[tuple[str, BaseModel]]:
    """Every model in ``node``, parents before children, with its path."""
    if isinstance(node, BaseModel):
        yield path, node
        for name in type(node).model_fields:
            yield from _walk_models(getattr(node, name), f"{path}.{name}" if path else name)
    elif isinstance(node, list | tuple):
        for index, item in enumerate(cast(list[object], node)):
            yield from _walk_models(item, f"{path}[{index}]")


# --------------------------------------------------------------------- brand
@dataclass(frozen=True)
class BrandFinding:
    rule: BrandRule
    matched: str  # the text as the draft wrote it
    suggestion: str
    claim: str  # the text it was found in (an excerpt)
    path: str = ""


@dataclass(frozen=True)
class BrandResult:
    hard: list[BrandFinding]
    soft: list[BrandFinding]

    @property
    def ok(self) -> bool:
        return not self.hard


def _pattern(term: str) -> re.Pattern[str]:
    """``term`` as a whole word or phrase, any case, any run of whitespace between its words."""
    words = [re.escape(word) for word in term.split()]
    return re.compile(r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", re.IGNORECASE)


Span = tuple[int, int]


def _find(
    rule: BrandRule, term: str, suggestion: str, text: str, path: str, taken: list[Span] | None = None
) -> list[BrandFinding]:
    """Every whole-word match of ``term``. The span of each is added to ``taken`` when given, so a later
    check can leave that part of the text alone."""
    if not term.strip():
        return []
    found: list[BrandFinding] = []
    for match in _pattern(term).finditer(text):
        found.append(BrandFinding(rule, match.group(0), suggestion, _excerpt(text), path))
        if taken is not None:
            taken.append(match.span())
    return found


def lint_brand(
    text: str,
    terminology: Terminology,
    audience: str,
    *,
    path: str = "",
    spelling: Sequence[SpellingPair] = (),
) -> BrandResult:
    """The terminology and spelling findings in one piece of text. ``audience`` is the asset's (``external``
    makes a ``banned_external`` phrase a hard failure; in an internal asset it is not reported). ``spelling``
    is the catalog's UK to US list; with none, there is no spelling check."""
    hard: list[BrandFinding] = []
    soft: list[BrandFinding] = []
    taken: list[Span] = []
    if audience == "external":
        for phrase in terminology.banned_external:
            hard += _find("banned_external", phrase, "remove it from an external asset", text, path, taken)
    for term in terminology.preferred:
        for avoid in term.avoid:
            soft += _find("avoid", avoid, term.use, text, path, taken)
    for product in terminology.product_names:
        for wrong in product.never:
            soft += _find("product_name", wrong, product.name, text, path, taken)
    soft += _spelling_findings(text, terminology, spelling, taken, path)
    return BrandResult(hard, soft)


def lint_draft(
    draft: BaseModel,
    terminology: Terminology,
    audience: str,
    *,
    spelling: Sequence[SpellingPair] = (),
) -> BrandResult:
    """``lint_brand`` over every string a reader of ``draft`` sees, with each finding's path."""
    hard: list[BrandFinding] = []
    soft: list[BrandFinding] = []
    for path, text in iter_texts(draft):
        result = lint_brand(text, terminology, audience, path=path, spelling=spelling)
        hard += result.hard
        soft += result.soft
    return BrandResult(hard, soft)


# ------------------------------------------------------------------ spelling
# The endings a UK stem may take (S40f). They are English word endings, not GTM taxonomy (invariant 7): the
# words are in the catalog's ``brand/spelling.yaml``. The US stem takes the same ending, so a stem is chosen
# for that to hold (``colour`` and ``color`` both take ``s``, ``ed``, ``ing`` and ``ful``).
SPELLING_ENDINGS = (
    *("s", "e", "es", "ed", "ing", "ings", "er", "ers"),
    *("ation", "ations", "ational", "al", "ally", "able", "ably", "ite", "ites", "ful", "less"),
)

# Text that quotes someone is not ours to correct: a pair of double quotes (straight ones within one line,
# so a stray inch mark can't swallow a page) and a Markdown block quote line (a ``>`` after at most three
# spaces, and not one that goes before a number: "> 50% of organisations" says "more than", it quotes nobody).
_QUOTED = re.compile(r"“[^“”]*”|\"[^\"\n]*\"|^[ \t]{0,3}>(?![ \t]*\d).*$", re.MULTILINE)


def _spelling_pattern(pairs: Sequence[SpellingPair]) -> re.Pattern[str]:
    """One pattern for every UK stem: a whole word that is a stem, alone or with one ending. Longer stems come
    first, so ``centred`` is tried before ``centre``."""
    stems = sorted({pair.uk.lower() for pair in pairs if pair.uk.strip()}, key=len, reverse=True)
    endings = sorted(SPELLING_ENDINGS, key=len, reverse=True)
    return re.compile(
        rf"(?<!\w)(?P<stem>{'|'.join(map(re.escape, stems))})(?P<end>{'|'.join(endings)})?(?!\w)",
        re.IGNORECASE,
    )


def _protected_spans(text: str, terminology: Terminology) -> list[Span]:
    """Where a spelling is not ours to change: a fact ID (a keypath can hold a UK word), a product name as
    the catalog writes it (some keep a UK spelling) and a quotation."""
    spans = [match.span() for match in FACT_ID_PATTERN.finditer(text)]
    spans += [match.span() for match in _QUOTED.finditer(text)]
    for product in terminology.product_names:
        if product.name.strip():
            spans += [match.span() for match in _pattern(product.name).finditer(text)]
    return spans


def _overlaps(span: Span, others: Iterable[Span]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in others)


def _match_case(written: str, suggestion: str) -> str:
    """``suggestion`` in the case ``written`` used: all capitals, a capital first letter, or neither."""
    if len(written) > 1 and written.isupper():
        return suggestion.upper()
    if written[:1].isupper():
        return suggestion[:1].upper() + suggestion[1:]
    return suggestion


def _spelling_findings(
    text: str,
    terminology: Terminology,
    pairs: Sequence[SpellingPair],
    taken: Sequence[Span],
    path: str,
) -> list[BrandFinding]:
    """A soft finding for each UK spelling in ``text``, with the US word as its suggestion. ``taken`` is what
    a terminology flag already covers (``contact centre`` is one finding, not two)."""
    if not any(pair.uk.strip() for pair in pairs):
        return []
    skip = [*taken, *_protected_spans(text, terminology)]
    us_stem = {pair.uk.lower(): pair.us for pair in pairs}
    found: list[BrandFinding] = []
    for match in _spelling_pattern(pairs).finditer(text):
        if _overlaps(match.span(), skip):
            continue
        written = match.group(0)
        suggestion = us_stem[match.group("stem").lower()] + (match.group("end") or "").lower()
        found.append(
            BrandFinding("spelling", written, _match_case(written, suggestion), _excerpt(text), path)
        )
    return found
