"""A solution's asset pack: what goes into the download and what is missing from it (S43). Pure values.

``PackService`` gathers them from the stored drafts, the plan and the catalog; ``render.pack`` turns them
into a zip. A pack holds the **latest version of each asset**, each with its own review status (S36): a file
says "Approved by ..." only when that version was approved, and the pack as a whole is approved only when
every file in it is and nothing is missing. Nothing is ever called published.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from gtm_studio.domain.asset import (
    APPROVED_STATUS,
    DRAFT_STATUS,
    STATUS_LABELS,
    AssetVersionView,
    ChecksSummary,
    status_label_of,
    status_of,
)
from gtm_studio.domain.freshness import FreshnessSummary
from gtm_studio.domain.review import ReviewStamp

PackFormats = Literal["primary", "all"]

NOT_DRAFTED = "not drafted yet"
NOT_DEFINED = "no asset type is defined for it yet"
FAMILY_NOT_SUPPORTED = "its output family is not supported yet"
TYPE_DROPPED = "its asset type is no longer in the catalog"


@dataclass(frozen=True)
class PackAsset:
    """One drafted asset: its latest version and what the manifest says about it."""

    asset_key: str
    name: str
    audience: Literal["internal", "external"]
    gate: str | None
    family: str
    formats: tuple[str, ...]  # the spec's formats, the primary one first
    primary_format: str
    max_slides: int | None
    tier_label: str | None  # the label of the tier the draft was written for
    version: AssetVersionView
    checks: ChecksSummary
    freshness: FreshnessSummary  # S37: stale, how severe, and how many cited facts changed (advice only)
    model: str | None  # from ``llm_calls``; None when the draft has no recorded call
    prompt_hash: str | None
    review: ReviewStamp | None = None  # the latest version's review; None is a draft nobody has reviewed

    @property
    def context_changed(self) -> bool:
        """Alias of ``freshness.stale``, kept for one step (S38c removes it)."""
        return self.freshness.stale

    @property
    def status(self) -> str:
        """``draft_not_approved``, ``approved`` or ``changes_requested``."""
        return status_of(self.review)

    @property
    def status_label(self) -> str:
        """The words a file and the manifest use: "Approved by <name>, <date>" for an approval."""
        return status_label_of(self.review)


@dataclass(frozen=True)
class PackMissing:
    """An asset that has no file in the pack, and why: planned but not drafted, not defined or not supported
    yet, or drafted under an asset type the catalog has since dropped."""

    asset_key: str
    name: str
    audience: Literal["internal", "external"] | None
    gate: str | None
    reason: str


@dataclass(frozen=True)
class PackContents:
    solution_id: str
    solution_name: str
    tier_key: str | None
    tier_label: str | None
    catalog_version_hash: str  # of the catalog loaded now
    tier_labels: dict[str, str]  # every tier's label: a draft may have been written for another tier
    generated_at: datetime
    assets: tuple[PackAsset, ...]  # the plan's order for planned assets, then the others by key
    missing: tuple[PackMissing, ...]

    def formats_needed(self, mode: PackFormats) -> frozenset[str]:
        """The file formats ``build_pack`` will try to render: each asset's primary format, or every format
        it lists. The route uses it to load only the files those renderers need (S40c)."""
        if mode == "primary":
            return frozenset(asset.primary_format for asset in self.assets)
        return frozenset(fmt for asset in self.assets for fmt in asset.formats)

    @property
    def status(self) -> str:
        """The pack's own status: ``approved`` only when it holds at least one file, every file is an approved
        version and nothing planned is missing. Anything less is ``draft_not_approved``, so a pack never
        claims more than it holds."""
        whole = bool(self.assets) and not self.missing
        return (
            APPROVED_STATUS
            if whole and all(a.status == APPROVED_STATUS for a in self.assets)
            else DRAFT_STATUS
        )

    @property
    def status_label(self) -> str:
        return STATUS_LABELS[self.status]

    def counts_by_status(self) -> dict[str, int]:
        """How many drafts have each status (only the statuses present, in the order first met)."""
        counts: dict[str, int] = {}
        for asset in self.assets:
            counts[asset.status] = counts.get(asset.status, 0) + 1
        return counts
