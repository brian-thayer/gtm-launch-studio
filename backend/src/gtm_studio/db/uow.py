"""The SQLAlchemy implementation of the ``UnitOfWork`` port (``services/ports.py``)."""

from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from gtm_studio.audit.sql_audit_log import SqlAuditLog
from gtm_studio.db.repositories.aha import SqlAhaImportRepository, SqlAhaUploadRepository
from gtm_studio.db.repositories.asset import SqlAssetRepository
from gtm_studio.db.repositories.deferral import SqlDeferralRepository
from gtm_studio.db.repositories.identity import SqlIdentityRepository
from gtm_studio.db.repositories.job import SqlJobRepository
from gtm_studio.db.repositories.launch import SqlLaunchRepository
from gtm_studio.db.repositories.llm import SqlLlmCallRepository
from gtm_studio.db.repositories.review import SqlReviewRepository
from gtm_studio.db.repositories.solution import SqlContextRepository, SqlSolutionRepository
from gtm_studio.db.repositories.worker import SqlWorkerHeartbeatRepository


class SqlUnitOfWork:
    """A transaction around one ``Session``: commit on a clean exit, roll back on an exception.

    >>> with SqlUnitOfWork(session_factory) as uow:
    ...     uow.session.add(...)

    Repositories and the audit log are built over ``session`` and exposed as properties (``identity``,
    ``audit``, ``llm_calls``, ``solutions``, ``launches``, ``context``, ``aha_uploads``, ``aha_imports``,
    ``assets``, ``reviews``, ``deferrals``, ``jobs``, ``workers``), so an
    audit event commits or rolls back with the change it records. Not reusable while entered, and not
    thread-safe: make one per use case through a ``UnitOfWorkFactory``.
    """

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("the unit of work is not active: use it in a `with` block")
        return self._session

    @property
    def identity(self) -> SqlIdentityRepository:
        return SqlIdentityRepository(self.session)

    @property
    def audit(self) -> SqlAuditLog:
        return SqlAuditLog(self.session)

    @property
    def llm_calls(self) -> SqlLlmCallRepository:
        return SqlLlmCallRepository(self.session)

    @property
    def solutions(self) -> SqlSolutionRepository:
        return SqlSolutionRepository(self.session)

    @property
    def launches(self) -> SqlLaunchRepository:
        return SqlLaunchRepository(self.session)

    @property
    def context(self) -> SqlContextRepository:
        return SqlContextRepository(self.session)

    @property
    def aha_uploads(self) -> SqlAhaUploadRepository:
        return SqlAhaUploadRepository(self.session)

    @property
    def aha_imports(self) -> SqlAhaImportRepository:
        return SqlAhaImportRepository(self.session)

    @property
    def assets(self) -> SqlAssetRepository:
        return SqlAssetRepository(self.session)

    @property
    def reviews(self) -> SqlReviewRepository:
        return SqlReviewRepository(self.session)

    @property
    def deferrals(self) -> SqlDeferralRepository:
        return SqlDeferralRepository(self.session)

    @property
    def jobs(self) -> SqlJobRepository:
        return SqlJobRepository(self.session)

    @property
    def workers(self) -> SqlWorkerHeartbeatRepository:
        return SqlWorkerHeartbeatRepository(self.session)

    def __enter__(self) -> Self:
        if self._session is not None:
            raise RuntimeError("the unit of work is already active")
        self._session = self._session_factory()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
        /,
    ) -> None:
        session = self.session
        self._session = None
        try:
            if exc_type is None:
                session.commit()
            else:
                session.rollback()
        finally:
            session.close()  # also rolls back anything left uncommitted when the commit itself failed
