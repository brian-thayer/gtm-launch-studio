"""Heading chunks and their slugs. The old POC has no test for ``chunk_markdown``, so these are written from
its behaviour (split on headings, split a long section on paragraph boundaries) plus the rules this step adds:
stable slugs, a label for text before the first heading, and a cut inside a paragraph that is too long."""

import pytest

from gtm_studio.adapters.docs.chunk import Section, chunk_markdown, chunk_sections, sections_from_markdown
from gtm_studio.domain.documents import DocumentLimits
from gtm_studio.domain.errors import InvalidInputError

LIMITS = DocumentLimits()


def _labels(text: str, limits: DocumentLimits = LIMITS) -> list[tuple[str, str]]:
    return [(c.heading, c.slug) for c in chunk_markdown(text, limits)]


# ------------------------------------------------------------------ headings
def test_each_heading_starts_a_chunk_at_any_level() -> None:
    text = "# One\nfirst\n## Two\nsecond\n###### Six\nsixth\n"
    chunks = chunk_markdown(text, LIMITS)
    assert [(c.heading, c.slug, c.text) for c in chunks] == [
        ("One", "one", "first"),
        ("Two", "two", "second"),
        ("Six", "six", "sixth"),
    ]


def test_text_before_the_first_heading_is_document_start() -> None:
    chunks = chunk_markdown("Intro line.\n\n# Pricing\nfree\n", LIMITS)
    assert [(c.heading, c.slug, c.text) for c in chunks] == [
        ("Document start", "document_start", "Intro line."),
        ("Pricing", "pricing", "free"),
    ]


def test_a_document_with_no_headings_is_cut_into_parts() -> None:
    limits = DocumentLimits(chunk_chars=30)
    text = "alpha beta gamma delta.\n\nepsilon zeta eta theta.\n\niota kappa lambda mu."
    chunks = chunk_markdown(text, limits)
    assert [(c.heading, c.slug) for c in chunks] == [
        ("Part 1", "part_1"),
        ("Part 2", "part_2"),
        ("Part 3", "part_3"),
    ]
    assert chunks[0].text == "alpha beta gamma delta."


def test_one_short_document_with_no_headings_is_part_1() -> None:
    assert _labels("Just a paragraph.") == [("Part 1", "part_1")]


def test_markdown_in_the_text_is_kept() -> None:
    body = "- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |"
    assert chunk_markdown(f"## List\n{body}\n", LIMITS)[0].text == body


def test_a_hash_line_inside_a_code_fence_is_not_a_heading() -> None:
    text = "## Setup\nRun:\n\n```bash\n# install it\nmake\n```\n\nDone.\n"
    chunks = chunk_markdown(text, LIMITS)
    assert [c.heading for c in chunks] == ["Setup"]
    assert "# install it" in chunks[0].text


def test_hash_lines_that_are_not_headings() -> None:
    # No space after the hashes, seven hashes, a closing run, and a trailing '#' that belongs to the word.
    text = "#tag\n####### seven\n## Closed ##\nbody\n## Learn C#\nmore\n"
    assert [h for h, _ in _labels(text)] == ["Document start", "Closed", "Learn C#"]


def test_crlf_line_endings_give_the_same_chunks() -> None:
    text = "# A\nfirst\n\nsecond\n## B\nthird\n"
    assert chunk_markdown(text.replace("\n", "\r\n"), LIMITS) == chunk_markdown(text, LIMITS)


def test_a_heading_with_nothing_under_it_adds_no_chunk() -> None:
    assert _labels("# Title\n## Real\ntext\n") == [("Real", "real")]


# ------------------------------------------------------------------ slugs
def test_repeated_headings_get_numeric_suffixes_in_document_order() -> None:
    text = "## Intro\na\n## Intro\nb\n## Intro\nc\n"
    assert [s for _, s in _labels(text)] == ["intro", "intro_2", "intro_3"]


def test_a_suffixed_slug_never_collides_with_a_heading_that_has_that_name() -> None:
    text = "## Intro\na\n## Intro\nb\n## Intro 2\nc\n"
    slugs = [s for _, s in _labels(text)]
    assert slugs == ["intro", "intro_2", "intro_2_2"]
    assert len(set(slugs)) == 3


def test_slugs_depend_only_on_the_content() -> None:
    text = "# Pricing & Plans\na\n## Q&A: 'Why?'\nb\n"
    assert _labels(text) == _labels(text)
    assert [s for _, s in _labels(text)] == ["pricing_plans", "q_a_why"]


def test_a_heading_with_no_letters_or_digits_still_gets_a_slug() -> None:
    assert [s for _, s in _labels("## 日本語\na\n## ★\nb\n")] == ["section", "section_2"]


def test_a_very_long_heading_is_cut_for_the_label_and_the_slug() -> None:
    (chunk,) = chunk_markdown(f"## {'word ' * 100}\ntext\n", LIMITS)
    assert len(chunk.heading) <= 150
    assert len(chunk.slug) <= 60


# ------------------------------------------------------------------ the size limit
def test_a_long_section_is_split_on_paragraphs_at_the_limit() -> None:
    limits = DocumentLimits(chunk_chars=50)
    paragraphs = ["a" * 20, "b" * 20, "c" * 20, "d" * 20]
    chunks = chunk_markdown("## Big\n" + "\n\n".join(paragraphs), limits)
    assert [(c.heading, c.slug) for c in chunks] == [
        ("Big (part 1 of 2)", "big"),
        ("Big (part 2 of 2)", "big_2"),
    ]
    assert [c.text for c in chunks] == [
        f"{paragraphs[0]}\n\n{paragraphs[1]}",
        f"{paragraphs[2]}\n\n{paragraphs[3]}",
    ]
    assert all(len(c.text) <= 50 for c in chunks)


def test_a_paragraph_longer_than_the_limit_is_cut_at_a_space() -> None:
    limits = DocumentLimits(chunk_chars=40)
    text = "## Wall\n" + " ".join(f"word{i}" for i in range(30))
    chunks = chunk_markdown(text, limits)
    assert len(chunks) > 1
    assert all(len(c.text) <= 40 for c in chunks)
    assert " ".join(c.text for c in chunks).split() == [
        f"word{i}" for i in range(30)
    ]  # nothing lost or cut mid-word


def test_text_with_no_space_is_cut_at_the_limit() -> None:
    chunks = chunk_markdown("## Blob\n" + "x" * 95, DocumentLimits(chunk_chars=40))
    assert [len(c.text) for c in chunks] == [40, 40, 15]


# ------------------------------------------------------------------ refusals
@pytest.mark.parametrize("text", ["", "   \n\n  ", "# Only a heading\n", "## A\n## B\n"])
def test_a_document_with_no_text_is_refused(text: str) -> None:
    with pytest.raises(InvalidInputError, match="no text"):
        chunk_markdown(text, LIMITS)


def test_too_much_text_is_refused() -> None:
    with pytest.raises(InvalidInputError, match="characters of text"):
        chunk_markdown("## A\n" + "x " * 60, DocumentLimits(max_text_chars=100))


def test_too_many_chunks_is_refused() -> None:
    text = "".join(f"## H{i}\nbody\n" for i in range(6))
    with pytest.raises(InvalidInputError, match="more than 5 sections"):
        chunk_markdown(text, DocumentLimits(max_chunks=5))
    assert len(chunk_markdown(text, DocumentLimits(max_chunks=6))) == 6


def test_the_refusal_never_quotes_the_text() -> None:
    with pytest.raises(InvalidInputError) as error:
        chunk_markdown("## SECRET-HEADING\n" + "SECRET-BODY " * 30, DocumentLimits(max_text_chars=100))
    assert "SECRET" not in error.value.detail


# ------------------------------------------------------------------ sections from other readers
def test_a_section_list_from_docx_or_pdf_is_chunked_the_same_way() -> None:
    sections = [
        Section(None, "Preface."),
        Section("Page 1", "# of seats stays text"),
        Section("Page 2", "two"),
    ]
    chunks = chunk_sections(sections, LIMITS)
    assert [(c.heading, c.slug) for c in chunks] == [
        ("Document start", "document_start"),
        ("Page 1", "page_1"),
        ("Page 2", "page_2"),
    ]
    assert chunks[1].text == "# of seats stays text"  # not re-read as a heading


def test_sections_from_markdown_keeps_a_heading_with_no_body() -> None:
    assert sections_from_markdown("# Title\n## Sub\ntext") == [Section("Title", ""), Section("Sub", "text")]
