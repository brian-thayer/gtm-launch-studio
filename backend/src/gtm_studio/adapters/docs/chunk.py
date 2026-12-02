"""Heading chunks with stable slugs (ADR-0007). Ported from the old POC's ``chunk_markdown``, with three
changes: a section longer than the limit is also cut inside a long paragraph; ``#`` lines inside a code
fence are not headings; and every chunk gets a slug that depends only on the document's content.

A reader turns a file into ``Section`` values (a heading and the text under it). Markdown and text files
find their sections from ``#`` lines (``sections_from_markdown``); docx and pdf readers build them from the
file's own structure, so a paragraph that happens to start with ``# `` is never taken for a heading.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from gtm_studio.domain.documents import Chunk, DocumentLimits
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.domain.solution import slugify

PREAMBLE_HEADING = "Document start"  # the text before the first heading, when the document has headings
HEADLESS_LABEL = "Part"  # a document with no headings is "Part 1", "Part 2", ...
FALLBACK_SLUG = "section"  # a heading with no ASCII letters or digits
HEADING_MAX_CHARS = 150  # leaves room for " (part 12 of 40)" inside the label limit

_HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(?:```|~~~)")
_BLANK_LINES = re.compile(r"\n[ \t]*\n")


@dataclass(frozen=True)
class Section:
    """A heading and the text under it. ``heading`` is None for text with no heading above it."""

    heading: str | None
    text: str


def sections_from_markdown(text: str) -> list[Section]:
    """Split on ATX headings (``#`` to ``######``). Text before the first heading is a section with no
    heading. A heading with nothing under it is kept (it can still be the document's title)."""
    sections: list[Section] = []
    heading: str | None = None
    lines: list[str] = []
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        match = None if fenced else _HEADING.match(line)
        title = match.group(1).strip() if match else ""
        if title:
            if heading is not None or any(lines):
                sections.append(Section(heading, "\n".join(lines).strip()))
            heading, lines = title, []
        else:
            lines.append(line)
    if heading is not None or any(lines):
        sections.append(Section(heading, "\n".join(lines).strip()))
    return sections


def chunk_sections(sections: Sequence[Section], limits: DocumentLimits) -> tuple[Chunk, ...]:
    """The chunks of a document, in order. A section longer than ``limits.chunk_chars`` is cut into several
    chunks that share its heading (``Pricing (part 2 of 3)``); a document with no headings is cut into
    ``Part 1``, ``Part 2``. Slugs come from the heading, with ``_2``, ``_3`` for repeats (and for the pieces
    of one long section), so they depend on the content and its order, never on when it was uploaded.

    ``InvalidInputError`` for a document with no text, more text than ``limits.max_text_chars`` or more
    chunks than ``limits.max_chunks``.
    """
    if sum(len(section.text) for section in sections) > limits.max_text_chars:
        raise InvalidInputError(f"the document has more than {limits.max_text_chars:,} characters of text")
    has_headings = any(section.heading for section in sections)
    used: set[str] = set()
    chunks: list[Chunk] = []
    for section in sections:
        parts = _split(section.text, limits.chunk_chars)
        heading = _clean_heading(section.heading) if section.heading else None
        if heading is None and has_headings:
            heading = PREAMBLE_HEADING
        for number, part in enumerate(parts, start=1):
            if heading is None:
                label = f"{HEADLESS_LABEL} {number}"
                slug_source = label
            else:
                label = heading if len(parts) == 1 else f"{heading} (part {number} of {len(parts)})"
                slug_source = heading
            chunks.append(Chunk(heading=label, slug=_unique_slug(slug_source, used), text=part))
    if not chunks:
        raise InvalidInputError("the document has no text")
    if len(chunks) > limits.max_chunks:
        raise InvalidInputError(f"the document has more than {limits.max_chunks} sections")
    return tuple(chunks)


def chunk_markdown(text: str, limits: DocumentLimits) -> tuple[Chunk, ...]:
    return chunk_sections(sections_from_markdown(text), limits)


def split_text(text: str, max_chars: int) -> list[str]:
    """Pieces of at most ``max_chars``, cut between paragraphs where possible and at a space inside a long
    one. Nothing for blank text. This is how a long Aha! cell becomes several facts (S17)."""
    return _split(text, max_chars)


def _clean_heading(heading: str) -> str:
    return " ".join(heading.split())[:HEADING_MAX_CHARS].rstrip()


def _unique_slug(source: str, used: set[str]) -> str:
    base = slugify(source) or FALLBACK_SLUG
    slug, number = base, 2
    while slug in used:  # 'Intro', 'Intro' and 'Intro 2' must not collide
        slug = f"{base}_{number}"
        number += 1
    used.add(slug)
    return slug


def _split(body: str, max_chars: int) -> list[str]:
    """Pieces of at most ``max_chars``, cut between paragraphs where possible."""
    pieces: list[str] = []
    current = ""
    for paragraph in _BLANK_LINES.split(body.strip()):
        for part in _wrap(paragraph.strip(), max_chars):
            if current and len(current) + 2 + len(part) > max_chars:
                pieces.append(current)
                current = part
            else:
                current = f"{current}\n\n{part}" if current else part
    if current:
        pieces.append(current)
    return pieces


def _wrap(paragraph: str, max_chars: int) -> list[str]:
    """A paragraph longer than ``max_chars`` is cut at the last whitespace within the limit (at the limit
    when there is none in the second half)."""
    parts: list[str] = []
    while len(paragraph) > max_chars:
        cut = max(paragraph.rfind(" ", 0, max_chars + 1), paragraph.rfind("\n", 0, max_chars + 1))
        if cut < max_chars // 2:
            cut = max_chars
        parts.append(paragraph[:cut].rstrip())
        paragraph = paragraph[cut:].lstrip()
    if paragraph:
        parts.append(paragraph)
    return parts
