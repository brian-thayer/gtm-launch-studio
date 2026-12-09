"""``JobService`` and the job queue on a migrated database and ``catalog_min`` (tiers ``tier_big`` and
``tier_small``): one job per plannable asset, idempotent requests, who may ask, and a queue that hands each
job to exactly one worker."""

import threading
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.job import Job as JobRow
from gtm_studio.db.models.solution import ContextSnapshot
from gtm_studio.domain.asset import NewAssetVersion
from gtm_studio.domain.audit import AuditAction, AuditEventView, AuditFilters
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.jobs import GENERATE_ASSET, JobView, NewJob
from gtm_studio.domain.solution import Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService

PMM_ID = "00000000-0000-4000-8000-000000000003"
VIEWER_ID = "00000000-0000-4000-8000-000000000002"
NOTE_TEXT = "Zebra-crossing sentence that only the note holds"


def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def viewer(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, VIEWER_ID)


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory, catalog_min_dir: Path) -> CatalogService:
    service = CatalogService(FileCatalogSource(catalog_min_dir), uow_factory)
    service.load_initial()
    return service


@pytest.fixture
def context(uow_factory: UnitOfWorkFactory) -> ContextService:
    return ContextService(uow_factory)


@pytest.fixture
def jobs(uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService) -> JobService:
    return JobService(uow_factory, catalog, context)


@pytest.fixture
def make_solution(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor
) -> Callable[..., Solution]:
    def make(tier_key: str | None = "tier_big", *, notes: int = 1) -> Solution:
        solutions = SolutionService(uow_factory, catalog)
        solution = solutions.create(pmm, "Recording pause")
        for number in range(notes):
            context.add_note(pmm, solution.id, f"{NOTE_TEXT} {number}.", f"Note {number}")
        return solutions.set_tier(pmm, solution.id, tier_key) if tier_key else solution

    return make


def _events(uow_factory: UnitOfWorkFactory, solution_id: str) -> list[AuditEventView]:
    with uow_factory() as uow:
        page = uow.audit.query(AuditFilters(entity_type="solution", entity_id=solution_id), None, 200)
    return list(reversed(page.items))


def _count(uow_factory: UnitOfWorkFactory, solution_id: str, action: AuditAction) -> int:
    return sum(event.action == action for event in _events(uow_factory, solution_id))


def _raw_job(
    uow_factory: UnitOfWorkFactory, key: str, *, age_minutes: int = 0, user_id: str | None = None
) -> JobView:
    """A queued job made directly, ``age_minutes`` old, for tests of the queue itself."""
    with uow_factory() as uow:
        return uow.jobs.add(
            NewJob(GENERATE_ASSET, {"solution_id": "s", "asset_key": key}, f"raw:{key}", user_id),
            at=utcnow() - timedelta(minutes=age_minutes),
        )


# ------------------------------------------------------------------ enqueue
def test_one_job_per_plannable_asset_with_the_foundation_first(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor
) -> None:
    solution = make_solution("tier_big")

    queued = jobs.enqueue_generation(pmm, solution.id, None)

    assert [job.asset_key for job in queued] == ["brief", "classify", "deep_dive"]
    assert {job.status for job in queued} == {"queued"}
    assert len({job.id for job in queued}) == 3
    assert [job.created_at for job in queued] == sorted(
        {job.created_at for job in queued}
    )  # strictly increasing
    first = queued[0]
    assert first.kind == GENERATE_ASSET and first.created_by_user_id == pmm.id and first.max_attempts == 1
    assert first.payload["tier_key"] == "tier_big" and first.payload["solution_id"] == solution.id
    assert first.idempotency_key.startswith(f"gen:{solution.id}:brief:") and first.idempotency_key.endswith(
        ":tier_big"
    )


def test_a_subset_is_queued_in_plan_order(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor
) -> None:
    solution = make_solution("tier_big")

    queued = jobs.enqueue_generation(pmm, solution.id, ["deep_dive", "brief", "deep_dive"])

    assert [job.asset_key for job in queued] == ["brief", "deep_dive"]


def test_the_same_request_twice_returns_the_same_jobs_and_audits_once(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution("tier_big")

    first = jobs.enqueue_generation(pmm, solution.id, None)
    again = jobs.enqueue_generation(pmm, solution.id, None)
    part = jobs.enqueue_generation(pmm, solution.id, ["classify"])

    assert [job.id for job in again] == [job.id for job in first]
    assert [job.id for job in part] == [first[1].id]
    assert _count(uow_factory, solution.id, AuditAction.JOB_ENQUEUED) == 3
    assert _count(uow_factory, solution.id, AuditAction.GENERATION_REQUESTED) == 1


def test_new_facts_or_a_new_tier_are_new_work(
    jobs: JobService,
    make_solution: Callable[..., Solution],
    pmm: Actor,
    context: ContextService,
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
) -> None:
    solution = make_solution("tier_big")
    first = jobs.enqueue_generation(pmm, solution.id, ["brief"])

    context.add_note(pmm, solution.id, "A second fact.")
    after_note = jobs.enqueue_generation(pmm, solution.id, ["brief"])
    SolutionService(uow_factory, catalog).set_tier(pmm, solution.id, "tier_small")
    after_tier = jobs.enqueue_generation(pmm, solution.id, ["brief"])

    assert len({first[0].id, after_note[0].id, after_tier[0].id}) == 3
    assert after_note[0].payload["snapshot_id"] != first[0].payload["snapshot_id"]
    assert after_tier[0].payload["tier_key"] == "tier_small"


def _job_rows(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(JobRow)) or 0


def _snapshot_rows(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(ContextSnapshot)) or 0


def _draft(
    uow_factory: UnitOfWorkFactory, context: ContextService, actor: Actor, solution: Solution, *keys: str
) -> None:
    """Store a draft of each asset, as the worker would, without calling a model."""
    snapshot = context.build_snapshot(actor, solution.id).snapshot
    with uow_factory() as uow:
        for key in keys:
            asset = uow.assets.get_or_create(solution.id, key, at=utcnow())
            uow.assets.add_version(
                asset,
                NewAssetVersion(
                    snapshot_id=snapshot.id,
                    snapshot_hash=snapshot.content_hash,
                    catalog_version_hash="catalog",
                    tier_key=solution.tier_key,
                    content={},
                    rendered_md="",
                    manifest=[],
                    checks={},
                    missing_inputs=[],
                    llm_call_id=None,
                    created_by_user_id=None,
                ),
                at=utcnow(),
            )


def test_a_tier_change_drafts_only_the_assets_it_adds(
    jobs: JobService,
    make_solution: Callable[..., Solution],
    pmm: Actor,
    context: ContextService,
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
) -> None:
    solution = make_solution("tier_small")
    assert [job.asset_key for job in jobs.enqueue_generation(pmm, solution.id, None)] == ["brief", "classify"]
    _draft(uow_factory, context, pmm, solution, "brief", "classify")

    bigger = SolutionService(uow_factory, catalog).set_tier(pmm, solution.id, "tier_big")
    added = jobs.enqueue_generation(pmm, solution.id, None)

    assert [job.asset_key for job in added] == ["deep_dive"]
    assert added[0].payload["tier_key"] == bigger.tier_key == "tier_big"
    assert _count(uow_factory, solution.id, AuditAction.GENERATION_REQUESTED) == 2
    assert _events(uow_factory, solution.id)[-1].details["asset_keys"] == ["deep_dive"]


def test_with_nothing_new_to_draft_nothing_is_queued_or_written(
    jobs: JobService,
    make_solution: Callable[..., Solution],
    pmm: Actor,
    context: ContextService,
    uow_factory: UnitOfWorkFactory,
    migrated_engine: Engine,
) -> None:
    solution = make_solution("tier_big")
    _draft(uow_factory, context, pmm, solution, "brief", "classify", "deep_dive")
    context.add_note(pmm, solution.id, "The facts changed after every draft was written.")
    before = (
        len(_events(uow_factory, solution.id)),
        _job_rows(migrated_engine),
        _snapshot_rows(migrated_engine),
    )

    assert jobs.enqueue_generation(pmm, solution.id, None) == []  # a stale draft is not net new

    # No audit event, no job and no snapshot (the note's new facts would have made one).
    assert (
        len(_events(uow_factory, solution.id)),
        _job_rows(migrated_engine),
        _snapshot_rows(migrated_engine),
    ) == before


def test_naming_assets_or_regenerating_drafts_them_again(
    jobs: JobService,
    make_solution: Callable[..., Solution],
    pmm: Actor,
    context: ContextService,
    uow_factory: UnitOfWorkFactory,
) -> None:
    solution = make_solution("tier_big")
    _draft(uow_factory, context, pmm, solution, "brief", "classify", "deep_dive")

    named = jobs.enqueue_generation(pmm, solution.id, ["brief"])
    everything = jobs.enqueue_generation(pmm, solution.id, None, regenerate=True)

    assert [job.asset_key for job in named] == ["brief"]
    assert [job.asset_key for job in everything] == ["brief", "classify", "deep_dive"]


def test_regenerate_always_queues_new_jobs(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution("tier_big")
    [first] = jobs.enqueue_generation(pmm, solution.id, ["brief"])

    [second] = jobs.enqueue_generation(pmm, solution.id, ["brief"], regenerate=True)
    [third] = jobs.enqueue_generation(pmm, solution.id, ["brief"], regenerate=True)
    [plain] = jobs.enqueue_generation(pmm, solution.id, ["brief"])

    assert len({first.id, second.id, third.id}) == 3
    assert second.idempotency_key == f"{first.idempotency_key}:r1"
    assert third.idempotency_key == f"{first.idempotency_key}:r2"
    assert plain.id == first.id  # an ordinary request still finds the first
    assert _count(uow_factory, solution.id, AuditAction.GENERATION_REQUESTED) == 3


def test_a_viewer_cannot_enqueue_and_nothing_is_written(
    jobs: JobService, make_solution: Callable[..., Solution], viewer: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution("tier_big")

    with pytest.raises(NotPermittedError):
        jobs.enqueue_generation(viewer, solution.id, None)

    with uow_factory() as uow:
        assert uow.jobs.list_for_solution(solution.id) == []
    assert _count(uow_factory, solution.id, AuditAction.GENERATION_REQUESTED) == 0


def test_without_a_tier_only_the_tier_recommendation_can_be_queued(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor
) -> None:
    solution = make_solution(None)

    for refused in (None, ["brief"], ["classify", "brief"]):
        with pytest.raises(ConflictError, match="tier"):
            jobs.enqueue_generation(pmm, solution.id, refused)
    [job] = jobs.enqueue_generation(pmm, solution.id, ["classify"])

    assert (
        job.asset_key == "classify" and job.payload["tier_key"] is None and job.idempotency_key.endswith(":-")
    )


def test_a_solution_with_no_context_is_refused_and_nothing_is_written(
    jobs: JobService,
    make_solution: Callable[..., Solution],
    pmm: Actor,
    uow_factory: UnitOfWorkFactory,
    context: ContextService,
) -> None:
    solution = make_solution("tier_big", notes=0)

    with pytest.raises(ConflictError, match="no context"):
        jobs.enqueue_generation(pmm, solution.id, None)

    assert _count(uow_factory, solution.id, AuditAction.CONTEXT_SNAPSHOT_BUILT) == 0  # no empty snapshot
    with uow_factory() as uow:
        assert uow.jobs.list_for_solution(solution.id) == []
    assert context.current_facts(solution.id) == []


def test_unknown_and_empty_requests_are_refused(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor
) -> None:
    solution = make_solution("tier_big")

    with pytest.raises(InvalidInputError, match="not part of"):
        jobs.enqueue_generation(pmm, solution.id, ["no_such_asset"])
    with pytest.raises(InvalidInputError, match="no assets"):
        jobs.enqueue_generation(pmm, solution.id, [])
    with pytest.raises(NotFoundError):
        jobs.enqueue_generation(pmm, "99999999-9999-4999-8999-999999999999", None)


def test_an_asset_that_cannot_be_drafted_is_refused_by_name_and_skipped_for_all(
    uow_factory: UnitOfWorkFactory, catalog_min_copy: Path, pmm: Actor, context: ContextService
) -> None:
    spec = catalog_min_copy / "asset_types" / "deep_dive" / "spec.yaml"
    spec.write_text(spec.read_text(encoding="utf-8").replace("family: generic_doc", "family: launch_video"))
    catalog = CatalogService(FileCatalogSource(catalog_min_copy), uow_factory)
    catalog.load_initial()
    service = JobService(uow_factory, catalog, context)
    solutions = SolutionService(uow_factory, catalog)
    solution = solutions.create(pmm, "S")
    context.add_note(pmm, solution.id, "A fact.")
    solutions.set_tier(pmm, solution.id, "tier_big")

    with pytest.raises(InvalidInputError, match="family is not supported"):
        service.enqueue_generation(pmm, solution.id, ["deep_dive"])

    assert [job.asset_key for job in service.enqueue_generation(pmm, solution.id, None)] == [
        "brief",
        "classify",
    ]


def test_a_tier_the_catalog_no_longer_has_is_a_conflict(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution(None)
    with uow_factory() as uow:
        uow.solutions.set_tier(solution.id, "tier_gone", pmm.id, at=utcnow())

    with pytest.raises(ConflictError, match="set the tier again"):
        jobs.plan_for(solution.id)
    with pytest.raises(ConflictError, match="set the tier again"):
        jobs.enqueue_generation(pmm, solution.id, None)


def test_the_audit_events_hold_ids_and_hashes_only(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution("tier_big")
    queued = jobs.enqueue_generation(pmm, solution.id, ["brief", "deep_dive"])

    events = [
        e
        for e in _events(uow_factory, solution.id)
        if e.action in (AuditAction.JOB_ENQUEUED, AuditAction.GENERATION_REQUESTED)
    ]

    assert [e.action for e in events] == ["job.enqueued", "job.enqueued", "generation.requested"]
    assert {e.actor_user_id for e in events} == {pmm.id}
    assert events[0].details["job_id"] == queued[0].id and events[0].details["asset_key"] == "brief"
    requested = events[2].details
    assert requested["job_ids"] == [job.id for job in queued]
    assert (requested["new_jobs"], requested["reused_jobs"], requested["tier_key"]) == (2, 0, "tier_big")
    assert requested["catalog_version_hash"] == queued[0].payload["catalog_version_hash"]
    assert NOTE_TEXT not in repr([e.details for e in events])


def test_a_failed_audit_event_rolls_the_jobs_back(
    audit_fails: UnitOfWorkFactory,
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    context: ContextService,
    make_solution: Callable[..., Solution],
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")

    with pytest.raises(RuntimeError, match="audit failed"):
        JobService(audit_fails, catalog, context).enqueue_generation(pmm, solution.id, None)

    with uow_factory() as uow:
        assert uow.jobs.list_for_solution(solution.id) == []


def test_the_plan_lists_what_the_tier_asks_for(
    jobs: JobService, make_solution: Callable[..., Solution]
) -> None:
    plan = jobs.plan_for(make_solution("tier_big").id)

    assert plan.tier_key == "tier_big"
    assert [item.asset_key for item in plan.items] == ["brief", "classify", "deep_dive"]
    with pytest.raises(NotFoundError):
        jobs.plan_for("99999999-9999-4999-8999-999999999999")


def test_the_latest_job_of_each_asset_is_listed_newest_first(
    jobs: JobService, make_solution: Callable[..., Solution], pmm: Actor
) -> None:
    solution = make_solution("tier_big")
    jobs.enqueue_generation(pmm, solution.id, None)
    [again] = jobs.enqueue_generation(pmm, solution.id, ["brief"], regenerate=True)

    latest = jobs.latest_jobs(solution.id)

    assert sorted(job.asset_key for job in latest) == ["brief", "classify", "deep_dive"]
    assert next(job for job in latest if job.asset_key == "brief").id == again.id
    assert jobs.get(again.id).id == again.id
    with pytest.raises(NotFoundError):
        jobs.get("99999999-9999-4999-8999-999999999999")


# -------------------------------------------------------------------- the queue
def test_claim_next_takes_the_oldest_queued_job_and_marks_it_running(uow_factory: UnitOfWorkFactory) -> None:
    newer = _raw_job(uow_factory, "newer", age_minutes=1)
    older = _raw_job(uow_factory, "older", age_minutes=5)  # inserted second, created earlier

    with uow_factory() as uow:
        first = uow.jobs.claim_next(at=utcnow())
    with uow_factory() as uow:
        second = uow.jobs.claim_next(at=utcnow())
    with uow_factory() as uow:
        nothing = uow.jobs.claim_next(at=utcnow())

    assert first is not None and second is not None and nothing is None
    assert (first.id, second.id) == (older.id, newer.id)
    assert (first.status, first.attempts, first.started_at is not None) == ("running", 1, True)
    with uow_factory() as uow:
        assert (view := uow.jobs.get(older.id)) is not None and view.status == "running"


def test_two_workers_never_claim_the_same_job(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine
) -> None:
    ids = {_raw_job(uow_factory, f"job{n}", age_minutes=n).id for n in range(8)}
    barrier = threading.Barrier(2)
    claimed: list[list[str]] = [[], []]

    def work(slot: int) -> None:
        barrier.wait()
        while True:
            with uow_factory() as uow:
                job = uow.jobs.claim_next(at=utcnow())
            if job is None:
                return
            claimed[slot].append(job.id)

    threads = [threading.Thread(target=work, args=(slot,)) for slot in (0, 1)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert sorted(claimed[0] + claimed[1]) == sorted(ids)  # every job once, none twice, none lost
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(JobRow).where(JobRow.attempts != 1)) == 0


def test_finishing_a_job_only_works_on_a_running_one(uow_factory: UnitOfWorkFactory) -> None:
    done, failed, waiting = (_raw_job(uow_factory, key) for key in ("done", "failed", "waiting"))
    with uow_factory() as uow:
        uow.jobs.claim_next(at=utcnow())
        uow.jobs.claim_next(at=utcnow())

    with uow_factory() as uow:
        uow.jobs.mark_succeeded(done.id, {"version": 3}, at=utcnow())
        uow.jobs.mark_failed(failed.id, "no luck", at=utcnow())
        uow.jobs.mark_succeeded(waiting.id, {"version": 9}, at=utcnow())  # never claimed: ignored
        uow.jobs.mark_failed(done.id, "too late", at=utcnow())  # already finished: ignored
    with uow_factory() as uow:
        views = {
            key: uow.jobs.get(job.id)
            for key, job in (("done", done), ("failed", failed), ("waiting", waiting))
        }

    assert all(view is not None for view in views.values())
    assert [
        (v.status, v.progress, v.error) for v in (views["done"], views["failed"], views["waiting"]) if v
    ] == [
        ("succeeded", {"version": 3}, None),
        ("failed", {}, "no luck"),
        ("queued", {}, None),
    ]
    assert views["done"] is not None and views["done"].finished_at is not None


def test_fail_stale_running_fails_only_what_a_dead_worker_left_running(
    uow_factory: UnitOfWorkFactory,
) -> None:
    left_running, finished, queued = (
        _raw_job(uow_factory, key, age_minutes=n) for n, key in ((3, "a"), (2, "b"), (1, "c"))
    )
    with uow_factory() as uow:
        uow.jobs.claim_next(at=utcnow())
        uow.jobs.claim_next(at=utcnow())
        uow.jobs.mark_succeeded(finished.id, {}, at=utcnow())

    with uow_factory() as uow:
        assert uow.jobs.fail_stale_running("worker restarted", at=utcnow()) == 1
    with uow_factory() as uow:
        states = {job.id: uow.jobs.get(job.id) for job in (left_running, finished, queued)}

    assert [(v.status, v.error) for v in states.values() if v] == [
        ("failed", "worker restarted"),
        ("succeeded", None),
        ("queued", None),
    ]


def test_a_duplicate_idempotency_key_is_a_conflict(uow_factory: UnitOfWorkFactory) -> None:
    _raw_job(uow_factory, "same")

    with pytest.raises(ConflictError, match="try again"):
        _raw_job(uow_factory, "same")
