"""Request and response models for ``/api/solutions``."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm_studio.domain.changes import LastImport
from gtm_studio.domain.documents import DocumentAdded
from gtm_studio.domain.solution import (
    DESCRIPTION_MAX_CHARS,
    LABEL_MAX_CHARS,
    NAME_MAX_CHARS,
    NOTE_MAX_CHARS,
    FactView,
    Solution,
    SourceRef,
)


class SolutionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX_CHARS)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_CHARS)


class NoteCreate(BaseModel):
    title: str | None = Field(default=None, max_length=LABEL_MAX_CHARS)
    text: str = Field(min_length=1, max_length=NOTE_MAX_CHARS)


class TierSet(BaseModel):
    tier_key: str = Field(min_length=1, max_length=100)


class OptionalAssetSet(BaseModel):
    opted_in: bool = Field(
        description="Plan this optional asset for the solution (true) or stop planning it."
    )


class OptionalAssetResponse(BaseModel):
    asset_key: str
    opted_in: bool


class SolutionResponse(BaseModel):
    id: str
    name: str
    description: str | None
    tier_key: str | None
    tier_set_by_user_id: str | None
    tier_set_at: datetime | None
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    launch_id: str | None
    aha_solution_id: str | None = Field(description="The Aha! Solution ID it was imported from, if any.")
    aha_reference: str | None = Field(description="The Aha! Solution reference # it was imported from.")
    last_import_id: str | None = Field(description="The newest Aha! import that handled this solution.")
    last_import_at: datetime | None
    changed_in_last_import: bool = Field(
        description="That import added, changed or retired at least one fact for this solution."
    )

    @classmethod
    def from_solution(cls, solution: Solution, last_import: LastImport | None = None) -> "SolutionResponse":
        return cls(
            id=solution.id,
            name=solution.name,
            description=solution.description,
            tier_key=solution.tier_key,
            tier_set_by_user_id=solution.tier_set_by_user_id,
            tier_set_at=solution.tier_set_at,
            created_by_user_id=solution.created_by_user_id,
            created_at=solution.created_at,
            updated_at=solution.updated_at,
            launch_id=solution.launch_id,
            aha_solution_id=solution.aha_solution_id,
            aha_reference=solution.aha_reference,
            last_import_id=last_import.import_id if last_import else None,
            last_import_at=last_import.at if last_import else None,
            changed_in_last_import=last_import.changed if last_import else False,
        )


class SourceResponse(BaseModel):
    id: str
    kind: Literal["note", "document", "aha_file", "profile"]
    label: str
    seq: int

    @classmethod
    def from_ref(cls, ref: SourceRef) -> "SourceResponse":
        return cls(id=ref.id, kind=ref.kind, label=ref.label, seq=ref.seq)


class DocumentResponse(BaseModel):
    """An uploaded document: its source and how many facts (heading chunks) it gave."""

    source: SourceResponse
    fact_count: int
    already_present: bool  # the same file was added before: this is the existing source, nothing changed

    @classmethod
    def from_added(cls, added: DocumentAdded) -> "DocumentResponse":
        return cls(
            source=SourceResponse.from_ref(added.source),
            fact_count=added.chunk_count,
            already_present=not added.created,
        )


class FactResponse(BaseModel):
    """A fact at its current version. ``id`` is the ``F:<keypath>`` a draft cites."""

    id: str
    keypath: str
    label: str
    value: str
    source: SourceResponse
    version: int
    context_key: str | None

    @classmethod
    def from_view(cls, view: FactView) -> "FactResponse":
        return cls(
            id=view.id,
            keypath=view.keypath,
            label=view.label,
            value=view.value,
            source=SourceResponse.from_ref(view.source),
            version=view.version,
            context_key=view.context_key,
        )
