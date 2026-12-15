"""The HTML renderer for ``generic_doc``, ``classification``, ``deck`` and ``battlecard`` drafts (S39, S40e).

One self-contained page: inline CSS from the catalog's colours and font stacks, the logo inline with
clearspace, citations as numbered footnotes with a "Sources" list keyed by fact ID, the draft's review status
line ("Draft, not approved" until someone approves it), and print CSS that S40's PDF reuses. Every piece of
text is escaped before it is placed: a draft is model output built from untrusted documents, so it never
injects markup. Colours and fonts are checked against a strict pattern too, and fall back to neutral values.
"""

import base64
import re
from dataclasses import dataclass, field
from html import escape

from pydantic import ValidationError

from gtm_studio.domain.drafting import (
    BattlecardDraft,
    Claim,
    Comparison,
    CompetitorBlock,
    DeckDraft,
    GenericDraft,
    TierRecommendation,
)
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.render.model import Rendered, RenderInput, Theme
from gtm_studio.render.style import color, font
from gtm_studio.render.svg import chart_svg, diagram_svg, icon_data_uri

_LOGO_TYPES = {"image/svg+xml", "image/png"}

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
_CODE = re.compile(r"`([^`]+)`")


def inline(text: str) -> str:
    """Escape ``text``, then turn the three inline marks the writer uses into tags. Escaping first means a
    mark can only ever produce the tags written here."""
    out = escape(text, quote=True)
    out = _CODE.sub(r"<code>\1</code>", out)
    out = _BOLD.sub(r"<strong>\1</strong>", out)
    return _ITALIC.sub(r"<em>\1</em>", out)


@dataclass
class _Sources:
    """Fact IDs in the order they are first cited; each gets one footnote number."""

    numbers: dict[str, int] = field(default_factory=dict[str, int])

    def marks(self, fact_ids: list[str]) -> str:
        links: list[str] = []
        for fact_id in fact_ids:
            number = self.numbers.setdefault(fact_id, len(self.numbers) + 1)
            links.append(f'<a href="#source-{number}">{number}</a>')
        return f'<sup class="cite">[{", ".join(links)}]</sup>' if links else ""


def _is_item(text: str) -> bool:
    return text.startswith(("- ", "* "))


def _claims(claims: list[Claim], sources: _Sources, *, items: bool = False) -> str:
    """Claims as paragraphs and bullet lists. A claim the writer started with ``- `` is a list item, and
    with ``items`` every claim is (the battlecard's profile and proof points are lists whatever the model
    wrote)."""
    out: list[str] = []
    in_list = False
    for claim in claims:
        text = claim.text.strip()
        if not text:
            continue
        marks = sources.marks(claim.fact_ids)
        if items or _is_item(text):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(_strip_item(text))}{marks}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        out.append(f"<p>{inline(text)}{marks}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def _questions(title: str, questions: list[str]) -> str:
    if not questions:
        return ""
    items = "\n".join(f"<li>{inline(question.strip())}</li>" for question in questions)
    return f"<section>\n<h2>{escape(title)}</h2>\n<ul>\n{items}\n</ul>\n</section>"


def _generic_body(draft: GenericDraft, sources: _Sources) -> tuple[str, str]:
    parts = [
        f"<section>\n<h2>{escape(section.heading.strip())}</h2>\n"
        f"{_claims(section.claims, sources)}\n</section>"
        for section in draft.sections
    ]
    parts.append(_questions("Missing inputs", draft.missing_inputs))
    return draft.title.strip(), "\n".join(part for part in parts if part)


def _deck_body(draft: DeckDraft, sources: _Sources, theme: Theme) -> tuple[str, str]:
    """Slides as sections: the message, an optional pictogram, the body, the chart or diagram as inline SVG
    (S39b) and the speaker notes. The same SVG goes into the PPTX and DOCX in S40."""
    parts: list[str] = []
    for number, slide in enumerate(draft.slides, start=1):
        title = f"{inline(_strip_item(slide.title.text))}{sources.marks(slide.title.fact_ids)}"
        content = icon_data_uri(theme.icons.get(slide.icon, b"")) if slide.icon else None
        icon = f'<img class="slide-icon" alt="" src="{content}">' if content else ""
        block = [f'<section class="slide">\n<h2>{icon}{title}</h2>']
        if slide.body:
            block.append(_claims(slide.body, sources))
        if slide.chart is not None:
            citations = sources.marks(
                list(dict.fromkeys(i for s in slide.chart.series for p in s.points for i in p.fact_ids))
            )
            block.append(
                f'<figure class="visual">{chart_svg(slide.chart, theme, f"slide{number}-chart")}'
                f"<figcaption>{citations}</figcaption></figure>"
            )
        if slide.diagram is not None:
            ids = [i for n in slide.diagram.nodes for i in n.fact_ids]
            ids += [i for e in slide.diagram.edges for i in e.fact_ids]
            block.append(
                f'<figure class="visual">{diagram_svg(slide.diagram, theme, f"slide{number}-diagram")}'
                f"<figcaption>{sources.marks(list(dict.fromkeys(ids)))}</figcaption></figure>"
            )
        if slide.speaker_notes:
            notes = _claims(slide.speaker_notes, sources)
            block.append(f'<div class="notes"><h3>Speaker notes</h3>\n{notes}</div>')
        block.append("</section>")
        parts.append("\n".join(block))
    parts.append(_questions("Missing inputs", draft.missing_inputs))
    return draft.title.strip(), "\n".join(part for part in parts if part)


def _strip_item(text: str) -> str:
    text = text.strip()
    return text[2:].lstrip() if _is_item(text) else text


def _section(heading: str, body: str) -> str:
    """A titled section, or nothing when it has no content: an empty section is left out."""
    return f"<section>\n<h2>{escape(heading)}</h2>\n{body}\n</section>" if body.strip() else ""


def _competitor(block: CompetitorBlock, sources: _Sources) -> str:
    name = block.name.strip()
    compared = block.compared_on.text.strip()
    lines = ['<article class="competitor">']
    if name:
        lines.append(f"<h3>{escape(name)}</h3>")
    if compared:
        lines.append(
            f"<p><strong>Compared on:</strong> {inline(_strip_item(compared))}"
            f"{sources.marks(block.compared_on.fact_ids)}</p>"
        )
    if profile := _claims(block.profile, sources, items=True):
        lines.append(profile)
    if len(lines) == 1:  # nothing to show: no grey box for it
        return ""
    lines.append("</article>")
    return "\n".join(lines)


def _comparisons(items: list[Comparison], sources: _Sources) -> str:
    rows = [
        f"<li><strong>Against {escape(c.competitor.strip())}:</strong> "
        f"{inline(_strip_item(c.text))}{sources.marks(c.fact_ids)}</li>"
        for c in items
        if c.text.strip()
    ]
    return "<ul>\n" + "\n".join(rows) + "\n</ul>" if rows else ""


def _objections(draft: BattlecardDraft, sources: _Sources) -> str:
    """Each objection is a question (the heading) and its answer. With no answer from the facts the card says
    whom to check with, as the Markdown does. An answer with no question is kept, without a heading."""
    out: list[str] = []
    for objection in draft.objections:
        question = objection.objection.strip()
        answer = _claims(objection.answer, sources)
        if not answer and objection.check_with.strip():
            answer = f"<p>Check with {escape(objection.check_with.strip())}.</p>"
        if not question and not answer:
            continue
        lines = ['<article class="objection">']
        if question:
            lines.append(f"<h3>{inline(question)}</h3>")
        if answer:
            lines.append(answer)
        lines.append("</article>")
        out.append("\n".join(lines))
    return "\n".join(out)


def _talk_track(draft: BattlecardDraft, sources: _Sources) -> str:
    """Each row is the question and what it tests. A row keeps whichever of the two the writer gave."""
    rows: list[str] = []
    for item in draft.talk_track:
        question = item.question.strip()
        tests = item.tests.text.strip()
        pieces: list[str] = []
        if question:
            pieces.append(inline(question))
        if tests:
            pieces.append(f"<em>Tests:</em> {inline(_strip_item(tests))}{sources.marks(item.tests.fact_ids)}")
        if pieces:
            rows.append(f"<li>{' '.join(pieces)}</li>")
    return "<ul>\n" + "\n".join(rows) + "\n</ul>" if rows else ""


def _battlecard_body(draft: BattlecardDraft, sources: _Sources) -> tuple[str, str]:
    """The Markdown's sections in the Markdown's order (``domain.drafting``), each left out when empty.
    "Where we differ" and "Where they may win" share a grid that is two columns on a wide page and one on a
    narrow one (and one wide column when only one of them has content). Sources are numbered in page order,
    so each part is built where it is placed."""
    parts = [
        _section("At a glance", _claims(draft.overview, sources)),
        _section("The competitors", "\n".join(_competitor(b, sources) for b in draft.competitors)),
    ]
    columns = [
        _section("Where we differ", _comparisons(draft.where_we_win, sources)),
        _section("Where they may win", _comparisons(draft.where_we_lose, sources)),
    ]
    if any(columns):
        parts.append('<div class="compare">\n' + "\n".join(c for c in columns if c) + "\n</div>")
    parts += [
        _section("Objections and answers", _objections(draft, sources)),
        _section("Proof points", _claims(draft.proof_points, sources, items=True)),
        _section("Questions to ask the customer", _talk_track(draft, sources)),
        _questions("Missing inputs", draft.missing_inputs),
    ]
    return draft.title.strip(), "\n".join(part for part in parts if part)


def _classification_body(
    draft: TierRecommendation, labels: dict[str, str], sources: _Sources
) -> tuple[str, str]:
    def tier(key: str) -> str:
        return escape(labels.get(key.strip(), key.strip()))

    confidence = (
        f"<p><strong>Confidence:</strong> {escape(draft.confidence)}. "
        f"{inline(draft.confidence_reason.text.strip())}"
        f"{sources.marks(draft.confidence_reason.fact_ids)}</p>"
    )
    parts = [
        _claims([draft.summary], sources),
        confidence,
        "<section>\n<h2>Assessment against the criteria</h2>",
    ]
    for criterion in draft.criteria:
        parts.append(f"<h3>{escape(criterion.criterion.strip())}</h3>")
        parts.append(f"<p>Level: {escape(criterion.level.strip())}. Fits: {tier(criterion.fits_tier)}.</p>")
        parts.append(_claims(criterion.evidence, sources))
    parts.append("</section>")
    if draft.neighbours:
        items = "\n".join(
            f"<li><strong>{tier(n.tier)}</strong>: {inline(n.why_not.text.strip())}"
            f"{sources.marks(n.why_not.fact_ids)}</li>"
            for n in draft.neighbours
        )
        parts.append(f"<section>\n<h2>Why not the neighboring tiers</h2>\n<ul>\n{items}\n</ul>\n</section>")
    parts.append(_questions("Missing inputs", draft.missing_inputs))
    if draft.conditions_suggested:
        items = "\n".join(
            f"<li><strong>{escape(c.condition.strip())}</strong>: {inline(c.reason.text.strip())}"
            f"{sources.marks(c.reason.fact_ids)}</li>"
            for c in draft.conditions_suggested
        )
        parts.append(
            "<section>\n<h2>Conditions that may apply</h2>\n"
            f"<p>Suggestions from the facts, for a person to confirm.</p>\n<ul>\n{items}\n</ul>\n</section>"
        )
    recommended = draft.recommended_tier.strip()
    title = f"Tier recommendation: {labels.get(recommended, recommended)}"
    return title, "\n".join(part for part in parts if part)


def _logo(theme: Theme) -> str:
    if not theme.logo or theme.logo_media_type not in _LOGO_TYPES:
        return ""
    data = base64.b64encode(theme.logo).decode("ascii")
    return (
        '<div class="logo-space">'
        f'<img class="logo" alt="" src="data:{theme.logo_media_type};base64,{data}">'
        "</div>"
    )


def _css(theme: Theme) -> str:
    def c(role: str) -> str:
        return color(theme, role)

    return f"""
:root {{ --primary: {c("primary")}; --text: {c("text")}; --muted: {c("text_muted")}; --bg: {c("background")};
  --surface: {c("surface")}; --border: {c("border")}; --warning: {c("warning")}; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--text); font-family: {font(theme, "body")};
  font-weight: 300; line-height: 1.5; }}
main {{ max-width: 46rem; margin: 0 auto; padding: 2rem 1.5rem 4rem; }}
header.brand {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem;
  padding: 1.5rem 0 1rem; }}
/* Clearspace is one third of the logo's height, kept on the wrapper so it never shrinks the image. */
.logo-space {{ display: inline-block; padding: 1.34rem 1.34rem 1.34rem 0; }}
.logo {{ display: block; height: 4rem; min-width: 65px; }}
.status {{ display: inline-block; margin: 0 0 0 auto; padding: .25rem .75rem;
  border: 2px solid var(--warning); font-family: {font(theme, "mono")}; font-size: .8rem;
  letter-spacing: .025em; }}
h1, h2, h3 {{ font-family: {font(theme, "heading")}; font-weight: 500; letter-spacing: -.02em;
  line-height: 1.25; }}
h1 {{ color: var(--primary); font-size: 2rem; margin: .5rem 0 1.5rem; }}
h2 {{ font-size: 1.35rem; margin: 2rem 0 .5rem; border-top: 1px solid var(--border); padding-top: 1rem; }}
h3 {{ font-size: 1.1rem; margin: 1.25rem 0 .25rem; }}
code {{ font-family: {font(theme, "mono")}; background: var(--surface); padding: 0 .25rem; }}
sup.cite {{ font-family: {font(theme, "mono")}; font-size: .7rem; color: var(--muted); }}
sup.cite a {{ color: var(--primary); }}
figure.visual {{ margin: 1rem 0; }}
figure.visual svg {{ max-width: 100%; height: auto; border: 1px solid var(--border); }}
figcaption {{ min-height: 1rem; }}
.slide-icon {{ width: 2rem; height: 2rem; vertical-align: middle; margin-right: .5rem; }}
.notes {{ color: var(--muted); font-size: .9rem; }}
.notes h3 {{ font-size: .9rem; margin: .5rem 0 0; }}
section.slide {{ break-inside: avoid-page; }}
.competitor {{ margin: 1rem 0; padding: .25rem 1rem .5rem; background: var(--surface); }}
.competitor h3 {{ margin-top: .5rem; }}
.compare {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: 0 2rem; }}
.compare > section {{ min-width: 0; }}
.objection {{ margin: 1rem 0; padding-left: 1rem; border-left: 3px solid var(--primary); }}
.objection h3 {{ margin: 0 0 .25rem; }}
section.sources {{ margin-top: 3rem; border-top: 2px solid var(--primary); }}
section.sources ol {{ color: var(--muted); font-size: .85rem; }}
footer {{ margin-top: 2rem; color: var(--muted); font-size: .8rem; }}
@page {{ margin: 18mm; }}
@media print {{
  main {{ max-width: none; padding: 0; }}
  h2, h3 {{ break-after: avoid; }}
  li, p {{ break-inside: avoid; }}
  .objection, .competitor {{ break-inside: avoid; }}
  a {{ color: inherit; text-decoration: none; }}
  .status {{ border-color: #000; }}
}}
"""


def render_html(item: RenderInput) -> Rendered:
    sources = _Sources()
    try:
        if item.family == "generic_doc":
            title, body = _generic_body(GenericDraft.model_validate(item.content), sources)
        elif item.family == "deck":
            title, body = _deck_body(DeckDraft.model_validate(item.content), sources, item.theme)
        elif item.family == "battlecard":
            title, body = _battlecard_body(BattlecardDraft.model_validate(item.content), sources)
        elif item.family == "classification":
            title, body = _classification_body(
                TierRecommendation.model_validate(item.content), item.tier_labels, sources
            )
        else:
            raise InvalidInputError(f"the {item.family!r} family has no HTML renderer yet")
    except ValidationError as error:
        raise InvalidInputError(
            "this draft was stored under an older schema and cannot be rendered"
        ) from error
    source_items = "\n".join(
        f'<li id="source-{number}"><code>{escape(fact_id)}</code></li>'
        for fact_id, number in sources.numbers.items()
    )
    sources_html = (
        f'<section class="sources">\n<h2>Sources</h2>\n<ol>\n{source_items}\n</ol>\n</section>'
        if source_items
        else ""
    )
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{_css(item.theme)}</style>
</head>
<body>
<main>
<header class="brand">
{_logo(item.theme)}
<p class="status">{escape(item.status_label)}</p>
</header>
<h1>{escape(title)}</h1>
{body}
{sources_html}
<footer>{escape(item.asset_name)}, version {item.version}. {escape(item.status_label)}.</footer>
</main>
</body>
</html>
"""
    return Rendered(
        page.encode("utf-8"), "text/html; charset=utf-8", f"{item.asset_key}-v{item.version}.html"
    )
