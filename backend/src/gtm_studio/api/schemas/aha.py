"""Request and response models for ``/api/aha``."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm_studio.adapters.aha.reader import HEADER_MAX_CHARS
from gtm_studio.api.schemas.solutions import SourceResponse
from gtm_studio.domain.aha import (
    AhaImported,
    AhaPreview,
    ColumnPreview,
    RowMatchKind,
    SelectedRow,
    SheetSummary,
)
from gtm_studio.domain.aha_launch import (
    FactCounts,
    GroupChoice,
    GroupMatch,
    GroupTarget,
    LaunchGroup,
    LaunchImported,
    LaunchImportRequest,
    LaunchPreview,
    LaunchRow,
    RowChoice,
)
from gtm_studio.domain.launch_naming import MatchKind
from gtm_studio.domain.solution import NAME_MAX_CHARS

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
    # Headers the sheet lacks and `aha_columns.yaml` requires (the Solution ID and reference #). A sheet
    # with any of them can't be imported.
    missing_required: list[str] = []

    @classmethod
    def from_summary(cls, summary: SheetSummary) -> "SheetResponse":
        return cls(
            name=summary.name,
            row_count=summary.row_count,
            columns=list(summary.columns),
            rows=[RowRefResponse(index=row.index, label=row.label) for row in summary.rows],
            missing_required=list(summary.missing_required),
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
    reference_changed: bool = False  # the row's reference # replaced the one stored for its Solution ID
    linked: bool = False  # a solution made by hand took the row's Aha! identifiers
    retired: list[str] = Field(
        default=[],
        description="Fact IDs of Aha! facts the row no longer carries: they are no longer current.",
    )
    import_id: str | None = Field(
        default=None, description="The import record, when anything was written; its change report names it."
    )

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
            reference_changed=imported.reference_changed,
            linked=imported.linked,
            retired=list(imported.retired),
            import_id=imported.import_id,
        )


# ---------------------------------------------------------------- launch-grouped import (S17b, ADR-0010)
MAX_IMPORT_GROUPS = 200
MAX_LISTED_ROWS = 5_000  # as many rows as a sheet may have (`aha_max_rows`)


class ToLaunch(BaseModel):
    """Send a group's rows to an existing launch (any live launch: launches are open, ADR-0011)."""

    model_config = ConfigDict(extra="forbid")

    launch_id: str = Field(min_length=1, max_length=36)


class NewLaunch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=NAME_MAX_CHARS)
    target_date: date | None = None


class ToNewLaunch(BaseModel):
    """Create a launch for a group's rows. The importer becomes its owner."""

    model_config = ConfigDict(extra="forbid")

    create: NewLaunch


GroupTargetBody = ToLaunch | ToNewLaunch | Literal["skip"]
"""Where a launch group goes: `{"launch_id": ...}`, `{"create": {"name": ..., "target_date": ...}}` or
`"skip"`."""


def _target_body(target: GroupTarget) -> GroupTargetBody:
    if target.kind == "launch" and target.launch_id is not None:
        return ToLaunch(launch_id=target.launch_id)
    if target.kind == "create":
        return ToNewLaunch(create=NewLaunch(name=target.name or "", target_date=target.target_date))
    return "skip"


def _target(body: GroupTargetBody) -> GroupTarget:
    if body == "skip":
        return GroupTarget("skip")
    if isinstance(body, ToLaunch):
        return GroupTarget("launch", launch_id=body.launch_id)
    assert isinstance(body, ToNewLaunch)  # noqa: S101  (the union has three members)
    return GroupTarget("create", name=body.create.name, target_date=body.create.target_date)


class GroupMatchResponse(BaseModel):
    """How a launch-name value relates to the live launches: `exact` name, saved `alias`, a `near` match to
    suggest (never applied by itself), a `non_launch` value such as a backlog bucket, or `none`."""

    kind: MatchKind
    launch_id: str | None
    launch_name: str | None
    suggestion: str | None  # the launch's name, for a near match

    @classmethod
    def from_match(cls, found: GroupMatch) -> "GroupMatchResponse":
        return cls(
            kind=found.kind,
            launch_id=found.launch_id,
            launch_name=found.launch_name,
            suggestion=found.suggestion,
        )


class LaunchGroupResponse(BaseModel):
    aha_value: str  # the spelling that came first; "" for rows with no launch name
    normalized: str  # the group's key: `R1.2027` and `r1.2027 ` share it
    row_count: int
    conforms: bool  # follows `config/launch_naming.yaml`'s pattern
    match: GroupMatchResponse
    default_target: GroupTargetBody
    needs_choice: bool = Field(
        description="True for a near match: the launch name is spelled slightly differently from an existing "
        "launch, so it has no default. Its default target is skip; the person picks the existing launch, a "
        "new one or skip before the import."
    )

    @classmethod
    def from_group(cls, group: LaunchGroup) -> "LaunchGroupResponse":
        return cls(
            aha_value=group.aha_value,
            normalized=group.normalized,
            row_count=group.row_count,
            conforms=group.conforms,
            match=GroupMatchResponse.from_match(group.match),
            default_target=_target_body(group.default_target),
            needs_choice=group.needs_choice,
        )


class FactCountsResponse(BaseModel):
    added: int
    changed: int
    unchanged: int
    retired: int = Field(
        description="Stored Aha! facts the row no longer carries: an import would retire them."
    )

    @classmethod
    def from_counts(cls, counts: FactCounts) -> "FactCountsResponse":
        return cls(
            added=counts.added, changed=counts.changed, unchanged=counts.unchanged, retired=counts.retired
        )


class LaunchRowResponse(BaseModel):
    index: int
    aha_solution_id: str | None
    aha_reference: str | None
    label: str
    group: str  # the group's `normalized` key
    # new, update (known ID), unchanged (update with nothing different), reference_changed (known ID, other
    # reference #), conflict, or missing_id. The last two can't be imported, whatever is ticked.
    match: RowMatchKind
    solution_id: str | None  # the solution it would update
    current_launch_id: str | None
    current_launch_name: str | None
    moves: bool  # that solution is in another launch (or none) than its group's default
    tier_hint: str | None  # a tier key the file names: set only when you tick it
    blocked_reason: str | None
    facts: FactCountsResponse

    @classmethod
    def from_row(cls, row: LaunchRow) -> "LaunchRowResponse":
        return cls(
            index=row.index,
            aha_solution_id=row.aha_solution_id,
            aha_reference=row.aha_reference,
            label=row.label,
            group=row.group,
            match=row.match,
            solution_id=row.solution_id,
            current_launch_id=row.current_launch_id,
            current_launch_name=row.current_launch_name,
            moves=row.moves,
            tier_hint=row.tier_hint,
            blocked_reason=row.blocked_reason,
            facts=FactCountsResponse.from_counts(row.facts),
        )


class LaunchPreviewResponse(BaseModel):
    blob_key: str  # what `POST /api/aha/launch-import` takes; only the uploader may use it
    sheets: list[SheetResponse]
    sheet: str  # the sheet the groups and rows describe
    groups: list[LaunchGroupResponse]
    rows: list[LaunchRowResponse]  # one page
    total_rows: int  # after the launch and group filters, before paging
    page: int
    page_size: int

    @classmethod
    def from_preview(cls, preview: LaunchPreview) -> "LaunchPreviewResponse":
        return cls(
            blob_key=preview.blob_key,
            sheets=[SheetResponse.from_summary(s) for s in preview.sheets],
            sheet=preview.sheet,
            groups=[LaunchGroupResponse.from_group(g) for g in preview.groups],
            rows=[LaunchRowResponse.from_row(r) for r in preview.rows],
            total_rows=preview.total_rows,
            page=preview.page,
            page_size=preview.page_size,
        )


class GroupChoiceBody(BaseModel):
    aha_value: str = Field(max_length=200)  # any spelling of the group's launch name
    target: GroupTargetBody
    save_alias: bool = False  # remember the value as another name for the launch (an owner or an admin)


class RowChoiceBody(BaseModel):
    index: int = Field(ge=0)
    include: bool = True
    apply_tier: bool = False  # set the tier the file's tier column names (ignored when it names none)
    confirm_move: bool = False  # agree to move an existing solution out of the launch it is in
    link_to_solution_id: str | None = Field(default=None, max_length=36)  # a solution made by hand to link


class LaunchImportBody(BaseModel):
    """Only rows listed here with `include: true` are imported. A row whose launch name has no entry in
    `groups` is skipped."""

    blob_key: str = Field(min_length=1, max_length=255)
    sheet: str = Field(min_length=1, max_length=200)
    groups: list[GroupChoiceBody] = Field(max_length=MAX_IMPORT_GROUPS)
    rows: list[RowChoiceBody] = Field(max_length=MAX_LISTED_ROWS)
    include_ignored: list[ColumnName] = Field(default=[], max_length=MAX_COLUMN_NAMES)
    exclude: list[ColumnName] = Field(default=[], max_length=MAX_COLUMN_NAMES)

    def to_request(self) -> LaunchImportRequest:
        return LaunchImportRequest(
            blob_key=self.blob_key,
            sheet=self.sheet,
            groups=[GroupChoice(g.aha_value, _target(g.target), g.save_alias) for g in self.groups],
            rows=[
                RowChoice(r.index, r.include, r.apply_tier, r.confirm_move, r.link_to_solution_id)
                for r in self.rows
            ],
            include_ignored=self.include_ignored,
            exclude=self.exclude,
        )


class LaunchCreatedResponse(BaseModel):
    launch_id: str
    name: str


class SolutionCreatedResponse(BaseModel):
    index: int
    solution_id: str
    launch_id: str


class SolutionUpdatedResponse(BaseModel):
    index: int
    solution_id: str
    unchanged: bool  # every value was already there: nothing was written
    reference_changed: bool
    linked: bool


class SolutionMovedResponse(BaseModel):
    index: int
    solution_id: str
    from_launch_id: str | None
    to_launch_id: str


class TierSetResponse(BaseModel):
    index: int
    solution_id: str
    tier_key: str


class TierNotAppliedResponse(BaseModel):
    """A tier the file names that was not set, because the person importing may not set tiers. The row itself
    was imported."""

    index: int
    solution_id: str
    tier_key: str
    reason: str = Field(description="Names the roles that can set a tier.")


class SkippedRowResponse(BaseModel):
    index: int
    reason: str


class LaunchImportResponse(BaseModel):
    """What the import did, in one transaction. A skipped row is listed with the reason, never an error."""

    launches_created: list[LaunchCreatedResponse]
    solutions_created: list[SolutionCreatedResponse]
    solutions_updated: list[SolutionUpdatedResponse]
    solutions_moved: list[SolutionMovedResponse]
    tiers_set: list[TierSetResponse]
    tiers_not_applied: list[TierNotAppliedResponse]
    skipped: list[SkippedRowResponse]
    import_id: str | None = Field(
        default=None, description="The import record. Null when the import changed nothing."
    )

    @classmethod
    def from_imported(cls, done: LaunchImported) -> "LaunchImportResponse":
        return cls(
            import_id=done.import_id,
            launches_created=[
                LaunchCreatedResponse(launch_id=x.launch_id, name=x.name) for x in done.launches_created
            ],
            solutions_created=[
                SolutionCreatedResponse(index=x.index, solution_id=x.solution_id, launch_id=x.launch_id)
                for x in done.solutions_created
            ],
            solutions_updated=[
                SolutionUpdatedResponse(
                    index=x.index,
                    solution_id=x.solution_id,
                    unchanged=x.unchanged,
                    reference_changed=x.reference_changed,
                    linked=x.linked,
                )
                for x in done.solutions_updated
            ],
            solutions_moved=[
                SolutionMovedResponse(
                    index=x.index,
                    solution_id=x.solution_id,
                    from_launch_id=x.from_launch_id,
                    to_launch_id=x.to_launch_id,
                )
                for x in done.solutions_moved
            ],
            tiers_set=[
                TierSetResponse(index=x.index, solution_id=x.solution_id, tier_key=x.tier_key)
                for x in done.tiers_set
            ],
            tiers_not_applied=[
                TierNotAppliedResponse(
                    index=x.index, solution_id=x.solution_id, tier_key=x.tier_key, reason=x.reason
                )
                for x in done.tiers_not_applied
            ],
            skipped=[SkippedRowResponse(index=x.index, reason=x.reason) for x in done.skipped],
        )
