"""``llm_calls``: one row per call to a model, with token counts and never any text (ADR-0007).

Append-only by convention: nothing updates or deletes a row, so like ``audit_events`` it has ``created_at``
and no ``updated_at``. ``job_id`` is the job that made the call (a foreign key since S32).
"""

from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from gtm_studio.db.base import Base, IdMixin, UTCDateTime, utcnow


class LlmCall(IdMixin, Base):
    __tablename__ = "llm_calls"
    __table_args__ = (Index("ix_llm_calls_created_at", "created_at"),)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # NULL when no signed-in person made the call (a background job without a user).
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), default=None)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), default=None)
    purpose: Mapped[str] = mapped_column(String(100))  # an asset type key, 'smoke' or 'tier'
    route: Mapped[str] = mapped_column(String(50))  # a route name from config/models.yaml
    model: Mapped[str] = mapped_column(String(200))  # the model the provider says answered
    status: Mapped[str] = mapped_column(String(20))  # ok | refusal | truncated | error
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cache_read_tokens: Mapped[int] = mapped_column(Integer)
    cache_write_tokens: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    provider_request_id: Mapped[str | None] = mapped_column(String(100), default=None)
    prompt_hash: Mapped[str] = mapped_column(String(64))  # sha256 of the prompt: the text is never stored
    catalog_version: Mapped[str | None] = mapped_column(String(32), default=None)
