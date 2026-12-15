"""``AhaImportService.launch_preview`` and ``launch_import`` (S17b, ADR-0010) on a migrated database,
with a copy of ``catalog_min`` that has a tier context key (tiers ``tier_big`` rank 1, ``tier_small`` rank 2).

The rules under test: rows group by the first filled launch-name column; every row becomes or updates the
solution that holds its Aha! Solution ID (never by name); a re-import changes nothing; an ID and a reference #
that belong to two solutions are refused; a tier is set only when asked and a move only when confirmed; the
whole import is one transaction; and nothing starts generation (invariant 2).
"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.aha import LocalAhaTableReader
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.storage import LocalBlobStore
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.job import Job
from gtm_studio.db.models.launch import Launch
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.db.models.solution import ContextSource, Fact
from gtm_studio.db.models.solution import Solution as SolutionRow
from gtm_studio.domain.aha import (
    AhaColumnsConfig,
    AhaLimits,
    Concept,
    MissingColumnsError,
    RowField,
)
from gtm_studio.domain.aha_launch import (
    REASON_CANNOT_MOVE,
    REASON_CONFLICT,
    REASON_MISSING_ID,
    REASON_NO_TARGET,
    REASON_REPEATED,
    REASON_SKIPPED_GROUP,
    GroupChoice,
    GroupTarget,
    LaunchImported,
    LaunchImportRequest,
    LaunchPreview,
    RowChoice,
)
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import Solution
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT, Settings

FIXTURES = Path(__file__).parent.parent / "fixtures" / "aha"
PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"
VIEWER_ID = "00000000-0000-4000-8000-000000000002"
ADMIN_ID = "00000000-0000-4000-8000-000000000001"
NAMING = load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml")
CONFIG = AhaColumnsConfig(
    row_name_aliases=("Solution name",),
    concepts=(Concept("facts.tier", ("Launch tier",)),),
    ignore_patterns=(r"(?:.* )?comments?",),
    record_prefixes=("solution",),
    tier_context_key="facts.tier",
    solution_id=RowField(("Solution ID",), required=True),
    solution_reference=RowField(("Solution reference #",), required=True),
    launch_name=RowField(("Product launch name", "Roll-up product launch name", "Release")),
)
HEADERS = [
    "Solution name",
    "Product launch name",
    "Solution ID",
    "Solution reference #",
    "Description",
    "Launch tier",
]
R1, R2 = "R1.2027", "R2.2027"
MISSING_LAUNCH = "99999999-9999-4999-8999-999999999999"


# ------------------------------------------------------------------ helpers
def csv_bytes(*rows: list[str], headers: list[str] = HEADERS) -> bytes:
    import csv
    import io

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return out.getvalue().encode()


def row(
    n: int,
    name: str | None = None,
    launch: str = R1,
    *,
    tier: str = "",
    ref: str | None = None,
    text: str = "",
) -> list[str]:
    """Row ``n``: Solution ID ``700n``, reference ``SOL-n`` unless ``ref`` says otherwise."""
    return [name or f"Solution {n}", launch, str(7000 + n), ref or f"SOL-{n}", text or f"About {n}", tier]


def new(name: str, *, alias: bool = False) -> GroupChoice:
    return GroupChoice(name, GroupTarget("create", name=name), alias)


def into(value: str, launch_id: str, *, alias: bool = False) -> GroupChoice:
    return GroupChoice(value, GroupTarget("launch", launch_id=launch_id), alias)


def skip(value: str) -> GroupChoice:
    return GroupChoice(value, GroupTarget("skip"))


def ticked(*indexes: int, apply_tier: bool = False, confirm_move: bool = False) -> list[RowChoice]:
    return [RowChoice(i, apply_tier=apply_tier, confirm_move=confirm_move) for i in indexes]


def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def other(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PRODUCT_ID)


@pytest.fixture
def viewer(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, VIEWER_ID)


@pytest.fixture
def admin(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, ADMIN_ID)


@pytest.fixture
def settings(settings: Settings, catalog_min_copy: Path) -> Settings:
    keys = catalog_min_copy / "context_keys.yaml"
    keys.write_text(
        keys.read_text(encoding="utf-8")
        + "  - { key: facts.tier, label: Tier, description: The tier., type: text, sources: [aha] }\n",
        encoding="utf-8",
    )
    return settings.model_copy(update={"catalog_dir": catalog_min_copy})


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory, settings: Settings) -> CatalogService:
    service = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    service.load_initial()
    return service


def build(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    limits: AhaLimits | None = None,
) -> AhaImportService:
    limits = limits or AhaLimits()
    ticks = _clock()
    return AhaImportService(
        uow_factory,
        catalog,
        CONFIG,
        naming=NAMING,
        blobs=LocalBlobStore(settings.storage_dir / "blobs"),
        reader=LocalAhaTableReader(limits),
        limits=limits,
        clock=lambda: next(ticks),
    )


def _clock() -> Iterator[datetime]:
    moment = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    while True:
        yield moment
        moment += timedelta(seconds=1)


@pytest.fixture
def aha(uow_factory: UnitOfWorkFactory, catalog: CatalogService, settings: Settings) -> AhaImportService:
    return build(uow_factory, catalog, settings)


@pytest.fixture
def launches(uow_factory: UnitOfWorkFactory) -> LaunchService:
    return LaunchService(uow_factory, NAMING)


def upload(aha: AhaImportService, actor: Actor, data: bytes, **options: Any) -> LaunchPreview:
    return aha.launch_preview(actor, "export.csv", data, **options)


def run(
    aha: AhaImportService,
    actor: Actor,
    data: bytes,
    groups: list[GroupChoice],
    rows: list[RowChoice],
    **options: Any,
) -> LaunchImported:
    blob = upload(aha, actor, data).blob_key
    return aha.launch_import(actor, LaunchImportRequest(blob, "CSV", groups, rows, **options))


def stored(uow_factory: UnitOfWorkFactory) -> dict[str, Solution]:
    """Every solution by its Aha! reference # (those made by hand are left out)."""
    with uow_factory() as uow:
        return {s.aha_reference: s for s in uow.solutions.list_all() if s.aha_reference}


def launch_named(uow_factory: UnitOfWorkFactory, name: str) -> str:
    with uow_factory() as uow:
        return next(launch.id for launch in uow.launches.list_all() if launch.name == name)


def counts(db_session: Session) -> dict[str, int]:
    """Row counts of what an import writes, to compare before and after."""
    tables = {
        "audit": AuditEvent,
        "launches": Launch,
        "solutions": SolutionRow,
        "sources": ContextSource,
        "facts": Fact,
    }
    db_session.expire_all()
    return {
        name: db_session.scalar(select(func.count()).select_from(model)) or 0
        for name, model in tables.items()
    }


# ------------------------------------------------------------------ the identifier columns are required
def test_a_file_without_the_identifier_columns_is_refused_naming_both_headers(
    aha: AhaImportService, pmm: Actor
) -> None:
    data = (FIXTURES / "missing_ids.csv").read_bytes()

    with pytest.raises(MissingColumnsError) as launch:
        aha.launch_preview(pmm, "missing_ids.csv", data)
    with pytest.raises(MissingColumnsError) as single:
        aha.preview(pmm, "missing_ids.csv", data)

    for error in (launch.value, single.value):
        assert "Solution ID" in error.detail and "Solution reference #" in error.detail
        assert error.extra["missing_required"] == ["Solution ID", "Solution reference #"]


def test_a_refused_file_stores_nothing(
    aha: AhaImportService, pmm: Actor, settings: Settings, db_session: Session
) -> None:
    before = counts(db_session)

    with pytest.raises(MissingColumnsError):
        aha.launch_preview(pmm, "missing_ids.csv", (FIXTURES / "missing_ids.csv").read_bytes())

    assert not (settings.storage_dir / "blobs").exists()
    assert counts(db_session) == before  # no upload event either


def test_importing_from_a_stored_file_without_the_columns_is_refused_too(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, settings: Settings
) -> None:
    """The check is in the import, not only in the preview: a stored upload may be older than the rule."""
    data = (FIXTURES / "missing_ids.csv").read_bytes()
    blob = LocalBlobStore(settings.storage_dir / "blobs").put(data, suffix=".csv")
    with uow_factory() as uow:
        uow.aha_uploads.record(pmm.id, blob.key, "missing_ids.csv", blob.size, at=datetime.now(UTC))

    with pytest.raises(MissingColumnsError):
        aha.launch_import(pmm, LaunchImportRequest(blob.key, "CSV", [], []))
    with pytest.raises(MissingColumnsError):
        aha.import_row(pmm, blob.key, "CSV", 0)


def test_the_launch_name_column_is_not_required_so_a_file_without_it_groups_under_none(
    aha: AhaImportService, pmm: Actor
) -> None:
    data = csv_bytes(["A", "7001", "SOL-1"], headers=["Solution name", "Solution ID", "Solution reference #"])

    preview = upload(aha, pmm, data)

    (group,) = preview.groups
    assert (group.normalized, group.default_target.kind, group.row_count) == ("", "skip", 1)


def test_the_page_must_be_inside_the_limits(aha: AhaImportService, pmm: Actor) -> None:
    data = csv_bytes(row(1))
    for page, size in ((0, 10), (1, 0), (1, 201)):
        with pytest.raises(InvalidInputError):
            aha.launch_preview(pmm, "x.csv", data, page=page, page_size=size)


def test_a_viewer_may_not_preview_or_import(aha: AhaImportService, viewer: Actor) -> None:
    with pytest.raises(NotPermittedError):
        aha.launch_preview(viewer, "x.csv", csv_bytes(row(1)))
    with pytest.raises(NotPermittedError):
        aha.launch_import(viewer, LaunchImportRequest("k", "CSV", [], []))


# ------------------------------------------------------------------ grouping
def test_rows_group_by_the_first_filled_launch_column_and_normalise_spellings(
    aha: AhaImportService, pmm: Actor
) -> None:
    preview = upload(aha, pmm, (FIXTURES / "launch_groups.csv").read_bytes())

    assert [(g.normalized, g.row_count) for g in preview.groups] == [
        ("r1.2027", 3),  # "R1.2027", "r1.2027 " and a row whose roll-up name steps in
        ("r1 2027", 1),
        ("wf-r-5 2027 r!", 1),
        ("parking lot", 1),
        ("", 1),
        ("r2.2027", 1),
    ]
    first = preview.groups[0]
    assert first.aha_value == "R1.2027" and first.conforms
    assert [g.conforms for g in preview.groups] == [True, False, False, False, False, True]


def test_groups_with_no_match_default_to_a_new_launch_and_backlog_values_and_blanks_to_skip(
    aha: AhaImportService, pmm: Actor
) -> None:
    groups = {g.normalized: g for g in upload(aha, pmm, (FIXTURES / "launch_groups.csv").read_bytes()).groups}

    assert groups["r1.2027"].default_target == GroupTarget("create", name="R1.2027")
    assert groups["wf-r-5 2027 r!"].default_target == GroupTarget("create", name="WF-R-5 2027 R!")
    assert (
        groups["parking lot"].match.kind == "non_launch"
        and groups["parking lot"].default_target.kind == "skip"
    )
    assert groups[""].default_target.kind == "skip" and groups[""].match.kind == "none"


def test_a_known_launch_is_the_default_and_a_near_spelling_is_only_suggested(
    aha: AhaImportService, pmm: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    launch, _ = launches.create(pmm, R1)

    groups = {g.normalized: g for g in upload(aha, pmm, (FIXTURES / "launch_groups.csv").read_bytes()).groups}

    exact = groups["r1.2027"]
    assert (exact.match.kind, exact.match.launch_id, exact.match.launch_name) == ("exact", launch.id, R1)
    assert exact.default_target == GroupTarget("launch", launch_id=launch.id) and not exact.needs_choice
    near = groups["r1 2027"]
    assert (near.match.kind, near.match.suggestion) == ("near", R1)
    # Never applied without a yes, and never made into a look-alike launch without one: the person chooses.
    assert near.default_target == GroupTarget("skip") and near.needs_choice


def test_someone_off_the_launchs_team_gets_it_as_the_default_target_like_anyone(
    aha: AhaImportService, pmm: Actor, other: Actor, launches: LaunchService
) -> None:
    launch, _ = launches.create(pmm, R1)

    (group,) = upload(aha, other, csv_bytes(row(1))).groups

    assert group.match.kind == "exact" and not group.needs_choice
    assert group.default_target == GroupTarget("launch", launch_id=launch.id)


def test_the_launch_filter_keeps_only_that_launchs_groups_and_rows(
    aha: AhaImportService, pmm: Actor, other: Actor, launches: LaunchService
) -> None:
    launch, _ = launches.create(pmm, R1)
    data = csv_bytes(row(1), row(2, launch=R2), row(3))

    preview = upload(aha, pmm, data, launch_id=launch.id)

    assert [g.normalized for g in preview.groups] == ["r1.2027"]
    assert [r.index for r in preview.rows] == [0, 2] and preview.total_rows == 2
    assert [g.normalized for g in upload(aha, other, data, launch_id=launch.id).groups] == ["r1.2027"]
    with pytest.raises(NotFoundError):
        upload(aha, other, data, launch_id=MISSING_LAUNCH)


def test_a_preview_for_an_unknown_launch_stores_nothing(
    aha: AhaImportService, pmm: Actor, settings: Settings, db_session: Session
) -> None:
    before = counts(db_session)

    with pytest.raises(NotFoundError):
        upload(aha, pmm, csv_bytes(row(1)), launch_id=MISSING_LAUNCH)

    assert not (settings.storage_dir / "blobs").exists()
    assert counts(db_session) == before  # no upload event either


def test_rows_page_and_filter_to_one_group(aha: AhaImportService, pmm: Actor) -> None:
    data = csv_bytes(*[row(n, launch=R1 if n % 2 else R2) for n in range(1, 8)])

    first = upload(aha, pmm, data, page=1, page_size=3)
    last = upload(aha, pmm, data, page=3, page_size=3)
    only_r2 = upload(aha, pmm, data, group="R2.2027")

    assert (first.total_rows, [r.index for r in first.rows]) == (7, [0, 1, 2])
    assert [r.index for r in last.rows] == [6] and (last.page, last.page_size) == (3, 3)
    assert [r.index for r in only_r2.rows] == [1, 3, 5] and {r.group for r in only_r2.rows} == {"r2.2027"}


# ------------------------------------------------------------------ the first import
def test_importing_makes_the_launches_and_solutions_and_the_importer_owns_what_they_created(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(row(1), row(2), row(3, launch=R2), row(4, launch=R2))

    done = run(aha, pmm, data, [new(R1), new(R2)], ticked(0, 1, 2, 3))

    assert [x.name for x in done.launches_created] == [R1, R2]
    assert len(done.solutions_created) == 4 and not done.solutions_updated and not done.skipped
    solutions = stored(uow_factory)
    assert {ref: s.aha_solution_id for ref, s in solutions.items()} == {
        f"SOL-{n}": str(7000 + n) for n in (1, 2, 3, 4)
    }
    r1, r2 = launch_named(uow_factory, R1), launch_named(uow_factory, R2)
    assert {ref: s.launch_id for ref, s in solutions.items()} == {
        "SOL-1": r1,
        "SOL-2": r1,
        "SOL-3": r2,
        "SOL-4": r2,
    }
    with uow_factory() as uow:
        assert [(m.user_id, m.role) for m in uow.launches.members(r1)] == [(pmm.id, "owner")]
        facts = {f.keypath: f.value for f in uow.context.current_facts(solutions["SOL-1"].id)}
    assert facts["aha.description"] == "About 1" and facts["aha.solution_id"] == "7001"
    assert all(s.tier_key is None for s in solutions.values())  # a tier is never set on its own


def test_a_group_goes_to_an_existing_launch_for_a_member(
    aha: AhaImportService, pmm: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    launch, _ = launches.create(pmm, R1)

    done = run(aha, pmm, csv_bytes(row(1)), [into(R1, launch.id)], ticked(0))

    assert not done.launches_created and done.solutions_created[0].launch_id == launch.id
    assert stored(uow_factory)["SOL-1"].launch_id == launch.id


def test_someone_off_the_launchs_team_imports_into_it(
    aha: AhaImportService, pmm: Actor, other: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    launch, _ = launches.create(pmm, R1)

    done = run(aha, other, csv_bytes(row(1)), [into(R1, launch.id)], ticked(0))

    assert [c.launch_id for c in done.solutions_created] == [launch.id] and done.skipped == ()
    assert stored(uow_factory)["SOL-1"].launch_id == launch.id


def test_an_unknown_launch_is_a_not_found_and_writes_nothing(
    aha: AhaImportService, pmm: Actor, db_session: Session
) -> None:
    before = counts(db_session)

    with pytest.raises(NotFoundError):
        run(aha, pmm, csv_bytes(row(1)), [into(R1, MISSING_LAUNCH)], ticked(0))

    assert counts(db_session) == {**before, "audit": counts(db_session)["audit"]}  # an upload event, no more
    assert counts(db_session)["solutions"] == before["solutions"]


def test_an_admin_may_import_into_any_launch(
    aha: AhaImportService, pmm: Actor, admin: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    launch, _ = launches.create(pmm, R1)

    run(aha, admin, csv_bytes(row(1)), [into(R1, launch.id)], ticked(0))

    assert stored(uow_factory)["SOL-1"].launch_id == launch.id


def test_an_archived_launch_is_refused(aha: AhaImportService, pmm: Actor, launches: LaunchService) -> None:
    launch, _ = launches.create(pmm, R1)
    launches.archive(pmm, launch.id)

    with pytest.raises(ConflictError):
        run(aha, pmm, csv_bytes(row(1)), [into(R1, launch.id)], ticked(0))


def test_a_new_launch_whose_name_is_taken_is_a_conflict_that_writes_nothing(
    aha: AhaImportService, pmm: Actor, launches: LaunchService, db_session: Session
) -> None:
    launches.create(pmm, R1)
    before = counts(db_session)

    with pytest.raises(ConflictError):
        run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))

    assert counts(db_session)["solutions"] == before["solutions"] == 0


def test_only_ticked_rows_in_a_chosen_group_are_imported(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(row(1), row(2), row(3, launch="Parking lot"), row(4, launch="Lost"))
    rows = [RowChoice(0), RowChoice(1, include=False), RowChoice(2), RowChoice(3)]

    done = run(aha, pmm, data, [new(R1), skip("Parking lot")], rows)

    assert set(stored(uow_factory)) == {"SOL-1"}
    assert {(s.index, s.reason) for s in done.skipped} == {(2, REASON_SKIPPED_GROUP), (3, REASON_NO_TARGET)}


# ------------------------------------------------------------------ re-importing
def test_importing_the_same_file_again_creates_nothing_and_every_row_is_unchanged(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, db_session: Session
) -> None:
    data = csv_bytes(row(1), row(2, launch=R2))
    groups, rows = [new(R1), new(R2)], ticked(0, 1)
    run(aha, pmm, data, groups, rows)
    first = stored(uow_factory)
    launch_ids = {launch_named(uow_factory, R1), launch_named(uow_factory, R2)}
    before = counts(db_session)

    again = run(
        aha,
        pmm,
        data,
        [into(R1, launch_named(uow_factory, R1)), into(R2, launch_named(uow_factory, R2))],
        rows,
    )

    assert not again.launches_created and not again.solutions_created and not again.skipped
    assert [u.unchanged for u in again.solutions_updated] == [True, True]
    assert stored(uow_factory) == first
    after = counts(db_session)
    assert {k: v for k, v in after.items() if k != "audit"} == {
        k: v for k, v in before.items() if k != "audit"
    }
    assert after["audit"] == before["audit"]  # an upload that was already stored, and nothing else
    assert launch_ids == {launch_named(uow_factory, R1), launch_named(uow_factory, R2)}


def test_the_preview_of_a_re_import_calls_each_row_unchanged(aha: AhaImportService, pmm: Actor) -> None:
    data = csv_bytes(row(1), row(2))
    run(aha, pmm, data, [new(R1)], ticked(0, 1))

    rows = upload(aha, pmm, data).rows

    assert [r.match for r in rows] == ["unchanged", "unchanged"]
    assert [(r.facts.added, r.facts.changed) for r in rows] == [(0, 0), (0, 0)] and rows[
        0
    ].facts.unchanged > 0
    assert rows[0].aha_solution_id == "7001" and rows[0].solution_id is not None and not rows[0].moves


def test_a_changed_value_is_a_new_fact_version_and_the_row_is_an_update(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1, text="Old")), [new(R1)], ticked(0))
    launch_id = launch_named(uow_factory, R1)
    edited = csv_bytes(row(1, text="New"))

    preview_row = upload(aha, pmm, edited).rows[0]
    done = run(aha, pmm, edited, [into(R1, launch_id)], ticked(0))

    assert (preview_row.match, preview_row.facts.changed) == ("update", 1)
    (update,) = done.solutions_updated
    assert not update.unchanged and not update.reference_changed
    solution = stored(uow_factory)["SOL-1"]
    with uow_factory() as uow:
        assert {f.keypath: f.value for f in uow.context.current_facts(solution.id)}[
            "aha.description"
        ] == "New"


def test_a_changed_reference_under_the_same_id_is_updated_and_reported(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    launch_id = launch_named(uow_factory, R1)
    renamed = csv_bytes(row(1, ref="NEW-1"))

    shown = upload(aha, pmm, renamed).rows[0]
    done = run(aha, pmm, renamed, [into(R1, launch_id)], ticked(0))

    assert shown.match == "reference_changed" and shown.blocked_reason is None
    (update,) = done.solutions_updated
    assert update.reference_changed and not update.unchanged
    solutions = stored(uow_factory)
    assert (
        set(solutions) == {"NEW-1"} and solutions["NEW-1"].aha_solution_id == "7001"
    )  # one solution, not two


# ------------------------------------------------------------------ conflicts and bad rows
def test_an_id_and_a_reference_that_belong_to_two_solutions_is_a_conflict_refused_even_if_included(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1), row(2)), [new(R1)], ticked(0, 1))
    launch_id = launch_named(uow_factory, R1)
    crossed = csv_bytes(row(1, ref="SOL-2"))  # the first solution's ID with the second one's reference #

    shown = upload(aha, pmm, crossed).rows[0]
    done = run(aha, pmm, crossed, [into(R1, launch_id)], ticked(0))

    assert (shown.match, shown.blocked_reason, shown.solution_id) == ("conflict", REASON_CONFLICT, None)
    assert [(s.index, s.reason) for s in done.skipped] == [(0, REASON_CONFLICT)]
    assert set(stored(uow_factory)) == {"SOL-1", "SOL-2"} and not done.solutions_updated


def test_an_unknown_id_taking_a_known_reference_is_a_conflict_too(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    stolen = csv_bytes(["Other", R1, "7999", "SOL-1", "x", ""])

    done = run(aha, pmm, stolen, [into(R1, launch_named(uow_factory, R1))], ticked(0))

    assert [s.reason for s in done.skipped] == [REASON_CONFLICT]


def test_a_row_with_no_id_or_no_reference_cannot_be_imported(aha: AhaImportService, pmm: Actor) -> None:
    data = csv_bytes([*row(1)[:2], "", "SOL-1", "x", ""], [*row(2)[:3], "", "x", ""], row(3))

    shown = upload(aha, pmm, data).rows
    done = run(aha, pmm, data, [new(R1)], ticked(0, 1, 2))

    assert [r.match for r in shown] == ["missing_id", "missing_id", "new"]
    assert [r.blocked_reason for r in shown] == [REASON_MISSING_ID, REASON_MISSING_ID, None]
    assert [(s.index, s.reason) for s in done.skipped] == [(0, REASON_MISSING_ID), (1, REASON_MISSING_ID)]
    assert len(done.solutions_created) == 1


def test_a_later_row_with_an_earlier_rows_id_is_blocked_so_one_solution_is_never_written_twice(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(row(1), row(2), row(1, text="Second copy"), row(3, ref="SOL-2"))

    shown = upload(aha, pmm, data).rows
    done = run(aha, pmm, data, [new(R1)], ticked(0, 1, 2, 3))

    assert [r.blocked_reason for r in shown] == [None, None, REASON_REPEATED, REASON_REPEATED]
    assert [(s.index, s.reason) for s in done.skipped] == [(2, REASON_REPEATED), (3, REASON_REPEATED)]
    assert set(stored(uow_factory)) == {"SOL-1", "SOL-2"}


def test_a_solution_in_another_persons_launch_is_found_but_only_an_owner_of_both_launches_moves_it(
    aha: AhaImportService, pmm: Actor, other: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    first = launch_named(uow_factory, R1)
    mine, _ = launches.create(other, R2)

    shown = upload(aha, other, csv_bytes(row(1, launch=R2))).rows[0]
    asked = run(aha, other, csv_bytes(row(1, launch=R2)), [into(R2, mine.id)], ticked(0))
    confirmed = run(
        aha, other, csv_bytes(row(1, launch=R2)), [into(R2, mine.id)], ticked(0, confirm_move=True)
    )

    # It matches by its Aha! ID like any solution, and nothing blocks it as "not yours" (ADR-0011) ...
    assert shown.match in ("update", "unchanged") and shown.blocked_reason is None
    assert (shown.current_launch_id, shown.moves) == (first, True)
    # ... but moving it out of a launch the importer doesn't own is the owner-only rule that stays.
    assert [s.reason for s in asked.skipped] == [f"Moves from {R1}; not confirmed"]
    assert [s.reason for s in confirmed.skipped] == [REASON_CANNOT_MOVE]
    assert stored(uow_factory)["SOL-1"].launch_id == first


def test_a_row_with_too_many_facts_is_skipped_not_fatal(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, settings: Settings, pmm: Actor
) -> None:
    aha = build(uow_factory, catalog, settings, AhaLimits(max_row_facts=3))

    done = run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))

    assert [s.index for s in done.skipped] == [0] and "more facts" in done.skipped[0].reason


def test_ticking_more_rows_than_the_import_limit_is_refused_before_anything_is_written(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    pmm: Actor,
    db_session: Session,
) -> None:
    aha = build(uow_factory, catalog, settings, AhaLimits(max_import_rows=2))
    before = counts(db_session)

    with pytest.raises(InvalidInputError, match="at most 2 rows"):
        run(aha, pmm, csv_bytes(row(1), row(2), row(3)), [new(R1)], ticked(0, 1, 2))

    assert counts(db_session)["solutions"] == before["solutions"] and counts(db_session)["launches"] == 0


@pytest.mark.parametrize(
    "request_args",
    [
        {"rows": [RowChoice(99)]},  # a row the sheet doesn't have
        {"rows": [RowChoice(0), RowChoice(0)]},  # a row twice
        {"groups": [new(R1), new("r1.2027")]},  # one launch name twice, in two spellings
        {"exclude": ["No such column"]},
        {"include_ignored": ["No such column"]},
    ],
)
def test_a_request_that_names_what_the_file_lacks_is_refused(
    aha: AhaImportService, pmm: Actor, request_args: dict[str, Any]
) -> None:
    blob = upload(aha, pmm, csv_bytes(row(1))).blob_key
    base: dict[str, Any] = {"groups": [new(R1)], "rows": ticked(0)}

    with pytest.raises(InvalidInputError):
        aha.launch_import(pmm, LaunchImportRequest(blob, "CSV", **{**base, **request_args}))


def test_an_unknown_sheet_or_someone_elses_upload_is_refused(
    aha: AhaImportService, pmm: Actor, other: Actor
) -> None:
    blob = upload(aha, pmm, csv_bytes(row(1))).blob_key

    with pytest.raises(InvalidInputError, match="no such sheet"):
        aha.launch_import(pmm, LaunchImportRequest(blob, "Nope", [], []))
    with pytest.raises(NotFoundError):  # looks exactly like no upload at all
        aha.launch_import(other, LaunchImportRequest(blob, "CSV", [], []))


# ------------------------------------------------------------------ tiers and moves
def test_a_tier_is_set_only_for_rows_that_ask_for_it_and_have_a_hint(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(row(1, tier="Tier 1"), row(2, tier="Tier 2"), row(3), row(4, tier="Tier 1"))
    rows = [RowChoice(0, apply_tier=True), RowChoice(1), RowChoice(2, apply_tier=True), RowChoice(3)]

    shown = upload(aha, pmm, data).rows
    done = run(aha, pmm, data, [new(R1)], rows)

    assert [r.tier_hint for r in shown] == ["tier_big", "tier_small", None, "tier_big"]
    assert [(t.index, t.tier_key) for t in done.tiers_set] == [
        (0, "tier_big")
    ]  # row 3 asked, but has no hint
    solutions = stored(uow_factory)
    assert {ref: s.tier_key for ref, s in solutions.items()} == {
        "SOL-1": "tier_big",
        "SOL-2": None,
        "SOL-3": None,
        "SOL-4": None,
    }
    assert solutions["SOL-1"].tier_set_by_user_id == pmm.id


def test_a_tier_that_is_already_set_is_not_set_again(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(row(1, tier="Tier 1"))
    run(aha, pmm, data, [new(R1)], ticked(0, apply_tier=True))

    again = run(aha, pmm, data, [into(R1, launch_named(uow_factory, R1))], ticked(0, apply_tier=True))

    assert not again.tiers_set


def test_a_person_who_may_not_set_tiers_imports_the_rows_and_each_tier_is_left_with_a_reason(
    aha: AhaImportService, admin: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    """S36: only the roles that approve the tier decider set a tier, and an administrator who holds none of
    them is not one. The rows still import; the tier is skipped and the answer says why (never an error)."""
    data = csv_bytes(row(1, tier="Tier 1"), row(2, tier="Tier 2"), row(3))
    rows = [RowChoice(0, apply_tier=True), RowChoice(1, apply_tier=True), RowChoice(2, apply_tier=True)]

    done = run(aha, admin, data, [new(R1)], rows)

    assert not done.tiers_set
    assert [(t.index, t.tier_key) for t in done.tiers_not_applied] == [(0, "tier_big"), (1, "tier_small")]
    assert all(
        "Product marketing" in t.reason and "Product manager" in t.reason for t in done.tiers_not_applied
    )
    assert {t.solution_id for t in done.tiers_not_applied} == {
        s.id for s in stored(uow_factory).values() if s.name in ("Solution 1", "Solution 2")
    }
    assert {ref: s.tier_key for ref, s in stored(uow_factory).items()} == {  # all three rows came in
        "SOL-1": None,
        "SOL-2": None,
        "SOL-3": None,
    }


def test_a_row_that_does_not_ask_for_its_tier_is_not_reported_as_refused(
    aha: AhaImportService, admin: Actor
) -> None:
    done = run(aha, admin, csv_bytes(row(1, tier="Tier 1")), [new(R1)], ticked(0))
    assert not done.tiers_not_applied and not done.tiers_set


def test_the_same_import_by_an_approver_of_the_tier_decider_sets_the_tier(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    done = run(aha, pmm, csv_bytes(row(1, tier="Tier 1")), [new(R1)], ticked(0, apply_tier=True))
    assert [t.tier_key for t in done.tiers_set] == ["tier_big"] and not done.tiers_not_applied
    assert stored(uow_factory)["SOL-1"].tier_key == "tier_big"


def test_a_row_whose_solution_is_in_another_launch_is_a_move_that_needs_confirmation(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    r1 = launch_named(uow_factory, R1)
    moved = csv_bytes(row(1, launch=R2))

    shown = upload(aha, pmm, moved).rows[0]
    refused = run(aha, pmm, moved, [new(R2)], ticked(0))

    assert (shown.moves, shown.current_launch_id, shown.current_launch_name) == (True, r1, R1)
    assert [s.reason for s in refused.skipped] == [f"Moves from {R1}; not confirmed"]
    assert stored(uow_factory)["SOL-1"].launch_id == r1

    # The unconfirmed attempt created the launch (it is the same transaction as the skip, which is no error).
    confirmed = run(aha, pmm, moved, [into(R2, launch_named(uow_factory, R2))], ticked(0, confirm_move=True))

    (move,) = confirmed.solutions_moved
    assert (move.from_launch_id, move.to_launch_id) == (r1, launch_named(uow_factory, R2))
    assert stored(uow_factory)["SOL-1"].launch_id == launch_named(uow_factory, R2)
    assert not confirmed.skipped


def test_a_move_is_audited_as_a_move(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, db_session: Session
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    moved = csv_bytes(row(1, launch=R2))

    run(aha, pmm, moved, [new(R2)], ticked(0, confirm_move=True))

    solution = stored(uow_factory)["SOL-1"]
    actions = db_session.scalars(
        select(AuditEvent.action).where(AuditEvent.entity_id == solution.id).order_by(AuditEvent.occurred_at)
    ).all()
    assert "solution.moved" in actions and actions.count("solution.created") == 1


def test_a_move_needs_an_owner_of_both_launches_and_is_skipped_not_fatal(
    aha: AhaImportService, pmm: Actor, other: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    r1 = launch_named(uow_factory, R1)
    launches.add_member(pmm, r1, other.id, "member")  # a member, not an owner
    target, _ = launches.create(other, R2)

    done = run(aha, other, csv_bytes(row(1, launch=R2)), [into(R2, target.id)], ticked(0, confirm_move=True))

    assert [s.reason for s in done.skipped] == [REASON_CANNOT_MOVE]
    assert stored(uow_factory)["SOL-1"].launch_id == r1


def test_a_solution_in_no_launch_that_a_row_places_in_one_is_a_confirmed_move(
    aha: AhaImportService, pmm: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    with uow_factory() as uow:  # a solution made by hand, then linked to the row (below)
        made = uow.solutions.create("By hand", None, pmm.id, at=datetime.now(UTC))
    launch, _ = launches.create(pmm, R1)
    data = csv_bytes(row(1))

    unconfirmed = run(aha, pmm, data, [into(R1, launch.id)], [RowChoice(0, link_to_solution_id=made.id)])
    confirmed = run(
        aha, pmm, data, [into(R1, launch.id)], [RowChoice(0, link_to_solution_id=made.id, confirm_move=True)]
    )

    assert [s.reason for s in unconfirmed.skipped] == ["Moves from no launch; not confirmed"]
    (update,) = confirmed.solutions_updated
    assert update.linked and update.solution_id == made.id
    assert confirmed.solutions_moved[0].from_launch_id is None


# ------------------------------------------------------------------ linking a solution made by hand
def test_a_solution_made_by_hand_is_linked_only_by_an_explicit_audited_choice(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, db_session: Session
) -> None:
    with uow_factory() as uow:
        made = uow.solutions.create("By hand", None, pmm.id, at=datetime.now(UTC))
    data = csv_bytes(row(1, name="By hand"))  # the same name: never a reason to match

    plain = run(aha, pmm, data, [new(R1)], ticked(0))
    assert (
        plain.solutions_created
        and len(stored(uow_factory)) == 1
        and stored(uow_factory)["SOL-1"].id != made.id
    )

    with uow_factory() as uow:
        other_made = uow.solutions.create("Another", None, pmm.id, at=datetime.now(UTC))
    linked = run(
        aha,
        pmm,
        csv_bytes(row(2)),
        [into(R1, launch_named(uow_factory, R1))],
        [RowChoice(0, link_to_solution_id=other_made.id, confirm_move=True)],
    )

    assert linked.solutions_updated[0].linked and not linked.solutions_created
    assert stored(uow_factory)["SOL-2"].id == other_made.id
    actions = db_session.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == other_made.id)).all()
    assert "solution.aha_linked" in actions


def test_a_solution_that_already_has_aha_ids_cannot_be_linked_again(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    taken = stored(uow_factory)["SOL-1"]

    done = run(
        aha,
        pmm,
        csv_bytes(row(2)),
        [into(R1, launch_named(uow_factory, R1))],
        [RowChoice(0, link_to_solution_id=taken.id)],
    )

    assert [s.index for s in done.skipped] == [0] and not done.solutions_updated
    assert stored(uow_factory)["SOL-1"].aha_solution_id == "7001"


# ------------------------------------------------------------------ aliases
def test_saving_an_alias_makes_the_next_import_map_that_value_by_itself(
    aha: AhaImportService, pmm: Actor, launches: LaunchService
) -> None:
    launch, _ = launches.create(pmm, R1)
    data = csv_bytes(row(1, launch="R1 2027"))

    run(aha, pmm, data, [into("R1 2027", launch.id, alias=True)], ticked(0))

    (group,) = upload(aha, pmm, data).groups
    assert (group.match.kind, group.match.launch_id) == ("alias", launch.id)
    assert group.default_target == GroupTarget("launch", launch_id=launch.id)
    assert [a.aha_value for a in launches.get(pmm, launch.id).aliases] == ["R1 2027"]


def test_saving_an_alias_needs_an_owner_and_then_nothing_is_written(
    aha: AhaImportService, pmm: Actor, other: Actor, launches: LaunchService, db_session: Session
) -> None:
    launch, _ = launches.create(pmm, R1)
    launches.add_member(pmm, launch.id, other.id, "member")
    before = counts(db_session)["solutions"]

    with pytest.raises(NotPermittedError):
        run(
            aha,
            other,
            csv_bytes(row(1, launch="R1 2027")),
            [into("R1 2027", launch.id, alias=True)],
            ticked(0),
        )

    assert counts(db_session)["solutions"] == before


def test_a_new_launch_can_keep_the_spelling_it_came_from_as_an_alias(
    aha: AhaImportService, pmm: Actor, launches: LaunchService, uow_factory: UnitOfWorkFactory
) -> None:
    group = GroupChoice("r1 2027", GroupTarget("create", name=R1), save_alias=True)

    run(aha, pmm, csv_bytes(row(1, launch="r1 2027")), [group], ticked(0))

    launch_id = launch_named(uow_factory, R1)
    assert [a.aha_value for a in launches.get(pmm, launch_id).aliases] == ["r1 2027"]


# ------------------------------------------------------------------ one transaction
def test_a_failure_in_row_nine_leaves_nothing_written(
    aha: AhaImportService,
    pmm: Actor,
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
) -> None:
    rows = [row(n, launch=R1 if n <= 6 else R2) for n in range(1, 12)]  # 11 rows across 2 launches
    data = csv_bytes(*rows)
    blob = upload(aha, pmm, data).blob_key  # the upload (and its event) is its own earlier transaction
    before = counts(db_session)
    real = AhaImportService._write_facts  # pyright: ignore[reportPrivateUsage]
    calls = {"n": 0}

    def boom(self: AhaImportService, *args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 9:
            raise RuntimeError("row 9 fails")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(AhaImportService, "_write_facts", boom)

    with pytest.raises(RuntimeError, match="row 9"):
        aha.launch_import(pmm, LaunchImportRequest(blob, "CSV", [new(R1), new(R2)], ticked(*range(11))))

    assert calls["n"] == 9
    assert counts(db_session) == before  # no launch, no solution, no fact, no event


def test_eleven_rows_across_two_launches_import_in_one_go(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(*[row(n, launch=R1 if n <= 6 else R2) for n in range(1, 12)])

    done = run(aha, pmm, data, [new(R1), new(R2)], ticked(*range(11)))

    assert (len(done.launches_created), len(done.solutions_created)) == (2, 11)
    per_launch = [s.launch_id for s in stored(uow_factory).values()]
    assert (
        per_launch.count(launch_named(uow_factory, R1)),
        per_launch.count(launch_named(uow_factory, R2)),
    ) == (6, 5)


# ------------------------------------------------------------------ invariants
def test_no_import_queues_a_job_or_asks_a_model(
    aha: AhaImportService, pmm: Actor, db_session: Session
) -> None:
    data = csv_bytes(*[row(n, tier="Tier 1") for n in range(1, 4)])

    run(aha, pmm, data, [new(R1)], ticked(0, 1, 2, apply_tier=True))
    run(
        aha,
        pmm,
        csv_bytes(row(1, text="Edited"), row(2, launch=R2)),
        [new(R2)],
        ticked(0, 1, confirm_move=True),
    )

    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(Job)) == 0
    assert db_session.scalar(select(func.count()).select_from(LlmCall)) == 0


def test_the_audit_trail_names_who_and_holds_counts_never_a_cells_text(
    aha: AhaImportService, pmm: Actor, db_session: Session
) -> None:
    data = csv_bytes(row(1, tier="Tier 1", text="Secret sentence"), row(2, launch="Parking lot"))

    run(aha, pmm, data, [new(R1), skip("Parking lot")], ticked(0, 1, apply_tier=True))

    db_session.expire_all()
    events = db_session.scalars(select(AuditEvent).order_by(AuditEvent.occurred_at)).all()
    import_event = next(e for e in events if e.action == "import.launch_rows")
    assert import_event.actor_user_id == pmm.id
    assert import_event.details == {
        "blob_key": import_event.details["blob_key"],
        "sheet": "CSV",
        "import_id": import_event.details["import_id"],
        "launches_created": 1,
        "solutions_created": 1,
        "solutions_updated": 0,
        "solutions_unchanged": 0,
        "solutions_moved": 0,
        "tiers_set": 1,
        "skipped": 1,
    }
    assert {"launch.created", "solution.created", "solution.tier_set", "import.aha_row_imported"} <= {
        e.action for e in events
    }
    assert "Secret sentence" not in json.dumps([e.details for e in events])
    assert all(e.actor_user_id in (pmm.id, None) for e in events)


def test_a_failed_audit_event_rolls_the_whole_import_back(
    aha: AhaImportService,
    pmm: Actor,
    audit_fails: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    db_session: Session,
) -> None:
    blob = upload(aha, pmm, csv_bytes(row(1))).blob_key
    failing = build(audit_fails, catalog, settings)
    before = counts(db_session)

    with pytest.raises(RuntimeError, match="audit failed"):
        failing.launch_import(pmm, LaunchImportRequest(blob, "CSV", [new(R1)], ticked(0)))

    assert counts(db_session) == before


# ------------------------------------------------------------------ the single-row import, same rule
def test_a_single_row_import_updates_the_solution_with_the_same_aha_id(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    known = stored(uow_factory)["SOL-1"]
    edited = csv_bytes(row(1, text="Edited"))
    blob = upload(aha, pmm, edited).blob_key

    result = aha.import_row(pmm, blob, "CSV", 0)

    assert (result.solution_id, result.created_solution) == (known.id, False)
    assert "F:aha.description" in result.changed and not result.reference_changed
    assert len(stored(uow_factory)) == 1  # not a second solution


def test_a_single_row_import_creates_a_solution_that_holds_the_ids(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(row(1))).blob_key

    result = aha.import_row(pmm, blob, "CSV", 0)

    solution = stored(uow_factory)["SOL-1"]
    assert (
        result.created_solution and solution.id == result.solution_id and solution.aha_solution_id == "7001"
    )
    assert solution.launch_id is None  # one row on its own is not placed in a launch


def test_a_single_row_import_links_a_legacy_solution_that_has_no_ids(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, db_session: Session
) -> None:
    with uow_factory() as uow:
        legacy = uow.solutions.create("Legacy", None, pmm.id, at=datetime.now(UTC))
    blob = upload(aha, pmm, csv_bytes(row(1))).blob_key

    result = aha.import_row(pmm, blob, "CSV", 0, solution_id=legacy.id)

    assert (result.solution_id, result.created_solution, result.linked) == (legacy.id, False, True)
    assert stored(uow_factory)["SOL-1"].id == legacy.id
    actions = db_session.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == legacy.id)).all()
    assert "solution.aha_linked" in actions


def test_a_single_row_import_refuses_a_solution_that_is_another_aha_record(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1), row(2)), [new(R1)], ticked(0, 1))
    one = stored(uow_factory)["SOL-1"]
    blob = upload(aha, pmm, csv_bytes(row(2))).blob_key

    with pytest.raises(ConflictError, match="different Aha! solution"):
        aha.import_row(pmm, blob, "CSV", 0, solution_id=one.id)


def test_a_single_row_import_refuses_ids_that_belong_to_two_solutions(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1), row(2)), [new(R1)], ticked(0, 1))
    blob = upload(aha, pmm, csv_bytes(row(1, ref="SOL-2"))).blob_key

    with pytest.raises(ConflictError):
        aha.import_row(pmm, blob, "CSV", 0)


def test_a_single_row_import_needs_both_identifiers_in_the_row(aha: AhaImportService, pmm: Actor) -> None:
    blob = upload(aha, pmm, csv_bytes([*row(1)[:2], "", "SOL-1", "x", ""], row(2))).blob_key

    with pytest.raises(InvalidInputError, match="no Solution ID"):
        aha.import_row(pmm, blob, "CSV", 0)
    assert aha.import_row(pmm, blob, "CSV", 1).created_solution


def test_a_single_row_import_updates_a_solution_in_a_launch_whoever_is_on_its_team(
    aha: AhaImportService, pmm: Actor, other: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    blob = upload(aha, other, csv_bytes(row(1, text="Edited"))).blob_key

    imported = aha.import_row(other, blob, "CSV", 0)

    assert imported.solution_id == stored(uow_factory)["SOL-1"].id


def test_the_single_row_preview_picks_the_sheet_that_has_the_identifiers(
    aha: AhaImportService, pmm: Actor, make_xlsx: Any
) -> None:
    book = make_xlsx(
        {
            "Releases": [["Release name", "Date"], ["R1.2027", "2027-01-01"]],
            "Solutions": [HEADERS, row(1)],
        }
    )

    preview = aha.preview(pmm, "book.xlsx", book)

    assert preview.selected is not None and preview.selected.sheet == "Solutions"
    assert {s.name: s.missing_required for s in preview.sheets} == {
        "Releases": ("Solution ID", "Solution reference #"),
        "Solutions": (),
    }
    with pytest.raises(MissingColumnsError):  # asking for the other sheet by name is refused
        aha.preview(pmm, "book.xlsx", book, sheet="Releases")
