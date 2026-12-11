"""Running queued jobs: the worker's use case (S32, ADR-0004, ADR-0007).

One job is claimed, run and finished at a time, each step in a unit of work of its own, so the model is
never called inside a transaction and a crash in one job never touches another. A job fails with a **plain
message** (``jobs.error``): never prompt or draft text, and never an exception's own text unless it is a
domain or model error whose message is written to be shown.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import structlog

from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import (
    ConflictError,
    DomainError,
    InvalidInputError,
    NotFoundError,
    NotPermittedError,
)
from gtm_studio.domain.identity import Permission
from gtm_studio.domain.jobs import GENERATE_ASSET, GenerationJobPayload, JobView
from gtm_studio.domain.llm import LLMError
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.generation import GenerationService
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWorkFactory

log = structlog.get_logger()

STALE_ERROR = "worker restarted"
ERROR_MAX_CHARS = 500


class JobRunner:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        generation: GenerationService,
        catalog: CatalogService,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._generation = generation
        self._catalog = catalog
        self._clock = clock

    def recover(self) -> int:
        """Fail every job left ``running`` by a worker that died (one worker is assumed). Returns how many."""
        with self._uow_factory() as uow:
            count = uow.jobs.fail_stale_running(STALE_ERROR, at=self._clock())
        if count:
            log.warning("jobs left running by a dead worker were failed", count=count)
        return count

    def run_next(self) -> bool:
        """Claim the oldest queued job and run it to its end. False when there was nothing to claim. A job's
        own failure is recorded on the job and never raised; only a failure to claim or to record it is."""
        with self._uow_factory() as uow:
            job = uow.jobs.claim_next(at=self._clock())
        if job is None:
            return False
        log.info("job started", job_id=job.id, kind=job.kind, asset_key=job.asset_key)
        try:
            progress = self._execute(job)
        except Exception as exc:  # one job's crash must never stop the loop
            error = _plain_error(exc)
            if isinstance(exc, DomainError | LLMError):
                log.warning("job failed", job_id=job.id, error=error)
            else:
                log.exception("job crashed", job_id=job.id)
            with self._uow_factory() as uow:
                uow.jobs.mark_failed(job.id, error, at=self._clock())
        else:
            with self._uow_factory() as uow:
                uow.jobs.mark_succeeded(job.id, progress, at=self._clock())
            log.info("job succeeded", job_id=job.id, **progress)
        return True

    def _execute(self, job: JobView) -> dict[str, Any]:
        if job.kind != GENERATE_ASSET:
            raise InvalidInputError("this worker does not run that kind of job")
        try:
            payload = GenerationJobPayload.from_json(job.payload)
        except (KeyError, TypeError) as exc:
            raise InvalidInputError("the job's payload is not readable") from exc
        catalog = self._catalog.current
        if payload.catalog_version_hash != catalog.version_hash:
            raise ConflictError(
                "the catalog changed since this was queued: restart the worker, then generate again"
            )
        with self._uow_factory() as uow:
            solution = uow.solutions.get(payload.solution_id)
            user = uow.identity.get_user(job.created_by_user_id) if job.created_by_user_id else None
        if solution is None:
            raise NotFoundError("no such solution")
        if solution.tier_key != payload.tier_key:
            raise ConflictError("the solution's tier changed since this was queued: generate again")
        actor = user.to_actor() if user is not None and user.is_active else None
        if actor is None or Permission.ASSET_GENERATE not in actor.permissions:
            raise NotPermittedError("the person who asked is no longer allowed to generate")
        with self._uow_factory() as uow:
            try:
                LaunchAccess.require(uow, actor, solution)
            except NotFoundError:  # removed from the launch since the job was queued
                raise NotPermittedError("the person who asked is no longer a member of this launch") from None
        result = self._generation.generate_asset(
            actor, payload.solution_id, payload.asset_key, payload.snapshot_id, job_id=job.id
        )
        return {"asset_version_id": result.version.id, "version": result.version.version}


def _plain_error(exc: Exception) -> str:
    if isinstance(exc, DomainError):
        message = exc.detail
    elif isinstance(exc, LLMError):
        message = f"the model call failed: {exc.message}"
    else:
        message = f"unexpected {type(exc).__name__}"  # never the exception's text: it may hold request data
    return message[:ERROR_MAX_CHARS]
