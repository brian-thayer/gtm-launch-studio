"""Import records, per-import change reports and fact retirement (S17c, ADR-0010) on a migrated database.

The rules under test: a re-imported row retires the Aha! facts it no longer carries (a cell that grew or
shrank, a column that went, a cell that was emptied) and keeps their history; only a column the import covers
is retired, never a note, a document or a column left out on purpose; every import that changes anything is a
record that ties each fact version it wrote to the person and the file; the change report lists exactly what
changed, with the old and new values; an import that changes nothing writes nothing; and, since every launch
is open (ADR-0011), a person off the launch's team reads it like anyone else.
"""

import csv
import io
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.aha import LocalAhaTableReader
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.storage import LocalBlobStore
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.aha import AhaImport, AhaImportSolution
from gtm_studio.db.models.identity import User
from gtm_studio.db.models.solution import ContextSource, Fact, FactVersion
from gtm_studio.domain.aha import AhaColumnsConfig, AhaLimits, Concept, RowField
from gtm_studio.domain.aha_launch import (
    GroupChoice,
    GroupTarget,
    LaunchImported,
    LaunchImportRequest,
    RowChoice,
)
from gtm_studio.domain.changes import SolutionChanges
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import FactView
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.imports import ImportService
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT, Settings

FIXTURES = Path(__file__).parent.parent / "fixtures" / "aha"
ADMIN_ID = "00000000-0000-4000-8000-000000000001"
PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"
NAMING = load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml")
CONFIG = AhaColumnsConfig(
    row_name_aliases=("Solution name",),
    concepts=(Concept("facts.tier", ("Launch tier",)),),
    ignore_patterns=(r"(?:.* )?comments?",),
    record_prefixes=("solution",),
    tier_context_key="facts.tier",
    solution_id=RowField(("Solution ID",), required=True),
    solution_reference=RowField(("Solution reference #",), required=True),
    launch_name=RowField(("Product launch name",)),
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


# ------------------------------------------------------------------ helpers
def csv_bytes(*rows: list[str], headers: list[str] = HEADERS) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return out.getvalue().encode()


def row(
    n: int, launch: str = R1, *, text: str = "About it", tier: str = "Tier 1", name: str | None = None
) -> list[str]:
    """Row ``n``: Solution ID ``700n``, reference ``SOL-n``."""
    return [name or f"Solution {n}", launch, str(7000 + n), f"SOL-{n}", text, tier]


def new(name: str) -> GroupChoice:
    return GroupChoice(name, GroupTarget("create", name=name))


def into(value: str, launch_id: str) -> GroupChoice:
    return GroupChoice(value, GroupTarget("launch", launch_id=launch_id))


def ticked(*indexes: int, confirm_move: bool = False) -> list[RowChoice]:
    return [RowChoice(i, confirm_move=confirm_move) for i in indexes]


def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def admin(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, ADMIN_ID)


@pytest.fixture
def stranger(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PRODUCT_ID)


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


def _ticks() -> Iterator[datetime]:
    moment = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    while True:
        yield moment
        moment += timedelta(seconds=1)


def build(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    *,
    limits: AhaLimits | None = None,
    config: AhaColumnsConfig = CONFIG,
    clock: Callable[[], datetime] | None = None,
) -> AhaImportService:
    limits = limits or AhaLimits()
    ticks = _ticks()
    return AhaImportService(
        uow_factory,
        catalog,
        config,
        naming=NAMING,
        blobs=LocalBlobStore(settings.storage_dir / "blobs"),
        reader=LocalAhaTableReader(limits),
        limits=limits,
        clock=clock or (lambda: next(ticks)),
    )


@pytest.fixture
def aha(uow_factory: UnitOfWorkFactory, catalog: CatalogService, settings: Settings) -> AhaImportService:
    return build(uow_factory, catalog, settings)


@pytest.fixture
def imports(uow_factory: UnitOfWorkFactory) -> ImportService:
    return ImportService(uow_factory)


def run(
    aha: AhaImportService,
    actor: Actor,
    data: bytes,
    groups: list[GroupChoice],
    rows: list[RowChoice],
    *,
    name: str = "export.csv",
    sheet: str = "CSV",
    **options: Any,
) -> LaunchImported:
    blob = aha.launch_preview(actor, name, data, sheet=sheet).blob_key
    return aha.launch_import(actor, LaunchImportRequest(blob, sheet, groups, rows, **options))


def current(uow_factory: UnitOfWorkFactory, solution_id: str) -> dict[str, FactView]:
    with uow_factory() as uow:
        return {f.keypath: f for f in uow.context.current_facts(solution_id)}


def solution_by_ref(uow_factory: UnitOfWorkFactory, reference: str) -> str:
    with uow_factory() as uow:
        return next(s.id for s in uow.solutions.list_all() if s.aha_reference == reference)


def launch_named(uow_factory: UnitOfWorkFactory, name: str) -> str:
    with uow_factory() as uow:
        return next(launch.id for launch in uow.launches.list_all() if launch.name == name)


def versions(db_session: Session, solution_id: str, keypath: str) -> list[tuple[int, bool, str]]:
    """Every version of one fact, oldest first: ``(version, retired, value)``. History is never deleted."""
    db_session.expire_all()
    return [
        (v.version, v.retired, v.value)
        for v in db_session.scalars(
            select(FactVersion)
            .join(Fact, Fact.id == FactVersion.fact_id)
            .where(Fact.solution_id == solution_id, Fact.keypath == keypath)
            .order_by(FactVersion.version)
        )
    ]


def count(db_session: Session, model: Any) -> int:
    db_session.expire_all()
    return db_session.scalar(select(func.count()).select_from(model)) or 0


def by_ref(report: list[SolutionChanges]) -> dict[str, SolutionChanges]:
    return {r.aha_reference: r for r in report if r.aha_reference}


# ------------------------------------------------------------------ retirement: a cell that grows or shrinks
def test_a_cell_that_grows_into_pieces_and_shrinks_back_leaves_exactly_the_current_ones(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    pmm: Actor,
    db_session: Session,
) -> None:
    aha = build(uow_factory, catalog, settings, limits=AhaLimits(chunk_chars=200))
    short = "A short description."
    long = "\n\n".join(f"Paragraph {n}: " + "word " * 25 for n in range(3))
    first = run(aha, pmm, csv_bytes(row(1, text=short)), [new(R1)], ticked(0))
    solution_id = first.solutions_created[0].solution_id
    launch_id = first.launches_created[0].launch_id

    def description_keys() -> list[str]:
        return sorted(k for k in current(uow_factory, solution_id) if k.startswith("aha.description"))

    assert description_keys() == ["aha.description"]

    run(aha, pmm, csv_bytes(row(1, text=long)), [into(R1, launch_id)], ticked(0))
    assert description_keys() == ["aha.description.1", "aha.description.2", "aha.description.3"]

    run(aha, pmm, csv_bytes(row(1, text=short)), [into(R1, launch_id)], ticked(0))
    assert description_keys() == ["aha.description"]
    # Nothing was deleted: the whole cell fact has its value, then a tombstone, then its value again.
    assert versions(db_session, solution_id, "aha.description") == [
        (1, False, short),
        (2, True, ""),
        (3, False, short),
    ]
    assert [r for _, r, _ in versions(db_session, solution_id, "aha.description.2")] == [False, True]


# ------------------------------------------------------------------ retirement: a column that disappears
def test_a_column_that_disappears_is_retired_but_its_history_and_older_snapshots_stay(
    aha: AhaImportService,
    pmm: Actor,
    uow_factory: UnitOfWorkFactory,
    db_session: Session,
) -> None:
    first = run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    solution_id = first.solutions_created[0].solution_id
    launch_id = first.launches_created[0].launch_id
    context = ContextService(uow_factory)
    before = context.build_snapshot(pmm, solution_id)
    assert "aha.launch_tier" in {f.keypath for f in before.facts}

    second = run(aha, pmm, csv_bytes(row(1)[:-1], headers=HEADERS[:-1]), [into(R1, launch_id)], ticked(0))

    assert second.import_id is not None
    assert "aha.launch_tier" not in current(uow_factory, solution_id)
    after = context.build_snapshot(pmm, solution_id)
    assert "aha.launch_tier" not in {f.keypath for f in after.facts}  # gone from new snapshots
    assert after.snapshot.id != before.snapshot.id
    with uow_factory() as uow:  # an older snapshot keeps what it froze
        frozen = {f.keypath for f in uow.context.snapshot_facts(before.snapshot.id)}
    assert "aha.launch_tier" in frozen
    assert versions(db_session, solution_id, "aha.launch_tier") == [(1, False, "Tier 1"), (2, True, "")]


def test_a_cell_that_is_emptied_is_retired_and_a_value_that_comes_back_is_a_new_version(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, db_session: Session
) -> None:
    first = run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    solution_id = first.solutions_created[0].solution_id
    launch_id = first.launches_created[0].launch_id

    run(aha, pmm, csv_bytes(row(1, tier="")), [into(R1, launch_id)], ticked(0))
    assert "aha.launch_tier" not in current(uow_factory, solution_id)

    run(aha, pmm, csv_bytes(row(1, tier="Tier 2")), [into(R1, launch_id)], ticked(0))
    assert current(uow_factory, solution_id)["aha.launch_tier"].value == "Tier 2"
    assert versions(db_session, solution_id, "aha.launch_tier") == [
        (1, False, "Tier 1"),
        (2, True, ""),
        (3, False, "Tier 2"),
    ]


def test_an_import_never_retires_a_note_or_a_column_it_leaves_out_on_purpose(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    first = run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    solution_id = first.solutions_created[0].solution_id
    launch_id = first.launches_created[0].launch_id
    ContextService(uow_factory).add_note(pmm, solution_id, "Ask legal before launch.")
    emptied = row(1, text="")

    run(aha, pmm, csv_bytes(emptied), [into(R1, launch_id)], ticked(0), exclude=["Launch tier"])

    facts = current(uow_factory, solution_id)
    assert "aha.description" not in facts  # the cell was emptied: gone
    assert facts["aha.launch_tier"].value == "Tier 1"  # excluded this time: the file didn't say it is gone
    assert [f.value for k, f in facts.items() if k.startswith("note.")] == ["Ask legal before launch."]


# ------------------------------------------------------------------ the record ties versions to the import
def test_every_fact_version_an_import_wrote_is_traced_to_its_import_and_the_person(
    aha: AhaImportService,
    pmm: Actor,
    admin: Actor,
    uow_factory: UnitOfWorkFactory,
    db_session: Session,
) -> None:
    first = run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0), name="first.csv")
    launch_id = first.launches_created[0].launch_id
    second = run(
        aha, admin, csv_bytes(row(1, text="Changed", tier="")), [into(R1, launch_id)], ticked(0), name="b.csv"
    )

    db_session.expire_all()
    rows = db_session.execute(
        select(FactVersion.version, FactVersion.retired, AhaImport.id, AhaImport.imported_by_user_id)
        .join(ContextSource, ContextSource.id == FactVersion.source_id)
        .join(AhaImport, AhaImport.id == ContextSource.import_id)
        .join(Fact, Fact.id == FactVersion.fact_id)
        .where(Fact.keypath.in_(["aha.description", "aha.launch_tier"]))
    ).all()
    traced = {(version, retired): (import_id, user) for version, retired, import_id, user in rows}
    assert traced[(1, False)] == (first.import_id, pmm.id)  # the first import wrote version 1 of both
    assert traced[(2, False)] == (second.import_id, admin.id)  # the description changed
    assert traced[(2, True)] == (second.import_id, admin.id)  # and the tier was retired
    assert len(rows) == 4
    # Nothing was written without an import record: every aha_file source has one.
    assert (
        db_session.scalar(
            select(func.count()).select_from(ContextSource).where(ContextSource.import_id.is_(None))
        )
        == 0
    )


def test_a_single_row_import_is_a_record_too_and_reports_what_it_retired(
    aha: AhaImportService, pmm: Actor, imports: ImportService
) -> None:
    blob = aha.preview(pmm, "one.csv", csv_bytes(row(1))).blob_key
    first = aha.import_row(pmm, blob, "CSV", 0)
    later = aha.preview(pmm, "two.csv", csv_bytes(row(1)[:-1], headers=HEADERS[:-1])).blob_key

    second = aha.import_row(pmm, later, "CSV", 0)

    assert first.import_id is not None and second.import_id is not None
    assert second.import_id != first.import_id
    assert second.retired == ("F:aha.launch_tier",)
    assert second.solution_id == first.solution_id
    report = imports.changes(pmm, second.import_id)
    assert [(r.outcome, [(c.kind, c.keypath) for c in r.facts]) for r in report] == [
        ("updated", [("retired", "aha.launch_tier")])
    ]


# ------------------------------------------------------------------ the change report
def solutions_sheet() -> list[list[Any]]:
    """The fixture's Solutions sheet as rows, header first."""
    book = openpyxl.load_workbook(FIXTURES / "multi_sheet.xlsx", data_only=True)
    return [list(r) for r in book["Solutions"].iter_rows(values_only=True)]


def product_lines() -> list[str]:
    """The distinct launch names the fixture's rows carry, in file order (read from the file, not typed)."""
    rows = solutions_sheet()
    where = rows[0].index("Product line")
    return list(dict.fromkeys(row[where] for row in rows[1:] if row[where]))


def edited_export(make_xlsx: Callable[..., bytes]) -> tuple[bytes, dict[str, Any]]:
    """The next export of ``multi_sheet.xlsx``'s Solutions sheet: three cells edited, the Known limitations
    column gone and one new row. Returns the file and what a report must say about it."""
    rows = solutions_sheet()
    column = {str(header): i for i, header in enumerate(rows[0])}
    reference = {i: rows[i][column["Solution reference #"]] for i in range(1, len(rows))}
    edits: dict[tuple[str, str], tuple[str, str]] = {}
    for i, header, text in [
        (1, "Description", "A rewritten description of the proactive outreach solution."),
        (2, "Pricing notes", "Included in the standard and enterprise bundles"),
        (3, "Regions", "Global, excluding the EU"),
    ]:
        edits[(reference[i], "aha." + header.lower().replace(" ", "_"))] = (rows[i][column[header]], text)
        rows[i][column[header]] = text
    gone = column["Known limitations"]
    limits = {reference[i]: rows[i][gone] for i in range(1, len(rows)) if rows[i][gone]}
    next_rows = [[value for j, value in enumerate(r) if j != gone] for r in rows]
    new_row = {
        "Reference #": "CCAAS-E-106",
        "Name": "Smart Callbacks",
        "Product line": product_lines()[0],
        "Description": "Customers book a callback instead of waiting.",
        "Solution ID": "7999999999999999999",
        "Solution reference #": "CCAAS-E-106",
    }
    next_rows.append([new_row.get(str(header)) for header in next_rows[0]])
    return make_xlsx({"Solutions": next_rows}), {"edits": edits, "limits": limits}


def test_the_change_report_of_a_re_import_lists_exactly_what_changed_with_old_and_new_values(
    aha: AhaImportService,
    pmm: Actor,
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    imports: ImportService,
    db_session: Session,
    make_xlsx: Callable[..., bytes],
) -> None:
    config = AhaColumnsConfig(
        row_name_aliases=("Name",),
        solution_id=RowField(("Solution ID",), required=True),
        solution_reference=RowField(("Solution reference #",), required=True),
        launch_name=RowField(("Product line",)),
    )
    aha = build(uow_factory, catalog, settings, config=config)
    original = (FIXTURES / "multi_sheet.xlsx").read_bytes()
    groups = [new(line) for line in product_lines()]
    first = run(aha, pmm, original, groups, ticked(*range(11)), name="solutions.xlsx", sheet="Solutions")
    assert len(first.solutions_created) == 11
    placed = [into(g.aha_value, launch_named(uow_factory, g.aha_value)) for g in groups]
    sources_before = count(db_session, ContextSource)
    next_export, expected = edited_export(make_xlsx)

    second = run(
        aha, pmm, next_export, placed, ticked(*range(12)), name="solutions-2.xlsx", sheet="Solutions"
    )

    assert second.import_id is not None
    assert len(second.solutions_created) == 1
    report = by_ref(imports.changes(pmm, second.import_id))
    changes = {
        (ref, c.keypath): c for ref, found in report.items() for c in found.facts if c.kind == "changed"
    }
    assert {key: (c.old, c.new) for key, c in changes.items()} == expected["edits"]
    assert all(0.0 < c.change_ratio < 1.0 for c in changes.values())
    retired = {
        (ref, c.keypath): c.old for ref, found in report.items() for c in found.facts if c.kind == "retired"
    }
    assert retired == {(ref, "aha.known_limitations"): old for ref, old in expected["limits"].items()}
    assert len(retired) == 10  # every row but the one that had no limits
    added = {ref: found.facts for ref, found in report.items() if any(c.kind == "added" for c in found.facts)}
    assert set(added) == {"CCAAS-E-106"}  # only the new row's facts are new
    assert all(c.kind == "added" and c.old is None and c.new for c in added["CCAAS-E-106"])
    assert {k: v.outcome for k, v in report.items() if v.outcome != "updated"} == {
        "CCAAS-E-106": "created",
        "UCAAS-E-203": "unchanged",
    }
    assert report["UCAAS-E-203"].facts == ()
    assert len([r for r in report.values() if r.outcome == "updated"]) == 10
    # Each launch's history counts only its own solutions, and together they are the whole import.
    summaries = [
        imports.list_for_launch(pmm, launch_named(uow_factory, g.aha_value))[0].summary for g in groups
    ]
    assert (sum(s.solutions_created for s in summaries), sum(s.solutions_updated for s in summaries)) == (
        1,
        10,
    )
    assert (sum(s.solutions_unchanged for s in summaries), sum(s.facts_changed for s in summaries)) == (1, 3)
    assert sum(s.facts_retired for s in summaries) == 10
    # The solution that had nothing to change got no source and no fact version of its own.
    unchanged_id = solution_by_ref(uow_factory, "UCAAS-E-203")
    assert {f.version for f in current(uow_factory, unchanged_id).values()} == {1}
    assert count(db_session, ContextSource) == sources_before + 10 + 1  # ten updated, one created


def test_an_import_that_changes_nothing_writes_no_record_no_source_and_no_version(
    aha: AhaImportService,
    pmm: Actor,
    uow_factory: UnitOfWorkFactory,
    imports: ImportService,
    db_session: Session,
) -> None:
    data = csv_bytes(row(1), row(2))
    first = run(aha, pmm, data, [new(R1)], ticked(0, 1))
    launch_id = first.launches_created[0].launch_id
    before = (
        count(db_session, ContextSource),
        count(db_session, FactVersion),
        count(db_session, AhaImport),
        count(db_session, AhaImportSolution),
    )

    again = run(aha, pmm, data, [into(R1, launch_id)], ticked(0, 1))

    assert again.import_id is None
    assert [u.unchanged for u in again.solutions_updated] == [True, True]
    assert (
        count(db_session, ContextSource),
        count(db_session, FactVersion),
        count(db_session, AhaImport),
        count(db_session, AhaImportSolution),
    ) == before
    assert [i.id for i in imports.list_for_launch(pmm, launch_id)] == [first.import_id]


def test_a_solution_an_import_leaves_alone_is_unchanged_in_that_imports_report(
    aha: AhaImportService, pmm: Actor, imports: ImportService, uow_factory: UnitOfWorkFactory
) -> None:
    first = run(aha, pmm, csv_bytes(row(1), row(2)), [new(R1)], ticked(0, 1))
    launch_id = first.launches_created[0].launch_id

    second = run(aha, pmm, csv_bytes(row(1, text="Rewritten"), row(2)), [into(R1, launch_id)], ticked(0, 1))

    assert second.import_id is not None
    report = {r.aha_reference: r for r in imports.changes(pmm, second.import_id, launch_id)}
    assert report["SOL-1"].outcome == "updated"
    assert [(c.kind, c.old, c.new) for c in report["SOL-1"].facts] == [("changed", "About it", "Rewritten")]
    assert report["SOL-2"].outcome == "unchanged" and report["SOL-2"].facts == ()
    listed = imports.list_for_launch(pmm, launch_id)
    assert [i.id for i in listed] == [second.import_id, first.import_id]  # newest first
    assert (listed[0].filename, listed[0].sheet, listed[0].imported_by_user_id) == (
        "export.csv",
        "CSV",
        pmm.id,
    )
    assert listed[0].imported_by_name == pmm.display_name


# ------------------------------------------------------------------ the report says what the writer did
def test_after_a_source_is_removed_the_report_names_the_value_people_saw_not_the_hidden_one(
    aha: AhaImportService, pmm: Actor, imports: ImportService, uow_factory: UnitOfWorkFactory
) -> None:
    first = run(aha, pmm, csv_bytes(row(1, text="A")), [new(R1)], ticked(0))
    solution_id = first.solutions_created[0].solution_id
    launch_id = first.launches_created[0].launch_id
    run(aha, pmm, csv_bytes(row(1, text="B")), [into(R1, launch_id)], ticked(0))
    hidden = current(uow_factory, solution_id)["aha.description"].source.id  # version 2, "B"
    ContextService(uow_factory).remove_source(pmm, solution_id, hidden)
    assert current(uow_factory, solution_id)["aha.description"].value == "A"  # what people see again

    third = run(aha, pmm, csv_bytes(row(1, text="C")), [into(R1, launch_id)], ticked(0))

    [report] = imports.changes(pmm, third.import_id or "", launch_id)
    [change] = report.facts
    assert (change.keypath, change.kind, change.old, change.new) == ("aha.description", "changed", "A", "C")
    assert imports.list_for_launch(pmm, launch_id)[0].summary.facts_changed == 1


def test_a_value_supplied_again_after_its_source_was_removed_is_added_in_the_report_and_the_counts(
    aha: AhaImportService, pmm: Actor, imports: ImportService, uow_factory: UnitOfWorkFactory
) -> None:
    first = run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    solution_id = first.solutions_created[0].solution_id
    launch_id = first.launches_created[0].launch_id
    only_source = current(uow_factory, solution_id)["aha.description"].source.id
    ContextService(uow_factory).remove_source(pmm, solution_id, only_source)
    assert current(uow_factory, solution_id) == {}

    again = run(aha, pmm, csv_bytes(row(1)), [into(R1, launch_id)], ticked(0))

    [report] = imports.changes(pmm, again.import_id or "", launch_id)
    assert report.outcome == "updated" and report.facts
    assert {c.kind for c in report.facts} == {"added"}  # not "changed, old equal to new"
    assert all(c.old is None and c.change_ratio == 1.0 for c in report.facts)
    summary = imports.list_for_launch(pmm, launch_id)[0].summary
    assert (summary.facts_added, summary.facts_changed) == (len(report.facts), 0)


def test_two_imports_in_one_clock_tick_are_still_newest_first(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    pmm: Actor,
    imports: ImportService,
) -> None:
    tick = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
    aha = build(uow_factory, catalog, settings, clock=lambda: tick)
    first = run(aha, pmm, csv_bytes(row(1, text="A")), [new(R1)], ticked(0))
    launch_id = first.launches_created[0].launch_id
    second = run(aha, pmm, csv_bytes(row(1, text="B")), [into(R1, launch_id)], ticked(0))
    third = run(aha, pmm, csv_bytes(row(1, text="C")), [into(R1, launch_id)], ticked(0))

    listed = imports.list_for_launch(pmm, launch_id)

    assert [i.id for i in listed] == [third.import_id, second.import_id, first.import_id]
    assert listed[0].at > listed[1].at > listed[2].at


# ------------------------------------------------------------------ the latest import behind a solution
def test_the_last_import_of_a_solution_says_whether_it_wrote_a_fact(
    aha: AhaImportService, pmm: Actor, imports: ImportService, uow_factory: UnitOfWorkFactory
) -> None:
    first = run(aha, pmm, csv_bytes(row(1), row(2)), [new(R1)], ticked(0, 1))
    launch_id = first.launches_created[0].launch_id
    a, b = (solution_by_ref(uow_factory, ref) for ref in ("SOL-1", "SOL-2"))
    assert {k: v.changed for k, v in imports.last_import_for([a, b]).items()} == {a: True, b: True}

    second = run(aha, pmm, csv_bytes(row(1, text="Rewritten"), row(2)), [into(R1, launch_id)], ticked(0, 1))
    third = run(aha, pmm, csv_bytes(row(2)), [into(R1, launch_id)], ticked(0))  # nothing changes: no record

    last = imports.last_import_for([a, b, "no-such-solution"])
    assert set(last) == {a, b}  # a solution no import handled is absent
    assert third.import_id is None
    assert (last[a].import_id, last[a].changed) == (second.import_id, True)
    assert (last[b].import_id, last[b].changed) == (second.import_id, False)  # handled, nothing written
    assert last[a].at == last[b].at


# ------------------------------------------------------------------ moves, access and the transaction
def test_a_launch_sees_a_solution_that_moved_in_or_out_and_anyone_may_read_the_history(
    aha: AhaImportService,
    pmm: Actor,
    stranger: Actor,
    imports: ImportService,
    uow_factory: UnitOfWorkFactory,
) -> None:
    first = run(aha, pmm, csv_bytes(row(1), row(2, R2)), [new(R1), new(R2)], ticked(0, 1), name="a.csv")
    r1, r2 = (c.launch_id for c in first.launches_created)

    second = run(
        aha,
        pmm,
        csv_bytes(row(1, R2, text="Moved and rewritten")),
        [into(R2, r2)],
        ticked(0, confirm_move=True),
        name="b.csv",
    )

    assert second.import_id is not None
    out = imports.changes(pmm, second.import_id, r1)
    inn = imports.changes(pmm, second.import_id, r2)
    assert [(r.aha_reference, r.outcome, r.facts) for r in out] == [("SOL-1", "moved_out", ())]
    assert [(r.aha_reference, r.outcome) for r in inn] == [("SOL-1", "moved_in")]
    # The launch-name column is a fact like any other, so the move shows as a changed value as well.
    assert {c.keypath: (c.kind, c.old, c.new) for c in inn[0].facts} == {
        "aha.description": ("changed", "About it", "Moved and rewritten"),
        "aha.product_launch_name": ("changed", R1, R2),
    }
    old_launch = imports.list_for_launch(pmm, r1)
    assert [i.id for i in old_launch] == [second.import_id, first.import_id]
    assert old_launch[0].summary.solutions_updated == 0  # it left: the launch's own counts don't include it
    assert old_launch[1].summary.solutions_created == 1
    # Open to everyone (ADR-0011), so a person off the team reads both launches' history and report; only an
    # unknown launch is a 404.
    for launch_id in (r1, r2):
        assert imports.list_for_launch(stranger, launch_id)
        assert imports.changes(stranger, second.import_id, launch_id)
    with pytest.raises(NotFoundError, match="no such launch"):
        imports.list_for_launch(stranger, "no-such-launch")
    with pytest.raises(NotFoundError, match="no such launch"):
        imports.changes(stranger, second.import_id, "no-such-launch")
    third = run(aha, pmm, csv_bytes(row(3, R1)), [into(R1, r1)], ticked(0), name="c.csv")
    assert third.import_id is not None
    with pytest.raises(NotFoundError, match="no such import"):
        imports.changes(pmm, third.import_id, r2)  # that import never touched this launch
    with pytest.raises(NotFoundError, match="no such import"):
        imports.changes(pmm, "no-such-import", r1)


def test_a_solution_that_moved_away_since_still_reports_what_the_import_did_to_it(
    aha: AhaImportService,
    pmm: Actor,
    admin: Actor,
    imports: ImportService,
    uow_factory: UnitOfWorkFactory,
) -> None:
    first = run(aha, pmm, csv_bytes(row(1)), [new(R1)], ticked(0))
    r1 = first.launches_created[0].launch_id
    other = LaunchService(uow_factory, NAMING).create(admin, "Admin only")[0].id
    solution_id = solution_by_ref(uow_factory, "SOL-1")
    LaunchService(uow_factory, NAMING).move_solution(admin, solution_id, other)

    report = imports.changes(pmm, first.import_id or "", r1)

    # Launches are open (ADR-0011), so there is no one to hide the values from.
    assert [(r.aha_reference, r.outcome, r.facts != ()) for r in report] == [("SOL-1", "created", True)]
    assert [r.facts != () for r in imports.changes(admin, first.import_id or "")] == [True]


def test_a_failed_audit_event_leaves_no_import_record(
    uow_factory: UnitOfWorkFactory,
    audit_fails: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    pmm: Actor,
    aha: AhaImportService,
    db_session: Session,
) -> None:
    blob = aha.launch_preview(pmm, "export.csv", csv_bytes(row(1))).blob_key
    failing = build(audit_fails, catalog, settings)

    with pytest.raises(RuntimeError, match="audit failed"):
        failing.launch_import(pmm, LaunchImportRequest(blob, "CSV", [new(R1)], ticked(0)))

    assert (count(db_session, AhaImport), count(db_session, AhaImportSolution)) == (0, 0)
    assert count(db_session, User) > 0  # the database is the seeded one, and the rollback left it alone
