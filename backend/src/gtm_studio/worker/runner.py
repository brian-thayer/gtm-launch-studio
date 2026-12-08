"""The worker process: claims queued jobs one at a time and runs them (S32, ADR-0004, ADR-0007).

V1 assumes **one** worker. It loads the catalog once at start-up and does not reload it (S33b), so a job
queued under another catalog fails with a message that says to restart the worker. It has its own engine and
sessions: it never shares an ORM session with the API.
"""

import time
from collections.abc import Callable
from functools import partial

import structlog

from gtm_studio.adapters.llm import build_llm_client
from gtm_studio.adapters.llm.prompts import load_writer_policy
from gtm_studio.adapters.llm.routes import load_model_routes
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.engine import make_engine, make_session_factory
from gtm_studio.db.uow import SqlUnitOfWork
from gtm_studio.render.theme import slide_counter
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.generation import GenerationService, GenerationSettings
from gtm_studio.services.job_runner import JobRunner
from gtm_studio.services.llm import LlmService
from gtm_studio.services.ports import LLMClient, UnitOfWorkFactory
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


def run_worker(
    settings: Settings,
    *,
    once: bool = False,
    interval: float = POLL_INTERVAL_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    llm_client: LLMClient | None = None,
) -> None:
    """Fail what a dead worker left running, then claim and run jobs until stopped (Ctrl+C). With ``once``
    it runs at most one job and returns. A crash in one job is recorded on that job; a failure to reach the
    database is logged and the loop tries again after ``interval``."""
    engine = make_engine(settings)
    try:
        uow_factory: UnitOfWorkFactory = partial(SqlUnitOfWork, make_session_factory(engine))
        runner = build_job_runner(settings, uow_factory, llm_client)
        runner.recover()
        log.info("worker started", once=once)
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
        engine.dispose()
