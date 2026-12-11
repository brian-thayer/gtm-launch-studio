"""Implementations of the ``AhaTableReader`` port (``services/ports.py``) and the column-alias loader."""

from gtm_studio.adapters.aha.config import AhaColumnsError, load_aha_columns
from gtm_studio.adapters.aha.reader import LocalAhaTableReader
from gtm_studio.domain.aha import AhaLimits
from gtm_studio.services.ports import AhaTableReader
from gtm_studio.settings import Settings

__all__ = ["AhaColumnsError", "LocalAhaTableReader", "aha_limits", "build_aha_reader", "load_aha_columns"]


def aha_limits(settings: Settings) -> AhaLimits:
    """The export limits ``settings`` sets (``aha_max_*``), with the document chunk size and ZIP limit."""
    return AhaLimits(
        max_file_bytes=settings.aha_max_file_bytes,
        max_unzipped_bytes=settings.doc_max_unzipped_bytes,
        max_sheets=settings.aha_max_sheets,
        max_rows=settings.aha_max_rows,
        max_columns=settings.aha_max_columns,
        max_row_facts=settings.aha_max_row_facts,
        max_import_rows=settings.aha_max_import_rows,
        chunk_chars=settings.doc_chunk_chars,
    )


def build_aha_reader(settings: Settings) -> AhaTableReader:
    return LocalAhaTableReader(aha_limits(settings))
