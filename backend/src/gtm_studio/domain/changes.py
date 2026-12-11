"""What an Aha! import changed (S17c, ADR-0010). Pure: no IO, no framework.

An import is a record (``ImportRecord``). For each solution it handled it keeps one ``ImportSolutionRow``
(created, updated or unchanged, where the solution was and is, how many facts were added, changed and
retired). The facts themselves are not copied: a fact version written by an import is reached through its
source's ``import_id``, and ``fact_change`` turns it and the version before it into a ``FactChange``. One
rule, here, decides "added", "changed" and "retired", so the counts and the report can't disagree.
"""

import difflib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

ChangeKind = Literal["added", "changed", "retired"]
StoredOutcome = Literal["created", "updated", "unchanged"]
SolutionOutcome = Literal["created", "updated", "unchanged", "moved_in", "moved_out"]

CHANGE_RATIO_PLACES = 2


def change_ratio(old: str, new: str) -> float:
    """How different two texts are: 0.0 for the same text, 1.0 for nothing in common, rounded to two places.
    ``autojunk`` is off: with it on, a text over 200 characters treats its commonest characters as noise and
    a one-word edit to a paragraph reads as a rewrite (0.86 instead of 0.01)."""
    ratio = difflib.SequenceMatcher(None, old, new, autojunk=False).ratio()
    return round(1 - ratio, CHANGE_RATIO_PLACES)


@dataclass(frozen=True)
class FactChange:
    """One fact an import added, changed or retired. ``old`` is None for an added fact and ``new`` is None
    for a retired one. The values are the ones the users supplied: show them, never put them in an audit
    event."""

    keypath: str
    label: str
    kind: ChangeKind
    old: str | None
    new: str | None
    change_ratio: float


@dataclass(frozen=True)
class FactStep:
    """A fact version an import wrote, with the version just before it (None when it was the first)."""

    solution_id: str
    keypath: str
    label: str
    value: str  # empty for a tombstone
    retired: bool
    previous_value: str | None
    previous_retired: bool


def fact_change(step: FactStep) -> FactChange:
    """A tombstone is ``retired``; a version with no earlier one, or after a tombstone, is ``added``;
    anything else is ``changed``."""
    had = step.previous_value is not None and not step.previous_retired
    if step.retired:
        return FactChange(
            step.keypath, step.label, "retired", step.previous_value if had else None, None, 1.0
        )
    if not had or step.previous_value is None:
        return FactChange(step.keypath, step.label, "added", None, step.value, 1.0)
    return FactChange(
        step.keypath,
        step.label,
        "changed",
        step.previous_value,
        step.value,
        change_ratio(step.previous_value, step.value),
    )


_DIGITS = re.compile(r"(\d+)")


def _natural(keypath: str) -> list[tuple[int, int | str]]:
    """Digit runs as numbers, so ``aha.text.2`` sorts before ``aha.text.10``."""
    return [(0, int(part)) if part.isdigit() else (1, part) for part in _DIGITS.split(keypath) if part]


def changes_by_solution(steps: Iterable[FactStep]) -> dict[str, list[FactChange]]:
    """Each solution's changes, ordered by keypath (pieces in numeric order)."""
    grouped: dict[str, list[FactChange]] = {}
    for step in steps:
        grouped.setdefault(step.solution_id, []).append(fact_change(step))
    for found in grouped.values():
        found.sort(key=lambda c: _natural(c.keypath))
    return grouped


# ---------------------------------------------------------------- the import record
@dataclass(frozen=True)
class ImportRecord:
    """One Aha! import: which upload and sheet, by whom, when, and the counts across every launch it
    touched (``summary``, the keys of ``ImportSummary``)."""

    id: str
    upload_id: str
    sheet: str
    imported_by_user_id: str
    at: datetime
    summary: dict[str, int]


@dataclass(frozen=True)
class ImportSolutionRow:
    """What an import did to one solution. ``launch_id`` is where the solution was put (or stayed),
    ``from_launch_id`` where it was before, and ``moved`` whether those differ for a solution that already
    existed. ``outcome`` is about the solution's own data: ``created``, ``updated`` (a fact, its Aha!
    identifiers or its link changed) or ``unchanged`` (a move alone leaves it so)."""

    solution_id: str
    outcome: StoredOutcome
    launch_id: str | None
    from_launch_id: str | None
    moved: bool
    facts_added: int
    facts_changed: int
    facts_retired: int


def outcome_in(row: ImportSolutionRow, launch_id: str | None) -> SolutionOutcome:
    """The row's outcome as ``launch_id`` sees it: a solution that moved in or out of it says so, whatever
    else happened. With no launch the stored outcome stands."""
    if launch_id is not None and row.moved:
        if row.launch_id == launch_id:
            return "moved_in"
        if row.from_launch_id == launch_id:
            return "moved_out"
    return row.outcome


@dataclass(frozen=True)
class ImportSummary:
    solutions_created: int = 0
    solutions_updated: int = 0
    solutions_unchanged: int = 0
    facts_added: int = 0
    facts_changed: int = 0
    facts_retired: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "solutions_created": self.solutions_created,
            "solutions_updated": self.solutions_updated,
            "solutions_unchanged": self.solutions_unchanged,
            "facts_added": self.facts_added,
            "facts_changed": self.facts_changed,
            "facts_retired": self.facts_retired,
        }


def summarize(rows: Iterable[ImportSolutionRow]) -> ImportSummary:
    """Counts over ``rows``: a solution once, by its stored outcome, and the facts it got."""
    kept = list(rows)
    return ImportSummary(
        solutions_created=sum(1 for r in kept if r.outcome == "created"),
        solutions_updated=sum(1 for r in kept if r.outcome == "updated"),
        solutions_unchanged=sum(1 for r in kept if r.outcome == "unchanged"),
        facts_added=sum(r.facts_added for r in kept),
        facts_changed=sum(r.facts_changed for r in kept),
        facts_retired=sum(r.facts_retired for r in kept),
    )


@dataclass(frozen=True)
class ImportListItem:
    """An import as one launch's history shows it: ``summary`` counts only that launch's solutions."""

    id: str
    at: datetime
    imported_by_user_id: str
    imported_by_name: str
    filename: str
    sheet: str
    summary: ImportSummary


@dataclass(frozen=True)
class ImportEntry:
    """An import with the rows that concern one launch, as the repository reads them."""

    record: ImportRecord
    filename: str
    imported_by_name: str
    rows: tuple[ImportSolutionRow, ...]


@dataclass(frozen=True)
class SolutionChanges:
    """One solution in an import's change report. ``facts`` is empty for a solution that moved out of the
    launch, or that the reader can no longer see."""

    solution_id: str
    solution_name: str
    aha_reference: str | None
    outcome: SolutionOutcome
    facts: tuple[FactChange, ...]


@dataclass(frozen=True)
class LastImport:
    """The latest import that handled a solution, and whether it wrote any fact for it."""

    import_id: str
    at: datetime
    changed: bool
