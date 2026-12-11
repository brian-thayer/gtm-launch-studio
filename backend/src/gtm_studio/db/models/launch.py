"""Launches, their members and their Aha! name aliases (S16b, ADR-0010).

A launch is archived, never deleted. A membership or an alias is a plain row that is deleted when removed:
the audit trail keeps who did it and when.
"""

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from gtm_studio.db.base import Base, IdMixin, TimestampMixin, UTCDateTime, utcnow


class Launch(IdMixin, TimestampMixin, Base):
    __tablename__ = "launches"

    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    # An ISO date (YYYY-MM-DD) as text: the column types stay portable (see the backend conventions).
    target_date: Mapped[str | None] = mapped_column(String(10), default=None)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    archived_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), default=None)


class LaunchMember(IdMixin, TimestampMixin, Base):
    __tablename__ = "launch_members"
    __table_args__ = (UniqueConstraint("launch_id", "user_id", name="uq_launch_members_launch_id_user_id"),)

    launch_id: Mapped[str] = mapped_column(ForeignKey("launches.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))  # owner | member
    added_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), default=None)


class LaunchAlias(IdMixin, Base):
    __tablename__ = "launch_aliases"
    # One normalised value maps to one launch, so an import never has two answers.
    __table_args__ = (UniqueConstraint("normalized", name="uq_launch_aliases_normalized"),)

    launch_id: Mapped[str] = mapped_column(ForeignKey("launches.id"), index=True)
    aha_value: Mapped[str] = mapped_column(String(200))  # as the person typed it
    normalized: Mapped[str] = mapped_column(String(200))  # ``launch_naming.normalize(aha_value)``
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
