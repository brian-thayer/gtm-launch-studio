"""``LaunchService`` and ``LaunchAccess`` on a migrated database: ownership, membership, naming warnings,
Aha! aliases, solutions inside a launch, and the audit event behind every change (S16b, ADR-0010)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.launch import Launch
from gtm_studio.domain.solution import NAME_MAX_CHARS
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.launches import LaunchAccess, LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
ADMIN_ID = "00000000-0000-4000-8000-000000000001"
VIEWER_ID = "00000000-0000-4000-8000-000000000002"
PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"
CS_ID = "00000000-0000-4000-8000-000000000005"
MISSING_ID = "99999999-9999-4999-8999-999999999999"


def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def product(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PRODUCT_ID)


@pytest.fixture
def cs(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, CS_ID)


@pytest.fixture
def viewer(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, VIEWER_ID)


@pytest.fixture
def admin(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, ADMIN_ID)


def _stepping_clock() -> Iterator[datetime]:
    """One minute on every read, so two reads are never equal (the Windows clock ties)."""
    moment = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    while True:
        yield moment
        moment += timedelta(minutes=1)


@pytest.fixture
def launches(uow_factory: UnitOfWorkFactory, settings: Settings) -> LaunchService:
    clock = _stepping_clock()
    rules = load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml")
    return LaunchService(uow_factory, rules, clock=lambda: next(clock))


@pytest.fixture
def solutions(uow_factory: UnitOfWorkFactory, settings: Settings) -> SolutionService:
    catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    catalog.load_initial()
    return SolutionService(uow_factory, catalog)


def _events(uow_factory: UnitOfWorkFactory, entity_type: str, entity_id: str) -> list[AuditEventView]:
    """The entity's audit events, oldest first."""
    filters = AuditFilters(entity_type=entity_type, entity_id=entity_id)
    return list(reversed(ActivityService(uow_factory).list_events(filters, limit=100).items))


def _made(launches: LaunchService, owner: Actor, name: str = "R1.2027") -> Launch:
    launch, _ = launches.create(owner, name)
    return launch


# ------------------------------------------------------------------ create
def test_creating_a_launch_makes_the_creator_its_owner_and_audits_it(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch, warnings = launches.create(pmm, "  R1.2027 ", "The first one", date(2027, 3, 1))

    assert warnings == []
    assert (launch.name, launch.description, launch.target_date) == (
        "R1.2027",
        "The first one",
        date(2027, 3, 1),
    )
    assert launch.created_by_user_id == pmm.id and not launch.is_archived
    detail = launches.get(pmm, launch.id)
    assert [(m.user_id, m.role) for m in detail.members] == [(pmm.id, "owner")]
    [event] = _events(uow_factory, "launch", launch.id)
    assert (event.action, event.actor_user_id) == ("launch.created", pmm.id)
    assert event.details == {"name": "R1.2027", "target_date": "2027-03-01"}


@pytest.mark.parametrize("name", ["WF-R-5 2027 R!", "2026.3"])
def test_a_name_off_the_pattern_is_made_with_a_warning(
    launches: LaunchService, pmm: Actor, name: str
) -> None:
    launch, warnings = launches.create(pmm, name)

    assert [w.code for w in warnings] == ["pattern"]
    assert launches.get(pmm, launch.id).launch.name == name  # it exists all the same


def test_the_non_launch_value_and_a_near_duplicate_are_warnings_not_refusals(
    launches: LaunchService, pmm: Actor
) -> None:
    _made(launches, pmm, "R1.2027")

    _, parking = launches.create(pmm, "Parking lot")
    _, near = launches.create(pmm, "R1 2027")

    assert [w.code for w in parking] == ["non_launch"]
    assert {w.code for w in near} == {"pattern", "near_match"}


def test_the_same_name_twice_is_a_conflict_even_in_another_letter_case(
    launches: LaunchService, pmm: Actor, product: Actor
) -> None:
    _made(launches, pmm, "R1.2027")

    with pytest.raises(ConflictError, match="already exists"):
        launches.create(product, "r1.2027 ")


def test_a_name_that_is_another_launchs_alias_is_a_conflict(launches: LaunchService, pmm: Actor) -> None:
    first = _made(launches, pmm, "R1.2027")
    launches.add_alias(pmm, first.id, "Big launch")

    with pytest.raises(ConflictError, match="alias"):
        launches.create(pmm, "big LAUNCH")


def test_an_archived_launchs_name_can_be_used_again(launches: LaunchService, pmm: Actor) -> None:
    old = _made(launches, pmm, "R1.2027")
    launches.archive(pmm, old.id)

    assert launches.create(pmm, "R1.2027")[0].id != old.id


@pytest.mark.parametrize(
    ("name", "description", "problem"),
    [
        ("   ", None, "empty"),
        ("x" * (NAME_MAX_CHARS + 1), None, "name is longer"),
        ("R1.2027", "d" * 5_001, "description is longer"),
    ],
)
def test_an_empty_or_over_long_text_is_refused(
    launches: LaunchService, pmm: Actor, name: str, description: str | None, problem: str
) -> None:
    with pytest.raises(InvalidInputError, match=problem):
        launches.create(pmm, name, description)


def test_a_viewer_cannot_create_a_launch(launches: LaunchService, viewer: Actor) -> None:
    with pytest.raises(NotPermittedError):
        launches.create(viewer, "R1.2027")


# ------------------------------------------------------------------ rename and archive
def test_an_owner_renames_a_launch_and_the_change_is_audited(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch = _made(launches, pmm, "R1.2027")

    warnings = launches.rename(pmm, launch.id, "WF-R-5 2027 R!")

    assert [w.code for w in warnings] == ["pattern"]
    assert launches.get(pmm, launch.id).launch.name == "WF-R-5 2027 R!"
    created, renamed = _events(uow_factory, "launch", launch.id)
    assert renamed.action == "launch.renamed"
    assert renamed.details == {"old_name": "R1.2027", "new_name": "WF-R-5 2027 R!"}
    assert renamed.before_hash != renamed.after_hash and created.action == "launch.created"


def test_renaming_to_the_name_it_has_changes_and_audits_nothing(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch = _made(launches, pmm)

    assert launches.rename(pmm, launch.id, "R1.2027") == []
    assert len(_events(uow_factory, "launch", launch.id)) == 1  # only the creation


def test_renaming_onto_another_launchs_name_is_a_conflict(launches: LaunchService, pmm: Actor) -> None:
    _made(launches, pmm, "R1.2027")
    second = _made(launches, pmm, "R2.2027")

    with pytest.raises(ConflictError):
        launches.rename(pmm, second.id, "R1.2027")


def test_only_an_owner_or_an_admin_may_rename_or_archive(
    launches: LaunchService, pmm: Actor, product: Actor, cs: Actor, admin: Actor
) -> None:
    launch = _made(launches, pmm)
    launches.add_member(pmm, launch.id, product.id, "member")

    with pytest.raises(NotPermittedError):  # a member, not an owner
        launches.rename(product, launch.id, "R2.2027")
    with pytest.raises(NotPermittedError):
        launches.archive(product, launch.id)
    with pytest.raises(NotFoundError):  # a stranger doesn't learn it exists
        launches.rename(cs, launch.id, "R2.2027")
    assert launches.rename(admin, launch.id, "R2.2027") == []  # an admin may, without being a member


def test_archiving_hides_the_launch_from_the_default_list_and_is_audited_once(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    keep = _made(launches, pmm, "R1.2027")
    gone = _made(launches, pmm, "R2.2027")

    archived = launches.archive(pmm, gone.id)
    again = launches.archive(pmm, gone.id)

    assert archived.archived_at is not None and again == archived
    assert [launch.id for launch in launches.list_for_actor(pmm)] == [keep.id]
    assert {launch.id for launch in launches.list_for_actor(pmm, include_archived=True)} == {keep.id, gone.id}
    assert [e.action for e in _events(uow_factory, "launch", gone.id)] == [
        "launch.created",
        "launch.archived",
    ]


# ------------------------------------------------------------------ list and get
def test_a_person_lists_their_launches_and_an_admin_lists_all(
    launches: LaunchService, pmm: Actor, product: Actor, cs: Actor, admin: Actor
) -> None:
    mine = _made(launches, pmm, "R1.2027")
    theirs = _made(launches, product, "R2.2027")
    launches.add_member(product, theirs.id, pmm.id, "member")

    assert [launch.id for launch in launches.list_for_actor(pmm)] == [theirs.id, mine.id]  # newest first
    assert [launch.id for launch in launches.list_for_actor(product)] == [theirs.id]
    assert launches.list_for_actor(cs) == []
    assert {launch.id for launch in launches.list_for_actor(admin)} == {mine.id, theirs.id}


def test_get_shows_members_with_names_and_role_labels_aliases_and_warnings(
    launches: LaunchService, pmm: Actor, product: Actor
) -> None:
    launch = _made(launches, pmm, "WF-R-5 2027 R!")
    launches.add_member(pmm, launch.id, product.id, "member")
    alias = launches.add_alias(pmm, launch.id, "Wave 5")

    detail = launches.get(product, launch.id)

    assert [(m.user_id, m.display_name, m.role) for m in detail.members] == [
        (pmm.id, "Priya Marketing", "owner"),
        (product.id, "Pat Product", "member"),
    ]
    assert all(member.role_labels for member in detail.members)
    assert [(a.id, a.aha_value) for a in detail.aliases] == [(alias.id, "Wave 5")]
    assert [w.code for w in detail.name_warnings] == ["pattern"]


def test_a_stranger_cannot_get_a_launch_but_an_admin_can(
    launches: LaunchService, pmm: Actor, cs: Actor, admin: Actor
) -> None:
    launch = _made(launches, pmm)

    with pytest.raises(NotFoundError):
        launches.get(cs, launch.id)
    with pytest.raises(NotFoundError):
        launches.get(cs, MISSING_ID)  # the same answer as for one that doesn't exist
    assert launches.get(admin, launch.id).launch.id == launch.id


# ------------------------------------------------------------------ members
def test_adding_and_removing_a_member_is_audited(
    launches: LaunchService, pmm: Actor, product: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch = _made(launches, pmm)

    view = launches.add_member(pmm, launch.id, product.id, "member")
    launches.remove_member(pmm, launch.id, product.id)

    assert (view.user_id, view.role) == (product.id, "member")
    _created, added, removed = _events(uow_factory, "launch", launch.id)
    assert (added.action, added.details) == (
        "launch.member_added",
        {"user_id": product.id, "role": "member", "previous_role": None},
    )
    assert (removed.action, removed.details) == (
        "launch.member_removed",
        {"user_id": product.id, "role": "member"},
    )
    with pytest.raises(NotFoundError):  # no longer in it
        launches.get(product, launch.id)


def test_the_last_owner_cannot_be_removed_or_demoted(
    launches: LaunchService, pmm: Actor, product: Actor
) -> None:
    launch = _made(launches, pmm)

    with pytest.raises(ConflictError, match="needs an owner"):
        launches.remove_member(pmm, launch.id, pmm.id)
    with pytest.raises(ConflictError, match="needs an owner"):
        launches.add_member(pmm, launch.id, pmm.id, "member")

    launches.add_member(pmm, launch.id, product.id, "owner")
    launches.remove_member(pmm, launch.id, pmm.id)  # fine now: another owner remains
    assert [m.user_id for m in launches.get(product, launch.id).members] == [product.id]


def test_changing_a_members_role_is_audited_and_choosing_the_same_role_is_not(
    launches: LaunchService, pmm: Actor, product: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch = _made(launches, pmm)
    launches.add_member(pmm, launch.id, product.id, "member")

    launches.add_member(pmm, launch.id, product.id, "member")  # nothing to change
    promoted = launches.add_member(pmm, launch.id, product.id, "owner")

    assert promoted.role == "owner"
    events = _events(uow_factory, "launch", launch.id)
    assert [e.action for e in events] == ["launch.created", "launch.member_added", "launch.member_added"]
    assert events[-1].details["previous_role"] == "member"


def test_adding_needs_a_real_active_user_and_a_known_role(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch = _made(launches, pmm)

    with pytest.raises(InvalidInputError, match="no such user"):
        launches.add_member(pmm, launch.id, MISSING_ID, "member")
    with pytest.raises(InvalidInputError, match="role"):
        launches.add_member(pmm, launch.id, PRODUCT_ID, "boss")  # type: ignore[arg-type]
    with pytest.raises(NotFoundError, match="member"):
        launches.remove_member(pmm, launch.id, PRODUCT_ID)  # never was one


def test_an_inactive_user_cannot_be_added(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    from sqlalchemy import update

    from gtm_studio.db.models.identity import User

    launch = _made(launches, pmm)
    with uow_factory() as uow:
        uow.session.execute(update(User).where(User.id == PRODUCT_ID).values(is_active=False))  # type: ignore[attr-defined]

    with pytest.raises(InvalidInputError, match="no such user"):
        launches.add_member(pmm, launch.id, PRODUCT_ID, "member")


def test_only_an_owner_or_an_admin_changes_membership(
    launches: LaunchService, pmm: Actor, product: Actor, cs: Actor, admin: Actor
) -> None:
    launch = _made(launches, pmm)
    launches.add_member(pmm, launch.id, product.id, "member")

    with pytest.raises(NotPermittedError):
        launches.add_member(product, launch.id, cs.id, "member")
    with pytest.raises(NotPermittedError):
        launches.remove_member(product, launch.id, pmm.id)
    with pytest.raises(NotFoundError):
        launches.add_member(cs, launch.id, cs.id, "owner")  # a stranger can't promote themselves
    launches.add_member(admin, launch.id, cs.id, "member")  # an admin may
    assert {m.user_id for m in launches.get(pmm, launch.id).members} == {pmm.id, product.id, cs.id}


# ------------------------------------------------------------------ aliases
def test_an_alias_is_saved_audited_and_found_again(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch = _made(launches, pmm)

    alias = launches.add_alias(pmm, launch.id, "  Wave  5 ")

    assert (alias.aha_value, alias.normalized) == ("Wave  5", "wave 5")
    assert launches.add_alias(pmm, launch.id, "WAVE 5") == alias  # the same value again: nothing new
    [_, event] = _events(uow_factory, "launch", launch.id)
    assert (event.action, event.details) == (
        "launch.alias_added",
        {"alias_id": alias.id, "aha_value": "Wave  5"},
    )


def test_an_alias_another_launch_has_or_a_name_another_launch_has_is_a_conflict(
    launches: LaunchService, pmm: Actor
) -> None:
    first = _made(launches, pmm, "R1.2027")
    second = _made(launches, pmm, "R2.2027")
    launches.add_alias(pmm, first.id, "Wave 5")

    with pytest.raises(ConflictError, match="alias of another launch"):
        launches.add_alias(pmm, second.id, "wave   5")
    with pytest.raises(ConflictError, match="name of another launch"):
        launches.add_alias(pmm, second.id, "r1.2027")


def test_an_empty_or_over_long_alias_is_refused(launches: LaunchService, pmm: Actor) -> None:
    launch = _made(launches, pmm)

    with pytest.raises(InvalidInputError):
        launches.add_alias(pmm, launch.id, "  ")
    with pytest.raises(InvalidInputError):
        launches.add_alias(pmm, launch.id, "x" * 201)


def test_an_alias_whose_normalised_form_is_over_long_is_refused(launches: LaunchService, pmm: Actor) -> None:
    launch = _made(launches, pmm)
    square_mhz = "㎒"  # one character that NFKC turns into three ("MHz"), so 100 of them become 300

    with pytest.raises(InvalidInputError, match="longer than"):
        launches.add_alias(pmm, launch.id, square_mhz * 100)


def test_removing_an_alias_is_audited_and_frees_the_value(
    launches: LaunchService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    first = _made(launches, pmm, "R1.2027")
    second = _made(launches, pmm, "R2.2027")
    alias = launches.add_alias(pmm, first.id, "Wave 5")

    with pytest.raises(NotFoundError):  # not this launch's alias
        launches.remove_alias(pmm, second.id, alias.id)
    launches.remove_alias(pmm, first.id, alias.id)
    launches.add_alias(pmm, second.id, "Wave 5")  # free to map elsewhere now

    assert [e.action for e in _events(uow_factory, "launch", first.id)][-1] == "launch.alias_removed"


def test_only_an_owner_or_an_admin_changes_aliases(
    launches: LaunchService, pmm: Actor, product: Actor, cs: Actor
) -> None:
    launch = _made(launches, pmm)
    launches.add_member(pmm, launch.id, product.id, "member")

    with pytest.raises(NotPermittedError):
        launches.add_alias(product, launch.id, "Wave 5")
    with pytest.raises(NotFoundError):
        launches.add_alias(cs, launch.id, "Wave 5")


# ------------------------------------------------------------------ solutions in a launch
def test_a_member_creates_a_solution_in_the_launch_and_it_is_audited_with_the_launch(
    launches: LaunchService, pmm: Actor, product: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    launch = _made(launches, pmm)
    launches.add_member(pmm, launch.id, product.id, "member")

    solution = launches.create_solution_in(product, launch.id, " Recording pause ", "Agents can pause")

    assert (solution.launch_id, solution.name, solution.created_by_user_id) == (
        launch.id,
        "Recording pause",
        product.id,
    )
    [event] = _events(uow_factory, "solution", solution.id)
    assert (event.action, event.details) == (
        "solution.created",
        {"name": "Recording pause", "launch_id": launch.id},
    )


def test_a_stranger_or_a_viewer_member_cannot_create_a_solution_in_the_launch(
    launches: LaunchService, pmm: Actor, cs: Actor, viewer: Actor
) -> None:
    launch = _made(launches, pmm)
    launches.add_member(pmm, launch.id, viewer.id, "member")

    with pytest.raises(NotFoundError):
        launches.create_solution_in(cs, launch.id, "S")
    with pytest.raises(NotPermittedError):  # a viewer only reads
        launches.create_solution_in(viewer, launch.id, "S")


def test_moving_a_solution_in_between_and_out_is_audited(
    launches: LaunchService,
    solutions: SolutionService,
    pmm: Actor,
    uow_factory: UnitOfWorkFactory,
) -> None:
    first = _made(launches, pmm, "R1.2027")
    second = _made(launches, pmm, "R2.2027")
    solution = solutions.create(pmm, "Open one")

    into = launches.move_solution(pmm, solution.id, first.id)
    between = launches.move_solution(pmm, solution.id, second.id)
    same = launches.move_solution(pmm, solution.id, second.id)  # where it already is
    out = launches.move_solution(pmm, solution.id, None)

    assert [s.launch_id for s in (into, between, same, out)] == [first.id, second.id, second.id, None]
    moves = [e for e in _events(uow_factory, "solution", solution.id) if e.action == "solution.moved"]
    assert [(e.details["from_launch_id"], e.details["to_launch_id"]) for e in moves] == [
        (None, first.id),
        (first.id, second.id),
        (second.id, None),
    ]


def test_moving_needs_manage_rights_on_every_launch_involved(
    launches: LaunchService,
    solutions: SolutionService,
    pmm: Actor,
    product: Actor,
    cs: Actor,
) -> None:
    mine = _made(launches, pmm, "R1.2027")
    other = _made(launches, product, "R2.2027")
    launches.add_member(pmm, mine.id, product.id, "member")  # product only works in mine
    solution = launches.create_solution_in(pmm, mine.id, "S")

    with pytest.raises(NotPermittedError):  # a member who isn't an owner can't take it out
        launches.move_solution(product, solution.id, other.id)
    with pytest.raises(NotFoundError):  # a stranger can't even see it
        launches.move_solution(cs, solution.id, None)
    with pytest.raises(NotFoundError, match="launch"):
        launches.move_solution(pmm, solution.id, other.id)  # pmm isn't in `other`: it doesn't exist for them
    assert solutions.get(solution.id).launch_id == mine.id  # nothing moved


def test_moving_an_unknown_solution_is_not_found(launches: LaunchService, pmm: Actor) -> None:
    with pytest.raises(NotFoundError, match="solution"):
        launches.move_solution(pmm, MISSING_ID, None)


# ------------------------------------------------------------------ LaunchAccess and the solution service
def test_access_follows_the_launch_a_solution_is_in(
    launches: LaunchService,
    solutions: SolutionService,
    pmm: Actor,
    product: Actor,
    admin: Actor,
    uow_factory: UnitOfWorkFactory,
) -> None:
    launch = _made(launches, pmm)
    inside = launches.create_solution_in(pmm, launch.id, "Inside")
    outside = solutions.create(pmm, "Outside")

    with uow_factory() as uow:
        LaunchAccess.require(uow, pmm, inside)  # a member
        LaunchAccess.require(uow, admin, inside)  # an admin
        LaunchAccess.require(uow, None, inside)  # the system (a job, the command line)
        LaunchAccess.require(uow, product, outside)  # in no launch: open, as before launches
        with pytest.raises(NotFoundError, match="solution"):
            LaunchAccess.require(uow, product, inside)  # a stranger


def test_the_solution_list_and_reads_hide_a_launchs_solutions_from_strangers(
    launches: LaunchService, solutions: SolutionService, pmm: Actor, product: Actor, admin: Actor
) -> None:
    launch = _made(launches, pmm)
    inside = launches.create_solution_in(pmm, launch.id, "Inside")
    outside = solutions.create(pmm, "Outside")

    assert {s.id for s in solutions.list_for_actor(pmm)} == {inside.id, outside.id}
    assert {s.id for s in solutions.list_for_actor(admin)} == {inside.id, outside.id}
    assert [s.id for s in solutions.list_for_actor(product)] == [outside.id]
    assert solutions.get(inside.id, actor=pmm).id == inside.id
    with pytest.raises(NotFoundError):
        solutions.get(inside.id, actor=product)
    assert solutions.get(inside.id).id == inside.id  # no actor: an internal caller


def test_a_stranger_cannot_set_the_tier_of_a_launchs_solution(
    launches: LaunchService, solutions: SolutionService, pmm: Actor, product: Actor
) -> None:
    launch = _made(launches, pmm)
    inside = launches.create_solution_in(pmm, launch.id, "Inside")

    with pytest.raises(NotFoundError):
        solutions.set_tier(product, inside.id, "tier_big")
    launches.add_member(pmm, launch.id, product.id, "member")
    assert solutions.set_tier(product, inside.id, "tier_big").tier_key == "tier_big"


# ------------------------------------------------------------------ one audit event, in the same transaction
def _every_change(launches: LaunchService, owner: Actor, other: Actor) -> list[tuple[str, object]]:
    """Each state change of the service as a callable, applied to a launch ``owner`` made."""
    launch = _made(launches, owner, "R9.2027")
    launches.add_member(owner, launch.id, other.id, "member")
    alias = launches.add_alias(owner, launch.id, "Nine")
    solution = launches.create_solution_in(owner, launch.id, "S")
    return [
        ("create", lambda s: s.create(owner, "R8.2027")),
        ("rename", lambda s: s.rename(owner, launch.id, "R7.2027")),
        ("archive", lambda s: s.archive(owner, launch.id)),
        ("add_member", lambda s: s.add_member(owner, launch.id, other.id, "owner")),
        ("remove_member", lambda s: s.remove_member(owner, launch.id, other.id)),
        ("add_alias", lambda s: s.add_alias(owner, launch.id, "Ten")),
        ("remove_alias", lambda s: s.remove_alias(owner, launch.id, alias.id)),
        ("create_solution_in", lambda s: s.create_solution_in(owner, launch.id, "T")),
        ("move_solution", lambda s: s.move_solution(owner, solution.id, None)),
    ]


def test_every_change_writes_exactly_one_audit_event_and_rolls_back_with_a_failed_one(
    launches: LaunchService,
    audit_fails: UnitOfWorkFactory,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
    product: Actor,
) -> None:
    changes = _every_change(launches, pmm, product)
    failing = LaunchService(audit_fails, launches._rules)  # pyright: ignore[reportPrivateUsage]
    activity = ActivityService(uow_factory)

    for name, change in changes:
        before = len(activity.list_events(AuditFilters(), limit=500).items)
        with pytest.raises(RuntimeError, match="audit failed"):
            change(failing)  # type: ignore[operator]
        assert len(activity.list_events(AuditFilters(), limit=500).items) == before, name

        change(launches)  # type: ignore[operator]
        assert len(activity.list_events(AuditFilters(), limit=500).items) == before + 1, name
