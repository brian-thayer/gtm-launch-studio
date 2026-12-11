"""The exceptions services raise for an expected refusal (ADR-0006). Pure: no IO, no framework.

``api/errors.py`` maps each subclass to one HTTP status, so a router never catches them itself. ``detail``
goes to the client as it is: keep it short and safe, never request data, personal data or secrets.
"""

from typing import Any


class DomainError(Exception):
    """Base class. Raise a subclass: a bare ``DomainError`` has no status and surfaces as a 500.

    ``extra`` holds JSON keys a structured refusal sends next to ``detail`` (a missing-columns error lists the
    headers to add). Plain values only, and as safe as ``detail``."""

    detail: str
    extra: dict[str, Any] = {}  # noqa: RUF012  (never mutated: a subclass assigns its own on the instance)

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    """The thing asked for doesn't exist (404)."""


class ConflictError(DomainError):
    """The change clashes with the current state (409)."""


class InvalidInputError(DomainError):
    """The request is well-formed but its values can't be used (422)."""


class NotPermittedError(DomainError):
    """The actor may not do this to this thing, beyond the route's permission check (403)."""


class PayloadTooLargeError(DomainError):
    """What was sent is bigger than the limit (413): an upload over ``max_upload_bytes``."""


class UnavailableError(DomainError):
    """A tool the server needs for this request is missing or failed (503): a browser to print a PDF."""


class BusyError(UnavailableError):
    """The tool is there but every slot is taken (503 with a ``Retry-After`` header): the same request will
    probably work in ``retry_after_seconds``."""

    def __init__(self, detail: str, *, retry_after_seconds: int) -> None:
        super().__init__(detail)
        self.retry_after_seconds = retry_after_seconds
