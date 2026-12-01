"""``LocalDocumentExtractor``: md, txt, docx and pdf into chunks, and every way a file is refused. The docx
and pdf samples are built in memory (``make_docx``, ``make_pdf``), not committed as binaries."""

import io
import itertools
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from gtm_studio.adapters.docs import build_document_extractor, extract
from gtm_studio.adapters.docs.extract import LocalDocumentExtractor
from gtm_studio.domain.documents import DocumentLimits
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.settings import REPO_ROOT, Settings

MakeDocx = Callable[..., bytes]
MakePdf = Callable[..., bytes]

SAMPLE_PRD = REPO_ROOT / "fixtures" / "demo" / "prds" / "ai-proactive-outreach.md"


def _extractor(**limits: object) -> LocalDocumentExtractor:
    return LocalDocumentExtractor(DocumentLimits(**limits))  # type: ignore[arg-type]


def _refusal(name: str, data: bytes, extractor: LocalDocumentExtractor | None = None) -> str:
    with pytest.raises(InvalidInputError) as error:
        (extractor or LocalDocumentExtractor()).extract(name, data)
    return error.value.detail


# ------------------------------------------------------------------ md and txt
def test_the_sample_prd_becomes_one_chunk_per_section() -> None:
    document = LocalDocumentExtractor().extract("ai-proactive-outreach.md", SAMPLE_PRD.read_bytes())
    headings = [c.heading for c in document.chunks]
    assert document.title == "AI Proactive Outreach — Product Requirements Document"
    assert headings[:4] == [
        "AI Proactive Outreach — Product Requirements Document",
        "Overview",
        "Problem",
        "Target users and personas",
    ]
    assert "Pricing and packaging" in headings
    assert len({c.slug for c in document.chunks}) == len(document.chunks)
    overview = next(c for c in document.chunks if c.heading == "Overview")
    assert overview.slug == "overview" and overview.text.startswith(
        "AI Proactive Outreach lets contact centres"
    )


def test_text_files_are_read_as_utf8_with_or_without_a_bom() -> None:
    body = "# Café\nprix: 10 €\n"
    for data in (body.encode("utf-8"), b"\xef\xbb\xbf" + body.encode("utf-8")):
        (chunk,) = LocalDocumentExtractor().extract("notes.txt", data).chunks
        assert (chunk.heading, chunk.text) == ("Café", "prix: 10 €")


def test_a_windows_1252_file_and_a_utf16_file_are_read() -> None:
    (legacy,) = LocalDocumentExtractor().extract("a.txt", "# Prix\n10 € « net »".encode("cp1252")).chunks
    assert legacy.text == "10 € « net »"
    (wide,) = LocalDocumentExtractor().extract("b.md", "# Title\nwide text".encode("utf-16")).chunks
    assert wide.text == "wide text"


def test_the_extension_is_matched_in_any_case() -> None:
    assert LocalDocumentExtractor().extract("NOTES.MD", b"# A\ntext").chunks[0].heading == "A"


def test_the_title_falls_back_to_the_file_name() -> None:
    assert LocalDocumentExtractor().extract("roadmap.v2.txt", b"plain text").title == "roadmap.v2"


# ------------------------------------------------------------------ docx
def test_a_docx_keeps_its_headings_lists_and_tables_in_order(make_docx: MakeDocx) -> None:
    data = make_docx(
        [
            ("Title", "Launch plan"),
            ("Normal", "Preface text."),
            ("Heading 1", "Pricing"),
            ("Normal", "Free for everyone."),
            ("List Bullet", "first point"),
            ("Heading 2", "Terms"),
            ("Normal", "# of seats is not a heading."),
        ],
        table=[["Plan", "Price"], ["Pro", "10"]],
    )
    document = LocalDocumentExtractor().extract("plan.docx", data)
    assert document.title == "Launch plan"
    assert [(c.heading, c.slug) for c in document.chunks] == [
        ("Launch plan", "launch_plan"),
        ("Pricing", "pricing"),
        ("Terms", "terms"),
    ]
    assert document.chunks[0].text == "Preface text."
    assert document.chunks[1].text == "Free for everyone.\n\n- first point"
    assert document.chunks[2].text == "# of seats is not a heading.\n\nPlan | Price\n\nPro | 10"


def test_a_docx_with_no_headings_is_parts(make_docx: MakeDocx) -> None:
    document = LocalDocumentExtractor().extract("flat.docx", make_docx([("Normal", "Only text.")]))
    assert [(c.heading, c.slug) for c in document.chunks] == [("Part 1", "part_1")]
    assert document.title == "flat"


def test_an_empty_docx_is_refused(make_docx: MakeDocx) -> None:
    assert "no text" in _refusal("empty.docx", make_docx([]))


def test_a_docx_whose_zip_expands_past_the_cap_is_refused(make_docx: MakeDocx) -> None:
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"0" * 3_000_000)  # about 3 KB once compressed
    data = bomb.getvalue()
    assert len(data) < 20_000
    assert "expands to more than the limit" in _refusal(
        "bomb.docx", data, _extractor(max_unzipped_bytes=1_000_000)
    )
    # The same archive is only refused for its size: a real document under the cap is read.
    assert _extractor(max_unzipped_bytes=1_000_000).extract("ok.docx", make_docx([("Normal", "fine")]))


def test_a_zip_with_too_many_members_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_ZIP_MEMBERS", 3)
    many = io.BytesIO()
    with zipfile.ZipFile(many, "w") as archive:
        for i in range(5):
            archive.writestr(f"part{i}.xml", b"x")
    assert "too many parts" in _refusal("many.docx", many.getvalue())


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a zip at all", "not a .docx"),
        (b"PK\x03\x04 truncated", "damaged"),
        (b"%PDF-1.4 a pdf renamed", "not a .docx"),
    ],
)
def test_content_that_is_not_a_docx_is_refused(data: bytes, message: str) -> None:
    assert message in _refusal("a.docx", data)


def test_a_zip_that_is_not_a_word_document_is_refused() -> None:
    other = io.BytesIO()
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("hello.txt", "hi")
    assert "could not be read" in _refusal("a.docx", other.getvalue())


# ------------------------------------------------------------------ pdf
def test_a_pdf_gives_one_chunk_per_page_with_text(make_pdf: MakePdf) -> None:
    document = LocalDocumentExtractor().extract(
        "deck.pdf", make_pdf(["First page text.", "", "Third page (final)."])
    )
    assert document.title == "deck"
    assert [(c.heading, c.slug, c.text) for c in document.chunks] == [
        ("Page 1", "page_1", "First page text."),
        (
            "Page 3",
            "page_3",
            "Third page (final).",
        ),  # the empty page leaves a gap in the numbers, not a chunk
    ]


def test_a_pdf_with_no_text_layer_is_refused(make_pdf: MakePdf) -> None:
    assert "no extractable text" in _refusal("scan.pdf", make_pdf(["", ""]))


def test_an_encrypted_pdf_is_refused(make_pdf: MakePdf) -> None:
    data = make_pdf(["secret"], password="hunter2")  # noqa: S106 (a made-up password for a test file)
    assert b"/Encrypt" in data
    detail = _refusal("locked.pdf", data)
    assert "encrypted" in detail
    assert "secret" not in detail


def test_a_pdf_over_the_page_cap_is_refused(make_pdf: MakePdf) -> None:
    assert "more than 2 pages" in _refusal("long.pdf", make_pdf(["a", "b", "c"]), _extractor(max_pdf_pages=2))


@pytest.mark.parametrize(
    ("data", "message"), [(b"hello", "not a PDF"), (b"%PDF-1.7\ngarbage", "could not be read")]
)
def test_content_that_is_not_a_pdf_is_refused(data: bytes, message: str) -> None:
    assert message in _refusal("a.pdf", data)


# ------------------------------------------------------------------ what is refused before any reader runs
def test_a_program_renamed_to_md_is_refused_as_not_text() -> None:
    program = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00" + bytes(range(256))
    for name in ("setup.md", "setup.txt"):
        assert _refusal(name, program) == "the file is not a text file"


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xfe\x00\xd8",  # a lone surrogate: not valid UTF-16
        b"\xff\xfe\x41\x00\x00\x00\x42\x00",  # decodes, but holds a NUL character
        b"\xfe\xff\xd8\x00\xd8\x00",
    ],
)
def test_a_binary_that_starts_with_a_utf16_byte_order_mark_is_refused(data: bytes) -> None:
    assert _refusal("setup.md", data) == "the file is not a text file"


@pytest.mark.parametrize(
    "name", ["slides.pptx", "run.exe", "archive.zip", "noextension", "x.md.exe", ".md", ""]
)
def test_a_type_that_is_not_read_is_refused_without_quoting_the_name(name: str) -> None:
    detail = _refusal(name, b"# text")
    assert detail == "this file type is not supported (use .docx, .md, .pdf, .txt)"


def test_the_allowed_extensions_are_a_setting() -> None:
    narrow = _extractor(extensions=frozenset({".md"}))
    assert narrow.extract("a.md", b"text").chunks
    assert "use .md)" in _refusal("a.txt", b"text", narrow)
    # An extension with no reader behind it is never offered.
    assert "use .md)" in _refusal("a.pptx", b"text", _extractor(extensions=frozenset({".md", ".pptx"})))


def test_an_oversized_file_is_refused() -> None:
    assert "larger than the limit" in _refusal("a.md", b"x" * 11, _extractor(max_upload_bytes=10))


def test_too_much_extracted_text_is_refused() -> None:
    assert "characters of text" in _refusal(
        "a.md", b"## A\n" + b"word " * 100, _extractor(max_text_chars=200)
    )


# ------------------------------------------------------------------ time limit
def test_a_reader_that_runs_too_long_is_given_up_on(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(*_args: object) -> tuple[None, list[object]]:
        time.sleep(0.6)
        return None, []

    monkeypatch.setitem(extract._READERS, ".md", slow)  # type: ignore[arg-type]
    started = time.monotonic()
    assert _refusal("a.md", b"text", _extractor(timeout_seconds=0.05)) == extract.TOO_SLOW
    assert time.monotonic() - started < 0.5  # the caller did not wait for the reader


def test_a_reader_that_checks_the_clock_stops_itself(
    monkeypatch: pytest.MonkeyPatch, make_pdf: MakePdf
) -> None:
    # The Windows clock ticks every 1 to 15 ms, so patch it: every read of it is 10 s later than the last.
    ticks = itertools.count(0, 10)
    monkeypatch.setattr(extract, "monotonic", lambda: next(ticks))
    assert _refusal("a.pdf", make_pdf(["one", "two"]), _extractor(timeout_seconds=5)) == extract.TOO_SLOW


# ------------------------------------------------------------------ wiring
def test_the_extractor_is_built_from_settings(tmp_path: Path) -> None:
    settings = Settings(env="test", storage_dir=tmp_path, upload_extensions=[".md"], doc_chunk_chars=30)
    extractor = build_document_extractor(settings)
    chunks = extractor.extract("a.md", b"## H\n" + b"word " * 20).chunks
    assert len(chunks) > 1
    assert "use .md)" in _refusal(
        "a.txt", b"x", extractor if isinstance(extractor, LocalDocumentExtractor) else None
    )
