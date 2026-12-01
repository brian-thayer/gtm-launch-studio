"""Implementations of the ``DocumentExtractor`` port (``services/ports.py``)."""

from gtm_studio.adapters.docs.extract import LocalDocumentExtractor
from gtm_studio.domain.documents import DocumentLimits
from gtm_studio.services.ports import DocumentExtractor
from gtm_studio.settings import Settings

__all__ = ["LocalDocumentExtractor", "build_document_extractor", "document_limits"]


def document_limits(settings: Settings) -> DocumentLimits:
    """The upload limits ``settings`` sets (``max_upload_bytes``, ``upload_extensions``, ``doc_*``)."""
    return DocumentLimits(
        max_upload_bytes=settings.max_upload_bytes,
        extensions=frozenset(settings.upload_extensions),
        max_text_chars=settings.doc_max_text_chars,
        max_chunks=settings.doc_max_chunks,
        chunk_chars=settings.doc_chunk_chars,
        max_unzipped_bytes=settings.doc_max_unzipped_bytes,
        max_pdf_pages=settings.doc_max_pdf_pages,
        timeout_seconds=settings.doc_timeout_seconds,
    )


def build_document_extractor(settings: Settings) -> DocumentExtractor:
    return LocalDocumentExtractor(document_limits(settings))
