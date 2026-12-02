"""Stored drafts: an asset is one asset type for one solution, and each draft of it is a new, append-only
version (S34, ADR-0007). Pure. A version is always a draft: V1 has no approval (S36), so nothing here has a
status to approve."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Asset:
    id: str
    solution_id: str
    asset_type_key: str
    created_at: datetime


@dataclass(frozen=True)
class NewAssetVersion:
    """What the writer stores for one draft. ``manifest`` is ``[[fact_id, value_hash], ...]`` for the facts
    it cited that exist in the snapshot (ADR-0003: what S37 diffs to find a stale draft)."""

    snapshot_id: str
    snapshot_hash: str
    catalog_version_hash: str
    tier_key: str | None
    content: dict[str, Any]
    rendered_md: str
    manifest: list[list[str]]
    checks: dict[str, Any]
    missing_inputs: list[str]
    llm_call_id: str | None
    created_by_user_id: str | None  # None when the system drafted it (`gtm solution generate`)


@dataclass(frozen=True)
class AssetVersionView:
    id: str
    asset_id: str
    solution_id: str
    asset_type_key: str
    version: int  # 1, 2, ... per asset
    snapshot_id: str
    snapshot_hash: str
    catalog_version_hash: str
    tier_key: str | None
    content: dict[str, Any]
    rendered_md: str
    manifest: list[list[str]]
    checks: dict[str, Any]
    missing_inputs: list[str]
    llm_call_id: str | None
    created_by_user_id: str | None
    created_at: datetime
