"""What a launch's board shows: one status per planned asset of each solution, the counts over them, and which
assets a launch's members could approve (S32c, ADR-0010). Pure: no IO, no framework.

A **cell** is the status of one (solution, asset) pair, derived from three facts and nothing else: whether the
planner can draft the asset, whether a draft exists, and what the newest drafting job is doing. Code decides,
not a model (invariant 1). The statuses a review state machine adds (approved, changes requested, S36) and the
freshness ones (needs update, S37) are new ``CellStatus`` members plus a label each: ``STATUS_LABELS`` and
``STATUS_ORDER`` are the only places that list them, so the counts, the board and the labels follow.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.jobs import JobStatus
from gtm_studio.domain.planner import PlanItem


class CellStatus(StrEnum):
    """Where one asset of one solution stands. The stored and sent value is the plain string."""

    NOT_AVAILABLE = "not_available"  # in the plan, but it can't be drafted yet (no asset type, no schema)
    TO_DRAFT = "to_draft"  # can be drafted, and nothing has been
    DRAFTING = "drafting"  # a job is queued or running
    DRAFT_FAILED = "draft_failed"  # the newest job failed and there is no draft to fall back on
    READY_FOR_REVIEW = "ready_for_review"  # a draft exists (S36 adds the review states that follow)


STATUS_LABELS: Mapping[CellStatus, str] = {
    CellStatus.NOT_AVAILABLE: "Not available",
    CellStatus.TO_DRAFT: "To draft",
    CellStatus.DRAFTING: "Drafting",
    CellStatus.DRAFT_FAILED: "Draft failed",
    CellStatus.READY_FOR_REVIEW: "Ready for review",
}
"""Sentence case, as every label in the UI (``docs/ux-content-rules.md``). One entry per ``CellStatus``."""

STATUS_ORDER: tuple[CellStatus, ...] = tuple(CellStatus)
"""The order counts are listed in: the order of the enum, which is the order of the work."""

DONE_STATUSES: frozenset[CellStatus] = frozenset()
"""The statuses that count as done: approved and current. None until the approval workflow (S36)."""

_NOT_DRAFTABLE = frozenset({CellStatus.NOT_AVAILABLE})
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

    @property
    def label(self) -> str:
        return STATUS_LABELS[self.status]


def cell_status(item: PlanItem, latest: VersionInfo | None, job: JobInfo | None) -> Cell:
    """The cell for one plan item. In order:

    1. An item the planner can't draft (its asset type or output family isn't there yet) is ``not_available``.
    2. A job that is queued or running is ``drafting``, even when an older draft exists (a redraft is coming).
    3. A draft is ``ready_for_review``. A failed redraft doesn't take that away: the earlier draft is still
       there, and ``job_status`` says the newest job failed.
    4. A failed job with no draft is ``draft_failed``.
    5. Anything else is ``to_draft``.
    """
    job_status = job.status if job is not None else None
    if item.status != "plannable":
        status = CellStatus.NOT_AVAILABLE
    elif job_status in _IN_FLIGHT:
        status = CellStatus.DRAFTING
    elif latest is not None:
        status = CellStatus.READY_FOR_REVIEW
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
    status, zero counts included, so a legend never changes shape."""

    counts_by_status: tuple[StatusCount, ...]
    plannable: int
    done: int
    percent_done: int

    @classmethod
    def empty(cls) -> "Readiness":
        return summarize(())


def summarize(cells: Iterable[Cell]) -> Readiness:
    counts = dict.fromkeys(STATUS_ORDER, 0)
    for cell in cells:
        counts[cell.status] += 1
    plannable = sum(count for status, count in counts.items() if status not in _NOT_DRAFTABLE)
    done = sum(count for status, count in counts.items() if status in DONE_STATUSES)
    percent = round(100 * done / plannable) if plannable else 0
    return Readiness(
        counts_by_status=tuple(StatusCount(status, counts[status]) for status in STATUS_ORDER),
        plannable=plannable,
        done=done,
        percent_done=percent,
    )


@dataclass(frozen=True)
class Column:
    """One asset on the board: every solution whose plan has it shares the column."""

    asset_key: str
    name: str
    audience: Literal["internal", "external"] | None
    gate: str | None
    foundation: bool

    @classmethod
    def of(cls, item: PlanItem) -> "Column":
        return cls(item.asset_key, item.name, item.audience, item.gate, item.foundation)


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


def board_columns(catalog: Catalog, plans: Iterable[Iterable[PlanItem]]) -> list[Column]:
    """The union of the planned items of every solution, in catalog order with the foundation asset first (as
    in each plan). An asset in some plan with a key the catalog doesn't know sorts last, by key."""
    by_key: dict[str, PlanItem] = {}
    for items in plans:
        for item in items:
            by_key.setdefault(item.asset_key, item)
    position = {key: index for index, key in enumerate(asset_order(catalog))}
    ordered = sorted(
        by_key.values(),
        key=lambda item: (not item.foundation, position.get(item.asset_key, len(position)), item.asset_key),
    )
    return [Column.of(item) for item in ordered]


@dataclass(frozen=True)
class RoleRef:
    key: str
    label: str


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
