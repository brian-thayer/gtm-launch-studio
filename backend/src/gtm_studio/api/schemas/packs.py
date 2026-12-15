"""The asset pack's summary (S43): what the download will hold and what it won't. Each draft counts under its
version's review status (S36): "Draft, not approved", "Changes requested" or "Approved"."""

from typing import Literal

from pydantic import BaseModel

from gtm_studio.domain.asset import STATUS_LABELS
from gtm_studio.domain.pack import PackContents, PackMissing

Audience = Literal["internal", "external"]


class PackStatusCount(BaseModel):
    status: str  # a status key: `draft_not_approved`, `changes_requested` or `approved`
    label: str  # the words to show ("Draft, not approved")
    count: int


class PackMissingResponse(BaseModel):
    asset_key: str
    name: str
    audience: Audience | None
    gate: str | None
    reason: str  # a lowercase fragment: "not drafted yet"

    @classmethod
    def from_missing(cls, missing: PackMissing) -> "PackMissingResponse":
        return cls(
            asset_key=missing.asset_key,
            name=missing.name,
            audience=missing.audience,
            gate=missing.gate,
            reason=missing.reason,
        )


class PackSummaryResponse(BaseModel):
    """What ``GET .../pack`` would hold now: one file per draft in its primary format (or one per format it
    can be made in), and the assets with no file."""

    solution_id: str
    drafts: int
    by_status: list[PackStatusCount]
    missing: list[PackMissingResponse]

    @classmethod
    def from_contents(cls, contents: PackContents) -> "PackSummaryResponse":
        return cls(
            solution_id=contents.solution_id,
            drafts=len(contents.assets),
            by_status=[
                PackStatusCount(status=status, label=STATUS_LABELS.get(status, status), count=count)
                for status, count in contents.counts_by_status().items()
            ],
            missing=[PackMissingResponse.from_missing(missing) for missing in contents.missing],
        )
