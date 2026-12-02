"""Request and response models for ``/api/aha``."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from gtm_studio.adapters.aha.reader import HEADER_MAX_CHARS
from gtm_studio.api.schemas.solutions import SourceResponse
from gtm_studio.domain.aha import AhaImported, AhaPreview, ColumnPreview, SelectedRow, SheetSummary

MAX_COLUMN_NAMES = 200  # as many columns as a sheet may have
ColumnName = Annotated[str, Field(max_length=HEADER_MAX_CHARS)]  # the reader clips every header to this


class RowRefResponse(BaseModel):
    index: int
    label: str  # "Row N" when the file has no column to name a row by


class SheetResponse(BaseModel):
    name: str
    row_count: int
    columns: list[str]
    rows: list[RowRefResponse]  # the first 200 rows

    @classmethod
    def from_summary(cls, summary: SheetSummary) -> "SheetResponse":
        return cls(
            name=summary.name,
            row_count=summary.row_count,
            columns=list(summary.columns),
            rows=[RowRefResponse(index=row.index, label=row.label) for row in summary.rows],
        )


class ColumnResponse(BaseModel):
    """How one column of the chosen row is read: ``recognised`` (an alias tagged it with a catalog context
    key), ``passed_through`` (imported under its own header) or ``ignored`` (a discussion column, left out
    unless asked for)."""

    header: str
    slug: str
    role: Literal["recognised", "passed_through", "ignored"]
    context_key: str | None
    has_value: bool
    sample: str

    @classmethod
    def from_preview(cls, column: ColumnPreview) -> "ColumnResponse":
        return cls(
            header=column.header,
            slug=column.slug,
            role=column.role,
            context_key=column.context_key,
            has_value=column.has_value,
            sample=column.sample,
        )


class SelectedRowResponse(BaseModel):
    sheet: str
    row: int
    label: str
    columns: list[ColumnResponse]
    tier_hint: str | None  # a tier key the file's tier column names: a hint, never set for you

    @classmethod
    def from_selected(cls, selected: SelectedRow) -> "SelectedRowResponse":
        return cls(
            sheet=selected.sheet,
            row=selected.row,
            label=selected.label,
            columns=[ColumnResponse.from_preview(c) for c in selected.columns],
            tier_hint=selected.tier_hint,
        )


class PreviewResponse(BaseModel):
    blob_key: str  # what ``POST /api/aha/import`` takes; only the uploader may use it
    sheets: list[SheetResponse]
    selected: SelectedRowResponse | None

    @classmethod
    def from_preview(cls, preview: AhaPreview) -> "PreviewResponse":
        return cls(
            blob_key=preview.blob_key,
            sheets=[SheetResponse.from_summary(s) for s in preview.sheets],
            selected=SelectedRowResponse.from_selected(preview.selected) if preview.selected else None,
        )


class ImportRequest(BaseModel):
    blob_key: str = Field(min_length=1, max_length=255)
    sheet: str = Field(min_length=1, max_length=200)
    row_index: int = Field(ge=0)
    solution_id: str | None = Field(default=None, max_length=36)  # None: create a solution from the row
    include_ignored: list[ColumnName] = Field(
        default=[], max_length=MAX_COLUMN_NAMES
    )  # ignored columns to import
    exclude: list[ColumnName] = Field(default=[], max_length=MAX_COLUMN_NAMES)  # columns to leave out


class ImportResponse(BaseModel):
    """What the import did. ``added``, ``changed`` and ``unchanged`` list fact IDs (``F:aha.<slug>``)."""

    solution_id: str
    created_solution: bool
    source: SourceResponse | None  # None when every value was already there, so nothing was written
    added: list[str]
    changed: list[str]
    unchanged: list[str]
    tier_hint: str | None

    @classmethod
    def from_imported(cls, imported: AhaImported) -> "ImportResponse":
        return cls(
            solution_id=imported.solution_id,
            created_solution=imported.created_solution,
            source=SourceResponse.from_ref(imported.source) if imported.source else None,
            added=list(imported.added),
            changed=list(imported.changed),
            unchanged=list(imported.unchanged),
            tier_hint=imported.tier_hint,
        )
