"""Background jobs (S32, ADR-0004, ADR-0007). Pure: no IO, no framework.

V1 has one kind, ``generate_asset``: one job drafts one asset from one snapshot. A job is created by a
person's explicit action and its **idempotency key** says what it is for, so asking twice for the same thing
(same solution, asset, facts, catalog and tier) returns the first job instead of paying for a second draft.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

JobStatus = Literal["queued", "running", "succeeded", "failed"]
GENERATE_ASSET = "generate_asset"
NO_TIER = "-"  # the key's tier part for the asset that decides the tier, drafted before one is set


@dataclass(frozen=True)
class GenerationJobPayload:
    """What a ``generate_asset`` job needs, frozen when it was queued. The worker drafts from exactly this
    snapshot, and refuses the job when the tier or the catalog it was planned with has changed."""

    solution_id: str
    asset_key: str
    snapshot_id: str
    snapshot_hash: str
    tier_key: str | None
    catalog_version_hash: str

    def as_json(self) -> dict[str, Any]:
        return {
            "solution_id": self.solution_id,
            "asset_key": self.asset_key,
            "snapshot_id": self.snapshot_id,
            "snapshot_hash": self.snapshot_hash,
            "tier_key": self.tier_key,
            "catalog_version_hash": self.catalog_version_hash,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "GenerationJobPayload":
        """``KeyError`` or ``TypeError`` for a payload this version of the code did not write."""
        tier_key = data["tier_key"]
        if tier_key is not None and not isinstance(tier_key, str):
            raise TypeError("tier_key must be a string or null")
        return cls(
            solution_id=str(data["solution_id"]),
            asset_key=str(data["asset_key"]),
            snapshot_id=str(data["snapshot_id"]),
            snapshot_hash=str(data["snapshot_hash"]),
            tier_key=tier_key,
            catalog_version_hash=str(data["catalog_version_hash"]),
        )

    @property
    def idempotency_key(self) -> str:
        """``gen:<solution>:<asset>:<snapshot hash>:<catalog hash>:<tier>``. IDs and hashes only."""
        return ":".join(
            (
                "gen",
                self.solution_id,
                self.asset_key,
                self.snapshot_hash,
                self.catalog_version_hash,
                self.tier_key or NO_TIER,
            )
        )


def regenerate_key(base_key: str, earlier_regenerations: int) -> str:
    """The key of an explicit "Regenerate": the base key and a counter of the regenerations before it, so
    each one is new (``<base>:r1``, ``<base>:r2``, ...)."""
    return f"{base_key}:r{earlier_regenerations + 1}"


@dataclass(frozen=True)
class NewJob:
    kind: str
    payload: dict[str, Any]
    idempotency_key: str
    created_by_user_id: str | None
    max_attempts: int = 1  # V1 never retries (S33b)


@dataclass(frozen=True)
class JobView:
    id: str
    kind: str
    payload: dict[str, Any]
    status: JobStatus
    attempts: int
    max_attempts: int
    idempotency_key: str
    progress: dict[str, Any]  # on success: asset_version_id and version
    error: str | None  # a plain message, never prompt or draft text
    created_by_user_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @property
    def solution_id(self) -> str:
        return str(self.payload.get("solution_id", ""))

    @property
    def asset_key(self) -> str:
        return str(self.payload.get("asset_key", ""))
