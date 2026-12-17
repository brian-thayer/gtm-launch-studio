"""Response and request models for a launch's board and its launch-wide generate (S32c, ADR-0010)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from gtm_studio.api.schemas.generation import AssetKey
from gtm_studio.api.schemas.launches import LaunchResponse
from gtm_studio.api.schemas.reviews import RoleRefResponse
from gtm_studio.catalog.families import format_label
from gtm_studio.domain.freshness import Severity
from gtm_studio.domain.jobs import JobStatus
from gtm_studio.domain.launch import Launch
from gtm_studio.domain.readiness import (
    CellStatus,
    Column,
    Readiness,
    RoleSummary,
    TierSummary,
)
from gtm_studio.services.board import (
    Board,
    BoardCell,
    BoardCoverage,
    BoardRow,
    LaunchGenerated,
    PlannedJob,
    SkippedSolution,
)

SolutionIdStr = Annotated[str, StringConstraints(min_length=1, max_length=36)]


class StatusCountResponse(BaseModel):
    status: CellStatus
    label: str = Field(description="The status as a person reads it, in sentence case.")
    count: int


class ReadinessResponse(BaseModel):
    """The counts over a set of cells, one entry per status (zero counts included, in work order)."""

    counts_by_status: list[StatusCountResponse]
    plannable: int = Field(description="Cells that can be drafted and reviewed: every one but not available.")
    done: int = Field(description="Cells that are approved.")
    percent_done: int = Field(description="`done` as a whole percent of `plannable` (0 when none).")
    ready_for_my_review: int = Field(
        description="Cells that are ready for review and that the signed-in person holds an approver role "
        "for."
    )

    @classmethod
    def from_readiness(cls, readiness: Readiness) -> "ReadinessResponse":
        return cls(
            counts_by_status=[
                StatusCountResponse(status=item.status, label=item.label, count=item.count)
                for item in readiness.counts_by_status
            ],
            plannable=readiness.plannable,
            done=readiness.done,
            percent_done=readiness.percent_done,
            ready_for_my_review=readiness.ready_for_my_review,
        )


class LaunchListItemResponse(LaunchResponse):
    """A launch in the list, with how far its solutions' drafts have come."""

    readiness: ReadinessResponse

    @classmethod
    def from_launch_and_readiness(cls, launch: Launch, readiness: Readiness) -> "LaunchListItemResponse":
        base = LaunchResponse.from_launch(launch)
        return cls(**base.model_dump(), readiness=ReadinessResponse.from_readiness(readiness))


class BoardColumnResponse(BaseModel):
    """One asset on the board, shared by every solution whose plan has it."""

    asset_key: str
    name: str
    audience: Literal["internal", "external"] | None
    gate: str | None = Field(description="The gate's key. Null for an asset type that is not defined yet.")
    foundation: bool
    approver_roles: list[RoleRefResponse] = Field(
        description="The roles that may approve this asset: a person who holds any one of them can. Empty "
        "for an asset type that is not defined yet."
    )
    primary_format: str | None = Field(
        description="The file the asset is meant to be, such as `pptx`. Null for an asset type that is not "
        "defined yet."
    )
    primary_format_label: str | None = Field(
        description="`primary_format` as a person reads it, with its extension: `PowerPoint (.pptx)`."
    )

    @classmethod
    def from_column(cls, column: Column) -> "BoardColumnResponse":
        return cls(
            asset_key=column.asset_key,
            name=column.name,
            audience=column.audience,
            gate=column.gate,
            foundation=column.foundation,
            approver_roles=[
                RoleRefResponse(key=role.key, label=role.label) for role in column.approver_roles
            ],
            primary_format=column.primary_format,
            primary_format_label=format_label(column.primary_format),
        )


class BoardRowResponse(BaseModel):
    """One solution of the launch."""

    solution_id: str
    name: str
    tier_key: str | None
    tier_label: str | None
    aha_solution_id: str | None
    aha_reference: str | None
    changed_in_last_import: bool = Field(
        description="True when the latest Aha! import that handled it wrote at least one fact for it."
    )
    last_import_at: datetime | None

    @classmethod
    def from_row(cls, row: BoardRow) -> "BoardRowResponse":
        return cls(
            solution_id=row.solution_id,
            name=row.name,
            tier_key=row.tier_key,
            tier_label=row.tier_label,
            aha_solution_id=row.aha_solution_id,
            aha_reference=row.aha_reference,
            changed_in_last_import=row.changed_in_last_import,
            last_import_at=row.last_import_at,
        )


class DraftedByResponse(BaseModel):
    id: str
    display_name: str


class BoardCellResponse(BaseModel):
    """The status of one asset of one solution. A column the solution's plan does not include has no cell."""

    solution_id: str
    asset_key: str
    status: CellStatus
    label: str = Field(description="The status as a person reads it, in sentence case.")
    version: int | None = Field(description="The newest draft's version number.")
    version_id: str | None
    job_status: JobStatus | None = Field(
        description="The newest drafting job's status, also when a draft exists: a redraft can fail."
    )
    drafted_by: DraftedByResponse | None = Field(description="Null when the system drafted it.")
    drafted_at: datetime | None
    reviewed_by: DraftedByResponse | None = Field(
        description="Who made the newest draft's latest decision: approved it, asked for changes or reopened "
        "it. Null until someone has."
    )
    reviewed_at: datetime | None
    can_review: bool = Field(
        description="True when the signed-in person holds an approver role for this asset and has a decision "
        "open on it: the draft is ready for review (approve or ask for changes) or approved (reopen)."
    )
    severity: Severity | None = Field(
        description="How out of date the newest draft is, when it is stale and nobody has kept it (S37). "
        "Null for a fresh draft. Advice: it never starts a draft."
    )
    deferred: bool = Field(description="True while a person's choice to wait on the update holds.")
    stale_since: datetime | None = Field(description="When the earliest change that made it stale was made.")
    last_change_by: DraftedByResponse | None = Field(
        description="Who made the latest change that made the draft stale, when it is known."
    )

    @classmethod
    def from_cell(cls, item: BoardCell) -> "BoardCellResponse":
        cell = item.cell
        drafted_by = (
            DraftedByResponse(id=cell.drafted_by_user_id, display_name=item.drafted_by_name or "")
            if cell.drafted_by_user_id is not None
            else None
        )
        reviewed_by = (
            DraftedByResponse(id=cell.reviewed_by_user_id, display_name=item.reviewed_by_name or "")
            if cell.reviewed_by_user_id is not None
            else None
        )
        return cls(
            solution_id=item.solution_id,
            asset_key=cell.asset_key,
            status=cell.status,
            label=cell.label,
            version=cell.version,
            version_id=cell.version_id,
            job_status=cell.job_status,
            drafted_by=drafted_by,
            drafted_at=cell.drafted_at,
            reviewed_by=reviewed_by,
            reviewed_at=cell.reviewed_at,
            can_review=item.can_review,
            severity=cell.severity,
            deferred=cell.deferred,
            stale_since=cell.stale_since,
            last_change_by=(
                DraftedByResponse(id=cell.last_change_by_user_id, display_name=item.last_change_by_name or "")
                if cell.last_change_by_user_id is not None
                else None
            ),
        )


class CoverageResponse(BaseModel):
    """Who may approve one asset, and whether anyone in the launch can."""

    asset_key: str
    approver_roles: list[RoleRefResponse]
    covered: bool = Field(description="True when a member of the launch holds one of the approver roles.")

    @classmethod
    def from_coverage(cls, item: BoardCoverage) -> "CoverageResponse":
        return cls(
            asset_key=item.asset_key,
            approver_roles=[RoleRefResponse(key=role.key, label=role.label) for role in item.roles],
            covered=item.covered,
        )


class TierSummaryResponse(BaseModel):
    """The counts over the cells of the solutions at one tier."""

    tier_key: str | None = Field(description="Null for the solutions with no tier set.")
    tier_label: str = Field(description="The tier as a person reads it; `No tier set` for none.")
    solutions: int = Field(description="How many solutions of the launch are at this tier.")
    readiness: ReadinessResponse

    @classmethod
    def from_summary(cls, item: TierSummary) -> "TierSummaryResponse":
        return cls(
            tier_key=item.tier_key,
            tier_label=item.tier_label,
            solutions=item.solutions,
            readiness=ReadinessResponse.from_readiness(item.readiness),
        )


class RoleSummaryResponse(BaseModel):
    """The counts over the cells of the assets one approver role may approve."""

    role: RoleRefResponse
    readiness: ReadinessResponse

    @classmethod
    def from_summary(cls, item: RoleSummary) -> "RoleSummaryResponse":
        return cls(
            role=RoleRefResponse(key=item.role.key, label=item.role.label),
            readiness=ReadinessResponse.from_readiness(item.readiness),
        )


class BoardResponse(BaseModel):
    """Solutions by assets. `columns` are the assets any solution's plan asks for, in catalog order with the
    foundation first; `rows` are the solutions by name; each of `cells` is one solution and one column."""

    columns: list[BoardColumnResponse]
    rows: list[BoardRowResponse]
    cells: list[BoardCellResponse]
    summary: ReadinessResponse
    coverage: list[CoverageResponse]
    by_tier: list[TierSummaryResponse] = Field(
        description="The summary by tier, in the catalog's order with no tier last. Only tiers that have a "
        "solution in the launch are listed."
    )
    by_role: list[RoleSummaryResponse] = Field(
        description="The summary by approver role, in the order the columns first name them. A cell that two "
        "roles may approve counts under each, so the rows can add up to more than `summary`. A column with "
        "no approver is in no row."
    )

    @classmethod
    def from_board(cls, board: Board) -> "BoardResponse":
        return cls(
            columns=[BoardColumnResponse.from_column(column) for column in board.columns],
            rows=[BoardRowResponse.from_row(row) for row in board.rows],
            cells=[BoardCellResponse.from_cell(cell) for cell in board.cells],
            summary=ReadinessResponse.from_readiness(board.summary),
            coverage=[CoverageResponse.from_coverage(item) for item in board.coverage],
            by_tier=[TierSummaryResponse.from_summary(item) for item in board.by_tier],
            by_role=[RoleSummaryResponse.from_summary(item) for item in board.by_role],
        )


class LaunchGenerateRequest(BaseModel):
    scope: Literal["missing", "needs_update"] = Field(
        default="missing",
        description="`missing`: the assets that can be drafted and have neither a draft nor a job in flight. "
        "`needs_update`: the stale drafts, drafted again from what changed (the old version stays; the new "
        "one starts ready for review).",
    )
    min_severity: Severity | None = Field(
        default=None,
        description="With `needs_update`: only drafts at this severity or worse. Omit for every severity.",
    )
    include_deferred: bool = Field(
        default=False,
        description="With `needs_update`: also the drafts a person chose to wait on. They are left out by "
        "default.",
    )
    solution_ids: list[SolutionIdStr] | None = Field(
        default=None, min_length=1, max_length=500, description="Only these solutions. Omit for every one."
    )
    asset_keys: list[AssetKey] | None = Field(
        default=None, min_length=1, max_length=100, description="Only these assets. Omit for every one."
    )
    dry_run: bool = Field(
        default=False, description="Count the drafts a real request would queue, and queue nothing."
    )


class PlannedJobResponse(BaseModel):
    solution_id: str
    asset_key: str
    job_id: str | None = Field(description="The queued job. Null in a dry run.")

    @classmethod
    def from_job(cls, job: PlannedJob) -> "PlannedJobResponse":
        return cls(solution_id=job.solution_id, asset_key=job.asset_key, job_id=job.job_id)


class SkippedSolutionResponse(BaseModel):
    solution_id: str
    reason: str = Field(description="Why nothing was queued for the solution, written for people.")

    @classmethod
    def from_skipped(cls, skipped: SkippedSolution) -> "SkippedSolutionResponse":
        return cls(solution_id=skipped.solution_id, reason=skipped.reason)


class LaunchGenerateResponse(BaseModel):
    jobs: list[PlannedJobResponse]
    counts_by_solution: dict[str, int] = Field(
        description="Drafts queued (or, in a dry run, planned) by solution."
    )
    total: int
    capped: bool = Field(
        description="True when `total` is over the limit for one request. A dry run says so, and a real "
        "request over the limit is refused with a 422 that names the limit and the total."
    )
    cap: int = Field(description="The most drafts one request may queue.")
    launch_missing: int = Field(
        description="How many assets the whole launch still had to draft when the request was read, "
        "not only the ones asked for and before this request queued anything."
    )
    review_first: bool = Field(
        description="True when `launch_missing` is over the advice threshold: review each batch of drafts "
        "before asking for the next. Advice only; nothing is blocked."
    )
    skipped: list[SkippedSolutionResponse]

    @classmethod
    def from_result(cls, result: LaunchGenerated) -> "LaunchGenerateResponse":
        return cls(
            jobs=[PlannedJobResponse.from_job(job) for job in result.jobs],
            counts_by_solution=result.counts_by_solution,
            total=result.total,
            capped=result.capped,
            cap=result.cap,
            launch_missing=result.launch_missing,
            review_first=result.review_first,
            skipped=[SkippedSolutionResponse.from_skipped(item) for item in result.skipped],
        )
