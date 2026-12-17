"""``BoardService`` and ``ActivityService.for_launch`` on a migrated database (S32c, ADR-0010), on a copy of
``catalog_min`` whose approver roles are ``pmm`` (gate one) and ``enablement`` (gate two), so the dev
users can hold them. Tiers: ``tier_big`` plans ``brief``, ``classify`` and ``deep_dive``; ``tier_small`` plans
``brief`` and ``classify``; with no tier only ``classify`` is planned. The trigger ``needs_setup`` adds
``setup_guide``; ``extra_note`` is optional at ``tier_big``.

The rules under test: a cell's status follows the plan, the newest draft and the newest job; the board is
read with a fixed number of queries; reading writes nothing; and a launch-wide generate is counted first,
capped, scoped, audited once, and never discards the other solutions' drafts when one is refused."""

import dataclasses
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.freshness import load_freshness_rules
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.llm import MockLLM
from gtm_studio.audit.context import RequestContext, reset_request_context, set_request_context
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.job import Job
from gtm_studio.db.models.solution import ContextSnapshot
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.launch import Launch
from gtm_studio.domain.llm import LLMProviderError
from gtm_studio.domain.readiness import CellStatus
from gtm_studio.domain.solution import Solution
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.board import (
    NO_CONTEXT,
    Board,
    BoardService,
    GenerateRequest,
    TooManyJobsError,
)
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.freshness import FreshnessService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import REPO_ROOT, Settings
from gtm_studio.worker.runner import run_worker

ADMIN_ID = "00000000-0000-4000-8000-000000000001"
VIEWER_ID = "00000000-0000-4000-8000-000000000002"
PMM_ID = "00000000-0000-4000-8000-000000000003"
PEYTON_ID = "00000000-0000-4000-8000-000000000009"  # enablement
NEEDS_SETUP = "facts.needs_setup"
BIG = ["brief", "classify", "deep_dive"]
SMALL = ["brief", "classify"]
NAMING = load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml")


@pytest.fixture
def settings(settings: Settings, dev_role_catalog_dir: Path) -> Settings:
    """The approver roles of ``catalog_min`` renamed to roles the dev users hold."""
    return settings.model_copy(update={"catalog_dir": dev_role_catalog_dir})


def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def casey(add_person: Callable[..., Actor]) -> Actor:
    """A second PMM, on no team: the dev file has one person per role (ADR-0012)."""
    return add_person("Casey Colleague", "pmm")


@pytest.fixture
def peyton(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PEYTON_ID)


@pytest.fixture
def viewer(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, VIEWER_ID)


@pytest.fixture
def admin(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, ADMIN_ID)


@dataclass
class World:
    uow_factory: UnitOfWorkFactory
    settings: Settings
    catalog: CatalogService
    context: ContextService
    jobs: JobService
    board: BoardService
    launches: LaunchService
    solutions: SolutionService

    @property
    def freshness(self) -> FreshnessService:
        return _freshness(self.uow_factory, self.catalog, self.context, self.settings)

    def with_cap(self, max_jobs: int, review_above: int = 100) -> BoardService:
        return BoardService(
            self.uow_factory,
            self.catalog,
            self.jobs,
            self.context,
            self.freshness,
            max_jobs=max_jobs,
            review_above=review_above,
        )

    def launch(self, owner: Actor, name: str = "R1.2027") -> Launch:
        return self.launches.create(owner, name)[0]

    def solution(
        self,
        actor: Actor,
        launch: Launch,
        name: str,
        tier_key: str | None = "tier_big",
        *,
        note: bool = True,
    ) -> Solution:
        solution = self.launches.create_solution_in(actor, launch.id, name)
        if note:
            self.context.add_note(
                actor, solution.id, f"{name} lets agents pause a recording.", "What changes"
            )
        return self.solutions.set_tier(actor, solution.id, tier_key) if tier_key else solution

    def work(self, times: int = 1, llm: MockLLM | None = None) -> MockLLM:
        llm = llm or MockLLM()
        for _ in range(times):
            run_worker(self.settings, llm_client=llm, once=True)
        return llm

    def tag(
        self,
        solution: Solution,
        value: str,
        *,
        keypath: str = "aha.needs_setup",
        confirmed: bool = True,
        kind: Any = "aha_file",
        context_key: str = NEEDS_SETUP,
    ) -> str:
        """A fact tagged with a catalog key, as an Aha! import makes it. Returns the source ID."""
        with self.uow_factory() as uow:
            source = uow.context.add_source(solution.id, kind, "export.csv", PMM_ID, at=utcnow())
            uow.context.add_fact_version(
                solution.id,
                keypath,
                source_id=source.id,
                label="Needs setup",
                value=value,
                context_key=context_key,
                confirmed=confirmed,
            )
            return source.id


def _freshness(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, settings: Settings
) -> FreshnessService:
    return FreshnessService(uow_factory, catalog, context, load_freshness_rules(settings.freshness_file))


@pytest.fixture
def world(uow_factory: UnitOfWorkFactory, settings: Settings) -> World:
    catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    catalog.load_initial()
    assert catalog.state == "ok"
    context = ContextService(uow_factory, catalog=catalog)
    jobs = JobService(uow_factory, catalog, context)
    return World(
        uow_factory,
        settings,
        catalog,
        context,
        jobs,
        BoardService(
            uow_factory,
            catalog,
            jobs,
            context,
            _freshness(uow_factory, catalog, context, settings),
            max_jobs=40,
            review_above=100,
        ),
        LaunchService(uow_factory, NAMING),
        SolutionService(uow_factory, catalog),
    )


def _cells(board: Board, solution: Solution) -> dict[str, CellStatus]:
    return {c.cell.asset_key: c.cell.status for c in board.cells if c.solution_id == solution.id}


def _count(engine: Engine, model: Any) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def _tables(engine: Engine) -> tuple[int, int, int]:
    """Jobs, audit events and snapshots: what a read must leave alone."""
    return _count(engine, Job), _count(engine, AuditEvent), _count(engine, ContextSnapshot)


def _eleven(world: World, pmm: Actor) -> tuple[Launch, list[Solution]]:
    """A launch of 11 solutions at mixed tiers: 4 big, 4 small, 3 with no tier set."""
    launch = world.launch(pmm)
    tiers = ["tier_big", "tier_small", None]
    made = [world.solution(pmm, launch, f"Solution {n:02d}", tiers[n % 3]) for n in range(11)]
    return launch, made


# ------------------------------------------------------------------ the board
def test_the_board_of_a_launch_of_eleven_solutions_at_mixed_tiers(world: World, pmm: Actor) -> None:
    launch, made = _eleven(world, pmm)

    board = world.board.board(pmm, launch.id)

    assert [c.asset_key for c in board.columns] == BIG
    assert [r.name for r in board.rows] == [f"Solution {n:02d}" for n in range(11)]
    by_tier = {s.id: s.tier_key for s in made}
    for solution in made:
        expected = {"tier_big": BIG, "tier_small": SMALL, None: ["classify"]}[by_tier[solution.id]]
        assert sorted(_cells(board, solution)) == sorted(expected)
    assert len(board.cells) == 4 * 3 + 4 * 2 + 3 * 1
    assert {c.cell.status for c in board.cells} == {CellStatus.TO_DRAFT}
    counts = {c.status: c.count for c in board.summary.counts_by_status}
    assert counts[CellStatus.TO_DRAFT] == 23 and sum(counts.values()) == 23
    assert (board.summary.plannable, board.summary.done, board.summary.percent_done) == (23, 0, 0)


def test_a_row_names_the_tier_and_a_solution_with_none_has_a_row_and_one_cell(
    world: World, pmm: Actor
) -> None:
    launch = world.launch(pmm)
    big = world.solution(pmm, launch, "Beta", "tier_big")
    bare = world.solution(pmm, launch, "Alpha", None)

    board = world.board.board(pmm, launch.id)

    assert [(r.solution_id, r.tier_key, r.tier_label) for r in board.rows] == [
        (bare.id, None, None),
        (big.id, "tier_big", "Big"),
    ]
    assert list(_cells(board, bare)) == ["classify"]  # only the asset that recommends a tier


def test_a_solution_whose_tier_left_the_catalog_is_a_row_with_no_cells(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    lost = world.solution(pmm, launch, "Lost", None)
    with world.uow_factory() as uow:
        uow.solutions.set_tier(lost.id, "tier_gone", PMM_ID, at=utcnow())

    board = world.board.board(pmm, launch.id)

    assert [(r.solution_id, r.tier_key, r.tier_label) for r in board.rows] == [(lost.id, "tier_gone", None)]
    assert board.cells == () and board.columns == ()


def _status_counts(readiness: Any) -> dict[CellStatus, int]:
    return {part.status: part.count for part in readiness.counts_by_status if part.count}


def test_the_summary_by_tier_follows_the_catalogs_order_and_adds_up_to_the_launch(
    world: World, pmm: Actor
) -> None:
    """S46d: 4 big, 4 small and 3 with no tier set (_eleven), counted from the cells already loaded."""
    launch, _made = _eleven(world, pmm)

    board = world.board.board(pmm, launch.id)

    assert [(t.tier_key, t.tier_label, t.solutions) for t in board.by_tier] == [
        ("tier_big", "Big", 4),
        ("tier_small", "Small", 4),
        (None, "No tier set", 3),
    ]
    assert [t.readiness.plannable for t in board.by_tier] == [12, 8, 3]
    assert sum(t.readiness.plannable for t in board.by_tier) == board.summary.plannable == 23
    assert [t.solutions for t in board.by_tier] == [4, 4, 3] and sum(t.solutions for t in board.by_tier) == 11


def test_the_summary_by_tier_lists_only_tiers_with_a_solution_and_reads_a_lost_tier_as_none(
    world: World, pmm: Actor
) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Small", "tier_small")
    lost = world.solution(pmm, launch, "Lost", None)
    with world.uow_factory() as uow:
        uow.solutions.set_tier(lost.id, "tier_gone", PMM_ID, at=utcnow())

    board = world.board.board(pmm, launch.id)

    assert [(t.tier_key, t.solutions) for t in board.by_tier] == [("tier_small", 1), (None, 1)]
    assert board.by_tier[1].readiness.plannable == 0  # the lost tier has no plan, so no cells


def test_the_summary_by_role_counts_a_shared_asset_under_each_role(world: World, pmm: Actor) -> None:
    """``brief`` is gate one (pmm), ``deep_dive`` gate two (enablement) and ``classify`` either: so the rows
    add up to more than the launch's own cells."""
    launch, _made = _eleven(world, pmm)

    board = world.board.board(pmm, launch.id)

    assert [(r.role.key) for r in board.by_role] == ["pmm", "enablement"]  # the order the columns name them
    by_role = {r.role.key: r.readiness for r in board.by_role}
    assert by_role["pmm"].plannable == 8 + 11  # brief (8) and classify (11)
    assert by_role["enablement"].plannable == 11 + 4  # classify (11) and deep_dive (4)
    assert by_role["pmm"].plannable + by_role["enablement"].plannable > board.summary.plannable == 23
    assert all(r.role.label for r in board.by_role)


def test_the_summary_by_role_counts_the_readers_own_queue_per_row(
    world: World, pmm: Actor, peyton: Actor
) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_big")
    world.jobs.enqueue_generation(pmm, solution.id, None)
    world.work(3)

    as_pmm = {r.role.key: r.readiness for r in world.board.board(pmm, launch.id).by_role}
    as_peyton = {r.role.key: r.readiness for r in world.board.board(peyton, launch.id).by_role}

    assert _status_counts(as_pmm["pmm"]) == {CellStatus.READY_FOR_REVIEW: 2}  # brief and classify
    assert as_pmm["pmm"].ready_for_my_review == 2
    assert as_pmm["enablement"].ready_for_my_review == 1  # pmm may review classify, not deep_dive
    assert as_peyton["enablement"].ready_for_my_review == 2  # classify and deep_dive
    assert as_peyton["pmm"].ready_for_my_review == 1  # classify
    assert world.board.board(pmm, launch.id).summary.ready_for_my_review == 2


def test_the_summary_by_role_has_no_row_for_assets_nobody_approves(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    assert world.board.board(pmm, launch.id).by_role == ()  # an empty launch


def test_a_cell_follows_its_job_and_its_draft(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_small")

    world.jobs.enqueue_generation(pmm, solution.id, None)
    queued = world.board.board(pmm, launch.id)
    assert set(_cells(queued, solution).values()) == {CellStatus.DRAFTING}
    assert {c.cell.job_status for c in queued.cells} == {"queued"}

    world.work(2)
    done = world.board.board(pmm, launch.id)
    assert set(_cells(done, solution).values()) == {CellStatus.READY_FOR_REVIEW}
    cell = next(c for c in done.cells if c.cell.asset_key == "brief")
    assert (cell.cell.version, cell.cell.job_status, cell.drafted_by_name) == (
        1,
        "succeeded",
        "Priya Marketing",
    )
    assert (
        cell.cell.drafted_by_user_id == PMM_ID and cell.cell.drafted_at is not None and cell.cell.version_id
    )
    assert done.summary.plannable == 2 and done.summary.done == 0  # not approved: S36


def test_a_failed_job_with_no_draft_is_draft_failed(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_small")
    world.jobs.enqueue_generation(pmm, solution.id, None)

    world.work(2, MockLLM.raising(LLMProviderError("ServiceUnavailableError (HTTP 503)")))

    board = world.board.board(pmm, launch.id)
    assert set(_cells(board, solution).values()) == {CellStatus.DRAFT_FAILED}
    assert {c.cell.job_status for c in board.cells} == {"failed"}
    assert all(c.cell.version is None and c.drafted_by_name is None for c in board.cells)


def test_a_failed_redraft_leaves_the_earlier_draft_ready_for_review(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_small")
    world.jobs.enqueue_generation(pmm, solution.id, ["brief"])
    world.work()

    world.jobs.enqueue_generation(pmm, solution.id, ["brief"], regenerate=True)
    assert _cells(world.board.board(pmm, launch.id), solution)["brief"] is CellStatus.DRAFTING
    world.work(1, MockLLM.raising(LLMProviderError("boom (HTTP 500)")))

    cell = next(c for c in world.board.board(pmm, launch.id).cells if c.cell.asset_key == "brief")
    assert cell.cell.status is CellStatus.READY_FOR_REVIEW
    assert (cell.cell.version, cell.cell.job_status) == (1, "failed")


def test_a_planned_asset_the_catalog_has_no_type_for_is_not_available(
    world: World, pmm: Actor, catalog_min_copy: Path
) -> None:
    """``tiers.yaml`` names ``deep_dive`` but the folder is gone: the plan keeps it as ``not_defined``."""
    import shutil

    shutil.rmtree(catalog_min_copy / "asset_types" / "deep_dive")
    catalog = CatalogService(FileCatalogSource(catalog_min_copy), world.uow_factory)
    catalog.load_initial()
    context = ContextService(world.uow_factory, catalog=catalog)
    board = BoardService(
        world.uow_factory,
        catalog,
        JobService(world.uow_factory, catalog, context),
        context,
        _freshness(world.uow_factory, catalog, context, world.settings),
        max_jobs=40,
        review_above=100,
    )
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_big")

    result = board.board(pmm, launch.id)

    assert _cells(result, solution)["deep_dive"] is CellStatus.NOT_AVAILABLE
    assert (result.summary.plannable, result.summary.counts_by_status[0].count) == (2, 1)
    ghost = next(c for c in result.columns if c.asset_key == "deep_dive")
    assert (ghost.name, ghost.gate, ghost.audience) == ("deep_dive", None, None)
    assert "deep_dive" not in {c.asset_key for c in result.coverage}  # no asset type, no approver


# ------------------------------------------------------------------ the plan the board reads
def test_the_board_plans_what_each_solution_shows_for_triggers_opt_ins_and_dead_facts(
    world: World, pmm: Actor
) -> None:
    """The batch reads must reproduce ``plan_for`` for every kind of fact: a true trigger, a false one, an
    unconfirmed one, one whose source was removed, one retired by an import, one the shared profile
    supplied, and an opt-in."""
    launch = world.launch(pmm)
    plain = world.solution(pmm, launch, "01 plain")
    true = world.solution(pmm, launch, "02 true")
    false = world.solution(pmm, launch, "03 false")
    unconfirmed = world.solution(pmm, launch, "04 unconfirmed")
    removed = world.solution(pmm, launch, "05 removed")
    retired = world.solution(pmm, launch, "06 retired")
    profile = world.solution(pmm, launch, "07 profile")
    opted = world.solution(pmm, launch, "08 opted in")
    small = world.solution(pmm, launch, "09 small and true", "tier_small")
    world.tag(true, "yes")
    world.tag(false, "no")
    world.tag(unconfirmed, "true", confirmed=False)
    with world.uow_factory() as uow:
        uow.context.mark_source_removed(world.tag(removed, "true"), PMM_ID, at=utcnow())
    world.tag(retired, "true")
    with world.uow_factory() as uow:
        later = uow.context.add_source(retired.id, "aha_file", "again.csv", PMM_ID, at=utcnow())
        assert uow.context.retire_fact(retired.id, "aha.needs_setup", source_id=later.id) is not None
    world.tag(profile, "true", kind="profile")
    world.solutions.set_optional_asset(pmm, opted.id, "extra_note", True)
    world.tag(small, "1")

    board = world.board.board(pmm, launch.id)

    for solution in (plain, true, false, unconfirmed, removed, retired, profile, opted, small):
        shown = {item.asset_key for item in world.jobs.plan_for(solution.id).items}
        assert set(_cells(board, solution)) == shown, solution.name
    assert "setup_guide" in _cells(board, true) and "setup_guide" in _cells(board, small)
    assert "extra_note" in _cells(board, opted)
    for solution in (plain, false, unconfirmed, removed, retired, profile):
        assert "setup_guide" not in _cells(board, solution), solution.name
    assert [c.asset_key for c in board.columns] == [*BIG, "extra_note", "setup_guide"]


# ------------------------------------------------------------------ rows from the last import
def test_a_row_carries_the_aha_ids_and_the_last_import(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Imported")
    other = world.solution(pmm, launch, "By hand")
    with world.uow_factory() as uow:
        uow.solutions.set_aha_ids(solution.id, "7100000000000000001", "SOL-1", at=utcnow())

    board = world.board.board(pmm, launch.id)

    rows = {r.solution_id: r for r in board.rows}
    assert (rows[solution.id].aha_solution_id, rows[solution.id].aha_reference) == (
        "7100000000000000001",
        "SOL-1",
    )
    assert rows[other.id].aha_solution_id is None
    assert (rows[other.id].changed_in_last_import, rows[other.id].last_import_at) == (False, None)


# ------------------------------------------------------------------ approver coverage
def test_an_asset_nobody_in_the_launch_can_approve_is_not_covered(
    world: World, pmm: Actor, casey: Actor, peyton: Actor
) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause")
    world.launches.add_member(pmm, launch.id, casey.id, "member")

    board = world.board.board(pmm, launch.id)

    coverage = {c.asset_key: c for c in board.coverage}
    assert [c.asset_key for c in board.coverage] == BIG
    assert coverage["brief"].covered is True  # Priya holds pmm
    assert [(r.key, r.label) for r in coverage["brief"].roles] == [("pmm", "Product marketing")]
    assert coverage["deep_dive"].covered is False  # only enablement approves gate two (a second PMM doesn't)
    assert [(r.key, r.label) for r in coverage["deep_dive"].roles] == [("enablement", "Enablement")]

    world.launches.add_member(pmm, launch.id, peyton.id, "member")
    assert {c.asset_key: c.covered for c in world.board.board(pmm, launch.id).coverage} == dict.fromkeys(
        BIG, True
    )


def test_an_inactive_member_covers_nothing(world: World, pmm: Actor, peyton: Actor) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause")
    world.launches.add_member(pmm, launch.id, peyton.id, "member")
    with world.uow_factory() as uow:
        record = uow.identity.get_user(PEYTON_ID)
        assert record is not None
        uow.identity.upsert_user(dataclasses.replace(record, is_active=False))

    covered = {c.asset_key: c.covered for c in world.board.board(pmm, launch.id).coverage}

    assert covered["deep_dive"] is False


def test_an_admin_member_approves_no_gate(world: World, pmm: Actor, admin: Actor) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause")
    world.launches.add_member(pmm, launch.id, admin.id, "owner")
    world.launches.remove_member(pmm, launch.id, pmm.id)  # the admin is now the only member

    covered = {c.asset_key: c.covered for c in world.board.board(admin, launch.id).coverage}

    assert covered == dict.fromkeys(BIG, False)


# ------------------------------------------------------------------ access
def test_anyone_reads_the_board_of_any_launch_and_only_an_unknown_one_is_not_found(
    world: World, pmm: Actor, casey: Actor
) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause")

    assert len(world.board.board(casey, launch.id).rows) == 1  # casey is not on the launch's team
    with pytest.raises(NotFoundError):
        world.board.board(pmm, "99999999-9999-4999-8999-999999999999")


def test_an_admin_reads_the_board_of_a_launch_they_are_not_in(world: World, pmm: Actor, admin: Actor) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause")

    assert len(world.board.board(admin, launch.id).rows) == 1


def test_a_viewer_member_reads_the_board(world: World, pmm: Actor, viewer: Actor) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause")
    world.launches.add_member(pmm, launch.id, viewer.id, "member")

    assert len(world.board.board(viewer, launch.id).rows) == 1


def test_the_board_needs_a_loaded_catalog(world: World, pmm: Actor, no_catalog_settings: Settings) -> None:
    launch = world.launch(pmm)
    empty = CatalogService(FileCatalogSource(no_catalog_settings.catalog_dir), world.uow_factory)
    empty.load_initial()
    context = ContextService(world.uow_factory, catalog=empty)
    board = BoardService(
        world.uow_factory,
        empty,
        JobService(world.uow_factory, empty, context),
        context,
        _freshness(world.uow_factory, empty, context, world.settings),
        max_jobs=40,
        review_above=100,
    )

    with pytest.raises(NotFoundError):
        board.board(pmm, launch.id)
    summary = board.summaries(pmm, [launch.id])  # the dashboard still lists the launch, with nothing counted
    assert list(summary) == [launch.id] and summary[launch.id].plannable == 0


# ------------------------------------------------------------------ a read writes nothing
def test_reading_the_board_and_the_summaries_writes_nothing(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    launch, _ = _eleven(world, pmm)
    before = _tables(migrated_engine)

    world.board.board(pmm, launch.id)
    world.board.summaries(pmm, [launch.id])
    world.work(3)  # a worker with nothing queued does nothing

    assert _tables(migrated_engine) == before
    assert before[0] == 0


# ------------------------------------------------------------------ summaries
def test_summaries_count_every_launch_asked_for_and_leave_out_an_unknown_one(
    world: World, pmm: Actor, casey: Actor, admin: Actor
) -> None:
    mine = world.launch(pmm, "R1.2027")
    theirs = world.launch(casey, "R2.2027")
    world.solution(pmm, mine, "One", "tier_small")
    world.solution(pmm, mine, "Two", "tier_big")
    world.solution(casey, theirs, "Three", "tier_small")
    empty = world.launch(pmm, "R3.2027")

    result = world.board.summaries(
        pmm, [mine.id, theirs.id, empty.id, "99999999-9999-4999-8999-999999999999"]
    )

    assert set(result) == {mine.id, theirs.id, empty.id}  # open to everyone; an unknown ID is left out
    assert (result[mine.id].plannable, result[theirs.id].plannable, result[empty.id].plannable) == (5, 2, 0)
    assert result[mine.id] == world.board.board(pmm, mine.id).summary
    assert world.board.summaries(admin, [mine.id, theirs.id, empty.id]) == {
        k: result[k] for k in (mine.id, theirs.id, empty.id)
    }
    assert world.board.summaries(pmm, []) == {}


def test_a_summary_follows_the_drafts(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_small")
    world.jobs.enqueue_generation(pmm, solution.id, ["brief"])
    world.work()

    counts = {c.status: c.count for c in world.board.summaries(pmm, [launch.id])[launch.id].counts_by_status}

    assert (counts[CellStatus.READY_FOR_REVIEW], counts[CellStatus.TO_DRAFT]) == (1, 1)


# ------------------------------------------------------------------ the query bound
@contextmanager
def _statements(engine: Engine) -> Iterator[list[str]]:
    seen: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


def test_the_board_runs_the_same_queries_for_3_solutions_as_for_12(
    world: World, pmm: Actor, casey: Actor, migrated_engine: Engine
) -> None:
    small = world.launch(pmm, "R1.2027")
    large = world.launch(pmm, "R2.2027")
    world.launches.add_member(pmm, large.id, casey.id, "member")  # more members: still the same queries
    tiers = ["tier_big", "tier_small", None]
    for launch, size in ((small, 3), (large, 12)):
        for n in range(size):
            solution = world.solution(pmm, launch, f"Solution {n:02d}", tiers[n % 3])
            if n % 2 == 0:  # drafts, jobs, opt-ins and trigger facts all present
                keys = None if solution.tier_key else ["classify"]  # no tier: only the recommendation
                world.jobs.enqueue_generation(pmm, solution.id, keys)
            if n % 3 == 0:
                world.tag(solution, "true")
    world.work(8)

    with _statements(migrated_engine) as few:
        world.board.board(pmm, small.id)
    with _statements(migrated_engine) as many:
        world.board.board(pmm, large.id)
    with _statements(migrated_engine) as both:
        world.board.summaries(pmm, [small.id, large.id])
    with _statements(migrated_engine) as one:
        world.board.summaries(pmm, [small.id])

    assert len(few) == len(many), f"{len(few)} statements for 3 solutions, {len(many)} for 12"
    assert len(few) <= 25  # a bound, not a target: it would take a loop over solutions to break it
    assert len(one) == len(both)


def test_the_summary_by_tier_and_role_adds_no_query_as_tiers_grow(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    """S46d: one tier against three (no tier set included) runs the same statements, because the groups are
    made from the rows, columns and cells already loaded. The roles come from the columns the same way, so
    they have no query to add either: this catalog has two approver roles, and both launches show them."""
    one_tier = world.launch(pmm, "R1.2027")
    mixed = world.launch(pmm, "R2.2027")
    for n in range(3):
        world.solution(pmm, one_tier, f"Small {n}", "tier_small")
    for n, tier in enumerate(["tier_big", "tier_small", None, "tier_big", None, "tier_small"]):
        world.solution(pmm, mixed, f"Mixed {n}", tier)

    with _statements(migrated_engine) as few:
        narrow = world.board.board(pmm, one_tier.id)
    with _statements(migrated_engine) as many:
        wide = world.board.board(pmm, mixed.id)

    assert (len(narrow.by_tier), len(wide.by_tier)) == (1, 3)
    assert len(narrow.by_role) == len(wide.by_role) == 2
    assert len(few) == len(many), f"{len(few)} statements for 1 tier, {len(many)} for 3"


# ------------------------------------------------------------------ generate: counted, capped, scoped
def test_a_dry_run_counts_what_a_real_request_queues_and_writes_nothing(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    launch, made = _eleven(world, pmm)
    before = _tables(migrated_engine)

    dry = world.board.generate(pmm, launch.id, GenerateRequest(dry_run=True))

    assert _tables(migrated_engine) == before  # no job, no audit event, no snapshot
    assert dry.total == 23 and dry.capped is False and dry.skipped == ()
    assert all(job.job_id is None for job in dry.jobs) and len(dry.jobs) == 23
    assert dry.counts_by_solution == {
        s.id: {"tier_big": 3, "tier_small": 2, None: 1}[s.tier_key] for s in made
    }

    real = world.board.generate(pmm, launch.id, GenerateRequest())

    assert real.total == dry.total and real.counts_by_solution == dry.counts_by_solution
    assert [(j.solution_id, j.asset_key) for j in real.jobs] == [
        (j.solution_id, j.asset_key) for j in dry.jobs
    ]
    assert all(job.job_id for job in real.jobs) and real.capped is False
    assert _count(migrated_engine, Job) == 23


def test_a_request_queues_jobs_the_worker_drafts_in_plan_order(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_big")

    result = world.board.generate(pmm, launch.id, GenerateRequest())

    assert [j.asset_key for j in result.jobs] == BIG
    queued = world.board.board(pmm, launch.id)
    assert set(_cells(queued, solution).values()) == {CellStatus.DRAFTING}
    world.work(3)
    board = world.board.board(pmm, launch.id)
    assert set(_cells(board, solution).values()) == {CellStatus.READY_FOR_REVIEW}


def test_only_the_missing_assets_are_queued_not_drafted_ones_or_ones_in_flight(
    world: World, pmm: Actor
) -> None:
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_big")
    world.jobs.enqueue_generation(pmm, solution.id, ["brief"])
    world.work()  # brief is drafted
    world.jobs.enqueue_generation(pmm, solution.id, ["classify"])  # classify is queued

    result = world.board.generate(pmm, launch.id, GenerateRequest(dry_run=True))

    assert [(j.solution_id, j.asset_key) for j in result.jobs] == [(solution.id, "deep_dive")]
    again = world.board.generate(pmm, launch.id, GenerateRequest())
    assert [j.asset_key for j in again.jobs] == ["deep_dive"]
    assert world.board.generate(pmm, launch.id, GenerateRequest(dry_run=True)).total == 0
    world.work(2)  # everything is drafted now
    assert world.board.generate(pmm, launch.id, GenerateRequest(dry_run=True)).total == 0


def test_a_failed_asset_is_not_retried_by_a_launch_wide_request(world: World, pmm: Actor) -> None:
    """The job service answers an unchanged request with the failed job, so retrying is a named, explicit
    ``regenerate`` on the solution: the launch-wide request leaves it for the person to choose."""
    launch = world.launch(pmm)
    solution = world.solution(pmm, launch, "Recording pause", "tier_small")
    world.jobs.enqueue_generation(pmm, solution.id, None)
    world.work(2, MockLLM.raising(LLMProviderError("ServiceUnavailableError (HTTP 503)")))

    result = world.board.generate(pmm, launch.id, GenerateRequest())

    assert (result.total, result.jobs) == (0, ())
    assert set(_cells(world.board.board(pmm, launch.id), solution).values()) == {CellStatus.DRAFT_FAILED}


def test_a_request_can_name_solutions_and_assets(world: World, pmm: Actor) -> None:
    launch, made = _eleven(world, pmm)
    chosen = [made[0].id, made[1].id]  # a big one and a small one

    only_solutions = world.board.generate(
        pmm, launch.id, GenerateRequest(solution_ids=tuple(chosen), dry_run=True)
    )
    only_assets = world.board.generate(
        pmm, launch.id, GenerateRequest(asset_keys=("deep_dive",), dry_run=True)
    )
    both = world.board.generate(
        pmm,
        launch.id,
        GenerateRequest(solution_ids=tuple(chosen), asset_keys=("brief", "deep_dive"), dry_run=True),
    )

    assert only_solutions.counts_by_solution == {chosen[0]: 3, chosen[1]: 2}
    assert {j.asset_key for j in only_assets.jobs} == {"deep_dive"} and only_assets.total == 4
    assert sorted((j.solution_id, j.asset_key) for j in both.jobs) == sorted(
        [(chosen[0], "brief"), (chosen[0], "deep_dive"), (chosen[1], "brief")]
    )


@pytest.mark.parametrize(
    "request_",
    [
        GenerateRequest(solution_ids=("99999999-9999-4999-8999-999999999999",)),
        GenerateRequest(asset_keys=("no_such_asset",)),
        GenerateRequest(asset_keys=("extra_note",)),  # a real asset, but no solution of the launch plans it
        GenerateRequest(solution_ids=()),
        GenerateRequest(asset_keys=()),
    ],
)
def test_a_request_naming_something_outside_the_launch_is_refused(
    world: World, pmm: Actor, migrated_engine: Engine, request_: GenerateRequest
) -> None:
    launch, _ = _eleven(world, pmm)
    elsewhere = world.launch(pmm, "R2.2027")
    world.solution(pmm, elsewhere, "Elsewhere")

    for dry_run in (True, False):
        with pytest.raises(InvalidInputError):
            world.board.generate(pmm, launch.id, dataclasses.replace(request_, dry_run=dry_run))
    assert _count(migrated_engine, Job) == 0


def test_a_solution_of_another_launch_cannot_be_named(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm, "R1.2027")
    world.solution(pmm, launch, "Here")
    elsewhere = world.launch(pmm, "R2.2027")
    there = world.solution(pmm, elsewhere, "There")

    with pytest.raises(InvalidInputError):
        world.board.generate(pmm, launch.id, GenerateRequest(solution_ids=(there.id,)))


def test_a_request_over_the_cap_is_refused_with_the_cap_and_the_total_and_queues_nothing(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    launch, made = _eleven(world, pmm)
    small = world.with_cap(5)
    before = _tables(migrated_engine)

    with pytest.raises(TooManyJobsError) as caught:
        small.generate(pmm, launch.id, GenerateRequest())

    assert caught.value.extra == {"cap": 5, "total": 23}
    assert "5" in caught.value.detail and "23" in caught.value.detail
    assert _tables(migrated_engine) == before
    dry = small.generate(pmm, launch.id, GenerateRequest(dry_run=True))  # the dry run says so instead
    assert (dry.total, dry.capped) == (23, True)
    narrowed = small.generate(pmm, launch.id, GenerateRequest(solution_ids=(made[0].id, made[1].id)))
    assert (narrowed.total, narrowed.capped) == (5, False)  # exactly the cap is allowed


def test_the_default_cap_is_twenty_five(settings: Settings) -> None:
    assert settings.launch_generate_max_jobs == 25


def test_the_default_review_threshold_is_one_hundred(settings: Settings) -> None:
    assert settings.launch_generate_review_above == 100


def test_every_answer_carries_the_cap_and_what_the_whole_launch_still_lacks(world: World, pmm: Actor) -> None:
    launch, made = _eleven(world, pmm)

    dry = world.board.generate(pmm, launch.id, GenerateRequest(dry_run=True))
    narrowed = world.board.generate(pmm, launch.id, GenerateRequest(solution_ids=(made[0].id,)))

    assert (dry.cap, dry.total, dry.launch_missing) == (40, 23, 23)
    # the launch-wide figure is read before the request queues anything, and is not the selection's
    assert (narrowed.cap, narrowed.total, narrowed.launch_missing) == (40, 3, 23)
    after = world.board.generate(pmm, launch.id, GenerateRequest(dry_run=True))
    assert (after.total, after.launch_missing) == (20, 20)  # what is still to draft now


def test_review_first_is_set_only_above_the_threshold(world: World, pmm: Actor) -> None:
    launch, _ = _eleven(world, pmm)
    request = GenerateRequest(dry_run=True)

    at = world.with_cap(40, review_above=23).generate(pmm, launch.id, request)
    above = world.with_cap(40, review_above=22).generate(pmm, launch.id, request)

    assert (at.launch_missing, at.review_first) == (23, False)  # exactly the threshold is not above it
    assert (above.launch_missing, above.review_first) == (23, True)


def test_review_first_is_advice_only_and_blocks_nothing(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    launch, _ = _eleven(world, pmm)
    advised = world.with_cap(40, review_above=10)

    dry = advised.generate(pmm, launch.id, GenerateRequest(dry_run=True))
    real = advised.generate(pmm, launch.id, GenerateRequest())

    assert dry.review_first is True and real.review_first is True
    assert real.total == 23 and all(job.job_id for job in real.jobs)  # it still queued the whole request
    assert _count(migrated_engine, Job) == 23


def test_the_threshold_looks_at_the_launch_not_at_the_selection(world: World, pmm: Actor) -> None:
    launch, made = _eleven(world, pmm)
    advised = world.with_cap(40, review_above=10)

    one = advised.generate(pmm, launch.id, GenerateRequest(solution_ids=(made[0].id,), dry_run=True))

    assert one.total == 3 and one.review_first is True  # 3 is under 10, the launch's 23 is not


def test_a_solution_with_no_context_is_skipped_and_the_others_are_queued(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    ready = world.solution(pmm, launch, "With context", "tier_small")
    empty = world.solution(pmm, launch, "Without", "tier_small", note=False)

    dry = world.board.generate(pmm, launch.id, GenerateRequest(dry_run=True))
    real = world.board.generate(pmm, launch.id, GenerateRequest())

    for result in (dry, real):
        assert [(s.solution_id, s.reason) for s in result.skipped] == [(empty.id, NO_CONTEXT)]
        assert result.counts_by_solution == {ready.id: 2} and result.total == 2
    assert _cells(world.board.board(pmm, launch.id), empty) == {
        "brief": CellStatus.TO_DRAFT,
        "classify": CellStatus.TO_DRAFT,
    }


def test_one_solutions_refusal_does_not_discard_the_others(
    world: World, pmm: Actor, migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    launch = world.launch(pmm)
    first = world.solution(pmm, launch, "A first", "tier_small")
    blocked = world.solution(pmm, launch, "B blocked", "tier_small")
    last = world.solution(pmm, launch, "C last", "tier_small")
    real_enqueue = world.jobs.enqueue_generation

    def enqueue(actor: Actor, solution_id: str, *args: Any, **kwargs: Any) -> Any:
        if solution_id == blocked.id:
            from gtm_studio.domain.errors import ConflictError

            raise ConflictError("two requests met")
        return real_enqueue(actor, solution_id, *args, **kwargs)

    monkeypatch.setattr(world.jobs, "enqueue_generation", enqueue)

    result = world.board.generate(pmm, launch.id, GenerateRequest())

    assert result.counts_by_solution == {first.id: 2, last.id: 2} and result.total == 4
    assert [(s.solution_id, s.reason) for s in result.skipped] == [(blocked.id, "two requests met")]
    assert _count(migrated_engine, Job) == 4


def test_a_request_writes_one_launch_event_with_counts_and_the_per_job_events(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    launch, made = _eleven(world, pmm)

    world.board.generate(pmm, launch.id, GenerateRequest(solution_ids=(made[0].id, made[1].id)))

    events = ActivityService(world.uow_factory).for_launch(pmm, launch.id, limit=200).items
    launch_events = [e for e in events if e.action == AuditAction.GENERATION_REQUESTED_FOR_LAUNCH]
    assert len(launch_events) == 1
    event_ = launch_events[0]
    assert (event_.entity_type, event_.entity_id, event_.actor_user_id) == ("launch", launch.id, PMM_ID)
    assert event_.details == {
        "scope": "missing",
        "solutions": 2,
        "jobs": 5,
        "skipped": 0,
        "named_solutions": True,
        "named_assets": False,
        "min_severity": None,
        "include_deferred": None,
    }
    assert sum(e.action == AuditAction.JOB_ENQUEUED for e in events) == 5
    assert sum(e.action == AuditAction.GENERATION_REQUESTED for e in events) == 2
    assert "Solution 00" not in str(event_.details)  # counts, never names


def test_a_request_that_queues_nothing_writes_no_launch_event(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Without", "tier_small", note=False)

    world.board.generate(pmm, launch.id, GenerateRequest())

    events = ActivityService(world.uow_factory).for_launch(pmm, launch.id, limit=200).items
    assert not [e for e in events if e.action == AuditAction.GENERATION_REQUESTED_FOR_LAUNCH]


# ------------------------------------------------------------------ generate: who may ask
def test_a_viewer_member_may_not_generate(
    world: World, pmm: Actor, viewer: Actor, migrated_engine: Engine
) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause")
    world.launches.add_member(pmm, launch.id, viewer.id, "member")

    with pytest.raises(NotPermittedError):
        world.board.generate(viewer, launch.id, GenerateRequest())
    with pytest.raises(NotPermittedError):
        world.board.generate(viewer, launch.id, GenerateRequest(dry_run=True))
    assert _count(migrated_engine, Job) == 0


def test_an_unknown_launch_cannot_be_generated_or_counted(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    for dry_run in (True, False):
        with pytest.raises(NotFoundError):
            world.board.generate(
                pmm, "99999999-9999-4999-8999-999999999999", GenerateRequest(dry_run=dry_run)
            )
    assert _count(migrated_engine, Job) == 0


def test_someone_off_the_team_generates_in_a_launch_with_the_permission(
    world: World, pmm: Actor, casey: Actor, migrated_engine: Engine
) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause", "tier_small")

    dry = world.board.generate(casey, launch.id, GenerateRequest(dry_run=True))
    real = world.board.generate(casey, launch.id, GenerateRequest())

    assert dry.total == real.total == 2
    assert _count(migrated_engine, Job) == 2


def test_a_member_may_generate_in_a_launch_they_do_not_own(
    world: World, pmm: Actor, casey: Actor, migrated_engine: Engine
) -> None:
    launch = world.launch(pmm)
    world.solution(pmm, launch, "Recording pause", "tier_small")
    world.launches.add_member(pmm, launch.id, casey.id, "member")

    result = world.board.generate(casey, launch.id, GenerateRequest())

    assert result.total == 2
    with Session(migrated_engine) as session:
        assert set(session.scalars(select(Job.created_by_user_id))) == {casey.id}


# ------------------------------------------------------------------ the launch's activity
def _events_of(world: World, actor: Actor, launch: Launch, **kwargs: Any) -> list[Any]:
    return ActivityService(world.uow_factory).for_launch(actor, launch.id, limit=200, **kwargs).items


def test_the_activity_covers_the_launch_and_its_solutions_and_nothing_else(
    world: World, pmm: Actor, casey: Actor
) -> None:
    launch = world.launch(pmm, "R1.2027")
    mine = world.solution(pmm, launch, "In the launch")
    elsewhere = world.launch(casey, "R2.2027")
    other = world.solution(casey, elsewhere, "Elsewhere")
    loose = world.solutions.create(pmm, "In no launch")
    world.context.add_note(pmm, loose.id, "A note on a loose solution.", "Loose")

    events = _events_of(world, pmm, launch)

    assert {(e.entity_type, e.entity_id) for e in events} == {("launch", launch.id), ("solution", mine.id)}
    actions = {e.action for e in events}
    assert {"launch.created", "solution.created", "context.note_added", "solution.tier_set"} <= actions
    assert all(other.id != e.entity_id for e in events)


def test_the_activity_is_newest_first_and_pages_with_a_cursor(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)
    for n in range(4):
        world.solution(pmm, launch, f"Solution {n}")
    everything = _events_of(world, pmm, launch)
    service = ActivityService(world.uow_factory)

    first = service.for_launch(pmm, launch.id, limit=5)
    second = service.for_launch(pmm, launch.id, first.next_cursor, limit=5)

    assert [e.occurred_at for e in everything] == sorted((e.occurred_at for e in everything), reverse=True)
    assert first.next_cursor is not None
    assert [e.id for e in first.items + second.items] == [e.id for e in everything][
        : len(first.items + second.items)
    ]
    assert not {e.id for e in first.items} & {e.id for e in second.items}


def test_a_solution_that_left_the_launch_takes_its_events_with_it(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm, "R1.2027")
    target = world.launch(pmm, "R2.2027")
    moved = world.solution(pmm, launch, "Moving on")
    kept = world.solution(pmm, launch, "Staying")
    world.launches.move_solution(pmm, moved.id, target.id)

    events = _events_of(world, pmm, launch)

    assert {e.entity_id for e in events if e.entity_type == "solution"} == {kept.id}


def test_a_launch_with_no_solutions_still_has_its_own_events(world: World, pmm: Actor) -> None:
    launch = world.launch(pmm)

    assert [e.action for e in _events_of(world, pmm, launch)] == ["launch.created"]


def test_the_activity_hides_addresses_unless_the_reader_holds_audit_read(
    world: World, pmm: Actor, admin: Actor
) -> None:
    launch = world.launch(pmm)
    token = set_request_context(
        RequestContext(request_id="req-12345678", ip="203.0.113.9", user_agent="agent/1")
    )
    try:
        world.solution(pmm, launch, "Recording pause")
    finally:
        reset_request_context(token)
    world.launches.add_member(pmm, launch.id, admin.id, "member")

    member_view = _events_of(world, pmm, launch)
    admin_view = _events_of(world, admin, launch)

    assert member_view and all(e.ip is None and e.user_agent is None for e in member_view)
    assert any(e.ip == "203.0.113.9" and e.user_agent == "agent/1" for e in admin_view)
    assert [e.id for e in member_view] == [e.id for e in admin_view]
    assert all(e.request_id is not None for e in member_view if e.action == "solution.created")


def test_anyone_reads_a_launchs_activity_and_an_unknown_launch_is_not_found(
    world: World, pmm: Actor, casey: Actor, admin: Actor
) -> None:
    launch = world.launch(pmm)

    assert ActivityService(world.uow_factory).for_launch(casey, launch.id).items  # not on the team
    with pytest.raises(NotFoundError):
        ActivityService(world.uow_factory).for_launch(pmm, "99999999-9999-4999-8999-999999999999")
    assert ActivityService(world.uow_factory).for_launch(admin, launch.id).items
