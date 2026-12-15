"""Request and response models for reviewing a draft (S36, ADR-0010)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm_studio.domain.review import STATE_LABELS, Decision, ReviewState
from gtm_studio.services.reviews import Decided, ReviewEntry


class PersonResponse(BaseModel):
    """A person as a screen names them. Built from a domain value of the same shape."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    display_name: str


class RoleRefResponse(BaseModel):
    """A role as a screen names it: its key and its label ("Product Marketing (PMM)"). The screen shows the
    label and never reads the key to decide anything."""

    model_config = ConfigDict(from_attributes=True)

    key: str
    label: str


class ReviewRequest(BaseModel):
    decision: Literal["approve", "request_changes", "reopen"] = Field(
        description="`approve`, `request_changes` or `reopen`. Keeping a stale draft as it is has its own "
        "route (`keep`)."
    )
    comment: str | None = Field(
        default=None,
        max_length=10_000,
        description="Required for `request_changes` and `reopen`. Stored with the decision, never in the "
        "audit trail.",
    )


class ReviewResultResponse(BaseModel):
    """What a decision did: the version's new state, and who decided and when."""

    state: ReviewState
    label: str = Field(description="The state as a person reads it, in sentence case.")
    decided_by: PersonResponse
    decided_at: datetime

    @classmethod
    def from_decided(cls, done: Decided) -> "ReviewResultResponse":
        return cls(
            state=done.state,
            label=STATE_LABELS[done.state],
            decided_by=PersonResponse(id=done.decided_by_user_id, display_name=done.decided_by_name),
            decided_at=done.decided_at,
        )


class ReviewerResponse(PersonResponse):
    role_labels: list[str]


class ReviewEntryResponse(BaseModel):
    """One decision on one version of an asset."""

    version: int = Field(description="The draft's version number within its asset.")
    decision: Decision
    comment: str
    reviewer: ReviewerResponse
    at: datetime

    @classmethod
    def from_entry(cls, entry: ReviewEntry) -> "ReviewEntryResponse":
        record, reviewer = entry.record, entry.reviewer
        return cls(
            version=record.version,
            decision=record.decision,
            comment=record.comment,
            reviewer=ReviewerResponse(
                id=reviewer.id, display_name=reviewer.display_name, role_labels=list(reviewer.role_labels)
            ),
            at=record.at,
        )
