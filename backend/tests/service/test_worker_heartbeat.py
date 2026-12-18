"""The worker's heartbeat (S46e): the row each worker writes about itself, what ``WorkerStatus`` makes of the
rows, and that ``run_worker`` reports the provider it was **built with** (not what anything else is set to)
and takes its row away when it stops. ``MockLLM`` and fakes only (invariant 8)."""

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM, describe_client
from gtm_studio.adapters.llm.routes import ModelRoute, ModelRoutes
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.worker import WorkerHeartbeat as WorkerHeartbeatRow
from gtm_studio.domain.llm import GenerationRequest, LLMResult
from gtm_studio.domain.workers import PRUNE_AFTER
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.workers import WorkerHeartbeat, WorkerStatus
from gtm_studio.settings import Settings
from gtm_studio.worker import runner
from gtm_studio.worker.runner import run_worker

START = datetime(2026, 12, 18, 9, 0, 0, tzinfo=UTC)
ARN = "arn:aws:bedrock:us-east-1:123456789012:application-inference-profile/abc"


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def _rows(engine: Engine) -> list[WorkerHeartbeatRow]:
    with Session(engine) as session:
        return list(session.scalars(select(WorkerHeartbeatRow).order_by(WorkerHeartbeatRow.worker_id)))


def _heartbeat(
    uow_factory: UnitOfWorkFactory, clock: Clock, worker_id: str = "w1", **changes: object
) -> WorkerHeartbeat:
    fields: dict[str, object] = {"provider": "bedrock", "model_label": "anthropic.claude-test"}
    return WorkerHeartbeat(uow_factory, worker_id=worker_id, clock=clock, **{**fields, **changes})  # type: ignore[arg-type]


# --------------------------------------------------------------------------- the row
def test_start_writes_the_row_and_each_beat_moves_only_the_last_seen_time(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine
) -> None:
    clock = Clock()
    heartbeat = _heartbeat(uow_factory, clock)

    heartbeat.start()
    clock.advance(10)
    heartbeat.beat()

    (row,) = _rows(migrated_engine)
    assert (row.worker_id, row.provider, row.model_label) == ("w1", "bedrock", "anthropic.claude-test")
    assert row.started_at == START
    assert row.last_seen_at == START + timedelta(seconds=10)


def test_stop_takes_the_row_away_so_a_clean_stop_shows_at_once(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine
) -> None:
    clock = Clock()
    heartbeat = _heartbeat(uow_factory, clock)
    heartbeat.start()
    other = _heartbeat(uow_factory, clock, worker_id="w2")
    other.start()

    heartbeat.stop()

    assert [row.worker_id for row in _rows(migrated_engine)] == ["w2"]
    heartbeat.stop()  # stopping twice is nothing


def test_start_deletes_the_rows_of_workers_that_were_killed_a_day_ago(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine
) -> None:
    clock = Clock()
    _heartbeat(uow_factory, clock, worker_id="old").start()
    clock.advance(PRUNE_AFTER.total_seconds() + 1)
    _heartbeat(uow_factory, clock, worker_id="recent").start()
    clock.advance(60)

    _heartbeat(uow_factory, clock, worker_id="new").start()

    assert [row.worker_id for row in _rows(migrated_engine)] == ["new", "recent"]


def test_a_heartbeat_is_operational_and_writes_no_audit_event(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine
) -> None:
    with Session(migrated_engine) as session:
        before = session.scalar(select(func.count()).select_from(AuditEvent))

    heartbeat = _heartbeat(uow_factory, Clock())
    heartbeat.start()
    heartbeat.beat()
    heartbeat.stop()

    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == before


# ----------------------------------------------------------------------------- the status
def test_status_follows_the_rows_and_the_clock(uow_factory: UnitOfWorkFactory) -> None:
    clock = Clock()
    status = WorkerStatus(uow_factory, clock)
    assert (status.current().mode, status.current().last_seen_at) == ("none", None)

    _heartbeat(uow_factory, clock, provider="mock", model_label=None).start()
    assert status.current().mode == "mock"

    clock.advance(31)  # no beat for 31 seconds: the worker is not running
    assert status.current().mode == "none"
    assert status.current().last_seen_at == START

    _heartbeat(uow_factory, clock, worker_id="w2").start()
    assert (status.current().mode, status.current().model_label) == ("bedrock", "anthropic.claude-test")


def test_status_is_mixed_when_two_live_workers_disagree(uow_factory: UnitOfWorkFactory) -> None:
    clock = Clock()
    _heartbeat(uow_factory, clock, provider="mock", model_label=None).start()
    _heartbeat(uow_factory, clock, worker_id="w2").start()

    assert WorkerStatus(uow_factory, clock).current().mode == "mixed"


# ---------------------------------------------------------------------------- the client
def _routes(model: str = ARN) -> ModelRoutes:
    return ModelRoutes(
        client="legacy", region="us-east-1", routes={"writer": ModelRoute(model=model, max_tokens=10)}
    )


class RealLooking:
    """A client that does not say it is the mock: a status line must treat it as real."""

    def generate(self, request: GenerationRequest) -> LLMResult:  # pragma: no cover - never called
        raise AssertionError("a test must not call it")


def test_the_mock_reports_mock_with_no_model_and_anything_else_reports_real() -> None:
    assert describe_client(MockLLM(), _routes()) == ("mock", None)
    assert describe_client(RealLooking(), _routes()) == (
        "bedrock",
        "arn:aws:bedrock:us-east-1:************:application-inference-profile/abc",
    )


def test_a_routes_file_with_no_writer_route_leaves_the_model_unnamed() -> None:
    routes = ModelRoutes(routes={"smoke": ModelRoute(model="m", max_tokens=10)})

    assert describe_client(RealLooking(), routes) == ("bedrock", None)


# ------------------------------------------------------------------------------ the worker
def _watch(engine: Engine, seen: list[list[tuple[str, str | None]]]) -> Callable[[float], None]:
    """A ``sleep`` that looks at the rows the first time the worker is idle, then stops the worker."""

    def sleep(_seconds: float) -> None:
        seen.append([(row.provider, row.model_label) for row in _rows(engine)])
        raise KeyboardInterrupt

    return sleep


def test_a_worker_on_the_mock_reports_mock_while_it_runs_and_leaves_no_row_when_it_stops(
    settings: Settings, migrated_engine: Engine
) -> None:
    seen: list[list[tuple[str, str | None]]] = []

    with pytest.raises(KeyboardInterrupt):
        run_worker(settings, llm_client=MockLLM(), sleep=_watch(migrated_engine, seen))

    assert seen == [[("mock", None)]]
    assert _rows(migrated_engine) == []  # Ctrl+C is a clean stop


def test_a_worker_built_for_real_calls_reports_it_even_when_the_settings_say_mock(
    settings: Settings, migrated_engine: Engine, tmp_path: Path
) -> None:
    """The API and the worker are two processes with two sets of settings: the row is the worker's own."""
    routes = tmp_path / "models.local.yaml"
    routes.write_text(
        f"client: legacy\nregion: us-east-1\nroutes:\n  writer:\n    model: {ARN}\n    max_tokens: 100\n",
        encoding="utf-8",
    )
    assert settings.llm_provider == "mock" and not settings.allow_bedrock
    seen: list[list[tuple[str, str | None]]] = []

    with pytest.raises(KeyboardInterrupt):
        run_worker(
            settings.model_copy(update={"models_path": routes}),
            llm_client=RealLooking(),
            sleep=_watch(migrated_engine, seen),
        )

    assert seen == [[("bedrock", "arn:aws:bedrock:us-east-1:************:application-inference-profile/abc")]]


def test_a_worker_that_cannot_start_leaves_no_row(settings: Settings, migrated_engine: Engine) -> None:
    broken = settings.model_copy(update={"llm_provider": "bedrock", "allow_bedrock": False})

    with pytest.raises(Exception, match="GTM_ALLOW_BEDROCK"):
        run_worker(broken, once=True)

    assert _rows(migrated_engine) == []


def test_once_on_an_empty_queue_writes_the_row_and_removes_it(
    settings: Settings, migrated_engine: Engine
) -> None:
    run_worker(settings, llm_client=MockLLM(), once=True)

    assert _rows(migrated_engine) == []


# ------------------------------------------------------------------- beating during a long job
class _CountingHeartbeat:
    """Stands in for ``WorkerHeartbeat``: counts what the thread does."""

    def __init__(self, fail_beats: int = 0) -> None:
        self.events: list[str] = []
        self._fail_beats = fail_beats
        self._lock = threading.Lock()

    def start(self) -> None:
        self.events.append("start")

    def beat(self) -> None:
        with self._lock:
            self.events.append("beat")
            if self._fail_beats:
                self._fail_beats -= 1
                raise RuntimeError("the database is busy")

    def stop(self) -> None:
        self.events.append("stop")


def _wait_until(condition: Callable[[], bool], seconds: float = 10.0) -> None:
    """Wait for a thread to get somewhere. A fixed sleep counts beats by the scheduler's mood: on a busy
    machine a 20 ms thread can beat twice in 250 ms."""
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)


def test_the_heartbeat_thread_keeps_beating_while_the_worker_is_busy_and_stops_last() -> None:
    """A real draft takes minutes, and the loop is busy the whole time: the beat can't wait for the loop."""
    fake = _CountingHeartbeat()
    thread = runner._HeartbeatThread(fake, 0.02)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]

    thread.start()
    _wait_until(lambda: fake.events.count("beat") >= 3)  # the "job": this thread does nothing else meanwhile
    thread.stop()

    assert fake.events[0] == "start" and fake.events[-1] == "stop"
    assert fake.events.count("beat") >= 3
    assert fake.events.index("stop") == len(fake.events) - 1  # no beat can bring the row back after the stop


def test_a_failed_beat_is_logged_and_the_thread_goes_on() -> None:
    fake = _CountingHeartbeat(fail_beats=2)
    thread = runner._HeartbeatThread(fake, 0.02)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]

    thread.start()
    _wait_until(lambda: fake.events.count("beat") >= 3)
    thread.stop()

    assert fake.events.count("beat") >= 3  # it kept going after the two that raised
