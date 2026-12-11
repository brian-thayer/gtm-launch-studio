"""Planning a solution's assets and queueing their drafts (S32, ADR-0004, ADR-0007).

Generation starts only here, from a person's explicit request (invariant 2): code decides what is planned
(``domain/planner.py``), the person decides when to run it, and the worker drafts what was queued. Nothing in
this service reacts to a change of context, tier or catalog.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.jobs import (
    GENERATE_ASSET,
    GenerationJobPayload,
    JobView,
    NewJob,
    regenerate_key,
)
from gtm_studio.domain.planner import Plan, PlanItem, plan
from gtm_studio.domain.solution import Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SOLUTION_ENTITY

NEEDS_TIER = "set the solution's tier first: until then only the tier recommendation can be drafted"
_NOT_PLANNABLE = {
    "not_defined": "no asset type is defined for it yet",
    "family_not_supported": "its output family is not supported yet",
}


class JobService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        context: ContextService,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._context = context
        self._clock = clock

    # ---- reads
    def plan_for(self, solution_id: str, *, actor: Actor | None = None) -> Plan:
        """What the solution's tier asks for. ``NotFoundError`` for an unknown solution or no catalog, and for
        a solution in a launch ``actor`` isn't a member of (``actor=None`` skips that check: it is for
        internal callers, never for a request); ``ConflictError`` when the solution's tier is no longer in the
        loaded catalog."""
        return self._plan(self._solution(solution_id, actor))

    def latest_jobs(self, solution_id: str, *, actor: Actor | None = None) -> list[JobView]:
        """The newest job of each asset, newest first. ``NotFoundError`` for an unknown solution (or one
        ``actor`` may not see)."""
        self._solution(solution_id, actor)
        with self._uow_factory() as uow:
            jobs = uow.jobs.list_for_solution(solution_id)
        newest: dict[str, JobView] = {}
        for job in jobs:  # newest first
            newest.setdefault(job.asset_key, job)
        return list(newest.values())

    def get(self, job_id: str, *, actor: Actor | None = None) -> JobView:
        """``NotFoundError`` for an unknown job, and for one whose solution ``actor`` may not see."""
        with self._uow_factory() as uow:
            job = uow.jobs.get(job_id)
            if job is None:
                raise NotFoundError("no such job")
            solution = uow.solutions.get(job.solution_id)
            if solution is not None:
                try:
                    LaunchAccess.require(uow, actor, solution)
                except NotFoundError:
                    raise NotFoundError("no such job") from None
        return job

    # ---- the explicit action
    def enqueue_generation(
        self,
        actor: Actor,
        solution_id: str,
        asset_keys: list[str] | None,
        *,
        regenerate: bool = False,
    ) -> list[JobView]:
        """Queue one job per asset, from a snapshot of the solution's current facts. ``asset_keys`` None means
        the plannable assets of the tier **that have no draft yet**, in plan order (the foundation first), so
        a tier change drafts only what the new tier adds and never pays again for an asset already drafted;
        with none left the answer is an empty list and nothing is written. Naming ``asset_keys`` (or setting
        ``regenerate``) is the person's explicit choice to draft those assets again: they must be
        plannable.
        The same request again returns the jobs it made (same facts, catalog and tier); ``regenerate=True``
        is the explicit retry and always queues new ones.

        ``NotPermittedError`` without ``asset:generate``. ``ConflictError`` when the tier is not set (and the
        request is not only the tier recommendation), when there is no context, or when two requests meet.
        ``InvalidInputError`` for an asset that is not plannable. Writes a ``job.enqueued`` event per new job
        and one ``generation.requested`` event, in the same unit of work as the jobs."""
        if Permission.ASSET_GENERATE not in actor.permissions:
            raise NotPermittedError("you may not generate assets")
        solution = self._solution(solution_id, actor)
        catalog_hash = self._catalog.current.version_hash
        targets = self._select(self._plan(solution), asset_keys)
        if not self._context.has_context(solution_id):  # before building: a refusal writes nothing
            raise ConflictError(
                "the solution has no context yet: add a note, a document or an Aha! row first"
            )
        if asset_keys is None and not regenerate:
            # "Generate drafts" is net-new work only. A stale draft (the facts changed since) is regenerated
            # by naming it, and a draft written for another tier keeps its tier until then.
            # Read in its own unit of work, before the write one: a draft that lands in between costs at most
            # one extra draft, and two requests that meet still collide on the idempotency key (a conflict).
            with self._uow_factory() as uow:
                drafted = uow.assets.drafted_asset_keys(solution_id)
            targets = [item for item in targets if item.asset_key not in drafted]
            if not targets:  # before building a snapshot: nothing to draft writes nothing
                return []
        snapshot = self._context.build_snapshot(actor, solution_id)

        first_at = self._clock()
        jobs: list[JobView] = []
        created: list[JobView] = []
        with self._uow_factory() as uow:
            for index, item in enumerate(targets):
                payload = GenerationJobPayload(
                    solution_id=solution_id,
                    asset_key=item.asset_key,
                    snapshot_id=snapshot.snapshot.id,
                    snapshot_hash=snapshot.snapshot.content_hash,
                    tier_key=solution.tier_key,
                    catalog_version_hash=catalog_hash,
                )
                key = payload.idempotency_key
                if regenerate:
                    key = regenerate_key(key, uow.jobs.count_regenerations(key))
                elif (existing := uow.jobs.find_by_key(key)) is not None:
                    jobs.append(existing)
                    continue
                # Strictly increasing times (the Windows clock ties): a request's jobs run in plan order.
                job = uow.jobs.add(
                    NewJob(GENERATE_ASSET, payload.as_json(), key, actor.id),
                    at=first_at + timedelta(microseconds=index),
                )
                uow.audit.record(
                    actor,
                    AuditAction.JOB_ENQUEUED,
                    SOLUTION_ENTITY,
                    solution_id,
                    details={
                        "job_id": job.id,
                        "asset_key": item.asset_key,
                        "snapshot_id": payload.snapshot_id,
                        "snapshot_hash": payload.snapshot_hash,
                        "catalog_version_hash": catalog_hash,
                        "tier_key": solution.tier_key,
                        "regenerate": regenerate,
                    },
                )
                jobs.append(job)
                created.append(job)
            if created:
                uow.audit.record(
                    actor,
                    AuditAction.GENERATION_REQUESTED,
                    SOLUTION_ENTITY,
                    solution_id,
                    details={
                        "job_ids": [job.id for job in created],
                        "asset_keys": [job.asset_key for job in created],
                        "snapshot_id": snapshot.snapshot.id,
                        "snapshot_hash": snapshot.snapshot.content_hash,
                        "catalog_version_hash": catalog_hash,
                        "tier_key": solution.tier_key,
                        "regenerate": regenerate,
                        "new_jobs": len(created),
                        "reused_jobs": len(jobs) - len(created),
                    },
                )
        return jobs

    # ---- helpers
    def _solution(self, solution_id: str, actor: Actor | None = None) -> Solution:
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            LaunchAccess.require(uow, actor, solution)
        return solution

    def _plan(self, solution: Solution) -> Plan:
        catalog = self._catalog.current  # NotFoundError: no catalog loaded
        if solution.tier_key is not None and not any(t.key == solution.tier_key for t in catalog.tiers.tiers):
            raise ConflictError("the solution's tier is not in the loaded catalog: set the tier again")
        return plan(catalog, solution.tier_key, self._context.plan_choices(solution.id))

    @staticmethod
    def _select(current: Plan, requested: list[str] | None) -> list[PlanItem]:
        """The plan items to queue, in plan order."""
        if requested is None:
            if current.tier_key is None:
                raise ConflictError(NEEDS_TIER)
            if not current.plannable:
                raise ConflictError("none of this tier's assets can be drafted yet")
            return list(current.plannable)
        wanted = list(dict.fromkeys(requested))
        if not wanted:
            raise InvalidInputError("no assets requested")
        by_key = {item.asset_key: item for item in current.items}
        if current.tier_key is None and set(wanted) != set(by_key):
            raise ConflictError(NEEDS_TIER)
        for key in wanted:
            item = by_key.get(key)
            if item is None:
                raise InvalidInputError("an asset in the request is not part of this solution's plan")
            if item.status != "plannable":
                raise InvalidInputError(f"{item.name} cannot be drafted: {_NOT_PLANNABLE[item.status]}")
        return [item for item in current.items if item.asset_key in wanted]
