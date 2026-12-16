"""The seeded team launch (S46a, ADR-0010) on the synthetic demo catalog: ``DemoLaunchSeeder`` imports
``aha_launch_v1.xlsx`` as the story's importer, puts the team on each launch and sets three tiers, and a
second run changes nothing. The v2 export then tells the story the demo is for: one small edit, one removed
cited fact, a changed reference # and a move.

In the demo catalog the GTM Brief is approved by ``pmm`` only, and the mock writer cites the first two facts
of a prompt: for these exports that is ``aha.capabilities`` and ``aha.competitors`` (keypaths sort by
name)."""

from dataclasses import dataclass
from pathlib import Path

import openpyxl
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.aha import aha_limits, build_aha_reader, load_aha_columns
from gtm_studio.adapters.demo import DemoStoryError, build_demo_seeder, load_demo_story
from gtm_studio.adapters.freshness import load_freshness_rules
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.llm import MockLLM
from gtm_studio.adapters.storage import build_blob_store
from gtm_studio.auth.dev_users import load_dev_users
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.job import Job
from gtm_studio.domain.aha_launch import GroupChoice, LaunchImported, LaunchImportRequest, RowChoice
from gtm_studio.domain.demo import DemoStory
from gtm_studio.domain.errors import InvalidInputError, NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import Solution
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.demo import DemoLaunchSeeder, DemoSeeded
from gtm_studio.services.freshness import FreshnessService
from gtm_studio.services.identity import SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT, Settings
from gtm_studio.worker.runner import run_worker

DEMO_CATALOG = REPO_ROOT / "fixtures" / "demo" / "catalog"
EXPORTS = REPO_ROOT / "fixtures" / "demo" / "aha"
STORY_FILE = REPO_ROOT / "config" / "demo_launch.yaml"
BRIEF = "gtm_brief"  # approved by `pmm` in the demo catalog; planned at every tier


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"catalog_dir": DEMO_CATALOG})


@dataclass
class World:
    settings: Settings
    uow_factory: UnitOfWorkFactory
    story: DemoStory
    seeder: DemoLaunchSeeder
    imports: AhaImportService
    jobs: JobService
    launches: LaunchService
    freshness: FreshnessService

    def seed(self, *, draft: bool = False, name: str = "aha_launch_v1.xlsx") -> DemoSeeded:
        return self.seeder.seed(self.story, name, (EXPORTS / name).read_bytes(), draft=draft)

    def actor(self, email: str) -> Actor:
        with self.uow_factory() as uow:
            user = uow.identity.get_user_by_email(email)
        assert user is not None
        return user.to_actor()

    def solution(self, reference: str) -> Solution:
        with self.uow_factory() as uow:
            (found,) = uow.solutions.find_by_aha([], [reference])
        return found

    def import_export(self, name: str) -> LaunchImported:
        """What the wizard would do with the file's defaults, confirming the moves, as the importer."""
        importer = self.actor(self.story.importer_email)
        preview = self.imports.launch_preview(importer, name, (EXPORTS / name).read_bytes(), page_size=200)
        return self.imports.launch_import(
            importer,
            LaunchImportRequest(
                blob_key=preview.blob_key,
                sheet=preview.sheet,
                groups=[GroupChoice(group.aha_value, group.default_target) for group in preview.groups],
                rows=[
                    RowChoice(row.index, confirm_move=row.moves)
                    for row in preview.rows
                    if not row.blocked_reason
                ],
            ),
        )

    def launch_names_and_teams(self) -> dict[str, set[str]]:
        importer = self.actor(self.story.importer_email)
        return {
            launch.name: {member.display_name for member in self.launches.get(importer, launch.id).members}
            for launch in self.launches.list_for_actor(importer)
        }


@pytest.fixture
def world(uow_factory: UnitOfWorkFactory, settings: Settings, seeded: SeedSummary) -> World:
    catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    catalog.load_initial()
    assert catalog.state == "ok"
    imports = AhaImportService(
        uow_factory,
        catalog,
        load_aha_columns(settings.aha_columns_file),
        naming=load_launch_naming(settings.launch_naming_file),
        blobs=build_blob_store(settings),
        reader=build_aha_reader(settings),
        limits=aha_limits(settings),
    )
    context = ContextService(uow_factory, catalog=catalog)
    return World(
        settings,
        uow_factory,
        load_demo_story(STORY_FILE),
        build_demo_seeder(settings, uow_factory, catalog),
        imports,
        JobService(uow_factory, catalog, context),
        LaunchService(uow_factory, load_launch_naming(settings.launch_naming_file)),
        FreshnessService(uow_factory, catalog, context, load_freshness_rules(settings.freshness_file)),
    )


def _count(session: Session, model: type) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(model)) or 0


TEAM = {"Priya Marketing", "Pat Product", "Peyton Product Enablement", "Sasha Sales Enablement"}


# ------------------------------------------------------------------------------------------- the first run
def test_the_seed_makes_the_launches_the_team_and_three_tiers(world: World, db_session: Session) -> None:
    seeded = world.seed()

    assert seeded.launches == ("Demo pilot 2099", "R1.2099", "R2.2099")
    assert (seeded.launches_created, seeded.solutions_imported) == (3, 6)
    assert seeded.rows_skipped == 2  # the two `Parking lot` rows: a backlog value, not a launch
    assert (seeded.members_added, seeded.tiers_set, seeded.jobs_queued) == (9, 3, 0)
    assert world.launch_names_and_teams() == {name: TEAM for name in seeded.launches}
    assert [world.solution(ref).tier_key for ref in ("DEMO-101", "DEMO-102", "DEMO-103")] == [
        "tier_3",
        "tier_2",
        "tier_1",
    ]
    assert world.solution("DEMO-201").tier_key is None  # only the story's three have a tier
    assert _count(db_session, Job) == 0  # it drafts nothing by default


def test_the_importer_owns_the_launches_and_a_backlog_value_is_not_one(world: World) -> None:
    world.seed()
    importer = world.actor(world.story.importer_email)

    with world.uow_factory() as uow:
        launches = uow.launches.list_all()
    assert {launch.name for launch in launches} == {
        "R1.2099",
        "R2.2099",
        "Demo pilot 2099",
    }  # no `Parking lot`
    for launch in launches:
        detail = world.launches.get(importer, launch.id)
        assert [m.display_name for m in detail.members if m.role == "owner"] == ["Priya Marketing"]
    with world.uow_factory() as uow:  # a parked idea is skipped, not imported into no launch
        assert uow.solutions.find_by_aha([], ["DEMO-901", "DEMO-902"]) == []


def test_a_name_that_breaks_the_pattern_still_makes_a_launch_with_a_warning(world: World) -> None:
    world.seed()
    importer = world.actor(world.story.importer_email)
    with world.uow_factory() as uow:
        (odd,) = [launch for launch in uow.launches.list_all() if launch.name.startswith("Demo")]

    warnings = world.launches.get(importer, odd.id).name_warnings
    assert warnings  # the app warns about the name and keeps the launch


# ------------------------------------------------------------------------------------------ the second run
def test_running_the_seed_twice_leaves_the_same_launches_solutions_and_members(
    world: World, db_session: Session
) -> None:
    first = world.seed()
    teams = world.launch_names_and_teams()
    solutions = {ref: world.solution(ref) for ref in ("DEMO-101", "DEMO-201", "DEMO-301")}
    events = _count(db_session, AuditEvent)

    second = world.seed()

    assert (second.launches_created, second.members_added, second.tiers_set, second.jobs_queued) == (
        0,
        0,
        0,
        0,
    )
    assert second.launches == first.launches
    assert second.solutions_imported == first.solutions_imported
    assert world.launch_names_and_teams() == teams
    assert {ref: world.solution(ref) for ref in solutions} == solutions
    assert _count(db_session, AuditEvent) == events  # nothing changed, so nothing is audited


# ------------------------------------------------------------------------------------------------ --draft
def test_draft_queues_every_plannable_asset_of_the_three_solutions_once(
    world: World, db_session: Session
) -> None:
    first = world.seed(draft=True)

    expected = sum(
        len(
            [item for item in world.jobs.plan_for(world.solution(ref).id).items if item.status == "plannable"]
        )
        for ref in ("DEMO-101", "DEMO-102", "DEMO-103")
    )
    assert expected > 20
    assert first.jobs_queued == expected
    assert _count(db_session, Job) == expected

    again = world.seed(draft=True)  # the same request: the same jobs, none new
    assert again.jobs_queued == 0
    assert _count(db_session, Job) == expected


# --------------------------------------------------------------------------------------- who the story names
def test_a_person_the_story_does_not_find_stops_the_seed_before_it_imports(world: World) -> None:
    story = DemoStory("nobody@example.test", (), {})
    with pytest.raises(NotFoundError, match="gtm seed dev-users"):
        world.seeder.seed(story, "aha_launch_v1.xlsx", (EXPORTS / "aha_launch_v1.xlsx").read_bytes())
    assert world.launch_names_and_teams() == {}


def test_the_tier_is_set_by_the_first_person_who_may_set_one(world: World) -> None:
    """In the demo catalog the tier decider is approved by `pmm`, the importer. The seed names no role."""
    world.seed()
    with world.uow_factory() as uow:
        solution = uow.solutions.find_by_aha([], ["DEMO-101"])[0]
    assert solution.tier_set_by_user_id == world.actor(world.story.importer_email).id


# --------------------------------------------------------------------------- the story the v2 export tells
def _draft_briefs(world: World) -> None:
    """The importer drafts the GTM Brief of the three solutions with a tier, and the worker writes them."""
    importer = world.actor(world.story.importer_email)
    for reference in ("DEMO-101", "DEMO-102", "DEMO-103"):
        world.jobs.enqueue_generation(importer, world.solution(reference).id, [BRIEF])
    for _ in range(3):
        run_worker(world.settings, llm_client=MockLLM(), once=True)


def test_the_second_export_makes_one_draft_minor_one_major_and_leaves_one_fresh(
    world: World, db_session: Session
) -> None:
    world.seed()
    _draft_briefs(world)
    jobs_before = _count(db_session, Job)
    ids = {ref: world.solution(ref).id for ref in ("DEMO-101", "DEMO-102", "DEMO-103")}
    fresh = world.freshness.for_solutions(list(ids.values()))
    assert {fresh[(sid, BRIEF)].stale for sid in ids.values()} == {False}

    result = world.import_export("aha_launch_v2.xlsx")

    measured = world.freshness.for_solutions(list(ids.values()))
    assert measured[(ids["DEMO-101"], BRIEF)].severity == "minor"  # a few words of one capability changed
    assert (
        measured[(ids["DEMO-102"], BRIEF)].severity == "major"
    )  # a cited fact is gone: its Competitors cell
    assert measured[(ids["DEMO-103"], BRIEF)].stale is False  # only its reference # changed
    assert result.launches_created == ()
    assert _count(db_session, Job) == jobs_before  # an import queues nothing (invariant 2)


def test_the_second_export_changes_a_reference_number_and_moves_one_solution(world: World) -> None:
    world.seed()
    before = world.solution("DEMO-103")
    moving = world.solution("DEMO-201")

    result = world.import_export("aha_launch_v2.xlsx")

    after = world.solution("DEMO-103A")
    assert (after.id, after.aha_solution_id) == (before.id, before.aha_solution_id)  # the same solution
    assert [u.solution_id for u in result.solutions_updated if u.reference_changed] == [before.id]
    (move,) = result.solutions_moved
    assert move.solution_id == moving.id
    assert world.solution("DEMO-201").launch_id == move.to_launch_id != moving.launch_id


# ----------------------------------------------------------------------------------- the story's own file
def test_the_story_file_names_real_users_references_and_tier_ranks(seeded: SeedSummary) -> None:
    story = load_demo_story(STORY_FILE)
    emails = {seed.email for seed in load_dev_users(REPO_ROOT / "config" / "dev_users.yaml")}
    assert {story.importer_email, *story.member_emails} <= emails
    assert sorted(story.tier_ranks.values()) == [1, 2, 3]  # one solution for each of the three tiers

    book = openpyxl.load_workbook(EXPORTS / "aha_launch_v1.xlsx", read_only=True)
    rows = list(book["Solutions"].iter_rows(values_only=True))
    column = list(rows[0]).index("Solution reference #")
    assert set(story.tier_ranks) <= {str(row[column]) for row in rows[1:]}


def test_a_broken_story_file_is_a_clear_error(tmp_path: Path) -> None:
    missing = tmp_path / "demo_launch.yaml"
    with pytest.raises(DemoStoryError, match="not found"):
        load_demo_story(missing)
    missing.write_text("importer: [not, text]\n", encoding="utf-8")
    with pytest.raises(DemoStoryError, match=r"demo_launch\.yaml is invalid: importer"):
        load_demo_story(missing)
    missing.write_text("importer: a@example.test\ntiers: {X: 0}\n", encoding="utf-8")
    with pytest.raises(DemoStoryError, match="a rank starts at 1"):
        load_demo_story(missing)
    missing.write_text("importer: a@example.test\nsurprise: 1\n", encoding="utf-8")
    with pytest.raises(DemoStoryError, match="surprise"):
        load_demo_story(missing)


# ---------------------------------------------------------------------- what the seed refuses to guess
PAT = "pat.product@example.test"  # `product`: the demo catalog's tier decider is approved by `pmm` alone


def test_a_near_match_has_no_default_so_the_seed_leaves_it_out_and_says_so(world: World) -> None:
    """`R1 2099` is a near match for the launch the first run made: the app makes a person choose, so it isn't
    imported (ADR-0011)."""
    world.seed()
    data = (
        b"Solution status,Solution name,Product launch name,Solution ID,Solution reference #\n"
        b"Planned,Another page,R1 2099,7100000000000000003,NEAR-1\n"
    )

    seeded = world.seeder.seed(world.story, "near.csv", data)

    assert any("R1 2099" in warning and "has to choose" in warning for warning in seeded.warnings)
    with world.uow_factory() as uow:
        assert uow.solutions.find_by_aha([], ["NEAR-1"]) == []  # the row that names `R1 2099`


def test_a_row_the_app_blocks_is_left_out_and_named_in_a_warning(world: World) -> None:
    """A repeated Aha! ID and a missing one are blocked rows: the seed never sends them, so it says so."""
    data = (
        b"Solution status,Solution name,Product launch name,Solution ID,Solution reference #\n"
        b"Planned,Guided setup,R1.2027,7100000000000000001,BLK-1\n"
        b"Planned,Guided setup again,R1.2027,7100000000000000001,BLK-2\n"
        b"Planned,No identifier,R1.2027,,BLK-3\n"
    )

    seeded = world.seeder.seed(DemoStory(world.story.importer_email, (), {}), "blocked.csv", data)

    blocked = [warning for warning in seeded.warnings if "blocks 2 of its rows" in warning]
    assert len(blocked) == 1
    assert (
        "BLK-2" in blocked[0] and "No identifier" in blocked[0]
    )  # the reference, or the row's label without one
    assert seeded.solutions_imported == 1  # only the first row came in
    with world.uow_factory() as uow:
        assert [s.aha_reference for s in uow.solutions.find_by_aha([], ["BLK-1", "BLK-2", "BLK-3"])] == [
            "BLK-1"
        ]


def test_nobody_who_may_set_a_tier_stops_the_seed_before_anything_is_written(world: World) -> None:
    story = DemoStory(PAT, (), {"DEMO-101": 3})
    with pytest.raises(InvalidInputError, match="nobody in the story may set a tier"):
        world.seeder.seed(story, "aha_launch_v1.xlsx", (EXPORTS / "aha_launch_v1.xlsx").read_bytes())
    assert world.launch_names_and_teams() == {}  # no launch, so no half-finished import


def test_a_story_with_no_tiers_needs_nobody_who_may_set_one(world: World) -> None:
    seeded = world.seeder.seed(
        DemoStory(PAT, (), {}), "aha_launch_v1.xlsx", (EXPORTS / "aha_launch_v1.xlsx").read_bytes()
    )
    assert (seeded.launches_created, seeded.tiers_set) == (3, 0)


# ------------------------------------------------------------------- a launch that is not the demo's own
ADMIN = "avery.admin@example.test"


def _launch_named(world: World, name: str) -> str:
    with world.uow_factory() as uow:
        (found,) = [launch for launch in uow.launches.list_all() if launch.name == name]
    return found.id


def test_a_launch_someone_else_made_is_refused_before_anything_is_written(world: World) -> None:
    data = (EXPORTS / "aha_launch_v1.xlsx").read_bytes()
    world.seeder.seed(DemoStory(PAT, (), {}), "aha_launch_v1.xlsx", data)  # Pat owns the three launches

    with pytest.raises(InvalidInputError, match="Priya Marketing is not an owner of it"):
        world.seed()  # Priya would import into them, but can't add people to launches she doesn't own

    assert world.solution("DEMO-101").tier_key is None  # the tiers were not set, nor the team added


def test_a_real_launch_with_a_demo_name_gets_nothing_from_the_seed(world: World) -> None:
    """The demo used to name its first launch `R1.2027`, which a real launch has too: the import matched it by
    name, put demo solutions in it and then failed to add the team. Now the seed stops before the import."""
    pat = world.actor(PAT)
    real, _ = world.launches.create(pat, "R1.2099")  # someone else's launch, with the demo's name
    world.launches.create_solution_in(pat, real.id, "A real solution")

    with pytest.raises(
        InvalidInputError, match=r"only works in launches of its own.*R1\.2099 \(Priya Marketing"
    ):
        world.seed()

    with world.uow_factory() as uow:
        assert [launch.name for launch in uow.launches.list_all()] == ["R1.2099"]  # none was made
        assert uow.solutions.find_by_aha([], ["DEMO-101", "DEMO-102", "DEMO-103"]) == []


def test_a_demo_solution_that_sits_in_a_real_launch_is_named_and_not_touched(world: World) -> None:
    """The state a database was left in by the first version: the demo's solutions inside a real launch."""
    world.seed()
    pat = world.actor(PAT)
    real, _ = world.launches.create(pat, "R1.2027")
    world.launches.create_solution_in(pat, real.id, "A real solution")
    demo = world.solution("DEMO-101")
    world.launches.move_solution(world.actor(ADMIN), demo.id, real.id)  # an administrator manages both

    with pytest.raises(InvalidInputError, match=r"R1\.2027 \(.*; in it from this export: DEMO-101\)"):
        world.seed()

    assert world.solution("DEMO-101").launch_id == real.id  # left where it was


def test_a_demo_launch_that_holds_other_work_is_refused(world: World) -> None:
    world.seed()
    priya = world.actor(world.story.importer_email)
    world.launches.create_solution_in(priya, _launch_named(world, "R2.2099"), "Hand-made")

    with pytest.raises(
        InvalidInputError, match=r"R2\.2099 \(it holds 1 solution that is not in this export;"
    ):
        world.seed()


def test_seeding_again_after_the_second_export_puts_the_demo_back_as_the_first_export_has_it(
    world: World,
) -> None:
    """The seed always imports v1, so it undoes what v2 did, including the move (the launches are the demo's
    own, so the move needs no one to confirm it)."""
    world.seed()
    world.import_export("aha_launch_v2.xlsx")
    assert world.solution("DEMO-201").launch_id == _launch_named(world, "R1.2099")

    world.seed()

    assert world.solution("DEMO-201").launch_id == _launch_named(world, "R2.2099")
    assert world.solution("DEMO-103").aha_reference == "DEMO-103"  # the reference # is back too
