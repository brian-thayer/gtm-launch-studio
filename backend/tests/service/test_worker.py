"""The worker (``run_worker``) and ``JobRunner`` on a migrated database and ``catalog_min``, with ``MockLLM``
only (invariant 8): jobs run oldest first and end with a stored draft, a failed job says why in plain words
and never stops the next one, and a job queued under other conditions is refused."""

import dataclasses
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import BaseModel
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.adapters.llm.bedrock import SIGN_IN_MESSAGE
from gtm_studio.adapters.llm.mock import default_responder
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.asset import AssetVersion
from gtm_studio.db.models.job import Job
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.domain.audit import AuditAction, AuditFilters
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.jobs import GENERATE_ASSET, NewJob
from gtm_studio.domain.llm import GenerationRequest, LLMProviderError, LLMRefusalError, LLMTruncatedError
from gtm_studio.domain.solution import Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings
from gtm_studio.worker import runner
from gtm_studio.worker.runner import POLL_INTERVAL_SECONDS, run_worker

PMM_ID = "00000000-0000-4000-8000-000000000003"
SECRET = "Zebra-crossing sentence that must never reach a job's error"  # noqa: S105 (a marker, not a password)


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory, catalog_min_dir: Path) -> CatalogService:
    service = CatalogService(FileCatalogSource(catalog_min_dir), uow_factory)
    service.load_initial()
    return service


@pytest.fixture
def queue(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, pmm: Actor
) -> Callable[..., tuple[Solution, JobService]]:
    """``queue("tier_big")``: a solution with a note and the tier, and the service that queues its drafts."""

    def make(tier_key: str | None = "tier_big") -> tuple[Solution, JobService]:
        context = ContextService(uow_factory)
        solutions = SolutionService(uow_factory, catalog)
        solution = solutions.create(pmm, "Recording pause")
        context.add_note(pmm, solution.id, f"Agents can pause a call recording. {SECRET}.", "What changes")
        if tier_key:
            solution = solutions.set_tier(pmm, solution.id, tier_key)
        return solution, JobService(uow_factory, catalog, context)

    return make


def _run(settings: Settings, llm: MockLLM, times: int = 1) -> None:
    for _ in range(times):
        run_worker(settings, llm_client=llm, once=True)


def _jobs(engine: Engine) -> list[Job]:
    with Session(engine) as session:
        return list(session.scalars(select(Job).order_by(Job.created_at, Job.id)))


def test_jobs_run_oldest_first_and_each_ends_with_a_stored_draft(
    queue: Callable[..., tuple[Solution, JobService]],
    settings: Settings,
    migrated_engine: Engine,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution, jobs = queue("tier_big")
    jobs.enqueue_generation(pmm, solution.id, None)
    llm = MockLLM()

    _run(settings, llm, times=4)  # the fourth finds nothing to do

    assert [call.purpose for call in llm.calls] == ["brief", "classify", "deep_dive"]  # the foundation first
    rows = _jobs(migrated_engine)
    assert [row.status for row in rows] == ["succeeded"] * 3
    assert all(row.attempts == 1 and row.started_at and row.finished_at and row.error is None for row in rows)
    with Session(migrated_engine) as session:
        versions = {v.id: v for v in session.scalars(select(AssetVersion))}
        calls = {c.job_id: c for c in session.scalars(select(LlmCall))}
    assert {row.progress["asset_version_id"] for row in rows} == set(versions)
    for row in rows:
        version = versions[row.progress["asset_version_id"]]
        assert row.progress["version"] == version.version == 1
        assert version.created_by_user_id == pmm.id and version.snapshot_id == row.payload["snapshot_id"]
        assert version.tier_key == "tier_big"
        assert calls[row.id].user_id == pmm.id and calls[row.id].status == "ok"  # llm_calls.job_id links
        assert version.llm_call_id == calls[row.id].id
    with uow_factory() as uow:
        events = uow.audit.query(AuditFilters(entity_id=solution.id), None, 200).items
    drafted = [e for e in events if e.action == AuditAction.ASSET_DRAFT_GENERATED]
    assert {e.details["job_id"] for e in drafted} == {row.id for row in rows}
    assert {e.actor_user_id for e in drafted} == {pmm.id}


def test_a_failed_job_says_why_in_plain_words_and_the_next_job_still_runs(
    queue: Callable[..., tuple[Solution, JobService]], settings: Settings, migrated_engine: Engine, pmm: Actor
) -> None:
    solution, jobs = queue("tier_big")
    jobs.enqueue_generation(pmm, solution.id, None)
    answers: list[Exception | None] = [
        LLMRefusalError(f"refused: {SECRET}"),
        LLMTruncatedError("cut off"),
        None,
    ]

    def responder(request: GenerationRequest) -> BaseModel:
        error = answers[len(llm.calls) - 1]
        if error is not None:
            raise error
        return default_responder(request)

    llm = MockLLM(responder)

    _run(settings, llm, times=3)

    refused, truncated, drafted = _jobs(migrated_engine)
    assert (refused.status, refused.error) == ("failed", "the model declined to draft this asset")
    assert (truncated.status, truncated.error) == ("failed", "the draft was cut off at the token limit")
    assert (drafted.status, drafted.error) == ("succeeded", None)
    with Session(migrated_engine) as session:
        statuses = {c.job_id: c.status for c in session.scalars(select(LlmCall))}
        assert len(session.scalars(select(AssetVersion)).all()) == 1
    assert statuses == {refused.id: "refusal", truncated.id: "truncated", drafted.id: "ok"}
    assert SECRET not in repr([row.error for row in (refused, truncated)])


def test_a_provider_failure_and_a_crash_fail_the_job_without_leaking_text(
    queue: Callable[..., tuple[Solution, JobService]], settings: Settings, migrated_engine: Engine, pmm: Actor
) -> None:
    solution, jobs = queue("tier_big")
    jobs.enqueue_generation(pmm, solution.id, ["brief", "classify", "deep_dive"])
    errors: list[Exception | None] = [
        LLMProviderError("ServiceUnavailableError (HTTP 503)"),
        ValueError(SECRET),
        None,
    ]

    def responder(request: GenerationRequest) -> BaseModel:
        error = errors[len(llm.calls) - 1]
        if error is not None:
            raise error
        return default_responder(request)

    llm = MockLLM(responder)

    _run(settings, llm, times=3)

    provider, crashed, drafted = _jobs(migrated_engine)
    assert (provider.status, provider.error) == (
        "failed",
        "the model call failed: ServiceUnavailableError (HTTP 503)",
    )
    assert (crashed.status, crashed.error) == ("failed", "unexpected ValueError")
    assert drafted.status == "succeeded"


def test_an_expired_aws_sign_in_fails_the_job_with_the_plain_message_and_no_secret(
    queue: Callable[..., tuple[Solution, JobService]], settings: Settings, migrated_engine: Engine, pmm: Actor
) -> None:
    """What the adapter raises for a missing or expired sign-in (S46e) is what the person reads on the job."""
    solution, jobs = queue("tier_big")
    jobs.enqueue_generation(pmm, solution.id, ["brief"])

    _run(settings, MockLLM.raising(LLMProviderError(SIGN_IN_MESSAGE)))

    [job] = _jobs(migrated_engine)
    assert (job.status, job.error) == ("failed", f"the model call failed: {SIGN_IN_MESSAGE}")
    assert "aws sso login" in (job.error or "")
    with Session(migrated_engine) as session:
        assert [call.status for call in session.scalars(select(LlmCall))] == [
            "error"
        ]  # the cost log says so too


def test_start_up_fails_a_job_a_dead_worker_left_running(
    uow_factory: UnitOfWorkFactory, settings: Settings, migrated_engine: Engine
) -> None:
    with uow_factory() as uow:
        uow.jobs.add(NewJob(GENERATE_ASSET, {}, "left-running", None), at=utcnow())
    with uow_factory() as uow:
        assert uow.jobs.claim_next(at=utcnow()) is not None

    _run(settings, MockLLM())

    [job] = _jobs(migrated_engine)
    assert (job.status, job.error) == ("failed", "worker restarted")


def test_a_job_queued_under_another_catalog_is_refused(
    queue: Callable[..., tuple[Solution, JobService]],
    settings: Settings,
    migrated_engine: Engine,
    catalog_min_copy: Path,
    pmm: Actor,
) -> None:
    solution, jobs = queue("tier_big")
    jobs.enqueue_generation(pmm, solution.id, ["brief"])
    prompt = catalog_min_copy / "asset_types" / "brief" / "prompt.md"
    prompt.write_text(prompt.read_text(encoding="utf-8") + "\nAnd one more line.\n", encoding="utf-8")
    llm = MockLLM()

    _run(settings.model_copy(update={"catalog_dir": catalog_min_copy}), llm)

    [job] = _jobs(migrated_engine)
    assert job.status == "failed" and "restart the worker" in (job.error or "")
    assert llm.calls == []  # nothing was asked of the model


def test_a_job_whose_tier_changed_since_it_was_queued_is_refused(
    queue: Callable[..., tuple[Solution, JobService]],
    settings: Settings,
    migrated_engine: Engine,
    catalog: CatalogService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution, jobs = queue("tier_big")
    jobs.enqueue_generation(pmm, solution.id, ["brief"])
    SolutionService(uow_factory, catalog).set_tier(pmm, solution.id, "tier_small")
    llm = MockLLM()

    _run(settings, llm)

    [job] = _jobs(migrated_engine)
    assert (job.status, job.error) == (
        "failed",
        "the solution's tier changed since this was queued: generate again",
    )
    assert llm.calls == []


def test_a_job_whose_requester_is_no_longer_active_is_refused(
    queue: Callable[..., tuple[Solution, JobService]],
    settings: Settings,
    migrated_engine: Engine,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution, jobs = queue("tier_big")
    jobs.enqueue_generation(pmm, solution.id, ["brief"])
    with uow_factory() as uow:
        user = uow.identity.get_user(pmm.id)
        assert user is not None
        uow.identity.upsert_user(dataclasses.replace(user, is_active=False))
    llm = MockLLM()

    _run(settings, llm)

    [job] = _jobs(migrated_engine)
    assert (job.status, job.error) == ("failed", "the person who asked is no longer allowed to generate")
    assert llm.calls == []


def test_an_idle_worker_sleeps_between_looks_until_it_is_stopped(
    settings: Settings, migrated_engine: Engine
) -> None:
    sleeps: list[float] = []

    def stop_after_three(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_worker(settings, llm_client=MockLLM(), sleep=stop_after_three)

    assert sleeps == [POLL_INTERVAL_SECONDS] * 3


def test_a_failure_to_reach_the_queue_does_not_end_the_worker(
    settings: Settings, migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[int] = []
    sleeps: list[float] = []

    def flaky(_self: object) -> bool:
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("the database went away")
        return False

    def stop_after_two_sleeps(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(runner.JobRunner, "run_next", flaky)

    with pytest.raises(KeyboardInterrupt):
        run_worker(settings, llm_client=MockLLM(), sleep=stop_after_two_sleeps)

    assert len(attempts) == 2  # it waited, then looked again after the failure
