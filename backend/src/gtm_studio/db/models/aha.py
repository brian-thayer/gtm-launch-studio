"""``aha_uploads``: which person uploaded which Aha! export (S17).

An upload is staged for a preview before any solution exists, so it belongs to a person, not to a solution.
The file itself is in the blob store, named by its content: two people uploading the same bytes share one
file and each get a row.
"""

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from gtm_studio.db.base import Base, IdMixin, UTCDateTime, utcnow


class AhaUpload(IdMixin, Base):
    __tablename__ = "aha_uploads"
    __table_args__ = (UniqueConstraint("uploaded_by_user_id", "blob_key", name="uq_aha_uploads_user_blob"),)

    blob_key: Mapped[str] = mapped_column(String(255))
    filename: Mapped[str] = mapped_column(String(200))  # the uploaded file's display name, never a path
    size: Mapped[int] = mapped_column(Integer)
    uploaded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
