"""``LocalAhaTableReader``: an Aha! export (``.csv`` or ``.xlsx``) as tables of text (ADR-0007).

The file is untrusted. A CSV is decoded and parsed with the standard ``csv`` module. An ``.xlsx`` is read by
openpyxl in read-only mode with ``data_only=True``: **cached values only, a formula is never evaluated**, and
the workbook's ZIP directory is checked before anything is extracted. The extension picks the reader but the
content must match it. Every refusal is a ``DomainError`` whose message never quotes the file. openpyxl is
imported here, lazily and only here.

Whatever the columns are, the reader keeps them: the first non-empty row is the header (a blank header
becomes ``column_<n>``, a repeat ``name_2``), a fully empty row is dropped, and a cell is plain text (dates
as ISO strings, numbers as written, HTML turned into text).
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta
from html.parser import HTMLParser

from gtm_studio.adapters.docs.chunk import split_text
from gtm_studio.domain.aha import CSV_SHEET_NAME, AhaLimits, Cell, SheetTable
from gtm_studio.domain.documents import file_suffix
from gtm_studio.domain.errors import InvalidInputError, PayloadTooLargeError

AHA_EXTENSIONS = (".csv", ".xlsx")
HEADER_MAX_CHARS = 150
MAX_ZIP_MEMBERS = 2_000
HTML_MAX_CHARS = 200_000  # a longer cell is kept as written: the parser is not made for megabytes
NO_DATA = "the file has no data"

_BLOCK_TAGS = frozenset(
    {"p", "div", "br", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "tr", "blockquote"}
    | {"pre", "hr", "section", "article", "thead", "tbody", "figure"}
)
_INLINE_TAGS = frozenset(
    {"span", "strong", "b", "em", "i", "u", "a", "td", "th", "code", "img", "font", "s", "sub", "sup", "mark"}
    | {"small"}
)
_SKIPPED_TAGS = frozenset({"script", "style"})
_KNOWN_TAGS = _BLOCK_TAGS | _INLINE_TAGS | _SKIPPED_TAGS
_LOOKS_LIKE_HTML = re.compile(rf"</?(?:{'|'.join(sorted(_KNOWN_TAGS))})(?:\s[^<>]*)?/?>", re.IGNORECASE)
_BLANK_RUNS = re.compile(r"\n{3,}")


class _TextExtractor(HTMLParser):
    """Aha! rich text as plain text: block tags become line breaks, list items ``- ``, scripts and styles
    are dropped, entities are decoded. A tag it doesn't know (``<name>`` in prose) is kept as written."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag in _SKIPPED_TAGS:
            self._skipping += 1
        elif self._skipping:
            return
        elif tag == "li":
            self._parts.append("\n- ")
        elif tag in ("td", "th"):
            self._parts.append(" ")
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")
        elif tag not in _INLINE_TAGS:
            self._parts.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self._skipping = max(0, self._skipping - 1)
        elif self._skipping:
            return
        elif tag in _BLOCK_TAGS:
            if tag not in ("br", "li"):
                self._parts.append("\n")
        elif tag not in _INLINE_TAGS:
            self._parts.append(f"</{tag}>")  # an unknown tag was kept as written, so its end is too

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self._parts.append(data)

    def text(self) -> str:
        lines = [line.strip() for line in "".join(self._parts).replace("\xa0", " ").split("\n")]
        return _BLANK_RUNS.sub("\n\n", "\n".join(lines)).strip()


def _html_to_text(text: str) -> str:
    if len(text) > HTML_MAX_CHARS or not _LOOKS_LIKE_HTML.search(text):
        return text
    parser = _TextExtractor()
    parser.feed(text)
    parser.close()
    return parser.text()


def _scalar_text(value: object) -> str:
    """One cell value as text. A string is never interpreted: ``=1+1`` stays ``=1+1``."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time.min else value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.isoformat(timespec="seconds")
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    return str(value)


def _cell_text(value: object) -> str:
    text = _scalar_text(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    return _html_to_text(text).strip()


def _header_text(value: object) -> str:
    return " ".join(_cell_text(value).split())[:HEADER_MAX_CHARS].rstrip()


def _headers(raw: Sequence[object], width: int) -> tuple[str, ...]:
    """The header texts: a blank one is ``column_<n>`` and a repeat gets ``_2``, ``_3`` in header order."""
    used: set[str] = set()
    headers: list[str] = []
    for position in range(1, width + 1):
        text = _header_text(raw[position - 1]) if position <= len(raw) else ""
        base = text or f"column_{position}"
        candidate, number = base, 2
        while candidate in used:
            candidate = f"{base}_{number}"
            number += 1
        used.add(candidate)
        headers.append(candidate)
    return tuple(headers)


def _table(name: str, raw_rows: Iterable[Sequence[object]], limits: AhaLimits) -> SheetTable | None:
    """Header, then data rows as pieces of text. None for a sheet with nothing in it."""
    header: Sequence[object] | None = None
    data: list[tuple[str, ...]] = []
    width = 0
    for raw in raw_rows:
        texts = tuple(_cell_text(value) for value in raw)
        if not any(texts):
            continue
        if header is None:
            header = raw
            width = len(raw)
            if width > limits.max_columns:
                raise InvalidInputError(f"a sheet has more than {limits.max_columns} columns")
            continue
        if len(data) >= limits.max_rows:
            raise InvalidInputError(f"a sheet has more than {limits.max_rows:,} rows")
        if len(texts) > limits.max_columns:
            raise InvalidInputError(f"a sheet has more than {limits.max_columns} columns")
        width = max(width, len(texts))
        data.append(texts)
    if header is None:
        return None
    rows = tuple(
        tuple(_pieces(texts[i] if i < len(texts) else "", limits) for i in range(width)) for texts in data
    )
    return SheetTable(name=name, headers=_headers(header, width), rows=rows)


def _pieces(text: str, limits: AhaLimits) -> Cell:
    return tuple(split_text(text, limits.chunk_chars)) if text else ()


# ------------------------------------------------------------------ CSV
def _decode(data: bytes) -> str:
    if b"\x00" in data:
        raise InvalidInputError("the file is not a text CSV")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # Excel's "CSV" on a Windows machine


def _delimiter(text: str) -> str:
    """The delimiter (comma, semicolon or tab) that splits the header, the first line with anything but
    whitespace and delimiters in it, into the most fields; a comma on a tie. Counting fields respects
    quotes, so a comma inside a quoted cell doesn't count."""
    offset = 0
    for line in text.splitlines(keepends=True):
        if line.strip(" \t\r\n,;"):
            break
        offset += len(line)
    sample = text[offset:]
    best, best_fields = ",", 0
    for candidate in (",", ";", "\t"):
        try:
            record = next(csv.reader(io.StringIO(sample, newline=""), delimiter=candidate), [])
        except csv.Error:
            continue
        if len(record) > best_fields:
            best, best_fields = candidate, len(record)
    return best


def _read_csv(data: bytes, limits: AhaLimits) -> list[SheetTable]:
    text = _decode(data)
    try:
        table = _table(
            CSV_SHEET_NAME, csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text)), limits
        )
    except csv.Error:
        raise InvalidInputError("the file is not a valid CSV, or a cell is larger than 128 KB") from None
    return [table] if table is not None else []


# ------------------------------------------------------------------ XLSX
def _check_zip(data: bytes, limits: AhaLimits) -> None:
    """Read the member sizes from the workbook's ZIP directory before anything is extracted."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
    except zipfile.BadZipFile:
        raise InvalidInputError("the .xlsx file is damaged") from None
    if len(members) > MAX_ZIP_MEMBERS:
        raise InvalidInputError("the .xlsx file has too many parts")
    if sum(member.file_size for member in members) > limits.max_unzipped_bytes:
        raise InvalidInputError("the .xlsx file expands to more than the limit")


def _read_xlsx(data: bytes, limits: AhaLimits) -> list[SheetTable]:
    if not data.startswith(b"PK\x03\x04"):
        raise InvalidInputError("the file is not an .xlsx workbook")
    _check_zip(data, limits)
    tables: list[SheetTable] = []
    try:
        import openpyxl

        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            if len(book.worksheets) > limits.max_sheets:
                raise InvalidInputError(f"the workbook has more than {limits.max_sheets} sheets")
            for sheet in book.worksheets:
                sheet.reset_dimensions()  # a lying "A1:XFD1048576" must not pad every row to 16,384 cells
                table = _table(sheet.title, sheet.iter_rows(values_only=True), limits)
                if table is not None:
                    tables.append(table)
        finally:
            book.close()
    except InvalidInputError:
        raise
    except Exception:  # the parser of an untrusted file may fail in many ways; none may reach the client
        raise InvalidInputError("the .xlsx file could not be read") from None
    return tables


class LocalAhaTableReader:
    """The ``AhaTableReader`` port over the standard library and openpyxl."""

    def __init__(self, limits: AhaLimits) -> None:
        self._limits = limits

    def read(self, filename: str, data: bytes) -> list[SheetTable]:
        if len(data) > self._limits.max_file_bytes:
            raise PayloadTooLargeError(f"the file is larger than {self._limits.max_file_bytes // 1024:,} KB")
        if not data:
            raise InvalidInputError("the file is empty")
        suffix = file_suffix(filename)
        if suffix not in AHA_EXTENSIONS:
            raise InvalidInputError("only .csv and .xlsx exports are read")
        tables = _read_csv(data, self._limits) if suffix == ".csv" else _read_xlsx(data, self._limits)
        if not tables:
            raise InvalidInputError(NO_DATA)
        return tables
