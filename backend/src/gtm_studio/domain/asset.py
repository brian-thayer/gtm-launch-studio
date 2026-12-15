"""Stored drafts: an asset is one asset type for one solution, and each draft of it is a new, append-only
version (S34, ADR-0007). Pure. A version starts as a draft that nobody has approved; the review state machine
(S36, ``domain/review.py``) moves it to approved or to changes requested, and a file, the manifest and a
screen say so in the words below. Nothing is ever "published"."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from gtm_studio.domain.review import ReviewStamp, ReviewState, format_date

# What a version is called in a file, the manifest and a screen, so the words change in one place. A draft
# nobody has approved keeps the S34 key and words: ``ready_for_review`` is the state, and
# ``draft_not_approved`` is how a file says it.
DRAFT_STATUS = "draft_not_approved"
DRAFT_STATUS_LABEL = "Draft, not approved"
APPROVED_STATUS = "approved"
CHANGES_REQUESTED_STATUS = "changes_requested"
STATUS_LABELS = {
    DRAFT_STATUS: DRAFT_STATUS_LABEL,
    APPROVED_STATUS: "Approved",
    CHANGES_REQUESTED_STATUS: "Changes requested",
}
_STATUS_OF_STATE = {
    ReviewState.READY_FOR_REVIEW: DRAFT_STATUS,
    ReviewState.APPROVED: APPROVED_STATUS,
    ReviewState.CHANGES_REQUESTED: CHANGES_REQUESTED_STATUS,
}


def status_of(stamp: ReviewStamp | None) -> str:
    """The status key a file or manifest carries for a version with this review: ``draft_not_approved``,
    ``approved`` or ``changes_requested``. No stamp is a draft nobody has reviewed."""
    return _STATUS_OF_STATE[stamp.state if stamp else ReviewState.READY_FOR_REVIEW]


def status_label_of(stamp: ReviewStamp | None) -> str:
    """The words for it. Only an approval names a person: "Approved by Priya Marketing, 12 Feb 2026". An
    approval that lacks the person or the date (it never does when it is stored) says only "Approved"."""
    status = status_of(stamp)
    if stamp is None or status != APPROVED_STATUS:
        return STATUS_LABELS[status]
    if stamp.reviewed_by_name and stamp.reviewed_at:
        return f"{STATUS_LABELS[status]} by {stamp.reviewed_by_name}, {format_date(stamp.reviewed_at)}"
    return STATUS_LABELS[status]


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
