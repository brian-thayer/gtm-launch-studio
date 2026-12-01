"""Solutions: create one, read them, and set a solution's tier (ADR-0007).

Setting the tier is an explicit, audited user action and the only thing that later decides which assets a
solution is planned for (invariant 2). In V1 any holder of ``context:write`` may do it (the route checks
that); S36 narrows it to the tier decider's approver roles.
"""

from collections.abc import Callable
from datetime import datetime

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import InvalidInputError, NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import DESCRIPTION_MAX_CHARS, NAME_MAX_CHARS, Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.ports import UnitOfWorkFactory

SOLUTION_ENTITY = "solution"  # audit_events.entity_type, and the entity_id is the solution's ID


class SolutionService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._clock = clock

    def create(self, actor: Actor, name: str, description: str | None = None) -> Solution:
        """A new solution with no tier and no context. ``InvalidInputError`` for an empty or over-long
        name or description."""
        name = name.strip()
        if not name:
            raise InvalidInputError("the name is empty")
        if len(name) > NAME_MAX_CHARS:
            raise InvalidInputError(f"the name is longer than {NAME_MAX_CHARS} characters")
        description = (description or "").strip() or None
        if description is not None and len(description) > DESCRIPTION_MAX_CHARS:
            raise InvalidInputError(f"the description is longer than {DESCRIPTION_MAX_CHARS} characters")
        with self._uow_factory() as uow:
            solution = uow.solutions.create(name, description, actor.id, at=self._clock())
            uow.audit.record(
                actor,
                AuditAction.SOLUTION_CREATED,
                SOLUTION_ENTITY,
                solution.id,
                details={"name": solution.name},
            )
        return solution

    def get(self, solution_id: str) -> Solution:
        """Raises ``NotFoundError`` for an unknown ID."""
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
        if solution is None:
            raise NotFoundError("no such solution")
        return solution

    def list_for_actor(self, actor: Actor) -> list[Solution]:
        """The solutions this person may see, newest first. In V1 that is every solution; per-solution
        ownership is a hosting-readiness item (ADR-0007), and this is where it will apply."""
        del actor
        with self._uow_factory() as uow:
            return uow.solutions.list_all()

    def set_tier(self, actor: Actor, solution_id: str, tier_key: str) -> Solution:
        """Set the solution's tier to a key of the loaded catalog and audit the old and new value. Setting
        the tier it already has changes nothing and audits nothing. ``InvalidInputError`` for a key the
        catalog doesn't have; ``NotFoundError`` for an unknown solution, or when no catalog is loaded."""
        if not any(tier.key == tier_key for tier in self._catalog.current.tiers.tiers):
            raise InvalidInputError("unknown tier")
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            if solution.tier_key == tier_key:
                return solution
            updated = uow.solutions.set_tier(solution_id, tier_key, actor.id, at=self._clock())
            uow.audit.record(
                actor,
                AuditAction.SOLUTION_TIER_SET,
                SOLUTION_ENTITY,
                solution_id,
                details={"old_tier_key": solution.tier_key, "new_tier_key": tier_key},
                before={"tier_key": solution.tier_key},
                after={"tier_key": tier_key},
            )
        return updated
