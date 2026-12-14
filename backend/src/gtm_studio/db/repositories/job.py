"""SQLAlchemy implementation of the ``JobRepository`` port (``services/ports.py``). ORM rows are imported as
``JobRow``: the plain names belong to the domain values."""

from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, func, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from gtm_studio.db.models.job import Job as JobRow
from gtm_studio.domain.errors import ConflictError
from gtm_studio.domain.jobs import GENERATE_ASSET, JobStatus, JobView, NewJob

_SQLITE_BUSY_CODES = (5, 6)  # SQLITE_BUSY, SQLITE_LOCKED (the low byte of an extended code)
_IN_CHUNK = 400  # values per IN (...): well under SQLite's variable limit


@contextmanager
def _conflict_on_contention() -> Iterator[None]:
    """Two writers meeting is an expected, retryable outcome (ADR-0006): a unique-key clash or SQLite's
    "database is locked" past its busy timeout becomes a ``ConflictError``. Any other database error is a bug
    or an outage and passes through."""
    try:
        yield
    except IntegrityError as exc:
        raise ConflictError(
            "the request clashed with another one made at the same moment: try again"
        ) from exc
    except OperationalError as exc:
        code = getattr(exc.orig, "sqlite_errorcode", None)
        if not isinstance(code, int) or code & 0xFF not in _SQLITE_BUSY_CODES:
            raise
        raise ConflictError("the database is busy: try again") from exc


class SqlJobRepository:
    """Flushes, never commits: the unit of work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, new: NewJob, *, at: datetime) -> JobView:
        row = JobRow(
            kind=new.kind,
            payload=new.payload,
            status="queued",
            attempts=0,
            max_attempts=new.max_attempts,
            idempotency_key=new.idempotency_key,
            progress={},
            created_by_user_id=new.created_by_user_id,
            created_at=at,
            updated_at=at,
        )
        with _conflict_on_contention():
            self._session.add(row)
            self._session.flush()
        return _view(row)

    def get(self, job_id: str) -> JobView | None:
        row = self._session.get(JobRow, job_id)
        return None if row is None else _view(row)

    def find_by_key(self, key: str) -> JobView | None:
        row = self._session.scalar(select(JobRow).where(JobRow.idempotency_key == key))
        return None if row is None else _view(row)

    def count_regenerations(self, base_key: str) -> int:
        """How many jobs carry a regenerate suffix of ``base_key`` (``<base_key>:r<n>``)."""
        return (
            self._session.scalar(
                select(func.count())
                .select_from(JobRow)
                .where(JobRow.idempotency_key.startswith(f"{base_key}:r", autoescape=True))
            )
            or 0
        )

    def list_for_solution(self, solution_id: str) -> list[JobView]:
        rows = self._session.scalars(
            select(JobRow)
            .where(JobRow.payload["solution_id"].as_string() == solution_id)
            .order_by(JobRow.created_at.desc(), JobRow.id.desc())
        )
        return [_view(row) for row in rows]

    def latest_by_asset(self, solution_ids: Collection[str]) -> dict[tuple[str, str], JobView]:
        wanted = sorted(set(solution_ids))
        latest: dict[tuple[str, str], JobView] = {}
        solution = JobRow.payload["solution_id"].as_string()
        asset = JobRow.payload["asset_key"].as_string()
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            ranked = (
                select(
                    JobRow.id.label("id"),
                    func.row_number()
                    .over(
                        partition_by=(solution, asset),
                        order_by=(JobRow.created_at.desc(), JobRow.id.desc()),
                    )
                    .label("rank"),
                )
                .where(JobRow.kind == GENERATE_ASSET, solution.in_(chunk))
                .subquery()
            )
            rows = self._session.scalars(
                select(JobRow).join(ranked, ranked.c.id == JobRow.id).where(ranked.c.rank == 1)
            )
            for row in rows:
                view = _view(row)
                latest[(view.solution_id, view.asset_key)] = view
        return latest

    def claim_next(self, *, at: datetime) -> JobView | None:
        """Move the oldest queued job to ``running`` in one statement and return it; None when there is
        none, or when another worker took it first. Best called as the **first** statement of a unit of
        work: on SQLite it then opens the transaction with ``BEGIN IMMEDIATE`` (the write lock is taken up
        front, so the claim can't fail half way with a busy snapshot; pysqlite's own lazy ``BEGIN`` is
        deferred). On Postgres ``FOR UPDATE SKIP LOCKED`` skips a row another worker holds (SQLite's
        compiler leaves the clause out)."""
        with _conflict_on_contention():
            if self._session.get_bind().dialect.name == "sqlite" and not self._in_sqlite_transaction():
                self._session.execute(text("BEGIN IMMEDIATE"))
            oldest = (
                select(JobRow.id)
                .where(JobRow.status == "queued")
                .order_by(JobRow.created_at, JobRow.id)
                .limit(1)
                .with_for_update(skip_locked=True)
                .scalar_subquery()
            )
            claimed = self._session.execute(
                update(JobRow)
                .where(JobRow.id == oldest, JobRow.status == "queued")
                .values(status="running", started_at=at, updated_at=at, attempts=JobRow.attempts + 1)
                .returning(*JobRow.__table__.c)
                .execution_options(synchronize_session=False)
            ).one_or_none()
        return None if claimed is None else _view(claimed)

    def _in_sqlite_transaction(self) -> bool:
        """pysqlite opens a transaction only before an INSERT, UPDATE or DELETE, so a unit of work that has
        written (or claimed) already holds one, and ``BEGIN`` inside it is an error."""
        dbapi: Any = self._session.connection().connection.driver_connection
        return bool(dbapi.in_transaction)

    def mark_succeeded(self, job_id: str, progress: dict[str, Any], *, at: datetime) -> None:
        self._finish(job_id, "succeeded", {"progress": progress, "error": None}, at)

    def mark_failed(self, job_id: str, error: str, *, at: datetime) -> None:
        self._finish(job_id, "failed", {"error": error}, at)

    def fail_stale_running(self, error: str, *, at: datetime) -> int:
        result = self._session.execute(
            update(JobRow)
            .where(JobRow.status == "running")
            .values(status="failed", error=error, finished_at=at, updated_at=at)
            .execution_options(synchronize_session=False)
        )
        return cast(CursorResult[Any], result).rowcount

    def _finish(self, job_id: str, status: JobStatus, values: dict[str, Any], at: datetime) -> None:
        """Only a running job can finish: a job already failed by a restart stays failed."""
        self._session.execute(
            update(JobRow)
            .where(JobRow.id == job_id, JobRow.status == "running")
            .values(status=status, finished_at=at, updated_at=at, **values)
            .execution_options(synchronize_session=False)
        )


def _view(row: Any) -> JobView:
    """From an ORM row or a ``RETURNING`` row: both have a column's name as an attribute."""
    return JobView(
        id=row.id,
        kind=row.kind,
        payload=row.payload,
        status=row.status,
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        idempotency_key=row.idempotency_key,
        progress=row.progress,
        error=row.error,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )
