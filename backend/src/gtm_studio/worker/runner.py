"""The worker process: claims queued jobs one at a time and runs them (S32, ADR-0004, ADR-0007).

V1 assumes **one** worker. It loads the catalog once at start-up and does not reload it (S33b), so a job
queued under another catalog fails with a message that says to restart the worker. It has its own engine and
sessions: it never shares an ORM session with the API.
"""

import threading
import time
import uuid
from collections.abc import Callable
from functools import partial

import structlog

from gtm_studio.adapters.llm import build_llm_client, describe_client
from gtm_studio.adapters.llm.prompts import load_writer_policy
from gtm_studio.adapters.llm.routes import load_model_routes
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.engine import make_engine, make_session_factory
from gtm_studio.db.uow import SqlUnitOfWork
from gtm_studio.domain.workers import HEARTBEAT_INTERVAL_SECONDS
from gtm_studio.render.theme import slide_counter
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.generation import GenerationService, GenerationSettings
from gtm_studio.services.job_runner import JobRunner
from gtm_studio.services.llm import LlmService
from gtm_studio.services.ports import LLMClient, UnitOfWorkFactory
from gtm_studio.services.workers import WorkerHeartbeat
from gtm_studio.settings import Settings

log = structlog.get_logger()

POLL_INTERVAL_SECONDS = 2.0


def build_job_runner(
    settings: Settings, uow_factory: UnitOfWorkFactory, llm_client: LLMClient | None = None
) -> JobRunner:
    """Wire the writer the way ``gtm solution generate`` does: the model routes, the standing policy, the
    catalog (its role sync is idempotent) and the LLM client from the settings (a test passes a ``MockLLM``).
    Raises what those raise: ``LLMError`` for a provider that is not allowed, a ``DomainError`` for a bad
    routes file, ``CatalogStartupError`` for a catalog with errors."""
    client = build_llm_client(settings) if llm_client is None else llm_client
    routes = load_model_routes(settings.models_file)
    policy = load_writer_policy(settings.prompts_dir)
    catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    catalog.load_initial()
    if catalog.state != "ok":
        log.warning("no catalog loaded: every job will fail until one is added and the worker restarted")
    generation = GenerationService(
        uow_factory,
        LlmService(client, uow_factory),
        catalog,
        policy,
        GenerationSettings(
            max_context_chars=settings.max_context_chars,
            route_max_tokens={name: route.max_tokens for name, route in routes.routes.items()},
        ),
        slide_counter=slide_counter(catalog),
    )
    return JobRunner(uow_factory, generation, catalog)


class _HeartbeatThread:
    """Writes the worker's heartbeat from its own thread, so a model call that takes minutes does not make a
    working worker look dead. A failed write is logged and the worker goes on: the row is operational, and
    losing it only makes the status line say "no worker" until the next beat gets through."""

    def __init__(self, heartbeat: WorkerHeartbeat, interval: float) -> None:
        self._heartbeat = heartbeat
        self._interval = interval
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._run, name="worker-heartbeat", daemon=True)

    def start(self) -> None:
        self._safely(self._heartbeat.start)
        self._thread.start()

    def stop(self) -> None:
        self._stopped.set()
        self._thread.join(timeout=5)
        self._safely(self._heartbeat.stop)  # after the last beat, so the row does not come back

    def _run(self) -> None:
        while not self._stopped.wait(self._interval):
            self._safely(self._heartbeat.beat)

    @staticmethod
    def _safely(write: Callable[[], None]) -> None:
        try:
            write()
        except Exception:  # an operational row must never stop the worker
            log.exception("worker heartbeat could not be written")


def run_worker(
    settings: Settings,
    *,
    once: bool = False,
    interval: float = POLL_INTERVAL_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    llm_client: LLMClient | None = None,
    heartbeat_seconds: float = HEARTBEAT_INTERVAL_SECONDS,
) -> None:
    """Fail what a dead worker left running, then claim and run jobs until stopped (Ctrl+C). With ``once``
    it runs at most one job and returns. A crash in one job is recorded on that job; a failure to reach the
    database is logged and the loop tries again after ``interval``.

    The worker reports which provider it was built with (S46e): a row in ``worker_heartbeats`` written when
    it starts, every ``heartbeat_seconds`` while it runs and removed when it stops. The API says "mock" or
    "real" from those rows, not from its own settings."""
    engine = make_engine(settings)
    heartbeat: _HeartbeatThread | None = None
    try:
        uow_factory: UnitOfWorkFactory = partial(SqlUnitOfWork, make_session_factory(engine))
        client = build_llm_client(settings) if llm_client is None else llm_client
        runner = build_job_runner(settings, uow_factory, client)
        provider, model_label = describe_client(client, load_model_routes(settings.models_file))
        runner.recover()
        heartbeat = _HeartbeatThread(
            WorkerHeartbeat(
                uow_factory, worker_id=str(uuid.uuid4()), provider=provider, model_label=model_label
            ),
            heartbeat_seconds,
        )
        heartbeat.start()
        log.info("worker started", once=once, provider=provider, model=model_label)
        while True:
            try:
                ran = runner.run_next()
            except Exception:  # a lost database connection must not end the worker
                log.exception("worker could not claim or finish a job")
                ran = False
            if once:
                return
            if not ran:
                sleep(interval)
    finally:
        if heartbeat is not None:
            heartbeat.stop()
        engine.dispose()
