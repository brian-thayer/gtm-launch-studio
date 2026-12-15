"""Two writers meeting, as a repository sees it (ADR-0006, S36). Shared by the job and review repositories."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import IntegrityError, OperationalError

from gtm_studio.domain.errors import ConflictError

_SQLITE_BUSY_CODES = (5, 6)  # SQLITE_BUSY, SQLITE_LOCKED (the low byte of an extended code)
DEFAULT_CLASH = "the request clashed with another one made at the same moment: try again"


@contextmanager
def conflict_on_contention(clash: str = DEFAULT_CLASH) -> Iterator[None]:
    """Two writers meeting is an expected, retryable outcome: a unique-key clash (``clash`` is what the person
    reads) or SQLite's "database is locked" or busy past its busy timeout becomes a ``ConflictError``. Any
    other database error is a bug or an outage and passes through."""
    try:
        yield
    except IntegrityError as exc:
        raise ConflictError(clash) from exc
    except OperationalError as exc:
        code = getattr(exc.orig, "sqlite_errorcode", None)
        if not isinstance(code, int) or code & 0xFF not in _SQLITE_BUSY_CODES:
            raise
        raise ConflictError("the database is busy: try again") from exc
