"""SQLAlchemy implementation of the ``WorkerHeartbeatRepository`` port (``services/ports.py``)."""

from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.orm import Session

from gtm_studio.db.models.worker import WorkerHeartbeat
from gtm_studio.domain.workers import WorkerBeat, WorkerProvider


class SqlWorkerHeartbeatRepository:
    """Flushes through the ``Session`` it is given and never commits: the unit of work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def beat(
        self,
        worker_id: str,
        provider: WorkerProvider,
        model_label: str | None,
        *,
        started_at: datetime,
        at: datetime,
    ) -> None:
        row = self._session.scalar(select(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id))
        if row is None:
            self._session.add(
                WorkerHeartbeat(
                    worker_id=worker_id,
                    provider=provider,
                    model_label=model_label,
                    started_at=started_at,
                    last_seen_at=at,
                )
            )
        else:
            row.provider = provider
            row.model_label = model_label
            row.last_seen_at = at
        self._session.flush()

    def all(self) -> list[WorkerBeat]:
        rows = self._session.scalars(select(WorkerHeartbeat).order_by(WorkerHeartbeat.last_seen_at.desc()))
        return [
            WorkerBeat(
                worker_id=row.worker_id,
                provider=cast(WorkerProvider, row.provider),
                model_label=row.model_label,
                last_seen_at=row.last_seen_at,
            )
            for row in rows
        ]

    def remove(self, worker_id: str) -> None:
        self._session.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id))

    def prune_before(self, cutoff: datetime) -> int:
        result = self._session.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.last_seen_at < cutoff))
        return cast(CursorResult[Any], result).rowcount
