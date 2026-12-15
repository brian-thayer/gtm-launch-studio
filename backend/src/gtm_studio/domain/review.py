"""Review of one draft version: its state, the decisions that move it, and who may decide (S36, ADR-0010).

Pure: no IO, no framework. A version starts ``ready_for_review``. A person who holds one of the asset's
approver roles approves it or asks for changes (a comment is required), and can reopen an approval (a comment
is required). Nothing else moves a version: a version that has had changes requested stays that way, and the
next draft is a new version that starts again. An approval belongs to one version and never carries over.

Code decides, not a model (invariant 1). Who may decide is ``domain.identity.can_approve`` over
``Catalog.approver_roles_for``: ``admin`` is never enough (invariant 4).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.errors import ConflictError, InvalidInputError
from gtm_studio.domain.identity import Actor, can_approve

COMMENT_MAX_CHARS = 2000


class ReviewState(StrEnum):
    """Where one draft version stands with its reviewers. The stored and sent value is the plain string."""

    READY_FOR_REVIEW = "ready_for_review"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"


class Decision(StrEnum):
    """What a reviewer does. ``keep_current`` (S37) is not a move: it leaves the state as it is and records
    that the person accepted the draft against today's facts (``ReviewRecord.baseline_snapshot_id``)."""

    APPROVE = "approve"
    REQUEST_CHANGES = "request_changes"
    REOPEN = "reopen"
    KEEP_CURRENT = "keep_current"


INITIAL_STATE = ReviewState.READY_FOR_REVIEW
"""A new version always starts here, whatever happened to the version before it."""

STATE_LABELS: Mapping[ReviewState, str] = {
    ReviewState.READY_FOR_REVIEW: "Ready for review",
    ReviewState.APPROVED: "Approved",
    ReviewState.CHANGES_REQUESTED: "Changes requested",
}
"""Sentence case, as every label in the UI (``docs/ux-content-rules.md``). One entry per state."""

TRANSITIONS: Mapping[tuple[ReviewState, Decision], ReviewState] = {
    (ReviewState.READY_FOR_REVIEW, Decision.APPROVE): ReviewState.APPROVED,
    (ReviewState.READY_FOR_REVIEW, Decision.REQUEST_CHANGES): ReviewState.CHANGES_REQUESTED,
    (ReviewState.APPROVED, Decision.REOPEN): ReviewState.READY_FOR_REVIEW,
}
"""The only legal moves. Anything else is a ``ConflictError`` (409)."""

STATE_DECISIONS: frozenset[Decision] = frozenset(decision for _, decision in TRANSITIONS)
"""The decisions that move a version between states. ``keep_current`` is not one of them: a version's state
is the result of its latest state decision, and a keep does not change it."""

COMMENT_REQUIRED: frozenset[Decision] = frozenset(
    {Decision.REQUEST_CHANGES, Decision.REOPEN, Decision.KEEP_CURRENT}
)

_NEEDS: Mapping[Decision, str] = {
    Decision.APPROVE: "Only a draft that is ready for review can be approved.",
    Decision.REQUEST_CHANGES: "Only a draft that is ready for review can have changes requested.",
    Decision.REOPEN: "Only an approved draft can be reopened.",
}
_COMMENT_PROMPT: Mapping[Decision, str] = {
    Decision.REQUEST_CHANGES: "Say what needs to change.",
    Decision.REOPEN: "Say why you are reopening this approval.",
    Decision.KEEP_CURRENT: "Say why the draft is still right.",
}

DECISIONS_OPEN_TO_A_REVIEWER: frozenset[ReviewState] = frozenset(
    {ReviewState.READY_FOR_REVIEW, ReviewState.APPROVED}
)
"""The states a reviewer can still act on: approve or ask for changes, or reopen. A draft that has had
changes requested waits for a new version."""


def apply(state: ReviewState, decision: Decision) -> ReviewState:
    """The state after ``decision``. ``ConflictError`` (409) when the table has no such move. A
    ``keep_current`` is allowed from any state and leaves it as it is."""
    if decision is Decision.KEEP_CURRENT:
        return state
    try:
        return TRANSITIONS[(state, decision)]
    except KeyError:
        raise ConflictError(f"{_NEEDS[decision]} This one is {STATE_LABELS[state].lower()}.") from None


def state_after(decision: Decision) -> ReviewState:
    """The state a version is in right after ``decision``, whatever it was in before: each state decision has
    one result in ``TRANSITIONS``. What a batch read uses: the latest state decision alone gives the state.
    ``ValueError`` for ``keep_current``, which has none (it leaves the state as it was)."""
    if decision not in STATE_DECISIONS:
        raise ValueError(f"{decision.value} does not set a state")
    return next(to for (_, made), to in TRANSITIONS.items() if made is decision)


def state_of(decisions: Iterable[Decision]) -> ReviewState:
    """The state of a version after these decisions, oldest first. Raises ``ConflictError`` on a history that
    breaks the table (a stored history never does: ``ReviewService`` checks each move)."""
    state = INITIAL_STATE
    for decision in decisions:
        state = apply(state, decision)
    return state


def clean_comment(decision: Decision, comment: str | None) -> str:
    """The comment as stored: trimmed, and required for ``COMMENT_REQUIRED`` decisions. ``InvalidInputError``
    (422) when it is missing or over ``COMMENT_MAX_CHARS``."""
    text = (comment or "").strip()
    if decision in COMMENT_REQUIRED and not text:
        raise InvalidInputError(_COMMENT_PROMPT[decision])
    if len(text) > COMMENT_MAX_CHARS:
        raise InvalidInputError(f"Keep the comment under {COMMENT_MAX_CHARS:,} characters.")
    return text


@dataclass(frozen=True)
class ReviewRecord:
    """One stored decision. ``seq`` orders the decisions on one version (1, 2, ...): the clock can tie, so the
    order is never read from ``at``. ``version`` is the draft's number within its asset."""

    id: str
    asset_version_id: str
    version: int
    seq: int
    decision: Decision
    comment: str
    reviewer_user_id: str
    at: datetime
    baseline_snapshot_id: str | None = (
        None  # set on a ``keep_current``: the facts the person accepted it against
    )
    baseline_tier_key: str | None = None  # ... and the tier they accepted it for

    @property
    def state(self) -> ReviewState:
        """The state this decision left the version in (a state decision only: see ``state_after``)."""
        return state_after(self.decision)


@dataclass(frozen=True)
class PersonRef:
    """A person as a screen names them: who they are and what to call them."""

    id: str
    display_name: str


@dataclass(frozen=True)
class ReviewStamp:
    """What a screen, a file and a manifest say about a version's review: its state and, once someone has
    decided, who and when. ``None`` for the state's decider means no one has: the draft is new."""

    state: ReviewState = INITIAL_STATE
    reviewed_by_user_id: str | None = None
    reviewed_by_name: str | None = None
    reviewed_at: datetime | None = None

    @property
    def reviewed_by(self) -> "PersonRef | None":
        """Who decided last, or None for a draft nobody has decided on."""
        if self.reviewed_by_user_id is None:
            return None
        return PersonRef(self.reviewed_by_user_id, self.reviewed_by_name or "")


@dataclass(frozen=True)
class ReviewerFeedback:
    """What a reviewer asked to change in the previous version of an asset: the next draft's writer reads it
    (S36). ``role_label`` is the role the reviewer acted in, never their name: the writer needs to know whose
    expertise the comment carries, not who they are."""

    role_label: str
    comment: str
    version: int  # the version the comment was about


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def format_date(at: datetime) -> str:
    """``12 Feb 2026``: day month year with no comma (``docs/ux-content-rules.md``), in UTC, whatever the
    machine's locale."""
    return f"{at.day} {_MONTHS[at.month - 1]} {at.year}"


def reviewable_asset_keys(actor: Actor, catalog: Catalog) -> frozenset[str]:
    """The asset types ``actor`` could review: those whose approver roles ``actor`` holds. ``admin`` alone
    gives none (invariant 4)."""
    return frozenset(
        key for key in catalog.asset_types if can_approve(actor, catalog.approver_roles_for(key))
    )


def tier_setter_roles(catalog: Catalog) -> list[str] | None:
    """The roles that may set a solution's tier: the approvers of the asset type that decides it (ADR-0010).
    ``None`` when the catalog has no such asset type, so nobody's role decides it."""
    decider = catalog.tier_decider()
    return None if decider is None else catalog.approver_roles_for(decider.spec.key)


def can_set_tier(actor: Actor, catalog: Catalog) -> bool:
    """Whether ``actor`` may set a tier. With a tier decider that is ``can_approve`` over its approvers, so an
    administrator who holds none of those roles may not. A catalog with no tier decider has nobody to ask, and
    then ``context:write`` (checked by the caller) is all there is."""
    roles = tier_setter_roles(catalog)
    return True if roles is None else can_approve(actor, roles)
