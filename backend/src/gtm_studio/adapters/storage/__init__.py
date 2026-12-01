"""Implementations of the ``BlobStore`` port (``services/ports.py``)."""

from gtm_studio.adapters.storage.local import LocalBlobStore
from gtm_studio.services.ports import BlobStore
from gtm_studio.settings import Settings

__all__ = ["LocalBlobStore", "build_blob_store"]


def build_blob_store(settings: Settings) -> BlobStore:
    """The store for uploaded files: ``blobs/`` under ``settings.storage_dir`` (git-ignored). Making it
    touches no disk; the folder appears with the first file."""
    return LocalBlobStore(settings.storage_dir / "blobs")
