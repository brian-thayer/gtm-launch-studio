"""``asset_reviews``: the append-only record of every review decision on a draft version (S36, ADR-0010).

A row is one decision by one person: approve, request changes or reopen. A version's state is the result of
its last decision (``domain/review.py``). Rows are only inserted: the migration adds SQLite triggers that
reject UPDATE and DELETE (Postgres uses ``REVOKE``, ``docs/hosting.md``), like ``audit_events``. ``seq``
orders one version's decisions (1, 2, ...) because the clock can tie, and its unique key makes two reviewers
deciding at the same moment a clash instead of two answers. The key's index also serves reads by version.
"""

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from gtm_studio.db.base import Base, IdMixin, UTCDateTime, utcnow


class AssetReview(IdMixin, Base):
    __tablename__ = "asset_reviews"
    __table_args__ = (
        UniqueConstraint("asset_version_id", "seq", name="uq_asset_reviews_asset_version_id_seq"),
    )

    asset_version_id: Mapped[str] = mapped_column(ForeignKey("asset_versions.id"))
    seq: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(30))  # 'approve', 'request_changes', 'reopen'
    comment: Mapped[str] = mapped_column(Text, default="")
    reviewer_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
