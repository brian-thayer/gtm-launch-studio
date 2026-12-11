"""``assets`` and ``asset_versions``: one row per (solution, asset type), and one append-only row per draft
(S34, ADR-0007). A version is never updated: regenerating adds version n+1. There is no status column,
because every V1 version is a draft (approval arrives in S36)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from gtm_studio.db.base import Base, IdMixin, UTCDateTime, utcnow


class Asset(IdMixin, Base):
    __tablename__ = "assets"
    __table_args__ = (
        UniqueConstraint("solution_id", "asset_type_key", name="uq_assets_solution_id_asset_type_key"),
    )

    solution_id: Mapped[str] = mapped_column(ForeignKey("solutions.id"))
    asset_type_key: Mapped[str] = mapped_column(String(100))  # a key of the catalog it was drafted from
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AssetVersion(IdMixin, Base):
    __tablename__ = "asset_versions"
    __table_args__ = (UniqueConstraint("asset_id", "version", name="uq_asset_versions_asset_id_version"),)

    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    version: Mapped[int] = mapped_column(Integer)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("context_snapshots.id"))
    snapshot_hash: Mapped[str] = mapped_column(String(64))
    catalog_version_hash: Mapped[str] = mapped_column(String(32))
    tier_key: Mapped[str | None] = mapped_column(String(100), default=None)
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    rendered_md: Mapped[str] = mapped_column(Text)
    manifest: Mapped[list[list[str]]] = mapped_column(JSON)  # [[fact_id, value_hash], ...] of cited facts
    checks: Mapped[dict[str, Any]] = mapped_column(JSON)
    missing_inputs: Mapped[list[str]] = mapped_column(JSON)
    llm_call_id: Mapped[str | None] = mapped_column(ForeignKey("llm_calls.id"), default=None)
    # NULL when the system drafted it (`gtm solution generate`), like an audit event with no actor.
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), default=None)
    # The solution's Aha! identifiers when the draft was written (S17b): provenance, never updated.
    aha_solution_id: Mapped[str | None] = mapped_column(String(100), default=None)
    aha_reference: Mapped[str | None] = mapped_column(String(100), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
