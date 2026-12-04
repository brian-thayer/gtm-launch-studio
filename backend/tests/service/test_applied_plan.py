"""The plan a solution's facts and opt-ins build (S32b, ADR-0005), on a migrated database and ``catalog_min``
(``tier_big`` and ``tier_small``; the trigger ``needs_setup`` adds ``setup_guide`` at every tier, and
``extra_note`` is optional at ``tier_big``).

A change of fact, opt-in or tier changes the plan a person reads and nothing else (invariant 2): no job is
queued, and drafting still needs ``JobService.enqueue_generation``."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.job import Job as JobRow
from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.planner import OPT_IN_REASON
from gtm_studio.domain.solution import Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService

PMM_ID = "00000000-0000-4000-8000-000000000003"
NEEDS_SETUP = "facts.needs_setup"
CORE_BIG = ["brief", "classify", "deep_dive"]


@dataclass
class Services:
    catalog: CatalogService
    context: ContextService
    jobs: JobService
    solutions: SolutionService


def _build(uow_factory: UnitOfWorkFactory, root: Path) -> Services:
    catalog = CatalogService(FileCatalogSource(root), uow_factory)
    catalog.load_initial()
    assert catalog.state == "ok"
    context = ContextService(uow_factory, catalog=catalog)
    return Services(
        catalog, context, JobService(uow_factory, catalog, context), SolutionService(uow_factory, catalog)
    )


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


@pytest.fixture
def services(uow_factory: UnitOfWorkFactory, catalog_min_dir: Path) -> Services:
    return _build(uow_factory, catalog_min_dir)


def _make_solution(services: Services, pmm: Actor, tier_key: str | None = "tier_big") -> Solution:
    solution = services.solutions.create(pmm, "Recording pause")
    services.context.add_note(pmm, solution.id, "Agents can pause a recording.", "What changes")
    return services.solutions.set_tier(pmm, solution.id, tier_key) if tier_key else solution


def _supply(
    uow_factory: UnitOfWorkFactory,
    solution: Solution,
    value: str,
    *,
    context_key: str = NEEDS_SETUP,
    user_id: str = PMM_ID,
) -> str:
    """A fact tagged with a catalog key, as an Aha! import makes it (nothing else tags a fact yet). Returns
    the source ID. The same keypath again is a new version of the same fact."""
    with uow_factory() as uow:
        source = uow.context.add_source(solution.id, "aha_file", "export.csv", user_id, at=utcnow())
        uow.context.add_fact_version(
            solution.id,
            "aha.needs_setup",
            source_id=source.id,
            label="Needs setup",
            value=value,
            context_key=context_key,
        )
        return source.id


def _planned(services: Services, solution: Solution) -> list[str]:
    return [item.asset_key for item in services.jobs.plan_for(solution.id).items]


def _origins(services: Services, solution: Solution) -> dict[str, str]:
    return {item.asset_key: item.origin for item in services.jobs.plan_for(solution.id).items}


def _events(uow_factory: UnitOfWorkFactory, solution: Solution) -> list[AuditEventView]:
    with uow_factory() as uow:
        return list(
            uow.audit.query(AuditFilters(entity_type="solution", entity_id=solution.id), None, 200).items
        )


def _job_rows(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(JobRow)) or 0


# ------------------------------------------------------------------ trigger facts
def test_a_true_trigger_fact_plans_the_triggered_asset_with_its_reason(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor
) -> None:
    solution = _make_solution(services, pmm)
    assert _planned(services, solution) == CORE_BIG

    _supply(uow_factory, solution, "Yes")

    plan = services.jobs.plan_for(solution.id)
    assert [item.asset_key for item in plan.items] == [*CORE_BIG, "setup_guide"]
    added = plan.items[-1]
    assert (added.origin, added.reason, added.status) == (
        "trigger",
        "Planned because: Needs setup",
        "plannable",
    )
    assert "setup_guide" not in {later.asset_key for later in plan.available_later}


@pytest.mark.parametrize("value", ["no", "false", "0", "unknown", ""])
def test_a_false_or_unclear_trigger_fact_plans_nothing(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor, value: str
) -> None:
    solution = _make_solution(services, pmm)

    _supply(uow_factory, solution, value or " ")

    assert _planned(services, solution) == CORE_BIG


def test_a_fact_that_no_catalog_key_tags_does_not_trigger_anything(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor
) -> None:
    """A note that says "true" is text, not a decision: only a fact tagged with the trigger's key counts."""
    solution = _make_solution(services, pmm)
    services.context.add_note(pmm, solution.id, "true", "Needs setup")

    assert _planned(services, solution) == CORE_BIG


def test_the_plan_follows_the_fact_when_it_changes_or_its_source_is_removed(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor
) -> None:
    solution = _make_solution(services, pmm)

    source = _supply(uow_factory, solution, "yes")
    assert "setup_guide" in _planned(services, solution)
    _supply(uow_factory, solution, "no")  # the same fact, a new version
    assert "setup_guide" not in _planned(services, solution)
    again = _supply(uow_factory, solution, "true")
    assert "setup_guide" in _planned(services, solution)
    services.context.remove_source(pmm, solution.id, again)
    assert "setup_guide" not in _planned(services, solution)  # back to the earlier version: "no"
    services.context.remove_source(pmm, solution.id, source)


def test_a_trigger_fact_applies_whichever_tier_the_trigger_names(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor
) -> None:
    solution = _make_solution(services, pmm, "tier_small")
    _supply(uow_factory, solution, "yes")

    assert _origins(services, solution) == {"brief": "core", "classify": "core", "setup_guide": "trigger"}
    services.solutions.set_tier(pmm, solution.id, "tier_big")
    assert _origins(services, solution) == {
        "brief": "core",
        "classify": "core",
        "deep_dive": "core",
        "setup_guide": "trigger",
    }


def test_a_trigger_for_one_tier_only_follows_the_solutions_tier(
    uow_factory: UnitOfWorkFactory, catalog_min_copy: Path, pmm: Actor, seeded: SeedSummary
) -> None:
    """The tier filter, with the trigger's ``tiers`` edited to ``tier_big``."""
    tiers = catalog_min_copy / "tiers.yaml"
    tiers.write_text(
        tiers.read_text(encoding="utf-8").replace(
            "    assets: [setup_guide]", "    assets: [setup_guide]\n    tiers: [tier_big]"
        ),
        encoding="utf-8",
    )
    services = _build(uow_factory, catalog_min_copy)
    solution = _make_solution(services, pmm, "tier_big")
    _supply(uow_factory, solution, "yes")

    assert "setup_guide" in _planned(services, solution)
    services.solutions.set_tier(pmm, solution.id, "tier_small")
    small = services.jobs.plan_for(
        solution.id
    )  # the trigger does not name this tier: not planned, not listed
    assert "setup_guide" not in {item.asset_key for item in small.items}
    assert "setup_guide" not in {later.asset_key for later in small.available_later}


# ------------------------------------------------------------------ opt-ins
def test_opting_in_adds_the_optional_asset_and_opting_out_removes_it(services: Services, pmm: Actor) -> None:
    solution = _make_solution(services, pmm)
    assert "extra_note" in {later.asset_key for later in services.jobs.plan_for(solution.id).available_later}

    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", True)
    plan = services.jobs.plan_for(solution.id)
    assert [item.asset_key for item in plan.items] == [*CORE_BIG, "extra_note"]
    assert (plan.items[-1].origin, plan.items[-1].reason) == ("opt_in", OPT_IN_REASON)
    assert "extra_note" not in {later.asset_key for later in plan.available_later}

    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", False)
    assert _planned(services, solution) == CORE_BIG


def test_an_opt_in_stops_counting_when_the_tier_no_longer_lists_the_asset(
    services: Services, pmm: Actor
) -> None:
    solution = _make_solution(services, pmm)
    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", True)

    services.solutions.set_tier(pmm, solution.id, "tier_small")
    assert "extra_note" not in _planned(services, solution)
    services.solutions.set_tier(pmm, solution.id, "tier_big")
    assert "extra_note" in _planned(services, solution)


def test_a_trigger_and_an_opt_in_each_add_their_own_asset(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor
) -> None:
    solution = _make_solution(services, pmm)
    _supply(uow_factory, solution, "yes")
    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", True)

    assert _planned(services, solution) == [*CORE_BIG, "setup_guide", "extra_note"]


# ------------------------------------------------------------------ the safety rule
def test_no_change_to_the_plan_ever_queues_a_job(
    uow_factory: UnitOfWorkFactory, migrated_engine: Engine, services: Services, pmm: Actor
) -> None:
    """Facts, opt-ins and tiers change what is planned. Only an explicit request queues drafting."""
    solution = _make_solution(services, pmm, None)

    services.solutions.set_tier(pmm, solution.id, "tier_big")
    source = _supply(uow_factory, solution, "yes")
    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", True)
    _supply(uow_factory, solution, "no")
    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", False)
    services.solutions.set_tier(pmm, solution.id, "tier_small")
    services.context.remove_source(pmm, solution.id, source)
    services.jobs.plan_for(solution.id)

    assert _job_rows(migrated_engine) == 0
    assert services.jobs.latest_jobs(solution.id) == []
    actions = {event.action for event in _events(uow_factory, solution)}
    assert {"job.enqueued", "generation.requested"}.isdisjoint(actions)
    assert "solution.optional_asset_set" in actions  # the choice itself is audited


def test_generating_everything_includes_what_a_trigger_and_an_opt_in_added(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor
) -> None:
    """Asking to generate is the explicit action, and it covers the whole plan the person was shown."""
    solution = _make_solution(services, pmm)
    _supply(uow_factory, solution, "yes")
    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", True)

    queued = services.jobs.enqueue_generation(pmm, solution.id, None)

    assert [job.asset_key for job in queued] == [*CORE_BIG, "setup_guide", "extra_note"]


def test_an_optional_asset_can_be_drafted_only_after_the_opt_in(services: Services, pmm: Actor) -> None:
    solution = _make_solution(services, pmm)

    with pytest.raises(InvalidInputError, match="not part of this solution's plan"):
        services.jobs.enqueue_generation(pmm, solution.id, ["extra_note"])
    services.solutions.set_optional_asset(pmm, solution.id, "extra_note", True)

    assert [job.asset_key for job in services.jobs.enqueue_generation(pmm, solution.id, ["extra_note"])] == [
        "extra_note"
    ]


def test_a_changed_plan_changes_the_context_hint_and_nothing_more(
    uow_factory: UnitOfWorkFactory, services: Services, pmm: Actor
) -> None:
    """A new trigger fact is new context, so a draft made before it shows `context_changed` (a hint)."""
    solution = _make_solution(services, pmm)
    before = services.context.current_snapshot_hash(solution.id)

    _supply(uow_factory, solution, "yes")

    assert services.context.current_snapshot_hash(solution.id) != before


# ------------------------------------------------------------------ the competitor profile
@pytest.fixture
def profile_services(
    uow_factory: UnitOfWorkFactory, profile_catalog_dir: Path, seeded: SeedSummary
) -> Callable[[], Services]:
    """``profile_catalog_dir`` with ``setup_guide`` (a trigger's asset at every tier) needing the key the
    competitor profile feeds. ``tier_small`` plans no such asset by itself."""
    spec = profile_catalog_dir / "asset_types" / "setup_guide" / "spec.yaml"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "required_context: [facts.summary]", "required_context: [facts.summary, facts.audience]"
        ),
        encoding="utf-8",
    )
    return lambda: _build(uow_factory, profile_catalog_dir)


def test_a_triggered_asset_that_needs_the_profile_brings_it_into_the_context(
    uow_factory: UnitOfWorkFactory, profile_services: Callable[[], Services], pmm: Actor
) -> None:
    services = profile_services()
    solution = _make_solution(services, pmm, "tier_small")
    assert [fact.id for fact in services.context.current_facts(solution.id)] == ["F:note.1"]

    _supply(uow_factory, solution, "yes")
    shown = [fact.id for fact in services.context.current_facts(solution.id)]
    assert shown[:2] == ["F:note.1", "F:aha.needs_setup"]
    assert any(fact_id.startswith("F:competitor.acme.") for fact_id in shown)  # the profile comes with it
    snapshot = services.context.build_snapshot(pmm, solution.id)
    assert {fact.source.kind for fact in snapshot.facts} == {"note", "aha_file", "profile"}
    assert services.context.current_snapshot_hash(solution.id) == snapshot.snapshot.content_hash

    _supply(uow_factory, solution, "no")  # the trigger no longer applies, so neither does the profile
    assert [fact.id for fact in services.context.current_facts(solution.id)] == [
        "F:note.1",
        "F:aha.needs_setup",
    ]
    assert {fact.source.kind for fact in services.context.build_snapshot(pmm, solution.id).facts} == {
        "note",
        "aha_file",
    }
