"""A launch's board: every solution against every asset its plan asks for, with a status per cell, and the one
action that follows from it, drafting what is missing (S32c, ADR-0010).

The board is a **read model**: it derives each cell from the plan (code, ``domain/planner.py``), the newest
draft and the newest job, and it writes nothing. Drafting stays an explicit, counted user action
(invariant 2): ``generate`` queues jobs only for a person with ``asset:generate`` who is in the launch, after
the person has seen the count (``dry_run``), and never more than ``max_jobs`` at once, so a launch of many
solutions can't run up model costs by surprise. Over ``review_above`` assets still to draft in the launch the
answer also says ``review_first``: advice to review each batch before asking for the next. It blocks nothing
(the cap already makes the person ask again for every batch); the screen words it. Each solution's jobs are
queued by ``JobService``, so every rule it has (tier, context, idempotency, the audit events per job) still
applies.

``board`` and ``summaries`` read in one unit of work with a fixed number of queries, however many solutions
the launch has (the repositories' batch methods): a dashboard must not cost a query per solution.
"""

from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.changes import LastImport
from gtm_studio.domain.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    NotPermittedError,
)
from gtm_studio.domain.freshness import Severity, at_least
from gtm_studio.domain.identity import Actor, Permission, UserRecord
from gtm_studio.domain.jobs import JobView
from gtm_studio.domain.launch import LAUNCH_ENTITY
from gtm_studio.domain.planner import PlanChoices, PlanItem, plan, true_context_keys
from gtm_studio.domain.readiness import (
    Cell,
    CellStatus,
    Column,
    JobInfo,
    Readiness,
    RoleRef,
    RoleSummary,
    StaleInfo,
    TierSummary,
    VersionInfo,
    approver_coverage,
    board_columns,
    can_review,
    cell_status,
    summarize,
    summarize_by_role,
    summarize_by_tier,
)
from gtm_studio.domain.review import ReviewRecord, reviewable_asset_keys
from gtm_studio.domain.solution import Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.directory import UNKNOWN_USER, role_labels_by_key
from gtm_studio.services.freshness import FreshnessService, Measured
from gtm_studio.services.jobs import JobService
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWork, UnitOfWorkFactory

GenerateScope = Literal["missing", "needs_update"]
NO_CONTEXT = "no context yet: add a note, a document or an Aha! row first"
_NOT_A_GENERATOR = "you may not generate assets"
_MAX_JOBS_HINT = "choose fewer solutions or assets"


class TooManyJobsError(InvalidInputError):
    """A launch-wide request would queue more drafts than one request may (422). ``extra`` carries ``cap``
    and ``total`` so a screen can ask the person to narrow the request."""

    def __init__(self, cap: int, total: int) -> None:
        super().__init__(
            f"this would queue {total} drafts, more than the limit of {cap} for one request: {_MAX_JOBS_HINT}"
        )
        self.extra = {"cap": cap, "total": total}


@dataclass(frozen=True)
class BoardRow:
    """One solution of the launch."""

    solution_id: str
    name: str
    tier_key: str | None
    tier_label: str | None
    aha_solution_id: str | None
    aha_reference: str | None
    changed_in_last_import: bool
    last_import_at: datetime | None


@dataclass(frozen=True)
class BoardCell:
    """The status of one asset of one solution, with the names of whoever drafted it and whoever decided on
    it last. ``can_review`` is true when the person asking holds an approver role for the asset and has a
    decision open on it (approve or ask for changes; reopen)."""

    solution_id: str
    cell: Cell
    drafted_by_name: str | None
    reviewed_by_name: str | None = None
    can_review: bool = False
    last_change_by_name: str | None = None  # who made the latest change that makes the draft stale (S37)


@dataclass(frozen=True)
class BoardCoverage:
    """Who may approve one asset, and whether the launch has such a person."""

    asset_key: str
    roles: tuple[RoleRef, ...]
    covered: bool


@dataclass(frozen=True)
class Board:
    columns: tuple[Column, ...]
    rows: tuple[BoardRow, ...]
    cells: tuple[BoardCell, ...]
    summary: Readiness
    coverage: tuple[BoardCoverage, ...]
    by_tier: tuple[TierSummary, ...] = ()
    by_role: tuple[RoleSummary, ...] = ()


@dataclass(frozen=True)
class GenerateRequest:
    """Which drafts to queue. ``scope`` ``missing`` is the cells with no draft yet; ``needs_update`` (S37) is
    the stale drafts, redrafted from what changed, at ``min_severity`` or worse and leaving out the ones a
    person deferred unless ``include_deferred``. ``None`` for ``solution_ids`` or ``asset_keys`` means all of
    them."""

    scope: GenerateScope = "missing"
    solution_ids: tuple[str, ...] | None = None
    asset_keys: tuple[str, ...] | None = None
    dry_run: bool = False
    min_severity: Severity | None = None
    include_deferred: bool = False


@dataclass(frozen=True)
class PlannedJob:
    """One draft a request queues (``job_id`` is None in a dry run, which queues nothing)."""

    solution_id: str
    asset_key: str
    job_id: str | None


@dataclass(frozen=True)
class SkippedSolution:
    """A solution the request could not queue anything for, and why (``detail`` is written for people)."""

    solution_id: str
    reason: str


@dataclass(frozen=True)
class LaunchGenerated:
    """What a launch-wide request queued (or, in a dry run, would queue). ``capped`` is true when ``total`` is
    over the per-request limit ``cap``: a dry run says so and a real request is refused instead (422).
    ``launch_missing`` is how many assets the whole launch still had to draft when the request was read (the
    board's "to draft" count, not only the selection, and before this request queued anything), and
    ``review_first`` is true when that is over the advice threshold."""

    jobs: tuple[PlannedJob, ...]
    counts_by_solution: dict[str, int]
    total: int
    capped: bool
    cap: int
    launch_missing: int
    review_first: bool
    skipped: tuple[SkippedSolution, ...] = field(default=())


@dataclass(frozen=True)
class _Entry:
    """One solution with its plan and the status of each planned asset."""

    solution: Solution
    tier_label: str | None
    items: tuple[PlanItem, ...]
    cells: tuple[Cell, ...]


class BoardService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        jobs: JobService,
        context: ContextService,
        freshness: FreshnessService,
        *,
        max_jobs: int,
        review_above: int,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._jobs = jobs
        self._context = context
        self._freshness = freshness
        self._max_jobs = max_jobs
        self._review_above = review_above

    # ---- reads
    def board(self, actor: Actor, launch_id: str) -> Board:
        """The launch's board. ``NotFoundError`` for an unknown launch and for no loaded catalog. A solution
        whose tier is no longer in the catalog is a row with no cells until its tier is set again."""
        catalog = self._catalog.current
        fresh = self._fresh_for(actor, [launch_id], launch_id)
        with self._uow_factory() as uow:
            _launch, members = LaunchAccess.require_launch(uow, actor, launch_id)
            entries = _entries(uow, catalog, [launch_id], fresh)
            last = uow.aha_imports.last_for([entry.solution.id for entry in entries])
            named = {
                person
                for entry in entries
                for c in entry.cells
                for person in (c.drafted_by_user_id, c.reviewed_by_user_id, c.last_change_by_user_id)
                if person
            }
            users = {u.id: u for u in uow.identity.get_users([m.user_id for m in members] + sorted(named))}
            labels = role_labels_by_key(uow)

        member_roles = {
            role
            for member in members
            if (user := users.get(member.user_id)) is not None and user.is_active
            for role in user.roles
        }
        columns = board_columns(catalog, [entry.items for entry in entries], labels)
        position = {column.asset_key: index for index, column in enumerate(columns)}
        reviewable = reviewable_asset_keys(actor, catalog)
        cells = [
            BoardCell(
                entry.solution.id,
                cell,
                _display_name(users, cell.drafted_by_user_id),
                _display_name(users, cell.reviewed_by_user_id),
                can_review(cell, reviewable),
                _display_name(users, cell.last_change_by_user_id),
            )
            for entry in entries
            for cell in sorted(entry.cells, key=lambda c: position[c.asset_key])
        ]
        coverage = [
            BoardCoverage(
                item.asset_key,
                tuple(RoleRef(role, labels.get(role, role)) for role in item.roles),
                item.covered,
            )
            for item in approver_coverage([column.asset_key for column in columns], catalog, member_roles)
        ]
        # The summary's groups come from what is already loaded: no query of their own, whatever the number
        # of tiers and roles.
        by_tier = summarize_by_tier(
            ((entry.solution.id, entry.solution.tier_key) for entry in entries),
            ((tier.key, tier.label) for tier in catalog.tiers_by_rank()),
            ((item.solution_id, item.cell) for item in cells),
            reviewable,
        )
        by_role = summarize_by_role(columns, (item.cell for item in cells), reviewable)
        return Board(
            columns=tuple(columns),
            rows=tuple(_row(entry, last.get(entry.solution.id)) for entry in entries),
            cells=tuple(cells),
            summary=summarize((cell.cell for cell in cells), reviewable),
            coverage=tuple(coverage),
            by_tier=by_tier,
            by_role=by_role,
        )

    def summaries(self, actor: Actor, launch_ids: Collection[str]) -> dict[str, Readiness]:
        """The readiness of each of these launches (launches are open to every signed-in person, ADR-0011); an
        ID that is no launch is left out, not an error. With no catalog loaded every readiness is empty. One
        set of queries for all the launches, so the dashboard costs the same for 3 launches as for 30."""
        wanted = set(launch_ids)
        if not wanted:
            return {}
        with self._uow_factory() as uow:
            allowed = wanted & {launch.id for launch in uow.launches.list_all(include_archived=True)}
            try:
                catalog = self._catalog.current
            except NotFoundError:
                return {launch_id: Readiness.empty() for launch_id in allowed}
        fresh = self._fresh_for(actor, sorted(allowed))
        with self._uow_factory() as uow:
            entries = _entries(uow, catalog, sorted(allowed), fresh)
        cells: dict[str, list[Cell]] = {launch_id: [] for launch_id in allowed}
        for entry in entries:
            if entry.solution.launch_id in cells:
                cells[entry.solution.launch_id].extend(entry.cells)
        reviewable = reviewable_asset_keys(actor, catalog)
        return {launch_id: summarize(found, reviewable) for launch_id, found in cells.items()}

    def _fresh_for(
        self, actor: Actor, launch_ids: Collection[str], must_exist: str | None = None
    ) -> dict[tuple[str, str], Measured]:
        """The freshness of the newest draft of each asset of these launches' solutions. With ``must_exist``
        the launch is checked first, so an unknown launch is a 404 before anything is measured."""
        with self._uow_factory() as uow:
            if must_exist is not None:
                LaunchAccess.require_launch(uow, actor, must_exist)
            ids = [s.id for s in uow.solutions.list_for_launches(list(launch_ids))]
        return self._freshness.for_solutions(ids)

    # ---- the explicit action
    def generate(self, actor: Actor, launch_id: str, request: GenerateRequest) -> LaunchGenerated:
        """Queue drafts for the launch. Scope ``missing``: each planned asset that can be drafted and has
        neither a draft nor a job in flight, for the solutions and assets the request names (all when it
        names none). A failed asset is not retried here: ask for it by name on its solution. Scope
        ``needs_update`` (S37): the stale drafts at ``min_severity`` or worse, redrafted from what changed,
        leaving out the deferred ones unless ``include_deferred``.

        A solution with nothing to draft it from (no context) is listed in ``skipped``, as is one whose
        request the job service refuses (it names the reason); the others are still queued. ``dry_run``
        writes nothing and says how many drafts a real request would queue, and ``capped`` when that is over
        the limit. A real request over the limit is a ``TooManyJobsError`` (422) and queues nothing.

        ``NotPermittedError`` without ``asset:generate``. ``NotFoundError`` for an unknown launch.
        ``InvalidInputError`` for a solution that is not in the launch, an asset no
        solution of it plans, or an empty list. Writes one ``generation.requested_for_launch`` event when
        anything was queued, besides the per-solution events ``JobService`` writes."""
        if Permission.ASSET_GENERATE not in actor.permissions:
            raise NotPermittedError(_NOT_A_GENERATOR)
        catalog = self._catalog.current
        fresh = self._fresh_for(actor, [launch_id], launch_id)
        with self._uow_factory() as uow:
            LaunchAccess.require_launch(uow, actor, launch_id)
            entries = _entries(uow, catalog, [launch_id], fresh)
        wanted = _select(entries, request)
        redraft = request.scope == "needs_update"
        floor: Severity = request.min_severity or "minor"
        launch_missing = sum(
            1 for entry in entries for cell in entry.cells if cell.status is CellStatus.TO_DRAFT
        )
        review_first = launch_missing > self._review_above

        planned: dict[str, list[str]] = {}
        skipped: list[SkippedSolution] = []
        for entry in entries:
            keys = [
                item.asset_key
                for item, cell in zip(entry.items, entry.cells, strict=True)
                if _wanted_cell(cell, redraft, floor, request.include_deferred)
                and wanted.admits(entry.solution.id, item.asset_key)
            ]
            if not keys:
                continue
            if not self._context.has_context(entry.solution.id):
                skipped.append(SkippedSolution(entry.solution.id, NO_CONTEXT))
                continue
            planned[entry.solution.id] = keys
        total = sum(len(keys) for keys in planned.values())

        if request.dry_run:
            jobs = tuple(PlannedJob(sid, key, None) for sid, keys in planned.items() for key in keys)
            return LaunchGenerated(
                jobs,
                {sid: len(keys) for sid, keys in planned.items()},
                total,
                total > self._max_jobs,
                self._max_jobs,
                launch_missing,
                review_first,
                tuple(skipped),
            )
        if total > self._max_jobs:
            raise TooManyJobsError(self._max_jobs, total)

        queued: list[PlannedJob] = []
        for solution_id, keys in planned.items():
            try:
                views = self._jobs.enqueue_generation(actor, solution_id, keys, regenerate=redraft)
            except (ConflictError, InvalidInputError, NotFoundError) as exc:
                # One solution's refusal (its tier changed, two requests met) must not discard the drafts
                # already queued for the others: say so and go on.
                skipped.append(SkippedSolution(solution_id, exc.detail))
                continue
            queued += [_planned(solution_id, view) for view in views]
        counts = Counter(job.solution_id for job in queued)
        if queued:
            with self._uow_factory() as uow:
                uow.audit.record(
                    actor,
                    AuditAction.GENERATION_REQUESTED_FOR_LAUNCH,
                    LAUNCH_ENTITY,
                    launch_id,
                    details={
                        "scope": request.scope,
                        "solutions": len(counts),
                        "jobs": len(queued),
                        "skipped": len(skipped),
                        "named_solutions": request.solution_ids is not None,
                        "named_assets": request.asset_keys is not None,
                        "min_severity": request.min_severity if redraft else None,
                        "include_deferred": request.include_deferred if redraft else None,
                    },
                )
        return LaunchGenerated(
            tuple(queued),
            dict(counts),
            len(queued),
            False,
            self._max_jobs,
            launch_missing,
            review_first,
            tuple(skipped),
        )


def _wanted_cell(cell: Cell, redraft: bool, floor: Severity, include_deferred: bool) -> bool:
    """Whether a request queues this cell: with no draft yet (``missing``), or stale at ``floor`` or worse
    and not deferred unless the request includes them (``needs_update``)."""
    if not redraft:
        return cell.status is CellStatus.TO_DRAFT
    return (
        cell.status in (CellStatus.NEEDS_UPDATE, CellStatus.APPROVED_NEEDS_UPDATE)
        and at_least(cell.severity, floor)
        and (include_deferred or not cell.deferred)
    )


@dataclass(frozen=True)
class _Wanted:
    solutions: frozenset[str] | None
    assets: frozenset[str] | None

    def admits(self, solution_id: str, asset_key: str) -> bool:
        return (self.solutions is None or solution_id in self.solutions) and (
            self.assets is None or asset_key in self.assets
        )


def _select(entries: list[_Entry], request: GenerateRequest) -> _Wanted:
    """The solutions and assets a request names, checked against the launch's own board."""
    solutions: frozenset[str] | None = None
    if request.solution_ids is not None:
        if not request.solution_ids:
            raise InvalidInputError("no solutions requested")
        solutions = frozenset(request.solution_ids)
        if not solutions <= {entry.solution.id for entry in entries}:
            raise InvalidInputError("a solution in the request is not part of this launch")
    assets: frozenset[str] | None = None
    if request.asset_keys is not None:
        if not request.asset_keys:
            raise InvalidInputError("no assets requested")
        assets = frozenset(request.asset_keys)
        planned = {item.asset_key for entry in entries for item in entry.items}
        if not assets <= planned:
            raise InvalidInputError("an asset in the request is not part of this launch's plan")
    return _Wanted(solutions, assets)


def _planned(solution_id: str, view: JobView) -> PlannedJob:
    return PlannedJob(solution_id, view.asset_key, view.id)


def _display_name(users: dict[str, UserRecord], user_id: str | None) -> str | None:
    if user_id is None:
        return None
    user = users.get(user_id)
    return user.display_name if user is not None else UNKNOWN_USER


def _row(entry: _Entry, last: LastImport | None) -> BoardRow:
    solution = entry.solution
    return BoardRow(
        solution_id=solution.id,
        name=solution.name,
        tier_key=solution.tier_key,
        tier_label=entry.tier_label,
        aha_solution_id=solution.aha_solution_id,
        aha_reference=solution.aha_reference,
        changed_in_last_import=last.changed if last else False,
        last_import_at=last.at if last else None,
    )


def _entries(
    uow: UnitOfWork,
    catalog: Catalog,
    launch_ids: Iterable[str],
    fresh: dict[tuple[str, str], Measured],
) -> list[_Entry]:
    """Every solution of these launches with its plan and the status of each planned asset, sorted by name.
    ``fresh`` is the freshness of the newest drafts (``FreshnessService.for_solutions``). A fixed number of
    queries, whatever the number of solutions: this is what the board's query bound rests on."""
    solutions = sorted(
        uow.solutions.list_for_launches(list(launch_ids)), key=lambda s: (s.name.casefold(), s.id)
    )
    ids = [solution.id for solution in solutions]
    facts = uow.context.tagged_facts(ids)
    opted_in = uow.solutions.opted_in_assets_many(ids)
    versions = uow.assets.latest_versions(ids)
    reviews = uow.reviews.latest_by_version([info.version_id for info in versions.values()])
    jobs = uow.jobs.latest_by_asset(ids)
    tiers = {tier.key: tier.label for tier in catalog.tiers.tiers}

    entries: list[_Entry] = []
    for solution in solutions:
        if solution.tier_key is not None and solution.tier_key not in tiers:
            items: tuple[PlanItem, ...] = ()  # the tier left the catalog: no plan until it is set again
        else:
            choices = PlanChoices(
                true_context_keys(facts.get(solution.id, [])), opted_in.get(solution.id, frozenset())
            )
            items = plan(catalog, solution.tier_key, choices).items
        cells = tuple(
            cell_status(
                item,
                versions.get((solution.id, item.asset_key)),
                _job_info(jobs.get((solution.id, item.asset_key))),
                _review_of(versions.get((solution.id, item.asset_key)), reviews),
                _stale_info(fresh.get((solution.id, item.asset_key))),
            )
            for item in items
        )
        entries.append(
            _Entry(solution, tiers.get(solution.tier_key) if solution.tier_key else None, items, cells)
        )
    return entries


def _stale_info(measured: Measured | None) -> StaleInfo | None:
    """What a cell needs from a stale draft's freshness; None for a fresh or kept draft."""
    if measured is None or not measured.stale or measured.severity is None:
        return None
    return StaleInfo(
        measured.severity,
        measured.deferred,
        measured.freshness.stale_since,
        measured.last_change_by_user_id,
    )


def _review_of(info: VersionInfo | None, reviews: dict[str, ReviewRecord]) -> ReviewRecord | None:
    return reviews.get(info.version_id) if info is not None else None


def _job_info(job: JobView | None) -> JobInfo | None:
    return JobInfo(job.status) if job is not None else None
