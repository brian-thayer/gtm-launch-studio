"""Response models for a launch's Aha! imports (S17c, ADR-0010)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm_studio.domain.changes import FactChange, ImportListItem, ImportSummary, SolutionChanges


class ImportedByResponse(BaseModel):
    id: str
    display_name: str


class ImportSummaryResponse(BaseModel):
    """Counts over the launch's own solutions: a file can span several launches."""

    solutions_created: int
    solutions_updated: int
    solutions_unchanged: int
    facts_added: int
    facts_changed: int
    facts_retired: int

    @classmethod
    def from_summary(cls, summary: ImportSummary) -> "ImportSummaryResponse":
        return cls(**summary.as_dict())


class ImportRecordResponse(BaseModel):
    id: str
    at: datetime
    imported_by: ImportedByResponse
    filename: str = Field(description="The uploaded file's display name.")
    sheet: str
    summary: ImportSummaryResponse

    @classmethod
    def from_item(cls, item: ImportListItem) -> "ImportRecordResponse":
        return cls(
            id=item.id,
            at=item.at,
            imported_by=ImportedByResponse(id=item.imported_by_user_id, display_name=item.imported_by_name),
            filename=item.filename,
            sheet=item.sheet,
            summary=ImportSummaryResponse.from_summary(item.summary),
        )


class FactChangeResponse(BaseModel):
    """One fact an import added, changed or retired. ``old`` is null for an added fact and ``new`` for a
    retired one. These are values the users supplied."""

    keypath: str
    label: str
    kind: Literal["added", "changed", "retired"]
    old: str | None
    new: str | None
    change_ratio: float = Field(description="0.0 for the same text to 1.0 for nothing in common.")

    @classmethod
    def from_change(cls, change: FactChange) -> "FactChangeResponse":
        return cls(
            keypath=change.keypath,
            label=change.label,
            kind=change.kind,
            old=change.old,
            new=change.new,
            change_ratio=change.change_ratio,
        )


class SolutionChangesResponse(BaseModel):
    solution_id: str
    solution_name: str
    aha_reference: str | None
    outcome: Literal["created", "updated", "unchanged", "moved_in", "moved_out"]
    facts: list[FactChangeResponse] = Field(
        description="Empty for a solution that moved out of the launch or that you can no longer see."
    )

    @classmethod
    def from_changes(cls, found: SolutionChanges) -> "SolutionChangesResponse":
        return cls(
            solution_id=found.solution_id,
            solution_name=found.solution_name,
            aha_reference=found.aha_reference,
            outcome=found.outcome,
            facts=[FactChangeResponse.from_change(c) for c in found.facts],
        )
