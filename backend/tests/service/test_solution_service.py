"""``SolutionService``: creating, reading and setting the tier, on a migrated database and the ``catalog_min``
catalog (tiers ``tier_big`` and ``tier_small``)."""

import dataclasses
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.repositories.solution import SqlSolutionRepository
from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import DESCRIPTION_MAX_CHARS, NAME_MAX_CHARS, Solution
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings

PMM_ID = "00000000-0000-4000-8000-000000000003"
VIEWER_ID = "00000000-0000-4000-8000-000000000002"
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


@pytest.mark.parametrize(
    ("user_id", "may_set"),
    [
        (PMM_ID, True),  # approves the tier decider in catalog_min
        (PRODUCT_ID, True),  # so does product
        ("00000000-0000-4000-8000-000000000005", False),  # cs holds an approver role, but not this gate's
        ("00000000-0000-4000-8000-000000000001", False),  # admin: administering is not deciding
        (VIEWER_ID, False),
    ],
)
def test_only_the_tier_deciders_approver_roles_set_a_tier(
    uow_factory: UnitOfWorkFactory,
    solutions: SolutionService,
    pmm: Actor,
    seeded: SeedSummary,
    user_id: str,
    may_set: bool,
) -> None:
    """S36, ADR-0010, invariant 4: the tier is the decision of the gate that approves ``classify``."""
    solution = solutions.create(pmm, "Alpha")
    person = _actor(uow_factory, user_id)

    if may_set:
        assert solutions.set_tier(person, solution.id, "tier_big").tier_set_by_user_id == person.id
    else:
        with pytest.raises(NotPermittedError) as refused:
            solutions.set_tier(person, solution.id, "tier_big")
        assert "Product manager" in refused.value.detail and "Product marketing" in refused.value.detail
        assert solutions.get(solution.id).tier_key is None
        assert [e.action for e in _events(uow_factory, solution)] == ["solution.created"]


def test_an_admin_who_also_holds_a_deciding_role_sets_the_tier(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor, seeded: SeedSummary
) -> None:
    admin = _actor(uow_factory, "00000000-0000-4000-8000-000000000001")
    both = dataclasses.replace(admin, roles=admin.roles | {"product"})
    solution = solutions.create(pmm, "Alpha")

    assert solutions.set_tier(both, solution.id, "tier_small").tier_key == "tier_small"


def test_the_refusal_comes_before_the_lookup_so_an_unknown_solution_is_not_revealed(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, seeded: SeedSummary
) -> None:
    admin = _actor(uow_factory, "00000000-0000-4000-8000-000000000001")

    with pytest.raises(NotPermittedError):
        solutions.set_tier(admin, "no-such-solution", "tier_big")


def test_a_catalog_with_no_tier_decider_leaves_the_tier_to_context_write(
    uow_factory: UnitOfWorkFactory, catalog_min_copy: Path, seeded: SeedSummary
) -> None:
    """There is no approver to ask: the route's ``context:write`` is all there is."""
    import shutil

    shutil.rmtree(catalog_min_copy / "asset_types" / "classify")
    service = CatalogService(FileCatalogSource(catalog_min_copy), uow_factory)
    service.load_initial()
    solutions = SolutionService(uow_factory, service)
    cs = _actor(uow_factory, "00000000-0000-4000-8000-000000000005")
    solution = solutions.create(cs, "Alpha")

    assert solutions.set_tier(cs, solution.id, "tier_big").tier_key == "tier_big"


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
@pytest.mark.parametrize("change", ["create", "tier", "optional"])
def test_a_failed_audit_event_rolls_the_change_back_with_it(
    uow_factory: UnitOfWorkFactory,
    audit_fails: UnitOfWorkFactory,
    solutions: SolutionService,
    catalog: CatalogService,
    pmm: Actor,
    change: str,
) -> None:
    existing = solutions.create(pmm, "Existing")
    failing = SolutionService(audit_fails, catalog)
    if change == "optional":
        solutions.set_tier(pmm, existing.id, "tier_big")
    with pytest.raises(RuntimeError, match="audit failed"):
        if change == "create":
            failing.create(pmm, "Never stored")
        elif change == "tier":
            failing.set_tier(pmm, existing.id, "tier_big")
        else:
            failing.set_optional_asset(pmm, existing.id, "extra_note", True)

    assert [s.name for s in solutions.list_for_actor(pmm)] == ["Existing"]
    assert solutions.get(existing.id).tier_key == ("tier_big" if change == "optional" else None)
    with uow_factory() as uow:
        assert uow.solutions.opted_in_assets(existing.id) == []


# ------------------------------------------------------------------ optional assets (S32b)
def _opted_in(uow_factory: UnitOfWorkFactory, solution: Solution) -> list[str]:
    with uow_factory() as uow:
        return uow.solutions.opted_in_assets(solution.id)


def _choices(uow_factory: UnitOfWorkFactory, solution: Solution) -> list[AuditEventView]:
    return [e for e in _events(uow_factory, solution) if e.action == "solution.optional_asset_set"]


def _with_tier(solutions: SolutionService, actor: Actor, tier_key: str) -> Solution:
    return solutions.set_tier(actor, solutions.create(actor, "Alpha").id, tier_key)


def test_opting_in_and_out_stores_who_chose_and_audits_each_change(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    product = _actor(uow_factory, PRODUCT_ID)
    solution = _with_tier(solutions, pmm, "tier_big")

    assert solutions.set_optional_asset(pmm, solution.id, "extra_note", True) is True
    assert _opted_in(uow_factory, solution) == ["extra_note"]
    assert solutions.set_optional_asset(product, solution.id, "extra_note", False) is True
    assert _opted_in(uow_factory, solution) == []
    assert solutions.set_optional_asset(product, solution.id, "extra_note", True) is True
    assert _opted_in(uow_factory, solution) == ["extra_note"]

    events = _choices(uow_factory, solution)
    details = {"asset_key": "extra_note", "tier_key": "tier_big"}
    assert [(e.actor_user_id, e.entity_id, e.details) for e in events] == [
        (pmm.id, solution.id, {**details, "opted_in": True}),
        (product.id, solution.id, {**details, "opted_in": False}),
        (product.id, solution.id, {**details, "opted_in": True}),
    ]
    assert all(e.before_hash and e.after_hash for e in events)  # the state change, as hashes


def test_choosing_what_the_solution_already_has_changes_and_audits_nothing(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    solution = _with_tier(solutions, pmm, "tier_big")

    assert solutions.set_optional_asset(pmm, solution.id, "extra_note", False) is False  # never opted in
    assert solutions.set_optional_asset(pmm, solution.id, "extra_note", True) is True
    assert solutions.set_optional_asset(pmm, solution.id, "extra_note", True) is False

    assert len(_choices(uow_factory, solution)) == 1
    assert _opted_in(uow_factory, solution) == ["extra_note"]


@pytest.mark.parametrize("asset_key", ["brief", "deep_dive", "setup_guide", "no_such_asset", ""])
def test_only_an_asset_the_tier_lists_as_optional_can_be_chosen(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor, asset_key: str
) -> None:
    """Core, a trigger's asset and an unknown key are all refused, and the answer does not echo the key."""
    solution = _with_tier(solutions, pmm, "tier_big")

    with pytest.raises(InvalidInputError) as refused:
        solutions.set_optional_asset(pmm, solution.id, asset_key, True)

    assert refused.value.detail == "that asset is not optional for this solution's tier"
    assert _opted_in(uow_factory, solution) == []
    assert _choices(uow_factory, solution) == []


def test_an_asset_optional_at_another_tier_is_refused_here(solutions: SolutionService, pmm: Actor) -> None:
    """`extra_note` is optional at `tier_big` only: optional assets are never inherited."""
    solution = _with_tier(solutions, pmm, "tier_small")

    with pytest.raises(InvalidInputError):
        solutions.set_optional_asset(pmm, solution.id, "extra_note", True)


def test_a_choice_needs_a_tier(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    solution = solutions.create(pmm, "Alpha")

    with pytest.raises(ConflictError, match="set the solution's tier first"):
        solutions.set_optional_asset(pmm, solution.id, "extra_note", True)
    assert _choices(uow_factory, solution) == []


def test_changing_the_tier_keeps_the_stored_choice(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    """The choice stays stored when the tier stops listing the asset (the plan ignores it), and counts again
    if the tier comes back. It can't be changed from a tier that does not list the asset."""
    solution = _with_tier(solutions, pmm, "tier_big")
    solutions.set_optional_asset(pmm, solution.id, "extra_note", True)

    solutions.set_tier(pmm, solution.id, "tier_small")
    assert _opted_in(uow_factory, solution) == ["extra_note"]
    with pytest.raises(InvalidInputError):
        solutions.set_optional_asset(pmm, solution.id, "extra_note", False)
    solutions.set_tier(pmm, solution.id, "tier_big")

    assert _opted_in(uow_factory, solution) == ["extra_note"]
    assert len(_choices(uow_factory, solution)) == 1


def test_losing_a_race_to_the_first_opt_in_is_a_conflict_not_a_crash(
    solutions: SolutionService,
    pmm: Actor,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two first opt-ins for one asset meet on the unique key. The loser found no row and then lost the
    insert: simulated here by a lookup that finds nothing although the row exists. It is a retryable 409."""
    solution = _with_tier(solutions, pmm, "tier_big")
    solutions.set_optional_asset(pmm, solution.id, "extra_note", True)
    monkeypatch.setattr(db_session, "scalar", lambda *_args, **_kwargs: None)

    with pytest.raises(ConflictError, match="clashed with another one"):
        SqlSolutionRepository(db_session).set_optional_asset(
            solution.id, "extra_note", True, pmm.id, at=datetime(2026, 12, 4, tzinfo=UTC)
        )


def test_a_reader_cannot_choose(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor
) -> None:
    viewer = _actor(uow_factory, VIEWER_ID)
    solution = _with_tier(solutions, pmm, "tier_big")

    with pytest.raises(NotPermittedError):
        solutions.set_optional_asset(viewer, solution.id, "extra_note", True)

    assert _opted_in(uow_factory, solution) == []
    assert _choices(uow_factory, solution) == []


def test_choosing_for_an_unknown_solution_or_with_no_catalog_is_not_found(
    uow_factory: UnitOfWorkFactory, solutions: SolutionService, pmm: Actor, tmp_path: Path
) -> None:
    with pytest.raises(NotFoundError, match="no such solution"):
        solutions.set_optional_asset(pmm, "no-such-solution", "extra_note", True)

    empty = tmp_path / "empty_catalog"
    empty.mkdir()
    no_catalog = CatalogService(FileCatalogSource(empty), uow_factory)
    no_catalog.load_initial()
    with pytest.raises(NotFoundError, match="no catalog loaded"):
        SolutionService(uow_factory, no_catalog).set_optional_asset(pmm, "any", "extra_note", True)
