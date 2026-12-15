"""The values of the launch-grouped Aha! import (ADR-0010, S17b): what the preview shows and what an import is
asked to do and reports. Pure: no IO.

One export names a launch on every row. The rows are grouped by that value, each group maps to a launch, a
new launch or Skip, and each row becomes (or updates) the solution that holds its Aha! Solution ID.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from gtm_studio.domain.aha import RowMatchKind, SheetSummary
from gtm_studio.domain.launch_naming import MatchKind

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

# Why a row can't be imported. Shown to the person, so each says what to do. Never a cell's text.
REASON_MISSING_ID = "This row has no Solution ID or no Solution reference #."
REASON_CONFLICT = "Its Solution ID and its reference # belong to different solutions."
REASON_REPEATED = "An earlier row in this file has the same Solution ID or reference #."
REASON_NO_TARGET = "No launch was chosen for this row's launch name."
REASON_SKIPPED_GROUP = "Its launch name is set to skip."
REASON_NO_VALUES = "The row has no values to import."
REASON_TOO_MANY_FACTS = "The row would make more facts than the limit."
REASON_CANNOT_MOVE = "Moving it needs an owner of both launches."
REASON_BAD_LINK = "The solution chosen to link is not available."
REASON_ARCHIVED = "The launch is archived."


@dataclass(frozen=True)
class GroupTarget:
    """Where a launch group's rows go: an existing launch, a launch to create (``name``, ``target_date``) or
    nowhere."""

    kind: Literal["launch", "create", "skip"]
    launch_id: str | None = None
    name: str | None = None
    target_date: date | None = None


SKIP = GroupTarget("skip")


@dataclass(frozen=True)
class GroupMatch:
    """How a launch-name value relates to the live launches (``launch_naming.match``). ``suggestion`` is the
    launch's name for a ``near`` match."""

    kind: MatchKind
    launch_id: str | None = None
    launch_name: str | None = None
    suggestion: str | None = None


@dataclass(frozen=True)
class LaunchGroup:
    """The rows that name one launch. ``normalized`` is the key (``R1.2027`` and ``r1.2027 `` share it) and
    ``aha_value`` the spelling that came first. ``needs_choice`` is true for a near match: it has no default
    (its ``default_target`` is skip), and the person decides between the existing launch, a new one and skip
    (ADR-0011)."""

    aha_value: str
    normalized: str
    row_count: int
    conforms: bool
    match: GroupMatch
    default_target: GroupTarget
    needs_choice: bool


@dataclass(frozen=True)
class FactCounts:
    added: int
    changed: int
    unchanged: int
    retired: int = 0  # facts the earlier imports wrote that the row no longer carries (S17c)


@dataclass(frozen=True)
class LaunchRow:
    """One row of the file as an import would treat it. ``group`` is the launch group's ``normalized`` key."""

    index: int
    aha_solution_id: str | None
    aha_reference: str | None
    label: str
    group: str
    match: RowMatchKind
    solution_id: str | None
    current_launch_id: str | None
    current_launch_name: str | None
    moves: bool  # the solution is in another launch (or none) than the one its group goes to
    tier_hint: str | None
    blocked_reason: str | None
    facts: FactCounts


@dataclass(frozen=True)
class LaunchPreview:
    blob_key: str
    sheets: tuple[SheetSummary, ...]
    sheet: str  # the sheet the groups and rows describe
    groups: tuple[LaunchGroup, ...]
    rows: tuple[LaunchRow, ...]  # one page
    total_rows: int  # after the filters, before paging
    page: int
    page_size: int


# ---------------------------------------------------------------- the import request
@dataclass(frozen=True)
class GroupChoice:
    aha_value: str
    target: GroupTarget
    save_alias: bool = False


@dataclass(frozen=True)
class RowChoice:
    index: int
    include: bool = True
    apply_tier: bool = False
    confirm_move: bool = False
    link_to_solution_id: str | None = None  # a solution made by hand that takes this row's identifiers


@dataclass(frozen=True)
class LaunchImportRequest:
    blob_key: str
    sheet: str
    groups: Sequence[GroupChoice]
    rows: Sequence[RowChoice]
    include_ignored: Sequence[str] = ()
    exclude: Sequence[str] = ()


# ---------------------------------------------------------------- what an import reports
@dataclass(frozen=True)
class LaunchCreated:
    launch_id: str
    name: str


@dataclass(frozen=True)
class SolutionCreated:
    index: int
    solution_id: str
    launch_id: str


@dataclass(frozen=True)
class SolutionUpdated:
    index: int
    solution_id: str
    unchanged: bool  # every value was already there: nothing was written
    reference_changed: bool
    linked: bool


@dataclass(frozen=True)
class SolutionMoved:
    index: int
    solution_id: str
    from_launch_id: str | None
    to_launch_id: str


@dataclass(frozen=True)
class TierApplied:
    index: int
    solution_id: str
    tier_key: str


@dataclass(frozen=True)
class TierNotApplied:
    """A tier the file names that was not set because the person importing may not set tiers (S36): the row
    itself was imported. ``reason`` names the roles that can."""

    index: int
    solution_id: str
    tier_key: str
    reason: str


@dataclass(frozen=True)
class RowSkipped:
    index: int
    reason: str


@dataclass(frozen=True)
class LaunchImported:
    launches_created: tuple[LaunchCreated, ...]
    solutions_created: tuple[SolutionCreated, ...]
    solutions_updated: tuple[SolutionUpdated, ...]
    solutions_moved: tuple[SolutionMoved, ...]
    tiers_set: tuple[TierApplied, ...]
    skipped: tuple[RowSkipped, ...]
    import_id: str | None = None  # the import record; None when the import changed nothing
    tiers_not_applied: tuple[TierNotApplied, ...] = ()
