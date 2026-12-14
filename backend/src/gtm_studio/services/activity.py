"""Reading the audit trail. Who may read it is the route's permission check (``audit:read``); the one rule
that lives here is that "my activity" can never show anyone else's events. A launch's activity (S32c) is read
by its members instead, and shows no addresses: those stay with ``audit:read``."""

from dataclasses import replace

from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.launch import LAUNCH_ENTITY
from gtm_studio.domain.pagination import Page
from gtm_studio.domain.solution import SOLUTION_ENTITY
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWorkFactory

MAX_PAGE_SIZE = 200
DEFAULT_PAGE_SIZE = 50


class ActivityService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def list_events(
        self, filters: AuditFilters, cursor: str | None = None, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[AuditEventView]:
        """Every event that matches, newest first. Raises ``InvalidCursorError`` for a bad cursor."""
        with self._uow_factory() as uow:
            return uow.audit.query(filters, cursor, _clamp(limit))

    def list_own_events(
        self, actor: Actor, filters: AuditFilters, cursor: str | None = None, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[AuditEventView]:
        """Only ``actor``'s own events. Whatever ``filters.actor_id`` says is overridden."""
        return self.list_events(replace(filters, actor_id=actor.id), cursor, limit)

    def for_launch(
        self, actor: Actor, launch_id: str, cursor: str | None = None, limit: int = DEFAULT_PAGE_SIZE
    ) -> Page[AuditEventView]:
        """The launch's own events and those of the solutions it holds now, newest first (the solutions'
        whole history, including what happened before they joined). A member or an admin reads it; the
        events carry the details people supplied (names, keys, counts), and the IP address and browser of
        whoever acted only when ``actor`` holds ``audit:read``.

        ``NotFoundError`` for an unknown launch and for one ``actor`` isn't in. ``InvalidCursorError`` for a
        bad cursor."""
        with self._uow_factory() as uow:
            LaunchAccess.require_launch(uow, actor, launch_id)
            solution_ids = tuple(solution.id for solution in uow.solutions.list_for_launches([launch_id]))
            entities = ((LAUNCH_ENTITY, (launch_id,)),)
            if solution_ids:
                entities += ((SOLUTION_ENTITY, solution_ids),)
            page = uow.audit.query(AuditFilters(any_of=entities), cursor, _clamp(limit))
        if Permission.AUDIT_READ in actor.permissions:
            return page
        return Page(
            items=[replace(event, ip=None, user_agent=None) for event in page.items],
            next_cursor=page.next_cursor,
        )


def _clamp(limit: int) -> int:
    return max(1, min(limit, MAX_PAGE_SIZE))
