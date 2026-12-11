"""Stored drafts: an asset is one asset type for one solution, and each draft of it is a new, append-only
version (S34, ADR-0007). Pure. A version is always a draft: V1 has no approval (S36), so nothing here has a
status to approve."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

# What every draft is until the approval workflow (S36) exists. Files, the manifest and the screens use these,
# so the words change in one place. Nothing here may call a draft "approved" or "published".
DRAFT_STATUS = "draft_not_approved"
DRAFT_STATUS_LABEL = "Draft, not approved"
STATUS_LABELS = {DRAFT_STATUS: DRAFT_STATUS_LABEL}  # S36 adds the others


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
    aha_solution_id: str | None = None  # the solution's Aha! identifiers, copied when it was drafted
    aha_reference: str | None = None


@dataclass(frozen=True)
class ChecksSummary:
    """The counts a list shows from a version's stored ``checks`` (the viewer reads the full JSON)."""

    grounding_ok: bool
    unknown_ids: int
    uncited_claims: int
    brand_hard: int
    brand_soft: int
    tier_ok: bool | None  # only a tier recommendation has a tier check


def summarize_checks(checks: dict[str, Any]) -> ChecksSummary:
    """Every S34 draft has a grounding and a brand check. A version stored without one is read as not
    grounded (nothing proved it), so a list never fails on it."""
    grounding: dict[str, Any] = checks.get("grounding") or {}
    brand: dict[str, Any] = checks.get("brand") or {}
    tier: dict[str, Any] | None = checks.get("tier")
    return ChecksSummary(
        grounding_ok=bool(grounding.get("ok", False)),
        unknown_ids=_count(grounding, "unknown_ids"),
        uncited_claims=_count(grounding, "uncited_claims"),
        brand_hard=_count(brand, "hard"),
        brand_soft=_count(brand, "soft"),
        tier_ok=None if tier is None else bool(tier.get("ok", False)),
    )


def _count(section: dict[str, Any], key: str) -> int:
    items: list[Any] = section.get(key) or []
    return len(items)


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
    aha_solution_id: str | None = None
    aha_reference: str | None = None
