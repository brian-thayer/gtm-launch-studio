"""Uploaded documents: the values that cross the ``BlobStore`` and ``DocumentExtractor`` ports (ADR-0007).

Pure: no IO. An uploaded file is untrusted data, so every limit a reader enforces is named here.
"""

import re
import unicodedata
from dataclasses import dataclass

from gtm_studio.domain.solution import LABEL_MAX_CHARS, SourceRef

DEFAULT_FILE_NAME = "document"
_SUFFIX = re.compile(r"\.[a-z0-9]{1,10}")


@dataclass(frozen=True)
class DocumentLimits:
    """What an upload may be. ``Settings`` carries the same defaults (a test keeps them equal), so a limit is
    changed in one place at run time and the readers never read the environment."""

    max_upload_bytes: int = 10 * 1024 * 1024
    extensions: frozenset[str] = frozenset({".md", ".txt", ".docx", ".pdf"})
    max_text_chars: int = 250_000  # all the text a document may hold once extracted
    max_chunks: int = 200
    chunk_chars: int = 2_500  # a longer section is split at this size
    max_unzipped_bytes: int = 50 * 1024 * 1024  # a .docx is a ZIP: what its members may expand to
    max_pdf_pages: int = 200
    timeout_seconds: float = 20.0


@dataclass(frozen=True)
class BlobRef:
    """A stored file. ``key`` is what ``BlobStore.get`` takes and what ``context_sources.blob_key`` holds."""

    key: str
    sha256: str
    size: int


@dataclass(frozen=True)
class Chunk:
    """One citable piece of a document: it becomes the fact ``doc.<source seq>.<slug>``."""

    heading: str  # the label the fact shows
    slug: str  # the keypath segment: unique within the document and decided by its content alone
    text: str  # keeps its Markdown


@dataclass(frozen=True)
class ExtractedDocument:
    title: str
    chunks: tuple[Chunk, ...]


@dataclass(frozen=True)
class DocumentAdded:
    """What ``ContextService.add_document`` returns. ``created`` is False when the same bytes were already
    added to the solution: ``source`` is then the existing one and nothing was written."""

    source: SourceRef
    chunk_count: int
    created: bool


def display_file_name(raw: str | None) -> str:
    """The name a source shows: the part after the last ``/`` or ``\\`` (a client may send a whole path),
    control characters removed, at most ``LABEL_MAX_CHARS`` (a long name is shortened before its extension,
    which picks the reader). Never used as a path on disk."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch) != "Cc").strip()
    if len(name) > LABEL_MAX_CHARS:
        suffix = file_suffix(name)
        name = name[: LABEL_MAX_CHARS - len(suffix)].rstrip() + suffix
    return name or DEFAULT_FILE_NAME


def file_suffix(name: str) -> str:
    """The lower-case extension with its dot (``.pdf``), or ``""`` when the name has none or an odd one."""
    stem, dot, extension = name.strip().rpartition(".")
    suffix = f".{extension.lower()}" if dot and stem else ""  # '.bashrc' has no extension
    return suffix if _SUFFIX.fullmatch(suffix) else ""
