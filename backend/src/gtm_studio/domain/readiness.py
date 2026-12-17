"""What a launch's board shows: one status per planned asset of each solution, the counts over them, and which
assets a launch's members could approve (S32c, ADR-0010). Pure: no IO, no framework.

A **cell** is the status of one (solution, asset) pair, derived from three facts and nothing else: whether the
planner can draft the asset, whether a draft exists, and what the newest drafting job is doing. Code decides,
not a model (invariant 1). A draft's status is its review state (S36: ready for review, changes requested,
approved). A draft that is **stale** (S37: what it was written from changed in a way that touches it, and
nobody kept it) shows as ``needs_update``, or ``approved_needs_update`` when it was approved; the cell also
says how severe, whether a person chose to wait, since when and who made the latest change. A kept draft is
not stale. ``STATUS_LABELS`` and ``STATUS_ORDER`` are the only places that list the statuses, so the counts,
the board and the labels follow.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.freshness import Severity
from gtm_studio.domain.jobs import JobStatus
from gtm_studio.domain.planner import PlanItem
from gtm_studio.domain.review import DECISIONS_OPEN_TO_A_REVIEWER, ReviewRecord, ReviewState


class CellStatus(StrEnum):
    """Where one asset of one solution stands. The stored and sent value is the plain string."""

    NOT_AVAILABLE = "not_available"  # in the plan, but it can't be drafted yet (no asset type, no schema)
    TO_DRAFT = "to_draft"  # can be drafted, and nothing has been
    DRAFTING = "drafting"  # a job is queued or running
    DRAFT_FAILED = "draft_failed"  # the newest job failed and there is no draft to fall back on
    READY_FOR_REVIEW = "ready_for_review"  # a draft exists and nobody has decided on it (or it was reopened)
    CHANGES_REQUESTED = "changes_requested"  # a reviewer sent the newest draft back: it waits for a redraft
    APPROVED = "approved"  # a reviewer approved the newest draft
    NEEDS_UPDATE = (
        "needs_update"  # a draft nobody has approved, and what it was written from has changed (S37)
    )
    APPROVED_NEEDS_UPDATE = "approved_needs_update"  # an approved draft whose source facts have changed (S37)


STATUS_LABELS: Mapping[CellStatus, str] = {
    CellStatus.NOT_AVAILABLE: "Not available",
    CellStatus.TO_DRAFT: "To draft",
    CellStatus.DRAFTING: "Drafting",
    CellStatus.DRAFT_FAILED: "Draft failed",
    CellStatus.READY_FOR_REVIEW: "Ready for review",
    CellStatus.CHANGES_REQUESTED: "Changes requested",
    CellStatus.APPROVED: "Approved",
    CellStatus.NEEDS_UPDATE: "Needs update",
    CellStatus.APPROVED_NEEDS_UPDATE: "Approved, needs update",
}
"""Sentence case, as every label in the UI (``docs/ux-content-rules.md``). One entry per ``CellStatus``."""

STATUS_ORDER: tuple[CellStatus, ...] = tuple(CellStatus)
"""The order counts are listed in: the order of the enum, which is the order of the work."""

DONE_STATUSES: frozenset[CellStatus] = frozenset({CellStatus.APPROVED})
"""The statuses that count as done: approved **and current**. An approved draft that went stale is
``approved_needs_update`` and is not done until it is updated or kept."""

_STALE_OF: Mapping[CellStatus, CellStatus] = {
    CellStatus.READY_FOR_REVIEW: CellStatus.NEEDS_UPDATE,
    CellStatus.APPROVED: CellStatus.APPROVED_NEEDS_UPDATE,
}
"""A stale draft's status, by the status its review would give it. ``changes_requested`` stays as it is: the
reviewer already asked for a redraft."""

_STATUS_OF_REVIEW: Mapping[ReviewState, CellStatus] = {
    ReviewState.READY_FOR_REVIEW: CellStatus.READY_FOR_REVIEW,
    ReviewState.CHANGES_REQUESTED: CellStatus.CHANGES_REQUESTED,
    ReviewState.APPROVED: CellStatus.APPROVED,
}

_NOT_DRAFTABLE = frozenset({CellStatus.NOT_AVAILABLE})
_REVIEWABLE_STATUSES = frozenset(
    status
    for state in DECISIONS_OPEN_TO_A_REVIEWER
    for status in (_STATUS_OF_REVIEW[state], _STALE_OF[_STATUS_OF_REVIEW[state]])
)
_IN_FLIGHT: frozenset[JobStatus] = frozenset({"queued", "running"})


@dataclass(frozen=True)
class VersionInfo:
    """The newest draft of one asset, without its content: what a cell says about who drafted it and when."""

    solution_id: str
    asset_key: str
    version_id: str
    version: int
    drafted_by_user_id: str | None  # None when the system drafted it (the command line)
    drafted_at: datetime
    # What freshness (S37) measures the draft by, without loading its content: the snapshot it was written
    # from, the tier it was written for and the facts it cited as ``(fact ID, value hash)`` pairs.
    snapshot_id: str = ""
    tier_key: str | None = None
    manifest: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class StaleInfo:
    """What a cell says about a stale draft (S37). ``deferred`` is true while a person's choice to wait
    holds."""

    severity: Severity
    deferred: bool
    stale_since: datetime | None
    last_change_by_user_id: str | None


@dataclass(frozen=True)
class JobInfo:
    """The newest drafting job of one asset."""

    status: JobStatus


@dataclass(frozen=True)
class Cell:
    """The status of one asset of one solution, with the draft and job it was read from."""

    asset_key: str
    status: CellStatus
    version: int | None = None
    version_id: str | None = None
    job_status: JobStatus | None = None
    drafted_by_user_id: str | None = None
    drafted_at: datetime | None = None
    reviewed_by_user_id: str | None = None  # who made the newest draft's latest decision, once someone has
    reviewed_at: datetime | None = None
    severity: Severity | None = None  # set when the draft is stale (S37), whatever its status says
    deferred: bool = False
    stale_since: datetime | None = None
    last_change_by_user_id: str | None = None

    @property
    def label(self) -> str:
        return STATUS_LABELS[self.status]


def can_review(cell: Cell, reviewable: Collection[str]) -> bool:
    """Whether a person who can review ``reviewable`` asset types has a decision open on this cell: the
    asset is theirs and the newest draft is ready for review (approve, ask for changes) or approved (reopen).
    Not while a redraft is being made, and not once changes were requested (the next draft starts again)."""
    return cell.status in _REVIEWABLE_STATUSES and cell.asset_key in reviewable


def cell_status(
    item: PlanItem,
    latest: VersionInfo | None,
    job: JobInfo | None,
    review: ReviewRecord | None = None,
    stale: StaleInfo | None = None,
) -> Cell:
    """The cell for one plan item. In order:

    1. An item the planner can't draft (its asset type or output family isn't there yet) is ``not_available``.
    2. A job that is queued or running is ``drafting``, even when an older draft exists (a redraft is coming).
    3. A draft has the status of its review: ``ready_for_review`` until someone decides, then ``approved``,
       ``changes_requested`` or, after a reopen, ``ready_for_review`` again. ``review`` is the newest decision
       on the newest draft. A failed redraft doesn't take that away: the earlier draft is still there, and
       ``job_status`` says the newest job failed.
    4. A failed job with no draft is ``draft_failed``.
    5. Anything else is ``to_draft``.

    ``stale`` (S37) is the freshness of the newest draft when it is stale and not kept. It turns
    ``ready_for_review`` into ``needs_update`` and ``approved`` into ``approved_needs_update``, and the cell
    carries its severity, deferral, date and the person behind the latest change whatever the status.
    """
    job_status = job.status if job is not None else None
    if item.status != "plannable":
        status = CellStatus.NOT_AVAILABLE
    elif job_status in _IN_FLIGHT:
        status = CellStatus.DRAFTING
    elif latest is not None:
        status = _STATUS_OF_REVIEW[review.state] if review is not None else CellStatus.READY_FOR_REVIEW
        if stale is not None:
            status = _STALE_OF.get(status, status)
    elif job_status == "failed":
        status = CellStatus.DRAFT_FAILED
    else:
        status = CellStatus.TO_DRAFT
    return Cell(
        asset_key=item.asset_key,
        status=status,
        version=latest.version if latest else None,
        version_id=latest.version_id if latest else None,
        job_status=job_status,
        drafted_by_user_id=latest.drafted_by_user_id if latest else None,
        drafted_at=latest.drafted_at if latest else None,
        reviewed_by_user_id=review.reviewer_user_id if latest and review else None,
        reviewed_at=review.at if latest and review else None,
        severity=stale.severity if latest and stale else None,
        deferred=stale.deferred if latest and stale else False,
        stale_since=stale.stale_since if latest and stale else None,
        last_change_by_user_id=stale.last_change_by_user_id if latest and stale else None,
    )


@dataclass(frozen=True)
class StatusCount:
    status: CellStatus
    count: int

    @property
    def label(self) -> str:
        return STATUS_LABELS[self.status]


@dataclass(frozen=True)
class Readiness:
    """The counts over a set of cells. ``plannable`` is every cell that can be drafted and reviewed (all but
    ``not_available``); ``done`` is the cells at a ``DONE_STATUSES`` status; ``percent_done`` is the whole
    percent of ``plannable`` that is done (0 when nothing is plannable). ``counts_by_status`` lists every
    status, zero counts included, so a legend never changes shape. ``ready_for_my_review`` is the cells that
    are ready for review and that the person asking could review (0 when no reviewable assets were given)."""

    counts_by_status: tuple[StatusCount, ...]
    plannable: int
    done: int
    percent_done: int
    ready_for_my_review: int = 0

    @classmethod
    def empty(cls) -> "Readiness":
        return summarize(())


def summarize(cells: Iterable[Cell], reviewable: Collection[str] = frozenset()) -> Readiness:
    """The counts over ``cells``. ``reviewable`` is the asset types the reader could review
    (``domain.review.reviewable_asset_keys``): it only feeds ``ready_for_my_review``."""
    counts = dict.fromkeys(STATUS_ORDER, 0)
    mine = 0
    for cell in cells:
        counts[cell.status] += 1
        if cell.status is CellStatus.READY_FOR_REVIEW and cell.asset_key in reviewable:
            mine += 1
    plannable = sum(count for status, count in counts.items() if status not in _NOT_DRAFTABLE)
    done = sum(count for status, count in counts.items() if status in DONE_STATUSES)
    percent = round(100 * done / plannable) if plannable else 0
    return Readiness(
        counts_by_status=tuple(StatusCount(status, counts[status]) for status in STATUS_ORDER),
        plannable=plannable,
        done=done,
        percent_done=percent,
        ready_for_my_review=mine,
    )


@dataclass(frozen=True)
class RoleRef:
    key: str
    label: str


@dataclass(frozen=True)
class Column:
    """One asset on the board: every solution whose plan has it shares the column. ``approver_roles`` is who
    may approve it (its own override, else its gate's roles), each with the label a person reads; it is empty
    for an asset type that is not defined yet. ``primary_format`` is the file it is meant to be (the key; the
    API names it from the format table, S46b)."""

    asset_key: str
    name: str
    audience: Literal["internal", "external"] | None
    gate: str | None
    foundation: bool
    approver_roles: tuple[RoleRef, ...] = ()
    primary_format: str | None = None

    @classmethod
    def of(cls, item: PlanItem, approver_roles: tuple[RoleRef, ...] = ()) -> "Column":
        return cls(
            item.asset_key,
            item.name,
            item.audience,
            item.gate,
            item.foundation,
            approver_roles,
            item.primary_format,
        )


NO_TIER_LABEL = "No tier set"
"""What a person reads for the solutions with no tier (or one the catalog no longer has)."""


@dataclass(frozen=True)
class TierSummary:
    """The counts over the cells of the solutions at one tier (``tier_key`` None: no tier set)."""

    tier_key: str | None
    tier_label: str
    solutions: int
    readiness: Readiness


@dataclass(frozen=True)
class RoleSummary:
    """The counts over the cells of the assets one approver role may approve."""

    role: RoleRef
    readiness: Readiness


def summarize_by_tier(
    solution_tiers: Iterable[tuple[str, str | None]],
    tiers: Iterable[tuple[str, str]],
    cells: Iterable[tuple[str, Cell]],
    reviewable: Collection[str] = frozenset(),
) -> tuple[TierSummary, ...]:
    """The counts over each tier's cells, for the board's summary. ``solution_tiers`` is every solution's
    ``(solution ID, tier key or None)``; ``tiers`` is the catalog's ``(key, label)`` in the order to list
    them; ``cells`` is every ``(solution ID, cell)``.

    Only tiers that have a solution are listed, in the order of ``tiers``, then "no tier set" last (a tier the
    catalog no longer has counts as none: it has no plan). Every solution is in exactly one group, so the
    groups add up to the launch's own counts."""
    labels = dict(tiers)
    group_of = {
        solution_id: (tier_key if tier_key in labels else None) for solution_id, tier_key in solution_tiers
    }
    solutions: dict[str | None, int] = {}
    grouped: dict[str | None, list[Cell]] = {}
    for group in group_of.values():
        solutions[group] = solutions.get(group, 0) + 1
    for solution_id, cell in cells:
        if solution_id in group_of:
            grouped.setdefault(group_of[solution_id], []).append(cell)
    order: list[str | None] = [key for key in labels if key in solutions]
    if None in solutions:
        order.append(None)
    return tuple(
        TierSummary(
            key,
            labels[key] if key is not None else NO_TIER_LABEL,
            solutions[key],
            summarize(grouped.get(key, ()), reviewable),
        )
        for key in order
    )


def summarize_by_role(
    columns: Iterable[Column], cells: Iterable[Cell], reviewable: Collection[str] = frozenset()
) -> tuple[RoleSummary, ...]:
    """The counts over each approver role's cells: the cells of the columns that list the role in
    ``approver_roles``, roles in the order the columns first name them. **A cell that two roles may approve
    counts under each**, so the rows can add up to more than the launch's total. A column nobody approves (an
    asset type that is not defined yet) is in no row."""
    roles: dict[str, RoleRef] = {}
    roles_of: dict[str, list[str]] = {}
    for column in columns:
        for role in column.approver_roles:
            roles.setdefault(role.key, role)
            roles_of.setdefault(column.asset_key, []).append(role.key)
    grouped: dict[str, list[Cell]] = {key: [] for key in roles}
    for cell in cells:
        for key in roles_of.get(cell.asset_key, ()):
            grouped[key].append(cell)
    return tuple(RoleSummary(roles[key], summarize(grouped[key], reviewable)) for key in roles)


def asset_order(catalog: Catalog) -> list[str]:
    """Every asset key in catalog order, for the board's columns: the tier x gate matrix first (tiers by rank,
    gates in gate order, keys sorted inside a gate), then the defined assets the matrix leaves out (optional
    and triggered ones) by gate order then key, then keys with no asset type, sorted."""
    order: list[str] = []
    seen: set[str] = set()

    def add(keys: Iterable[str]) -> None:
        for key in keys:
            if key not in seen:
                seen.add(key)
                order.append(key)

    for gates in catalog.matrix().values():
        for keys in gates.values():
            add(keys)
    for gate in catalog.gates_in_order():
        add(sorted(key for key, asset in catalog.asset_types.items() if asset.spec.gate == gate.key))
    add(sorted(catalog.asset_types))
    add(sorted(catalog.undefined_asset_keys()))
    return order


def board_columns(
    catalog: Catalog,
    plans: Iterable[Iterable[PlanItem]],
    role_labels: Mapping[str, str] | None = None,
) -> list[Column]:
    """The union of the planned items of every solution, in catalog order with the foundation asset first (as
    in each plan). An asset in some plan with a key the catalog doesn't know sorts last, by key.

    Each column lists who may approve it (``Catalog.approver_roles_for``, empty for an asset type the catalog
    doesn't define). ``role_labels`` maps a role key to the label a person reads; a role with no label shows
    its key."""
    labels = role_labels or {}
    by_key: dict[str, PlanItem] = {}
    for items in plans:
        for item in items:
            by_key.setdefault(item.asset_key, item)
    position = {key: index for index, key in enumerate(asset_order(catalog))}
    ordered = sorted(
        by_key.values(),
        key=lambda item: (not item.foundation, position.get(item.asset_key, len(position)), item.asset_key),
    )
    return [
        Column.of(
            item,
            tuple(
                RoleRef(role, labels.get(role, role))
                for role in (
                    catalog.approver_roles_for(item.asset_key)
                    if item.asset_key in catalog.asset_types
                    else ()
                )
            ),
        )
        for item in ordered
    ]


@dataclass(frozen=True)
class Coverage:
    """Who may approve one asset (its own override, else its gate's approver roles) and whether any member of
    the launch holds one of those roles. An asset nobody in the launch can approve is a gap to fill before
    review starts, not an error."""

    asset_key: str
    roles: tuple[str, ...]
    covered: bool


def approver_coverage(
    asset_keys: Iterable[str], catalog: Catalog, member_roles: Collection[str]
) -> list[Coverage]:
    """One entry per defined asset in ``asset_keys`` (a key with no asset type has no approver and is left
    out). ``member_roles`` is every role key any member of the launch holds. An admin holds ``admin``, which
    is never an approver role, so an admin member covers nothing (invariant 4)."""
    held = set(member_roles)
    coverage: list[Coverage] = []
    for key in asset_keys:
        if key not in catalog.asset_types:
            continue
        roles = tuple(catalog.approver_roles_for(key))
        coverage.append(Coverage(key, roles, any(role in held for role in roles)))
    return coverage
