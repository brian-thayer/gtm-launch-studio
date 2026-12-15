"""``FreshnessService`` and what it feeds, on a migrated database (S37, ADR-0003, ADR-0010), on a copy of
``catalog_min`` whose approver roles are ``pmm`` (gate one: ``brief``, ``classify``) and
``product_enablement`` (gate two: ``deep_dive``). Every asset asks for ``facts.summary``. ``tier_big`` plans
all three assets, ``tier_small`` plans ``brief`` and ``classify``. The mock writer cites the first facts of
the context, so a solution with one note has a draft that cites exactly ``note.1``.

The rules under test: a draft is stale only when a fact it cited changed or left, a fact its asset asks for
arrived, or the tier changed; severity is advice from ``config/freshness.yaml``; a stale draft is **never**
redrafted by itself (invariant 2); a keep belongs to the asset's approver role and leaves an approval
standing; a deferral holds only while the same changes are outstanding; and the board, the pack and the lists
read freshness in a fixed number of queries."""

import csv
import io
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.aha import LocalAhaTableReader
from gtm_studio.adapters.freshness import load_freshness_rules
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.llm import MockLLM
from gtm_studio.adapters.llm.mock import default_responder
from gtm_studio.adapters.storage import LocalBlobStore
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.job import Job
from gtm_studio.db.models.review import AssetDeferral, AssetReview
from gtm_studio.domain.aha import AhaColumnsConfig, AhaLimits, RowField
from gtm_studio.domain.aha_launch import (
    GroupChoice,
    GroupTarget,
    LaunchImported,
    LaunchImportRequest,
    RowChoice,
)
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.freshness import FreshnessSummary, cited_keypaths
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.launch import Launch
from gtm_studio.domain.llm import GenerationRequest
from gtm_studio.domain.readiness import CellStatus
from gtm_studio.domain.review import Decision, ReviewState
from gtm_studio.domain.solution import Solution
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.board import BoardService, GenerateRequest
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.freshness import (
    NOTHING_TO_DEFER,
    NOTHING_TO_KEEP,
    FreshnessService,
    Measured,
)
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.reviews import STALE_NOT_KEPT, ReviewService
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import REPO_ROOT, Settings
from gtm_studio.worker.runner import run_worker

ADMIN_ID = "00000000-0000-4000-8000-000000000001"
VIEWER_ID = "00000000-0000-4000-8000-000000000002"
PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"
PEYTON_ID = "00000000-0000-4000-8000-000000000009"  # product_enablement: gate two
NAMING = load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml")

NOTE = "Recording pause lets agents pause a recording and resume it later in the same call."
EDITED = "Recording pause lets agents pause a recording and resume it afterwards in the same call."
REWRITTEN = "Supervisors can export every call to the archive nightly, and agents never see the export."


@pytest.fixture
def settings(settings: Settings, dev_role_catalog_dir: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": dev_role_catalog_dir})


def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def product(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PRODUCT_ID)


@pytest.fixture
def peyton(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PEYTON_ID)


@pytest.fixture
def admin(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, ADMIN_ID)


@pytest.fixture
def viewer(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, VIEWER_ID)


@dataclass
class World:
    uow_factory: UnitOfWorkFactory
    settings: Settings
    catalog: CatalogService
    context: ContextService
    jobs: JobService
    solutions: SolutionService
    launches: LaunchService
    freshness: FreshnessService
    reviews: ReviewService
    board: BoardService
    llm: MockLLM

    def solution(self, actor: Actor, name: str = "Recording pause", *, tier: str = "tier_big") -> Solution:
        """A solution at ``tier`` with one note (``note.1``), made by ``actor`` (who may set a tier)."""
        solution = self.solutions.create(actor, name)
        self.context.add_note(actor, solution.id, NOTE, "What changes")
        return self.solutions.set_tier(actor, solution.id, tier)

    def in_launch(self, actor: Actor, launch: Launch, name: str, *, tier: str = "tier_big") -> Solution:
        solution = self.launches.create_solution_in(actor, launch.id, name)
        self.context.add_note(actor, solution.id, NOTE, "What changes")
        return self.solutions.set_tier(actor, solution.id, tier)

    def draft(
        self, actor: Actor, solution: Solution, asset_key: str = "brief", *, again: bool = False
    ) -> str:
        """Queue the asset's draft and run the worker once. Returns the new version's ID."""
        self.jobs.enqueue_generation(actor, solution.id, [asset_key], regenerate=again)
        run_worker(self.settings, llm_client=self.llm, once=True)
        with self.uow_factory() as uow:
            return uow.assets.latest_versions([solution.id])[(solution.id, asset_key)].version_id

    def cited(self, version_id: str) -> list[str]:
        with self.uow_factory() as uow:
            version = uow.assets.get_version(version_id)
        assert version is not None
        return cited_keypaths([(entry[0], entry[1]) for entry in version.manifest])

    def edit(self, solution: Solution, keypath: str, value: str, *, user_id: str = PRODUCT_ID) -> None:
        """A person supplies a new value for a fact (as an import would)."""
        with self.uow_factory() as uow:
            fact = next(f for f in uow.context.current_facts(solution.id) if f.keypath == keypath)
            source = uow.context.add_source(
                solution.id, "aha_file", "export.csv", user_id, at=datetime.now(UTC)
            )
            uow.context.add_fact_version(
                solution.id,
                keypath,
                source_id=source.id,
                label=fact.label,
                value=value,
                context_key=fact.context_key,
            )

    def tag(self, solution: Solution, value: str, *, keypath: str = "aha.summary") -> None:
        """A new fact filed under ``facts.summary``, the key every asset asks for."""
        with self.uow_factory() as uow:
            source = uow.context.add_source(
                solution.id, "aha_file", "export.csv", PRODUCT_ID, at=datetime.now(UTC)
            )
            uow.context.add_fact_version(
                solution.id,
                keypath,
                source_id=source.id,
                label="Summary",
                value=value,
                context_key="facts.summary",
            )

    def measured(self, solution: Solution, asset_key: str = "brief") -> Measured:
        return self.freshness.for_solutions([solution.id])[(solution.id, asset_key)]

    def state(self, version_id: str) -> ReviewState:
        with self.uow_factory() as uow:
            record = uow.reviews.latest_by_version([version_id]).get(version_id)
        return record.state if record else ReviewState.READY_FOR_REVIEW

    def work(self, times: int = 1) -> None:
        for _ in range(times):
            run_worker(self.settings, llm_client=self.llm, once=True)


@pytest.fixture
def world(uow_factory: UnitOfWorkFactory, settings: Settings) -> World:
    catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    catalog.load_initial()
    assert catalog.state == "ok"
    context = ContextService(uow_factory, catalog=catalog)
    jobs = JobService(uow_factory, catalog, context)
    freshness = FreshnessService(uow_factory, catalog, context, load_freshness_rules(settings.freshness_file))
    return World(
        uow_factory,
        settings,
        catalog,
        context,
        jobs,
        SolutionService(uow_factory, catalog),
        LaunchService(uow_factory, NAMING),
        freshness,
        ReviewService(uow_factory, catalog, freshness=freshness),
        BoardService(uow_factory, catalog, jobs, context, freshness, max_jobs=40, review_above=100),
        MockLLM(),
    )


def _count(db_session: Session, model: Any) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(model)) or 0


def _events(db_session: Session, action: AuditAction) -> list[AuditEvent]:
    db_session.expire_all()
    return list(db_session.scalars(select(AuditEvent).where(AuditEvent.action == action.value)))


# ------------------------------------------------------------------------ what makes a draft stale
def test_a_new_draft_is_fresh_and_a_small_edit_to_a_cited_fact_makes_it_minor(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    assert world.cited(version) == ["note.1"]
    assert world.measured(solution).summary == FreshnessSummary(False, None, 0, 1, False)

    world.edit(solution, "note.1", EDITED)

    found = world.measured(solution)
    assert found.summary == FreshnessSummary(True, "minor", 1, 1, False)
    (delta,) = found.freshness.changed
    assert (delta.change.old, delta.change.new) == (NOTE, EDITED)
    assert found.last_change_by_user_id == PRODUCT_ID


def test_rewriting_a_cited_fact_is_moderate_and_removing_its_source_is_major(
    world: World, pmm: Actor
) -> None:
    rewritten, removed = world.solution(pmm, "A"), world.solution(pmm, "B")
    world.draft(pmm, rewritten)
    world.draft(pmm, removed)
    # a second note keeps the solution drafted-from-something after the cited one goes
    world.context.add_note(pmm, removed.id, "Agents also get a keyboard shortcut.", "Shortcut")
    world.edit(rewritten, "note.1", REWRITTEN)
    with world.uow_factory() as uow:
        source_id = next(f.source.id for f in uow.context.current_facts(removed.id) if f.keypath == "note.1")
    world.context.remove_source(pmm, removed.id, source_id)

    assert world.measured(rewritten).severity == "moderate"
    gone = world.measured(removed)
    assert gone.severity == "major"
    (delta,) = gone.freshness.removed
    assert (delta.change.kind, delta.change.old, delta.change.new) == ("retired", NOTE, None)


def test_a_fact_nobody_cited_and_nobody_asked_for_leaves_the_draft_fresh(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    world.draft(pmm, solution)

    world.context.add_note(pmm, solution.id, "The press release goes out on Tuesday.", "Press")

    assert world.measured(solution).stale is False  # the old whole-snapshot hint would have said stale
    assert world.context.current_snapshot_hash(solution.id) != _hash_of_draft(world, solution)


def _hash_of_draft(world: World, solution: Solution) -> str:
    with world.uow_factory() as uow:
        version = uow.assets.get_version(_newest(world, solution))
    assert version is not None
    return version.snapshot_hash


def test_a_new_fact_the_asset_asks_for_makes_the_draft_major(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    world.draft(pmm, solution)

    world.tag(solution, "Pause and resume a recording.")

    found = world.measured(solution)
    assert (found.stale, found.severity) == (True, "major")
    (added,) = found.freshness.added_required
    assert (added.keypath, added.context_key) == ("aha.summary", "facts.summary")


def test_a_tier_change_makes_a_draft_major_but_not_the_tier_recommendation(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    world.draft(pmm, solution, "brief")
    world.draft(pmm, solution, "classify")

    changed = world.solutions.set_tier(pmm, solution.id, "tier_small")

    brief, classify = world.measured(solution, "brief"), world.measured(solution, "classify")
    assert (brief.freshness.tier_changed, brief.severity) == (True, "major")
    assert brief.freshness.stale_since == changed.tier_set_at
    assert classify.stale is False  # the asset that decides the tier is not written for one


def test_nothing_the_world_does_queues_a_job_by_itself(world: World, pmm: Actor, db_session: Session) -> None:
    """Invariant 2: a stale draft waits for a person."""
    solution = world.solution(pmm)
    world.draft(pmm, solution)
    jobs, requested = _count(db_session, Job), len(_events(db_session, AuditAction.GENERATION_REQUESTED))

    world.edit(solution, "note.1", REWRITTEN)
    world.tag(solution, "A new summary.")
    world.solutions.set_tier(pmm, solution.id, "tier_small")
    world.measured(solution)
    world.freshness.for_version(pmm, _newest(world, solution))

    assert (_count(db_session, Job), len(_events(db_session, AuditAction.GENERATION_REQUESTED))) == (
        jobs,
        requested,
    )


def _newest(world: World, solution: Solution, asset_key: str = "brief") -> str:
    with world.uow_factory() as uow:
        return uow.assets.latest_versions([solution.id])[(solution.id, asset_key)].version_id


# ---------------------------------------------------- a re-import: who, which import, when, and no job
CONFIG = AhaColumnsConfig(
    row_name_aliases=("Solution name",),
    ignore_patterns=(r"(?:.* )?comments?",),
    record_prefixes=("solution",),
    solution_id=RowField(("Solution ID",), required=True),
    solution_reference=RowField(("Solution reference #",), required=True),
    launch_name=RowField(("Product launch name",)),
)
HEADERS = ["Solution name", "Product launch name", "Solution ID", "Solution reference #", "Description"]
R1 = "R1.2027"


def _csv(description: str) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADERS)
    writer.writerow(["Recording pause", R1, "7001", "SOL-1", description])
    return out.getvalue().encode()


def _ticks() -> Iterator[datetime]:
    moment = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    while True:
        yield moment
        moment += timedelta(seconds=1)


def _aha(world: World) -> AhaImportService:
    ticks = _ticks()
    return AhaImportService(
        world.uow_factory,
        world.catalog,
        CONFIG,
        naming=NAMING,
        blobs=LocalBlobStore(world.settings.storage_dir / "blobs"),
        reader=LocalAhaTableReader(AhaLimits()),
        limits=AhaLimits(),
        clock=lambda: next(ticks),
    )


def _import(aha: AhaImportService, actor: Actor, data: bytes, group: GroupChoice) -> LaunchImported:
    blob = aha.launch_preview(actor, "export.csv", data, sheet="CSV").blob_key
    return aha.launch_import(actor, LaunchImportRequest(blob, "CSV", [group], [RowChoice(0)]))


def test_re_importing_a_changed_export_marks_the_draft_stale_names_who_and_queues_nothing(
    world: World, pmm: Actor, product: Actor, db_session: Session, uow_factory: UnitOfWorkFactory
) -> None:
    """The safety rule (invariant 2) on the real path: a changed Aha! export is a raw field change."""
    aha = _aha(world)
    first = _import(
        aha, pmm, _csv("Pause and resume a recording."), GroupChoice(R1, GroupTarget("create", name=R1))
    )
    solution = world.solutions.get(first.solutions_created[0].solution_id)
    launch_id = first.launches_created[0].launch_id
    world.solutions.set_tier(pmm, solution.id, "tier_big")
    version = world.draft(pmm, solution)
    assert "aha.description" in world.cited(version)
    assert world.measured(solution).stale is False
    jobs, events = _count(db_session, Job), len(_events(db_session, AuditAction.GENERATION_REQUESTED))

    second = _import(
        aha,
        product,
        _csv("Pause and resume a recording, and mark the pause in the transcript."),
        GroupChoice(R1, GroupTarget("launch", launch_id=launch_id)),
    )

    assert second.import_id is not None
    # Marked stale, with the person, the import and the time of each change.
    full = world.freshness.for_version(pmm, version)
    assert (full.measured.stale, full.is_latest) == (True, True)
    (delta,) = [d for d in full.measured.freshness.changed if d.change.keypath == "aha.description"]
    assert (delta.origin.user_id, delta.origin.import_id) == (PRODUCT_ID, second.import_id)
    assert delta.origin.at is not None and delta.change.old != delta.change.new
    assert full.names[PRODUCT_ID] == product.display_name
    # And nothing was queued: no job, no generation event, no new draft.
    assert (_count(db_session, Job), len(_events(db_session, AuditAction.GENERATION_REQUESTED))) == (
        jobs,
        events,
    )
    assert _newest(world, solution) == version
    # The impact of the import names the asset and the fact it changed.
    (impact,) = world.freshness.impact(pmm, launch_id, second.import_id)
    assert (impact.solution_id, impact.solution_name) == (solution.id, "Recording pause")
    (asset,) = impact.assets
    assert (asset.asset_key, asset.review_state, asset.deferred) == (
        "brief",
        ReviewState.READY_FOR_REVIEW,
        False,
    )
    assert asset.changed_facts == ("aha.description",)
    with uow_factory() as uow:  # the board's cell is stale too
        assert uow.assets.latest_versions([solution.id])[(solution.id, "brief")].version_id == version


def test_the_impact_of_an_import_is_not_found_for_an_unknown_import_launch_or_a_launch_it_never_touched(
    world: World, pmm: Actor
) -> None:
    aha = _aha(world)
    first = _import(aha, pmm, _csv("Pause."), GroupChoice(R1, GroupTarget("create", name=R1)))
    launch_id = first.launches_created[0].launch_id
    other = world.launches.create(pmm, "R2.2027")[0]

    assert world.freshness.impact(pmm, launch_id, first.import_id or "") == []  # nothing drafted yet
    for launch, import_id in ((launch_id, "nope"), ("nope", first.import_id), (other.id, first.import_id)):
        with pytest.raises(NotFoundError):
            world.freshness.impact(pmm, launch, import_id or "")


# --------------------------------------------------------------------------------------------- keep
def test_only_the_assets_approver_role_can_keep_and_it_needs_a_reason(
    world: World, pmm: Actor, peyton: Actor, admin: Actor, viewer: Actor, db_session: Session
) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)

    for outsider in (peyton, admin, viewer):  # gate two, an administrator with no role, and a viewer
        with pytest.raises(NotPermittedError, match="Product marketing"):
            world.freshness.keep_current(outsider, version, "Cosmetic.")
    for reason in (None, "", "   "):
        with pytest.raises(InvalidInputError):
            world.freshness.keep_current(pmm, version, reason)

    assert world.measured(solution).stale is True
    assert (_count(db_session, AssetReview), len(_events(db_session, AuditAction.ASSET_KEPT_CURRENT))) == (
        0,
        0,
    )
    assert world.freshness.for_version(peyton, version).can_keep is False
    assert world.freshness.for_version(pmm, version).can_keep is True


def test_a_keep_moves_the_baseline_leaves_an_approval_standing_and_is_audited_without_its_text(
    world: World, pmm: Actor, db_session: Session
) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.reviews.decide(pmm, version, Decision.APPROVE, None)
    world.edit(solution, "note.1", EDITED)
    assert world.measured(solution).stale is True

    action = world.freshness.keep_current(pmm, version, "  Only the wording changed.  ")

    assert (action.kind, action.reason, action.by_user_id) == ("keep", "Only the wording changed.", PMM_ID)
    assert world.measured(solution).stale is False
    assert world.state(version) is ReviewState.APPROVED  # the approval survives
    (event,) = _events(db_session, AuditAction.ASSET_KEPT_CURRENT)
    assert event.entity_id == solution.id and event.actor_user_id == PMM_ID
    assert event.details["asset_version_id"] == version and event.details["fingerprint"]
    assert "Only the wording changed." not in str(event.details)
    assert world.freshness.for_version(pmm, version).history[0].reason == "Only the wording changed."
    assert world.freshness.for_version(pmm, version).history[0].by_name == pmm.display_name

    # A later change is measured from the facts the keep accepted.
    world.edit(solution, "note.1", REWRITTEN)
    later = world.measured(solution)
    assert later.stale is True
    (delta,) = later.freshness.changed
    assert (delta.change.old, delta.change.new) == (EDITED, REWRITTEN)


def test_a_keep_also_accepts_a_tier_change(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.solutions.set_tier(pmm, solution.id, "tier_small")
    assert world.measured(solution).severity == "major"

    world.freshness.keep_current(pmm, version, "The brief reads the same at either tier.")

    assert world.measured(solution).stale is False
    world.solutions.set_tier(pmm, solution.id, "tier_big")  # a second change, from the kept tier
    assert world.measured(solution).freshness.tier_changed is True


def test_a_draft_that_is_up_to_date_has_nothing_to_keep_or_defer(world: World, pmm: Actor) -> None:
    version = world.draft(pmm, world.solution(pmm))

    with pytest.raises(ConflictError) as keep:
        world.freshness.keep_current(pmm, version, "Why not.")
    with pytest.raises(ConflictError) as defer:
        world.freshness.defer(pmm, version, None)

    assert (keep.value.detail, defer.value.detail) == (NOTHING_TO_KEEP, NOTHING_TO_DEFER)


def test_a_keep_needs_the_newest_draft_and_no_job_in_flight(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    old = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)
    newest = world.draft(pmm, solution, again=True)
    world.edit(solution, "note.1", REWRITTEN)

    with pytest.raises(ConflictError, match="latest"):
        world.freshness.keep_current(pmm, old, "Too old.")
    world.jobs.enqueue_generation(pmm, solution.id, ["brief"], regenerate=True)  # a redraft is on its way
    with pytest.raises(ConflictError, match="being made"):
        world.freshness.keep_current(pmm, newest, "Wait for it.")
    with pytest.raises(NotFoundError):
        world.freshness.keep_current(pmm, "no-such-version", "x")


def test_a_failed_audit_event_rolls_the_keep_back(
    world: World, pmm: Actor, audit_fails: UnitOfWorkFactory, db_session: Session
) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)
    failing = FreshnessService(
        audit_fails, world.catalog, world.context, load_freshness_rules(world.settings.freshness_file)
    )

    with pytest.raises(RuntimeError, match="audit failed"):
        failing.keep_current(pmm, version, "Cosmetic.")

    assert _count(db_session, AssetReview) == 0
    assert world.measured(solution).stale is True


# ------------------------------------------------------------------ approving a stale draft (S36 + S37)
def test_a_stale_draft_cannot_be_approved_until_it_is_kept_but_changes_can_be_requested(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)

    with pytest.raises(ConflictError) as refused:
        world.reviews.decide(pmm, version, Decision.APPROVE, None)
    assert refused.value.detail == STALE_NOT_KEPT
    assert world.state(version) is ReviewState.READY_FOR_REVIEW

    world.freshness.keep_current(pmm, version, "Cosmetic.")
    world.reviews.decide(pmm, version, Decision.APPROVE, None)

    assert world.state(version) is ReviewState.APPROVED


def test_requesting_changes_on_a_stale_draft_is_allowed(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", REWRITTEN)

    world.reviews.decide(pmm, version, Decision.REQUEST_CHANGES, "Rewrite it for the new facts.")

    assert world.state(version) is ReviewState.CHANGES_REQUESTED


def test_keep_current_is_not_a_review_decision(world: World, pmm: Actor) -> None:
    version = world.draft(pmm, world.solution(pmm))

    with pytest.raises(InvalidInputError):
        world.reviews.decide(pmm, version, Decision.KEEP_CURRENT, "Use the keep action.")


# ------------------------------------------------------------------------------------------- defer
def test_a_deferral_holds_while_the_same_changes_are_outstanding_and_lapses_on_a_new_one(
    world: World, pmm: Actor, peyton: Actor, viewer: Actor, db_session: Session
) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.reviews.decide(pmm, version, Decision.APPROVE, None)
    world.edit(solution, "note.1", EDITED)

    with pytest.raises(NotPermittedError):
        world.freshness.defer(viewer, version, None)
    action = world.freshness.defer(peyton, version, None)  # anyone who can generate, whatever their role

    assert (action.kind, action.reason, action.by_user_id) == ("defer", "", PEYTON_ID)
    assert world.measured(solution).summary == FreshnessSummary(True, "minor", 1, 1, True)
    assert world.state(version) is ReviewState.APPROVED  # a deferral touches no review state
    (event,) = _events(db_session, AuditAction.ASSET_UPDATE_DEFERRED)
    assert event.details["asset_version_id"] == version and event.actor_user_id == PEYTON_ID

    world.edit(solution, "note.1", REWRITTEN)  # a new change: the deferral no longer covers it

    again = world.measured(solution)
    assert (again.stale, again.deferred, again.severity) == (True, False, "moderate")
    assert [h.kind for h in world.freshness.for_version(pmm, version).history] == ["defer"]


def test_a_defer_reason_is_optional_and_capped_and_the_version_must_be_the_newest(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)
    old = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)
    world.draft(pmm, solution, again=True)
    world.edit(solution, "note.1", REWRITTEN)

    with pytest.raises(ConflictError, match="latest"):
        world.freshness.defer(pmm, old, "Too old.")
    with pytest.raises(InvalidInputError):
        world.freshness.defer(pmm, _newest(world, solution), "x" * 5000)
    assert world.freshness.defer(pmm, _newest(world, solution), "  Waiting for the price list. ").reason == (
        "Waiting for the price list."
    )


# --------------------------------------------------------------------------------------- the board
def test_the_board_marks_stale_cells_counts_only_approved_ones_as_done_and_a_keep_makes_it_done_again(
    world: World, pmm: Actor, product: Actor
) -> None:
    launch = world.launches.create(pmm, "R1.2027")[0]
    approved, waiting = (world.in_launch(pmm, launch, name) for name in ("Approved one", "Waiting one"))
    approved_version, _ = world.draft(pmm, approved), world.draft(pmm, waiting)
    world.reviews.decide(pmm, approved_version, Decision.APPROVE, None)

    def cells() -> dict[str, Any]:
        board = world.board.board(pmm, launch.id)
        return {c.solution_id: c for c in board.cells if c.cell.asset_key == "brief"}

    assert (cells()[approved.id].cell.status, cells()[waiting.id].cell.status) == (
        CellStatus.APPROVED,
        CellStatus.READY_FOR_REVIEW,
    )
    world.edit(approved, "note.1", EDITED, user_id=PRODUCT_ID)
    world.edit(waiting, "note.1", EDITED, user_id=PRODUCT_ID)

    board = world.board.board(pmm, launch.id)
    by_solution = cells()
    assert by_solution[approved.id].cell.status is CellStatus.APPROVED_NEEDS_UPDATE
    assert by_solution[waiting.id].cell.status is CellStatus.NEEDS_UPDATE
    stale = by_solution[waiting.id]
    assert (stale.cell.severity, stale.cell.deferred) == ("minor", False)
    assert stale.cell.stale_since is not None and stale.last_change_by_name == product.display_name
    counts = {c.status: c.count for c in board.summary.counts_by_status}
    assert (counts[CellStatus.NEEDS_UPDATE], counts[CellStatus.APPROVED_NEEDS_UPDATE]) == (1, 1)
    assert board.summary.done == 0  # approved-but-stale is not done

    world.freshness.keep_current(pmm, approved_version, "Wording only.")

    assert cells()[approved.id].cell.status is CellStatus.APPROVED
    assert world.board.board(pmm, launch.id).summary.done == 1


def test_a_deferred_cell_keeps_its_status_and_says_it_is_deferred(world: World, pmm: Actor) -> None:
    launch = world.launches.create(pmm, "R1.2027")[0]
    solution = world.in_launch(pmm, launch, "Waiting one")
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)
    world.freshness.defer(pmm, version, "Later.")

    (cell,) = [c for c in world.board.board(pmm, launch.id).cells if c.cell.asset_key == "brief"]

    assert (cell.cell.status, cell.cell.deferred, cell.cell.severity) == (
        CellStatus.NEEDS_UPDATE,
        True,
        "minor",
    )


# ------------------------------------------------------------ generate: the stale drafts of a launch
def _stale_launch(world: World, pmm: Actor) -> tuple[Launch, dict[str, Solution]]:
    """Five solutions, each with a ``brief`` draft: one up to date, one minor, one moderate, one major (its
    tier changed) and one minor that a person deferred."""
    launch = world.launches.create(pmm, "R1.2027")[0]
    made = {n: world.in_launch(pmm, launch, n) for n in ("fresh", "minor", "moderate", "major", "deferred")}
    versions = {n: world.draft(pmm, s) for n, s in made.items()}
    world.edit(made["minor"], "note.1", EDITED)
    world.edit(made["moderate"], "note.1", REWRITTEN)
    world.solutions.set_tier(pmm, made["major"].id, "tier_small")
    world.edit(made["deferred"], "note.1", EDITED)
    world.freshness.defer(pmm, versions["deferred"], "Later.")
    return launch, made


def _planned(world: World, pmm: Actor, launch: Launch, made: dict[str, Solution], **options: Any) -> set[str]:
    names = {s.id: n for n, s in made.items()}
    done = world.board.generate(
        pmm, launch.id, GenerateRequest(scope="needs_update", asset_keys=("brief",), **options)
    )
    return {names[job.solution_id] for job in done.jobs}


def test_generate_needs_update_counts_by_severity_and_leaves_out_what_was_deferred(
    world: World, pmm: Actor, db_session: Session
) -> None:
    launch, made = _stale_launch(world, pmm)
    jobs = _count(db_session, Job)

    everything = _planned(world, pmm, launch, made, dry_run=True)
    moderate = _planned(world, pmm, launch, made, dry_run=True, min_severity="moderate")
    major = _planned(world, pmm, launch, made, dry_run=True, min_severity="major")
    with_deferred = _planned(world, pmm, launch, made, dry_run=True, include_deferred=True)

    assert everything == {"minor", "moderate", "major"}  # not the fresh one, not the deferred one
    assert moderate == {"moderate", "major"}
    assert major == {"major"}
    assert with_deferred == {"minor", "moderate", "major", "deferred"}
    assert _count(db_session, Job) == jobs  # a dry run writes nothing


def test_generate_needs_update_redrafts_only_what_it_counted_and_nothing_else(
    world: World, pmm: Actor, db_session: Session
) -> None:
    launch, made = _stale_launch(world, pmm)
    drafts_before = {n: _newest(world, s) for n, s in made.items()}

    done = world.board.generate(
        pmm, launch.id, GenerateRequest(scope="needs_update", asset_keys=("brief",), min_severity="moderate")
    )
    world.work(done.total)

    assert done.total == 2
    after = {n: _newest(world, s) for n, s in made.items()}
    assert {n for n in made if after[n] != drafts_before[n]} == {"moderate", "major"}
    # The redrafted ones are fresh again; the minor and the deferred ones still wait for a person.
    assert world.measured(made["moderate"]).stale is False and world.measured(made["major"]).stale is False
    assert world.measured(made["minor"]).stale is True and world.measured(made["deferred"]).stale is True
    audit = _events(db_session, AuditAction.GENERATION_REQUESTED_FOR_LAUNCH)[-1]
    assert (audit.details["scope"], audit.details["min_severity"], audit.details["jobs"]) == (
        "needs_update",
        "moderate",
        2,
    )


def test_a_launch_with_nothing_stale_has_nothing_to_update(world: World, pmm: Actor) -> None:
    launch = world.launches.create(pmm, "R1.2027")[0]
    world.draft(pmm, world.in_launch(pmm, launch, "Up to date"))

    done = world.board.generate(
        pmm, launch.id, GenerateRequest(scope="needs_update", asset_keys=("brief",), dry_run=True)
    )

    assert (done.total, done.jobs) == (0, ())


# ----------------------------------------------------------------- the redraft's prompt (what changed)
def test_a_redraft_reads_the_old_and_new_values_after_the_cached_blocks(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    world.draft(pmm, solution)
    first = world.llm.calls[-1]
    assert "<what_changed>" not in first.user
    world.edit(solution, "note.1", REWRITTEN)

    world.draft(pmm, solution, again=True)
    call = world.llm.calls[-1]

    section = call.user.split("<what_changed>")[1].split("</what_changed>")[0]
    assert NOTE in section and REWRITTEN in section
    assert section.index(NOTE) < section.index(REWRITTEN)
    assert "This draft replaces version 1." in section
    assert all("what_changed" not in block.text for block in call.system_blocks)  # not in the cached part
    assert call.system_blocks[0] == first.system_blocks[0]  # policy, brand and tiers: the same bytes
    assert REWRITTEN in call.system_blocks[1].text  # the new facts are in the context, where citations live

    world.draft(pmm, solution, again=True)  # nothing changed since: nothing to tell the writer

    assert "<what_changed>" not in world.llm.calls[-1].user


def test_a_redraft_after_a_keep_is_told_only_about_what_changed_since_the_keep(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)
    world.freshness.keep_current(pmm, version, "Wording only.")
    world.edit(solution, "note.1", REWRITTEN)

    world.draft(pmm, solution, again=True)

    section = world.llm.calls[-1].user.split("<what_changed>")[1].split("</what_changed>")[0]
    before_now = section.split("Before:")[1]
    assert EDITED in before_now.split("Now:")[0] and NOTE not in section


def test_a_tier_change_alone_adds_no_what_changed_section(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    world.draft(pmm, solution)
    world.solutions.set_tier(pmm, solution.id, "tier_small")

    world.draft(pmm, solution, again=True)

    assert "<what_changed>" not in world.llm.calls[-1].user  # the tier is in the asset layer already


def test_a_removed_cited_fact_is_named_in_the_redraft(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    world.draft(pmm, solution)
    world.context.add_note(pmm, solution.id, "Agents also get a keyboard shortcut.", "Shortcut")
    with world.uow_factory() as uow:
        source_id = next(f.source.id for f in uow.context.current_facts(solution.id) if f.keypath == "note.1")
    world.context.remove_source(pmm, solution.id, source_id)

    world.draft(pmm, solution, again=True)

    section = world.llm.calls[-1].user.split("<what_changed>")[1].split("</what_changed>")[0]
    assert "no longer in the context" in section and NOTE in section


# ------------------------------------------------------------------------------- reading in batches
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


def test_freshness_is_read_in_the_same_number_of_queries_for_3_solutions_as_for_12(
    world: World, pmm: Actor, migrated_engine: Engine
) -> None:
    small = world.launches.create(pmm, "R1.2027")[0]
    large = world.launches.create(pmm, "R2.2027")[0]
    for launch, size in ((small, 3), (large, 12)):
        for n in range(size):
            solution = world.in_launch(pmm, launch, f"Solution {n:02d}")
            world.draft(pmm, solution)
            if n % 3 == 0:
                world.edit(solution, "note.1", EDITED)  # a change
            if n % 3 == 1:
                world.tag(solution, "A summary.")  # a new fact the asset asks for
            if n % 3 == 2:
                world.solutions.set_tier(pmm, solution.id, "tier_small")  # a tier change
    with world.uow_factory() as uow:
        few_ids = [s.id for s in uow.solutions.list_for_launches([small.id])]
        many_ids = [s.id for s in uow.solutions.list_for_launches([large.id])]

    with _statements(migrated_engine) as few:
        found_few = world.freshness.for_solutions(few_ids)
    with _statements(migrated_engine) as many:
        found_many = world.freshness.for_solutions(many_ids)
    with _statements(migrated_engine) as board_few:
        world.board.board(pmm, small.id)
    with _statements(migrated_engine) as board_many:
        world.board.board(pmm, large.id)

    assert len(found_few) == 3 and len(found_many) == 12
    assert all(measured.stale for measured in (*found_few.values(), *found_many.values()))
    assert len(few) == len(many), f"{len(few)} statements for 3 solutions, {len(many)} for 12"
    assert len(board_few) == len(board_many)


def test_for_versions_measures_older_versions_too_and_reads_nothing_with_no_catalog(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)
    old = world.draft(pmm, solution)
    world.edit(solution, "note.1", REWRITTEN)
    newest = world.draft(pmm, solution, again=True)
    with world.uow_factory() as uow:
        versions = [uow.assets.get_version(old), uow.assets.get_version(newest)]

    found = world.freshness.for_versions([v for v in versions if v is not None])

    assert found[old].stale is True and found[newest].stale is False  # the old one is measured as it was
    assert world.freshness.for_versions([]) == {}
    assert world.freshness.for_solutions([]) == {}


def test_a_version_that_does_not_exist_is_not_found(world: World, pmm: Actor) -> None:
    with pytest.raises(NotFoundError):
        world.freshness.for_version(pmm, "no-such-version")
    with pytest.raises(NotFoundError):
        world.freshness.is_stale("no-such-version")


def test_a_deferral_row_cannot_be_updated_or_deleted(
    world: World, pmm: Actor, migrated_engine: Engine, db_session: Session
) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)
    world.freshness.defer(pmm, version, "Later.")

    assert _count(db_session, AssetDeferral) == 1
    for statement in ("UPDATE asset_deferrals SET reason = 'x'", "DELETE FROM asset_deferrals"):
        with migrated_engine.begin() as connection, pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text(statement))


def test_the_clock_the_service_reads_stamps_the_actions(
    world: World, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    moment = datetime(2026, 12, 12, 8, 30, tzinfo=UTC)
    timed = FreshnessService(
        uow_factory,
        world.catalog,
        world.context,
        load_freshness_rules(world.settings.freshness_file),
        clock=lambda: moment,
    )
    solution = world.solution(pmm)
    version = world.draft(pmm, solution)
    world.edit(solution, "note.1", EDITED)

    assert timed.defer(pmm, version, None).at == moment
    world.edit(solution, "note.1", REWRITTEN)
    assert timed.keep_current(pmm, version, "Fine.").at == moment


# --------------------------------------------- the card's re-import of a changed ``multi_sheet.xlsx``
FIXTURE = Path(__file__).parent.parent / "fixtures" / "aha" / "multi_sheet.xlsx"
SHEET_CONFIG = AhaColumnsConfig(
    row_name_aliases=("Name",),
    solution_id=RowField(("Solution ID",), required=True),
    solution_reference=RowField(("Solution reference #",), required=True),
    launch_name=RowField(("Product line",)),
)


def _cites_what_the_export_edits(request: GenerationRequest) -> Any:
    """The mock writer cites the first two fact IDs it finds. Point it at the description and the pricing
    notes, two of the three cells the next export edits (the third, the regions, stays uncited)."""
    wanted = request.model_copy(update={"system_blocks": [], "user": "F:aha.description F:aha.pricing_notes"})
    return default_responder(wanted)


def _sheet() -> list[list[Any]]:
    book = openpyxl.load_workbook(FIXTURE, data_only=True)
    return [list(row) for row in book["Solutions"].iter_rows(values_only=True)]


def test_re_importing_a_changed_multi_sheet_workbook_marks_the_citing_drafts_stale_and_queues_nothing(
    world: World, pmm: Actor, make_xlsx: Callable[..., bytes], db_session: Session
) -> None:
    rows = _sheet()
    column = {str(header): i for i, header in enumerate(rows[0])}
    original = FIXTURE.read_bytes()
    aha = AhaImportService(
        world.uow_factory,
        world.catalog,
        SHEET_CONFIG,
        naming=NAMING,
        blobs=LocalBlobStore(world.settings.storage_dir / "blobs"),
        reader=LocalAhaTableReader(AhaLimits()),
        limits=AhaLimits(),
    )

    def run(data: bytes, groups: list[GroupChoice], name: str) -> LaunchImported:
        blob = aha.launch_preview(pmm, name, data, sheet="Solutions").blob_key
        picked = [RowChoice(i) for i in range(len(_sheet_rows(data)))]
        return aha.launch_import(pmm, LaunchImportRequest(blob, "Solutions", groups, picked))

    def _sheet_rows(data: bytes) -> list[Any]:
        return list(openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Solutions"].iter_rows())[1:]

    lines = list(dict.fromkeys(r[column["Product line"]] for r in rows[1:] if r[column["Product line"]]))
    first = run(original, [GroupChoice(line, GroupTarget("create", name=line)) for line in lines], "a.xlsx")
    assert len(first.solutions_created) == 11
    placed = [
        GroupChoice(created.name, GroupTarget("launch", launch_id=created.launch_id))
        for created in first.launches_created
    ]
    with world.uow_factory() as uow:
        by_reference = {s.aha_reference: s for s in uow.solutions.list_all()}
    reference = {i: rows[i][column["Solution reference #"]] for i in range(1, len(rows))}

    # Rows 1 to 4 get a brief that cites the description and the pricing notes. The next export edits the
    # description of row 1, the pricing notes of row 2 and the regions of row 3 (which nothing cited).
    world.llm = MockLLM(_cites_what_the_export_edits)
    drafted = {}
    for i in (1, 2, 3, 4):
        solution = world.solutions.set_tier(pmm, by_reference[reference[i]].id, "tier_big")
        drafted[i] = (solution, world.draft(pmm, solution))
        assert {"aha.description", "aha.pricing_notes"} <= set(world.cited(drafted[i][1]))
        assert world.measured(solution).stale is False
    jobs = _count(db_session, Job)
    requested = len(_events(db_session, AuditAction.GENERATION_REQUESTED))

    edited = [list(row) for row in rows]
    for i, header, value in (
        (1, "Description", "A rewritten description of the proactive outreach solution."),
        (2, "Pricing notes", "Included in the standard and enterprise bundles"),
        (3, "Regions", "Global, excluding the EU"),
    ):
        edited[i][column[header]] = value
    second = run(make_xlsx({"Solutions": edited}), placed, "b.xlsx")

    assert second.import_id is not None
    stale = {i: world.measured(solution).stale for i, (solution, _) in drafted.items()}
    assert stale == {1: True, 2: True, 3: False, 4: False}  # only the drafts that cited an edited fact
    assert (_count(db_session, Job), len(_events(db_session, AuditAction.GENERATION_REQUESTED))) == (
        jobs,
        requested,
    )
    assert {i: _newest(world, s) for i, (s, _) in drafted.items()} == {i: v for i, (_, v) in drafted.items()}
    # The impact of the second import names exactly the two stale assets, and no other import's.
    impacted = {
        item.solution_id: [a.asset_key for a in item.assets]
        for launch in placed
        for item in world.freshness.impact(pmm, launch.target.launch_id or "", second.import_id)
    }
    assert impacted == {drafted[1][0].id: ["brief"], drafted[2][0].id: ["brief"]}
