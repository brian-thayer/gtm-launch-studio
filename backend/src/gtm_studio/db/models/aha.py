"""``aha_uploads``: which person uploaded which Aha! export (S17). ``aha_imports`` and
``aha_import_solutions``: what each import did (S17c, ADR-0010).

An upload is staged for a preview before any solution exists, so it belongs to a person, not to a solution.
The file itself is in the blob store, named by its content: two people uploading the same bytes share one
file and each get a row.

An import is a record: one ``aha_imports`` row per import that changed anything, and one
``aha_import_solutions`` row for each solution it handled. The facts it wrote are reached through
``context_sources.import_id``; nothing here is deleted or edited once the import's transaction commits.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, UniqueConstraint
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


class AhaImport(IdMixin, Base):
    """One import: the upload and sheet it read, who ran it, when, and the counts across every launch it
    touched. ``at`` stands in for ``created_at``, as ``occurred_at`` does for audit events."""

    __tablename__ = "aha_imports"

    upload_id: Mapped[str] = mapped_column(ForeignKey("aha_uploads.id"))
    sheet: Mapped[str] = mapped_column(String(200))
    imported_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class AhaImportSolution(IdMixin, Base):
    """What one import did to one solution. ``launch_id`` is where the solution was put or stayed and
    ``from_launch_id`` where it was before (both NULL for no launch); ``moved`` is true for a solution that
    already existed and changed launch."""

    __tablename__ = "aha_import_solutions"
    __table_args__ = (
        UniqueConstraint("import_id", "solution_id", name="uq_aha_import_solutions_import_solution"),
    )

    import_id: Mapped[str] = mapped_column(ForeignKey("aha_imports.id"))
    solution_id: Mapped[str] = mapped_column(ForeignKey("solutions.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(20))  # created | updated | unchanged
    launch_id: Mapped[str | None] = mapped_column(ForeignKey("launches.id"), default=None, index=True)
    from_launch_id: Mapped[str | None] = mapped_column(ForeignKey("launches.id"), default=None, index=True)
    moved: Mapped[bool] = mapped_column(Boolean, default=False)
    facts_added: Mapped[int] = mapped_column(Integer, default=0)
    facts_changed: Mapped[int] = mapped_column(Integer, default=0)
    facts_retired: Mapped[int] = mapped_column(Integer, default=0)
