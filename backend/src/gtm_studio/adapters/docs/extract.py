"""``LocalDocumentExtractor``: md, txt, docx and pdf files into heading chunks (ADR-0007).

The file is untrusted. Nothing in it is executed: Markdown and text are only decoded, a ``.docx`` is read
through python-docx (which does not run macros), a ``.pdf`` through pypdf (text only, no JavaScript). The
extension picks the reader, but the **content must match it** (a ZIP signature for docx, ``%PDF-`` for pdf,
no NUL bytes for text); the client's MIME type is never consulted. Every refusal is an ``InvalidInputError``
whose message never quotes the file. python-docx and pypdf are imported here, lazily and only here.
"""

import codecs
import io
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

from gtm_studio.adapters.docs.chunk import Section, chunk_sections, sections_from_markdown
from gtm_studio.domain.documents import DocumentLimits, ExtractedDocument, file_suffix
from gtm_studio.domain.errors import InvalidInputError

MAX_ZIP_MEMBERS = 2_000
TOO_SLOW = "the document took too long to read"
NOT_TEXT = "the file is not a text file"

_Parsed = tuple[str | None, list[Section]]  # (the title the file gives itself, its sections)


class _Deadline:
    """A reader calls ``check`` between pages and paragraphs, so a slow file stops itself soon after the
    time is up instead of working on after the caller has given up."""

    def __init__(self, seconds: float) -> None:
        self._end = monotonic() + seconds

    def check(self) -> None:
        if monotonic() > self._end:
            raise InvalidInputError(TOO_SLOW)


_Reader = Callable[[bytes, DocumentLimits, _Deadline], _Parsed]


def _read_text(data: bytes, limits: DocumentLimits, deadline: _Deadline) -> _Parsed:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        try:  # strict: a binary file that happens to start with these two bytes is not valid UTF-16
            text = data.decode("utf-16")
        except UnicodeDecodeError:
            raise InvalidInputError(NOT_TEXT) from None
        if "\x00" in text:
            raise InvalidInputError(NOT_TEXT)
    elif b"\x00" in data:  # a renamed program or archive: refuse rather than index its bytes as text
        raise InvalidInputError(NOT_TEXT)
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")  # Notepad's old default
    sections = sections_from_markdown(text)
    return next((s.heading for s in sections if s.heading), None), sections


def _check_zip(data: bytes, limits: DocumentLimits) -> None:
    """Read the member sizes from the ZIP's directory before anything is extracted. A reader is bounded by
    each member's declared size, so these are the numbers to cap."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
    except zipfile.BadZipFile:
        raise InvalidInputError("the .docx file is damaged") from None
    if len(members) > MAX_ZIP_MEMBERS:
        raise InvalidInputError("the .docx file has too many parts")
    if sum(member.file_size for member in members) > limits.max_unzipped_bytes:
        raise InvalidInputError("the .docx file expands to more than the limit")


def _read_docx(data: bytes, limits: DocumentLimits, deadline: _Deadline) -> _Parsed:
    if not data.startswith(b"PK\x03\x04"):
        raise InvalidInputError("the file is not a .docx file")
    _check_zip(data, limits)
    try:
        import docx
        from docx.text.paragraph import Paragraph

        sections: list[Section] = []
        heading: str | None = None
        lines: list[str] = []
        for block in docx.Document(io.BytesIO(data)).iter_inner_content():  # paragraphs and tables in order
            deadline.check()
            if isinstance(block, Paragraph):
                text = block.text.strip()
                style = (block.style.name if block.style is not None and block.style.name else "").lower()
                if not text:
                    continue
                if style == "title" or style.startswith("heading"):
                    sections.append(Section(heading, "\n\n".join(lines)))
                    heading, lines = text, []
                else:
                    lines.append(f"- {text}" if style.startswith("list") else text)
            else:
                rows = (" | ".join(cell.text.strip() for cell in row.cells) for row in block.rows)
                lines.extend(row for row in rows if row.strip(" |"))
        sections.append(Section(heading, "\n\n".join(lines)))
    except InvalidInputError:
        raise
    except Exception:
        raise InvalidInputError("the .docx file could not be read") from None
    sections = [s for s in sections if s.heading is not None or s.text]
    return next((s.heading for s in sections if s.heading), None), sections


def _read_pdf(data: bytes, limits: DocumentLimits, deadline: _Deadline) -> _Parsed:
    if b"%PDF-" not in data[:1024]:
        raise InvalidInputError("the file is not a PDF")
    sections: list[Section] = []
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise InvalidInputError("the PDF is encrypted")
        if len(reader.pages) > limits.max_pdf_pages:
            raise InvalidInputError(f"the PDF has more than {limits.max_pdf_pages} pages")
        for number, page in enumerate(reader.pages, start=1):
            deadline.check()
            text = (page.extract_text() or "").strip()
            if text:
                sections.append(Section(f"Page {number}", text))
    except InvalidInputError:
        raise
    except Exception:
        raise InvalidInputError("the PDF could not be read") from None
    if not sections:  # scanned pages: there is no OCR in V1
        raise InvalidInputError("the PDF has no extractable text")
    return None, sections


# Looked up at call time (a test swaps an entry). An extension needs an entry here *and* a place in
# ``DocumentLimits.extensions``.
_READERS: dict[str, _Reader] = {".md": _read_text, ".txt": _read_text, ".docx": _read_docx, ".pdf": _read_pdf}


class LocalDocumentExtractor:
    def __init__(self, limits: DocumentLimits | None = None) -> None:
        self._limits = limits or DocumentLimits()

    def extract(self, filename: str, data: bytes) -> ExtractedDocument:
        extension = file_suffix(filename)
        if extension not in self._limits.extensions or extension not in _READERS:
            allowed = ", ".join(sorted(self._limits.extensions & _READERS.keys()))
            raise InvalidInputError(f"this file type is not supported (use {allowed})")
        if len(data) > self._limits.max_upload_bytes:
            raise InvalidInputError("the file is larger than the limit")
        # A worker thread so the caller gets its answer on time even if one call inside a reader hangs. The
        # reader also checks the clock itself, so it stops soon after instead of running on unseen.
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="doc-extract")
        try:
            future = pool.submit(self._read, extension, filename, data)
            try:
                return future.result(timeout=self._limits.timeout_seconds)
            except TimeoutError:
                raise InvalidInputError(TOO_SLOW) from None
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _read(self, extension: str, filename: str, data: bytes) -> ExtractedDocument:
        title, sections = _READERS[extension](data, self._limits, _Deadline(self._limits.timeout_seconds))
        chunks = chunk_sections(sections, self._limits)
        return ExtractedDocument(title=title or filename.rsplit(".", 1)[0], chunks=chunks)
