"""``SolutionService``: creating, reading and setting the tier, on a migrated database and the ``catalog_min``
catalog (tiers ``tier_big`` and ``tier_small``)."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.errors import InvalidInputError, NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import DESCRIPTION_MAX_CHARS, NAME_MAX_CHARS, Solution
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings

PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"


# ------------------------------------------------------------------ helpers
def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory, settings: Settings) -> CatalogService:
    service = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    service.load_initial()
    assert service.state == "ok"
    return service


def _stepping_clock() -> Iterator[datetime]:
    """A clock that moves one minute on every read, so two reads are never equal."""
    moment = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    while True:
        yield moment
        moment += timedelta(minutes=1)


@pytest.fixture
def solutions(uow_factory: UnitOfWorkFactory, catalog: CatalogService) -> SolutionService:
    clock = _stepping_clock()
    return SolutionService(uow_factory, catalog, clock=lambda: next(clock))


def _events(uow_factory: UnitOfWorkFactory, solution: Solution) -> list[AuditEventView]:
    """The solution's audit events, oldest first."""
    filters = AuditFilters(entity_type="solution", entity_id=solution.id)
    return list(reversed(ActivityService(uow_factory).list_events(filters, limit=100).items))


# ------------------------------------------------------------------ create, get, list
def test_creating_a_solution_stores_it_and_audits_it(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    solution = solutions.create(pmm, "  Alpha  ", "  What it is.  ")

    assert (solution.name, solution.description) == ("Alpha", "What it is.")
    assert (solution.tier_key, solution.tier_set_by_user_id, solution.tier_set_at) == (None, None, None)
    assert solution.created_by_user_id == pmm.id
    assert solutions.get(solution.id) == solution
    [event] = _events(uow_factory, solution)
    assert (event.action, event.actor_user_id, event.entity_type, event.entity_id) == (
        "solution.created",
        pmm.id,
        "solution",
        solution.id,
    )
    assert event.details == {"name": "Alpha"}


def test_a_blank_description_is_stored_as_none(solutions: SolutionService, pmm: Actor) -> None:
    assert solutions.create(pmm, "Alpha", "   ").description is None
    assert solutions.create(pmm, "Beta").description is None


@pytest.mark.parametrize(
    ("name", "description"),
    [
        ("", None),
        ("   ", None),
        ("x" * (NAME_MAX_CHARS + 1), None),
        ("ok", "x" * (DESCRIPTION_MAX_CHARS + 1)),
    ],
)
def test_an_empty_or_over_long_name_or_description_is_refused(
    solutions: SolutionService, pmm: Actor, name: str, description: str | None
) -> None:
    with pytest.raises(InvalidInputError):
        solutions.create(pmm, name, description)
    assert solutions.list_for_actor(pmm) == []


def test_a_name_at_the_limit_is_accepted(solutions: SolutionService, pmm: Actor) -> None:
    assert len(solutions.create(pmm, "n" * NAME_MAX_CHARS).name) == NAME_MAX_CHARS


def test_an_unknown_solution_is_not_found(solutions: SolutionService) -> None:
    with pytest.raises(NotFoundError):
        solutions.get("no-such-solution")


def test_every_solution_is_listed_newest_first_for_any_actor(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    product = _actor(uow_factory, PRODUCT_ID)
    first = solutions.create(pmm, "First")
    second = solutions.create(product, "Second")  # someone else's: V1 shows it to everyone

    assert [s.id for s in solutions.list_for_actor(pmm)] == [second.id, first.id]
    assert [s.id for s in solutions.list_for_actor(product)] == [second.id, first.id]


# ------------------------------------------------------------------ the tier
def test_setting_the_tier_stores_who_and_when_and_audits_the_old_and_new_value(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    product = _actor(uow_factory, PRODUCT_ID)
    solution = solutions.create(pmm, "Alpha")

    big = solutions.set_tier(pmm, solution.id, "tier_big")
    assert (big.tier_key, big.tier_set_by_user_id) == ("tier_big", pmm.id)
    assert big.tier_set_at is not None and big.tier_set_at > solution.created_at
    small = solutions.set_tier(product, solution.id, "tier_small")
    assert (small.tier_key, small.tier_set_by_user_id) == ("tier_small", product.id)
    assert solutions.get(solution.id) == small

    tier_events = [e for e in _events(uow_factory, solution) if e.action == "solution.tier_set"]
    assert [(e.actor_user_id, e.details) for e in tier_events] == [
        (pmm.id, {"old_tier_key": None, "new_tier_key": "tier_big"}),
        (product.id, {"old_tier_key": "tier_big", "new_tier_key": "tier_small"}),
    ]
    assert all(e.before_hash and e.after_hash for e in tier_events)  # the state change, as hashes


def test_setting_the_tier_it_already_has_changes_and_audits_nothing(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    solution = solutions.create(pmm, "Alpha")
    first = solutions.set_tier(pmm, solution.id, "tier_big")
    again = solutions.set_tier(pmm, solution.id, "tier_big")

    assert again == first  # not even tier_set_at moved
    assert [e.action for e in _events(uow_factory, solution)] == ["solution.created", "solution.tier_set"]


@pytest.mark.parametrize("tier_key", ["tier_huge", "", "TIER_BIG", "gate_one"])
def test_a_tier_the_catalog_does_not_have_is_refused(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor, tier_key: str
) -> None:
    solution = solutions.create(pmm, "Alpha")
    with pytest.raises(InvalidInputError) as refused:
        solutions.set_tier(pmm, solution.id, tier_key)
    assert refused.value.detail == "unknown tier"  # the client's text is not echoed back
    assert solutions.get(solution.id).tier_key is None
    assert [e.action for e in _events(uow_factory, solution)] == ["solution.created"]


def test_the_tier_of_an_unknown_solution_is_not_found(solutions: SolutionService, pmm: Actor) -> None:
    with pytest.raises(NotFoundError):
        solutions.set_tier(pmm, "no-such-solution", "tier_big")


def test_with_no_catalog_loaded_the_tier_cannot_be_set(
    uow_factory: UnitOfWorkFactory, pmm: Actor, tmp_path: Path
) -> None:
    empty = tmp_path / "empty_catalog"
    empty.mkdir()
    catalog = CatalogService(FileCatalogSource(empty), uow_factory)
    catalog.load_initial()
    assert catalog.state == "missing"
    service = SolutionService(uow_factory, catalog)
    solution = service.create(pmm, "Alpha")  # creating needs no catalog
    with pytest.raises(NotFoundError, match="no catalog loaded"):
        service.set_tier(pmm, solution.id, "tier_big")


# ------------------------------------------------------------------ audit
@pytest.mark.parametrize("change", ["create", "tier"])
def test_a_failed_audit_event_rolls_the_change_back_with_it(
    audit_fails: UnitOfWorkFactory,
    solutions: SolutionService,
    catalog: CatalogService,
    pmm: Actor,
    change: str,
) -> None:
    existing = solutions.create(pmm, "Existing")
    failing = SolutionService(audit_fails, catalog)
    with pytest.raises(RuntimeError, match="audit failed"):
        if change == "create":
            failing.create(pmm, "Never stored")
        else:
            failing.set_tier(pmm, existing.id, "tier_big")

    assert [s.name for s in solutions.list_for_actor(pmm)] == ["Existing"]
    assert solutions.get(existing.id).tier_key is None
