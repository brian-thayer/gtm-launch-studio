"""Solutions and their context: ``solutions``, ``solution_optional_assets``, ``context_sources``, ``facts``,
``fact_versions``, ``context_snapshots`` and ``snapshot_facts`` (ADR-0003, ADR-0007).

Nothing here is deleted. Removing a source sets ``removed_at``; a fact changes by getting a new
``fact_versions`` row; a snapshot is written once. Ordering uses the integer ``seq`` and ``version``
columns, never a timestamp (the Windows clock ties).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from gtm_studio.db.base import Base, IdMixin, TimestampMixin, UTCDateTime, utcnow


class Solution(IdMixin, TimestampMixin, Base):
    __tablename__ = "solutions"

    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    tier_key: Mapped[str | None] = mapped_column(String(100), default=None)  # a key of the loaded catalog
    tier_set_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), default=None)
    tier_set_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    # The launch it belongs to (S16b, ADR-0010). NULL is a solution in no launch: open, as before.
    launch_id: Mapped[str | None] = mapped_column(ForeignKey("launches.id"), default=None, index=True)
    # The Aha! Solution ID and Solution reference # of the record it was imported from (S17b, ADR-0010).
    # NULL for a solution made by hand; unique, so one Aha! record is one solution.
    aha_solution_id: Mapped[str | None] = mapped_column(String(100), default=None, unique=True)
    aha_reference: Mapped[str | None] = mapped_column(String(100), default=None, unique=True)


class SolutionOptionalAsset(IdMixin, TimestampMixin, Base):
    """A person's choice to plan an optional asset for one solution (S32b, ADR-0005). One row per solution and
    asset, flipped in place: the audit trail keeps the history, and nothing here is deleted."""

    __tablename__ = "solution_optional_assets"
    __table_args__ = (
        UniqueConstraint(
            "solution_id", "asset_key", name="uq_solution_optional_assets_solution_id_asset_key"
        ),
    )

    solution_id: Mapped[str] = mapped_column(ForeignKey("solutions.id"))
    asset_key: Mapped[str] = mapped_column(String(100))  # a key the tier lists as optional when it is set
    opted_in: Mapped[bool] = mapped_column(Boolean)
    set_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


class ContextSource(IdMixin, Base):
    __tablename__ = "context_sources"
    # `seq` is assigned once per solution and never reused: a removed source keeps its row and its number.
    __table_args__ = (UniqueConstraint("solution_id", "seq", name="uq_context_sources_solution_id_seq"),)

    solution_id: Mapped[str] = mapped_column(ForeignKey("solutions.id"))
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # note | document | aha_file | profile
    label: Mapped[str] = mapped_column(String(200))
    blob_key: Mapped[str | None] = mapped_column(String(255), default=None)  # the stored file (S21)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    # NULL is the system: the competitor profile source made while a background job builds a snapshot.
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    removed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    removed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), default=None)
    # The Aha! import that wrote this source (S17c); NULL for a note, a document or the profile.
    import_id: Mapped[str | None] = mapped_column(ForeignKey("aha_imports.id"), default=None, index=True)


class Fact(IdMixin, Base):
    __tablename__ = "facts"
    __table_args__ = (UniqueConstraint("solution_id", "keypath", name="uq_facts_solution_id_keypath"),)

    solution_id: Mapped[str] = mapped_column(ForeignKey("solutions.id"))
    keypath: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class FactVersion(IdMixin, Base):
    __tablename__ = "fact_versions"
    __table_args__ = (
        UniqueConstraint("fact_id", "version", name="uq_fact_versions_fact_id_version"),
        Index("ix_fact_versions_source_id", "source_id"),
    )

    fact_id: Mapped[str] = mapped_column(ForeignKey("facts.id"))
    version: Mapped[int] = mapped_column(Integer)
    source_id: Mapped[str] = mapped_column(ForeignKey("context_sources.id"))
    label: Mapped[str] = mapped_column(String(300))
    value: Mapped[str] = mapped_column(Text)
    value_hash: Mapped[str] = mapped_column(String(64))
    context_key: Mapped[str | None] = mapped_column(String(100), default=None)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)
    # A tombstone (S17c): the import found the fact gone from the row. Its value is empty and a fact whose
    # current version is one is not current. The earlier versions stay.
    retired: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # The version this one replaced **as a reader saw it** when it was written: the highest version whose
    # source was not removed then (NULL when there was none). It is not always `version - 1`, because a
    # removed source's version is skipped. An import's change report reads it, so it says what the writer did.
    replaces_version: Mapped[int | None] = mapped_column(Integer, default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ContextSnapshot(IdMixin, Base):
    __tablename__ = "context_snapshots"
    __table_args__ = (
        UniqueConstraint("solution_id", "content_hash", name="uq_context_snapshots_solution_id_content_hash"),
    )

    solution_id: Mapped[str] = mapped_column(ForeignKey("solutions.id"))
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SnapshotFact(Base):
    __tablename__ = "snapshot_facts"

    snapshot_id: Mapped[str] = mapped_column(ForeignKey("context_snapshots.id"), primary_key=True)
    fact_version_id: Mapped[str] = mapped_column(ForeignKey("fact_versions.id"), primary_key=True)
