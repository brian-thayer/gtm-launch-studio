"""Solutions: create one, read them, and set a solution's tier (ADR-0007).

Setting the tier is an explicit, audited user action and the first thing that decides which assets a
solution is planned for (invariant 2). Opting into an optional asset (S32b) is the second: it too only
changes the plan a person reads. Opting in needs ``context:write``. Setting the tier needs the roles that
approve the tier decider (S36, ADR-0010, invariant 4): the tier is a decision at the gate that approves it,
so an administrator who holds none of those roles may not set one. A catalog with no tier decider leaves it to
``context:write``, which the route checks.
"""

from collections.abc import Callable, Mapping
from datetime import datetime

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.review import can_set_tier, tier_setter_roles
from gtm_studio.domain.solution import SOLUTION_ENTITY, Solution, clean_name_and_description
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.directory import role_labels_by_key, role_names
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


def tier_refusal(catalog: Catalog, labels: Mapping[str, str]) -> str:
    """The 403's words when someone who may not set a tier tries: it names the roles that may."""
    roles = tier_setter_roles(catalog) or []
    return f"Only {role_names(roles, labels)} can set a tier."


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

    def get(self, solution_id: str) -> Solution:
        """Raises ``NotFoundError`` for an unknown ID. Launches are open (ADR-0011), so any signed-in person
        may read any solution."""
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
        return solution

    def list_for_actor(self, actor: Actor) -> list[Solution]:
        """Every solution, newest first: launches are open to every signed-in person (ADR-0011), and so is a
        solution in no launch."""
        with self._uow_factory() as uow:
            return uow.solutions.list_all()

    def set_tier(self, actor: Actor, solution_id: str, tier_key: str) -> Solution:
        """Set the solution's tier to a key of the loaded catalog and audit the old and new value. Setting
        the tier it already has changes nothing and audits nothing. ``InvalidInputError`` for a key the
        catalog doesn't have; ``NotFoundError`` for an unknown solution, or when no catalog is loaded;
        ``NotPermittedError`` (403, naming the roles) for someone who holds none of the roles that approve the
        tier decider, an administrator included."""
        catalog = self._catalog.current
        if not any(tier.key == tier_key for tier in catalog.tiers.tiers):
            raise InvalidInputError("unknown tier")
        with self._uow_factory() as uow:
            if not can_set_tier(actor, catalog):
                raise NotPermittedError(tier_refusal(catalog, role_labels_by_key(uow)))
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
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
