"""Solutions: create one, read them, and set a solution's tier (ADR-0007).

Setting the tier is an explicit, audited user action and the first thing that decides which assets a
solution is planned for (invariant 2). Opting into an optional asset (S32b) is the second: it too only
changes the plan a person reads. In V1 any holder of ``context:write`` may do either; S36 narrows the tier to
the tier decider's approver roles.
"""

from collections.abc import Callable
from datetime import datetime

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.solution import SOLUTION_ENTITY, Solution, clean_name_and_description
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWork, UnitOfWorkFactory


def set_tier_in(uow: UnitOfWork, actor: Actor, solution: Solution, tier_key: str, now: datetime) -> Solution:
    """``SolutionService.set_tier`` inside ``uow``, for a solution the caller has loaded and checked access
    to, and a tier key it has checked against the catalog. Setting the tier it already has does nothing."""
    if solution.tier_key == tier_key:
        return solution
    updated = uow.solutions.set_tier(solution.id, tier_key, actor.id, at=now)
    uow.audit.record(
        actor,
        AuditAction.SOLUTION_TIER_SET,
        SOLUTION_ENTITY,
        solution.id,
        details={"old_tier_key": solution.tier_key, "new_tier_key": tier_key},
        before={"tier_key": solution.tier_key},
        after={"tier_key": tier_key},
    )
    return updated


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
        name, description = clean_name_and_description(name, description)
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

    def get(self, solution_id: str, *, actor: Actor | None = None) -> Solution:
        """Raises ``NotFoundError`` for an unknown ID, and for a solution in a launch ``actor`` isn't a member
        of. ``actor=None`` skips that check: it is for internal callers, never for a request."""
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            LaunchAccess.require(uow, actor, solution)
        return solution

    def list_for_actor(self, actor: Actor) -> list[Solution]:
        """The solutions this person may see, newest first: those in no launch (open, as before launches) and
        those in a launch they belong to. An admin sees every one (ADR-0010)."""
        with self._uow_factory() as uow:
            return LaunchAccess.visible(uow, actor, uow.solutions.list_all())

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
            LaunchAccess.require(uow, actor, solution)
            return set_tier_in(uow, actor, solution, tier_key, self._clock())

    def set_optional_asset(self, actor: Actor, solution_id: str, asset_key: str, opted_in: bool) -> bool:
        """Opt the solution into an optional asset of its tier, or out of it, and audit the change. It only
        changes the plan a person reads: it starts no draft (invariant 2). Choosing what the solution already
        has changes nothing and audits nothing. Returns whether it changed anything.

        ``NotPermittedError`` without ``context:write``. ``NotFoundError`` for an unknown solution or no
        catalog. ``ConflictError`` when the tier is not set, or is no longer in the loaded catalog (optional
        assets belong to a tier). ``InvalidInputError`` for an asset the tier does not list as optional.
        An opt-in for a tier the solution later leaves stays stored and is ignored by the plan."""
        if Permission.CONTEXT_WRITE not in actor.permissions:
            raise NotPermittedError("you may not change a solution's context")
        catalog = self._catalog.current
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            LaunchAccess.require(uow, actor, solution)
            if solution.tier_key is None:
                raise ConflictError("set the solution's tier first: optional assets belong to a tier")
            if not any(tier.key == solution.tier_key for tier in catalog.tiers.tiers):
                raise ConflictError("the solution's tier is not in the loaded catalog: set the tier again")
            if asset_key not in catalog.optional_assets(solution.tier_key):
                raise InvalidInputError("that asset is not optional for this solution's tier")
            if (asset_key in uow.solutions.opted_in_assets(solution_id)) == opted_in:
                return False
            uow.solutions.set_optional_asset(solution_id, asset_key, opted_in, actor.id, at=self._clock())
            uow.audit.record(
                actor,
                AuditAction.SOLUTION_OPTIONAL_ASSET_SET,
                SOLUTION_ENTITY,
                solution_id,
                details={"asset_key": asset_key, "opted_in": opted_in, "tier_key": solution.tier_key},
                before={"opted_in": not opted_in},
                after={"opted_in": opted_in},
            )
        return True
