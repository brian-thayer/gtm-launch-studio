"""SQLAlchemy implementation of the ``AhaUploadRepository`` port (``services/ports.py``)."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from gtm_studio.db.models.aha import AhaUpload as AhaUploadRow
from gtm_studio.domain.aha import AhaUpload


class SqlAhaUploadRepository:
    """Reads and writes through the ``Session`` it is given. It flushes but never commits: the unit of
    work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self, user_id: str, blob_key: str, filename: str, size: int, *, at: datetime
    ) -> tuple[AhaUpload, bool]:
        row = self._find(user_id, blob_key)
        if row is not None:
            return _upload(row), False
        row = AhaUploadRow(
            blob_key=blob_key, filename=filename, size=size, uploaded_by_user_id=user_id, created_at=at
        )
        self._session.add(row)
        self._session.flush()
        return _upload(row), True

    def get(self, user_id: str, blob_key: str) -> AhaUpload | None:
        row = self._find(user_id, blob_key)
        return _upload(row) if row is not None else None

    def _find(self, user_id: str, blob_key: str) -> AhaUploadRow | None:
        return self._session.scalar(
            select(AhaUploadRow).where(
                AhaUploadRow.uploaded_by_user_id == user_id, AhaUploadRow.blob_key == blob_key
            )
        )


def _upload(row: AhaUploadRow) -> AhaUpload:
    return AhaUpload(
        id=row.id,
        blob_key=row.blob_key,
        filename=row.filename,
        size=row.size,
        uploaded_by_user_id=row.uploaded_by_user_id,
    )
