"""``worker_heartbeats``: one row per worker process, rewritten as it runs (S46e).

Operational state, not data anyone owns: it is not audited and nothing reads it for a decision. The API reads
it only to say whether drafting is mock or real and whether any worker is running. A row is deleted when its
worker stops cleanly, and one that nobody has touched for a day is deleted at the next worker start.
"""

from datetime import datetime

from sqlalchemy import Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from gtm_studio.db.base import Base, IdMixin, TimestampMixin, UTCDateTime


class WorkerHeartbeat(IdMixin, TimestampMixin, Base):
    __tablename__ = "worker_heartbeats"
    __table_args__ = (
        UniqueConstraint("worker_id", name="uq_worker_heartbeats_worker_id"),
        Index("ix_worker_heartbeats_last_seen_at", "last_seen_at"),
    )

    worker_id: Mapped[str] = mapped_column(String(36))  # a fresh UUID for each process start
    provider: Mapped[str] = mapped_column(String(20))  # mock | bedrock
    model_label: Mapped[str | None] = mapped_column(String(200), default=None)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
