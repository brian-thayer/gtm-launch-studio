"""Whether a worker is running and which provider it drafts with (S46e). Operational state: nothing here is
audited, and nothing here starts a job or calls a model.

``WorkerHeartbeat`` is the worker's side: it writes its own row in a unit of work of its own. ``WorkerStatus``
is the API's side: it reads the rows and says what drafting will do, so a screen never has to guess from the
API's own settings (the worker is another process and may have been started differently).
"""

from collections.abc import Callable
from datetime import datetime

from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.workers import (
    PRUNE_AFTER,
    LlmStatus,
    WorkerProvider,
    summarize_workers,
)
from gtm_studio.services.ports import UnitOfWorkFactory


class WorkerHeartbeat:
    """One worker process's row. ``worker_id`` is fresh for each start, so a restart is a new row."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        worker_id: str,
        provider: WorkerProvider,
        model_label: str | None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._worker_id = worker_id
        self._provider: WorkerProvider = provider
        self._model_label = model_label
        self._clock = clock
        self._started_at = clock()

    def start(self) -> None:
        """Write the first beat and delete the rows of workers that were killed a day or more ago."""
        now = self._clock()
        with self._uow_factory() as uow:
            uow.workers.prune_before(now - PRUNE_AFTER)
            uow.workers.beat(
                self._worker_id, self._provider, self._model_label, started_at=self._started_at, at=now
            )

    def beat(self) -> None:
        with self._uow_factory() as uow:
            uow.workers.beat(
                self._worker_id,
                self._provider,
                self._model_label,
                started_at=self._started_at,
                at=self._clock(),
            )

    def stop(self) -> None:
        """Delete this worker's row, so a clean stop shows as "no worker" at once and not 30 seconds later."""
        with self._uow_factory() as uow:
            uow.workers.remove(self._worker_id)


class WorkerStatus:
    def __init__(self, uow_factory: UnitOfWorkFactory, clock: Callable[[], datetime] = utcnow) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def current(self) -> LlmStatus:
        """``mock`` or ``bedrock`` when every live worker agrees, ``mixed`` when they don't and ``none``
        when no worker has reported in the last 30 seconds."""
        with self._uow_factory() as uow:
            beats = uow.workers.all()
        return summarize_workers(beats, self._clock())
