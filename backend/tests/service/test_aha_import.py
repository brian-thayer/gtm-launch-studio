"""``AhaImportService``: previewing an upload and importing one row, on a migrated database and a copy of the
``catalog_min`` catalog that has a tier context key (tiers ``tier_big`` rank 1 and ``tier_small`` rank 2).

The rules under test: an import adds a fact per non-empty cell and never decides anything (no tier, nothing
started); the same row twice changes nothing; a later file with other columns keeps the same fact IDs; a
change is a new version; only the uploader may import from an upload; and the audit trail holds counts,
never a cell's text.
"""

import csv
import io
import json
from pathlib import Path

import pytest
import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.aha import LocalAhaTableReader
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.storage import LocalBlobStore
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.domain.aha import AhaColumnsConfig, AhaLimits, Concept
from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.errors import InvalidInputError, NotFoundError, PayloadTooLargeError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import FactView
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT, Settings

PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"
CONFIG = AhaColumnsConfig(
    row_name_aliases=("Solution name", "Name"),
    concepts=(
        Concept("facts.summary", ("Description",)),
        Concept("facts.launch_date", ("Target GA date",)),
        Concept("facts.tier", ("Launch tier",)),
        Concept("not.in.the.catalog", ("Owner",)),
    ),
    ignore_patterns=(r"(?:.* )?comments?",),
    record_prefixes=("solution",),
    tier_context_key="facts.tier",
)
HEADERS = ["Solution name", "Description", "Launch tier", "Colour", "Solution comments"]
ROW = ["Alpha", "A guided setup.", "Tier 1", "Blue", "Ask legal first"]


# ------------------------------------------------------------------ helpers
def csv_bytes(headers: list[str], *rows: list[str]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return out.getvalue().encode()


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
def settings(settings: Settings, catalog_min_copy: Path) -> Settings:
    """The test settings with a catalog that also has the key the tier concept points at."""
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
    assert service.state == "ok"
    return service


def build_service(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    limits: AhaLimits | None = None,
    config: AhaColumnsConfig = CONFIG,
) -> AhaImportService:
    limits = limits or AhaLimits()
    return AhaImportService(
        uow_factory,
        catalog,
        config,
        naming=load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml"),
        blobs=LocalBlobStore(settings.storage_dir / "blobs"),
        reader=LocalAhaTableReader(limits),
        limits=limits,
    )


@pytest.fixture
def aha(uow_factory: UnitOfWorkFactory, catalog: CatalogService, settings: Settings) -> AhaImportService:
    return build_service(uow_factory, catalog, settings)


def upload(aha: AhaImportService, actor: Actor, data: bytes, name: str = "export.csv") -> str:
    return aha.preview(actor, name, data).blob_key


def facts(uow_factory: UnitOfWorkFactory, solution_id: str) -> dict[str, FactView]:
    with uow_factory() as uow:
        return {f.keypath: f for f in uow.context.current_facts(solution_id)}


def events(uow_factory: UnitOfWorkFactory, solution_id: str) -> list[AuditEventView]:
    """The solution's audit events, oldest first."""
    filters = AuditFilters(entity_type="solution", entity_id=solution_id)
    return list(reversed(ActivityService(uow_factory).list_events(filters, limit=100).items))


def source_count(uow_factory: UnitOfWorkFactory, solution_id: str) -> int:
    with uow_factory() as uow:
        return len({f.source.id for f in uow.context.current_facts(solution_id)})


# ------------------------------------------------------------------ preview
def test_a_preview_stores_the_file_for_the_uploader_and_describes_it(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, settings: Settings
) -> None:
    preview = aha.preview(pmm, "export.csv", csv_bytes(HEADERS, ROW, ["Beta", "", "", "Red", ""]))

    (sheet,) = preview.sheets
    assert (sheet.name, sheet.row_count, sheet.columns) == ("CSV", 2, tuple(HEADERS))
    assert [(r.index, r.label) for r in sheet.rows] == [(0, "Alpha"), (1, "Beta")]
    selected = preview.selected
    assert selected is not None
    assert (selected.sheet, selected.row, selected.label, selected.tier_hint) == (
        "CSV",
        0,
        "Alpha",
        "tier_big",
    )
    assert [(c.header, c.role, c.context_key, c.has_value) for c in selected.columns] == [
        ("Solution name", "passed_through", None, True),
        ("Description", "recognised", "facts.summary", True),
        ("Launch tier", "recognised", "facts.tier", True),
        ("Colour", "passed_through", None, True),
        ("Solution comments", "ignored", None, True),
    ]
    assert selected.columns[1].sample == "A guided setup."
    with uow_factory() as uow:
        assert uow.aha_uploads.get(pmm.id, preview.blob_key) is not None
    assert (settings.storage_dir / "blobs" / preview.blob_key).is_file()


def test_a_preview_can_look_at_another_row_and_a_row_without_a_name_is_numbered(
    aha: AhaImportService, pmm: Actor
) -> None:
    data = csv_bytes(["Colour", "Size"], ["Blue", "L"], ["Red", ""])

    preview = aha.preview(pmm, "export.csv", data, sheet="CSV", row=1)

    assert preview.sheets[0].rows[1].label == "Row 2"
    assert preview.selected is not None
    assert [(c.header, c.has_value) for c in preview.selected.columns] == [("Colour", True), ("Size", False)]


def test_a_bad_sheet_or_row_is_refused_and_nothing_is_stored(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, settings: Settings
) -> None:
    data = csv_bytes(HEADERS, ROW)

    with pytest.raises(InvalidInputError, match="no such sheet"):
        aha.preview(pmm, "export.csv", data, sheet="Nope")
    with pytest.raises(InvalidInputError, match="no such row"):
        aha.preview(pmm, "export.csv", data, row=5)

    assert not (settings.storage_dir / "blobs").exists()


def test_a_file_the_reader_refuses_is_not_stored(
    aha: AhaImportService, pmm: Actor, settings: Settings, uow_factory: UnitOfWorkFactory
) -> None:
    with pytest.raises(InvalidInputError):
        aha.preview(pmm, "notes.pdf", b"%PDF-1.4")

    assert not (settings.storage_dir / "blobs").exists()


def test_an_oversized_file_is_413(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, settings: Settings, pmm: Actor
) -> None:
    small = build_service(uow_factory, catalog, settings, AhaLimits(max_file_bytes=20))

    with pytest.raises(PayloadTooLargeError):
        small.preview(pmm, "export.csv", csv_bytes(HEADERS, ROW))


def test_without_a_catalog_there_is_nothing_to_read_against(
    uow_factory: UnitOfWorkFactory, no_catalog_settings: Settings, pmm: Actor
) -> None:
    empty = CatalogService(FileCatalogSource(no_catalog_settings.catalog_dir), uow_factory)
    empty.load_initial()
    aha = build_service(uow_factory, empty, no_catalog_settings)

    with pytest.raises(NotFoundError, match="no catalog"):
        aha.preview(pmm, "export.csv", csv_bytes(HEADERS, ROW))


def test_an_alias_whose_context_key_the_catalog_lacks_is_skipped_with_a_warning(
    aha: AhaImportService, pmm: Actor
) -> None:
    data = csv_bytes(["Solution name", "Owner"], ["Alpha", "Sam"])

    with structlog.testing.capture_logs() as logs:
        preview = aha.preview(pmm, "export.csv", data)

    assert preview.selected is not None
    owner = next(c for c in preview.selected.columns if c.header == "Owner")
    assert (owner.role, owner.context_key) == ("passed_through", None)  # still imported, just not tagged
    warnings = [e for e in logs if e["event"] == "aha_columns_skipped"]
    assert warnings and warnings[0]["keys"] == ["not.in.the.catalog"]


# ------------------------------------------------------------------ importing a row
def test_importing_a_row_into_a_new_solution_makes_a_fact_per_non_empty_cell(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    result = aha.import_row(pmm, blob, "CSV", 0)

    assert result.created_solution is True
    assert result.source is not None
    assert result.added == ("F:aha.solution_name", "F:aha.description", "F:aha.launch_tier", "F:aha.colour")
    assert (result.changed, result.unchanged) == ((), ())
    stored = facts(uow_factory, result.solution_id)
    assert {k: (f.label, f.value, f.context_key) for k, f in stored.items()} == {
        "aha.solution_name": ("Solution name", "Alpha", None),
        "aha.description": ("Description", "A guided setup.", "facts.summary"),
        "aha.launch_tier": ("Launch tier", "Tier 1", "facts.tier"),
        "aha.colour": ("Colour", "Blue", None),  # the comment column was left out by default
    }
    assert {f.source.kind for f in stored.values()} == {"aha_file"}
    with uow_factory() as uow:
        solution = uow.solutions.get(result.solution_id)
    assert solution is not None
    assert solution.name == "Alpha"  # named from the row label


def test_the_file_is_a_hint_for_the_tier_and_the_import_never_sets_or_starts_anything(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory, db_session: Session
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    result = aha.import_row(pmm, blob, "CSV", 0)

    assert result.tier_hint == "tier_big"
    with uow_factory() as uow:
        solution = uow.solutions.get(result.solution_id)
    assert solution is not None
    assert (solution.tier_key, solution.tier_set_by_user_id, solution.tier_set_at) == (None, None, None)
    assert [e.action for e in events(uow_factory, result.solution_id)] == [
        "solution.created",
        "import.aha_row_imported",
    ]  # no tier decision, no generation: the only things recorded are the two this import is
    assert db_session.scalar(select(func.count()).select_from(LlmCall)) == 0  # and no model was asked


def test_the_audit_event_has_counts_and_never_a_cells_text(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    result = aha.import_row(pmm, blob, "CSV", 0)

    imported = events(uow_factory, result.solution_id)[-1]
    assert imported.action == "import.aha_row_imported"
    assert imported.actor_user_id == pmm.id
    assert imported.details == {
        "source_id": result.source.id if result.source else None,
        "seq": 1,
        "sheet": "CSV",
        "row_index": 0,
        "added": 4,
        "changed": 0,
        "unchanged": 0,
        "created_solution": True,
        "reference_changed": False,
        "linked": False,
    }
    text = json.dumps(imported.details)
    assert not any(cell in text for cell in ROW)


def test_the_source_records_how_the_file_was_read_but_no_cell_text(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    result = aha.import_row(pmm, blob, "CSV", 0, exclude_columns=["Colour"])

    assert result.source is not None
    with uow_factory() as uow:
        source = uow.context.get_source(result.solution_id, result.source.id)
    assert source is not None
    assert (source.kind, source.blob_key, source.label) == ("aha_file", blob, "Alpha (export.csv)")
    assert source.meta is not None
    assert (source.meta["sheet"], source.meta["row_index"], source.meta["row_label"]) == ("CSV", 0, "Alpha")
    imported = {c["header"]: c["imported"] for c in source.meta["columns"]}
    assert imported == {
        "Solution name": True,
        "Description": True,
        "Launch tier": True,
        "Colour": False,  # excluded
        "Solution comments": False,  # ignored
    }
    flat = json.dumps(source.meta)
    assert not any(cell in flat for cell in ROW[1:])  # the row label is the one value taken from a cell


def test_importing_the_same_row_twice_changes_nothing(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))
    first = aha.import_row(pmm, blob, "CSV", 0)
    before = facts(uow_factory, first.solution_id)
    events_before = len(events(uow_factory, first.solution_id))

    second = aha.import_row(pmm, blob, "CSV", 0, solution_id=first.solution_id)

    assert second.source is None  # nothing was written, not even a source
    assert (second.added, second.changed) == ((), ())
    assert second.unchanged == first.added
    assert second.created_solution is False
    assert facts(uow_factory, first.solution_id) == before
    assert len(events(uow_factory, first.solution_id)) == events_before
    assert all(f.version == 1 for f in before.values())


def test_a_second_file_with_extra_and_missing_columns_keeps_the_same_fact_ids(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    first = aha.import_row(pmm, upload(aha, pmm, csv_bytes(HEADERS, ROW)), "CSV", 0)
    # The next export lost "Colour", gained "Region", reordered the columns and changed the description.
    later = csv_bytes(
        ["Region", "Launch tier", "Description", "Solution name"],
        ["EU", "Tier 1", "A guided setup, now in two steps.", "Alpha"],
    )

    result = aha.import_row(
        pmm, upload(aha, pmm, later, "later.csv"), "CSV", 0, solution_id=first.solution_id
    )

    assert result.added == ("F:aha.region",)
    assert result.changed == ("F:aha.description",)
    assert set(result.unchanged) == {"F:aha.launch_tier", "F:aha.solution_name"}
    stored = facts(uow_factory, first.solution_id)
    assert set(stored) == {
        "aha.solution_name",
        "aha.description",
        "aha.launch_tier",
        "aha.colour",  # the column the new file lacks keeps its earlier fact
        "aha.region",
    }
    assert stored["aha.colour"].value == "Blue"
    assert stored["aha.description"].value == "A guided setup, now in two steps."
    assert stored["aha.description"].version == 2  # a changed value is a new version, not a new fact
    assert stored["aha.launch_tier"].version == 1


def test_the_audit_event_of_a_later_import_counts_what_changed(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    first = aha.import_row(pmm, upload(aha, pmm, csv_bytes(HEADERS, ROW)), "CSV", 0)
    changed_row = [*ROW[:1], "Rewritten.", *ROW[2:]]

    aha.import_row(
        pmm,
        upload(aha, pmm, csv_bytes(HEADERS, changed_row), "b.csv"),
        "CSV",
        0,
        solution_id=first.solution_id,
    )

    last = events(uow_factory, first.solution_id)[-1]
    assert last.action == "import.aha_row_imported"
    assert (last.details["added"], last.details["changed"], last.details["unchanged"]) == (0, 1, 3)
    assert (last.details["seq"], last.details["created_solution"]) == (2, False)


def test_importing_into_an_existing_solution_and_into_a_new_one_are_both_explicit(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    one = aha.import_row(pmm, blob, "CSV", 0)
    again = aha.import_row(pmm, blob, "CSV", 0)  # no solution_id: a new solution, never a silent match
    into = aha.import_row(pmm, blob, "CSV", 0, solution_id=one.solution_id)

    assert one.solution_id != again.solution_id
    assert (one.created_solution, again.created_solution, into.created_solution) == (True, True, False)
    with uow_factory() as uow:
        assert len(uow.solutions.list_all()) == 2
    with pytest.raises(NotFoundError, match="no such solution"):
        aha.import_row(pmm, blob, "CSV", 0, solution_id="99999999-9999-4999-8999-999999999999")


def test_an_unnamed_row_makes_a_solution_named_after_the_file(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(["Colour"], ["Blue"], ["Red"]), "Q4 export.csv")

    result = aha.import_row(pmm, blob, "CSV", 1)

    with uow_factory() as uow:
        solution = uow.solutions.get(result.solution_id)
    assert solution is not None
    assert solution.name == "Q4 export.csv row 2"


def test_an_ignored_column_is_imported_only_on_request_and_an_excluded_one_never(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    result = aha.import_row(
        pmm, blob, "CSV", 0, include_ignored=["Solution comments"], exclude_columns=["Colour", "Description"]
    )

    assert set(facts(uow_factory, result.solution_id)) == {
        "aha.solution_name",
        "aha.launch_tier",
        "aha.solution_comments",
    }


def test_a_long_cell_is_imported_in_numbered_pieces(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, settings: Settings, pmm: Actor
) -> None:
    aha = build_service(uow_factory, catalog, settings, AhaLimits(chunk_chars=200))
    text = "\n\n".join(f"Paragraph {n}: " + "word " * 20 for n in range(6))
    blob = upload(aha, pmm, csv_bytes(["Solution name", "Description"], ["Alpha", text]))

    result = aha.import_row(pmm, blob, "CSV", 0)

    stored = facts(uow_factory, result.solution_id)
    pieces = sorted(k for k in stored if k.startswith("aha.description."))
    assert len(pieces) > 1
    assert pieces[0] == "aha.description.1"
    assert all(stored[k].context_key == "facts.summary" for k in pieces)  # a tag follows every piece
    assert stored["aha.description.1"].label.startswith("Description (part 1 of ")


def test_a_row_with_nothing_to_import_or_too_much_is_refused(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, settings: Settings, pmm: Actor
) -> None:
    aha = build_service(uow_factory, catalog, settings, AhaLimits(max_row_facts=2))
    only_a_comment = upload(aha, pmm, csv_bytes(["Solution comments", "Colour"], ["Ask legal", ""]))
    wide = upload(aha, pmm, csv_bytes(["A", "B", "C"], ["1", "2", "3"]))

    with pytest.raises(InvalidInputError, match="no values to import"):
        aha.import_row(pmm, only_a_comment, "CSV", 0)
    with pytest.raises(InvalidInputError, match="more than 2 facts"):
        aha.import_row(pmm, wide, "CSV", 0)
    with uow_factory() as uow:
        assert uow.solutions.list_all() == []  # a refusal creates nothing


def test_a_sheet_row_or_column_that_is_not_in_the_file_is_refused(aha: AhaImportService, pmm: Actor) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    with pytest.raises(InvalidInputError, match="no such sheet"):
        aha.import_row(pmm, blob, "Nope", 0)
    for row in (-1, 1):
        with pytest.raises(InvalidInputError, match="no such row"):
            aha.import_row(pmm, blob, "CSV", row)
    with pytest.raises(InvalidInputError, match="column named"):
        aha.import_row(pmm, blob, "CSV", 0, exclude_columns=["Nope"])
    with pytest.raises(InvalidInputError, match="column named"):
        aha.import_row(pmm, blob, "CSV", 0, include_ignored=["Nope"])


# ------------------------------------------------------------------ whose upload it is
def test_another_persons_upload_looks_like_no_upload_at_all(
    aha: AhaImportService, pmm: Actor, other: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))

    with pytest.raises(NotFoundError, match="no such upload"):
        aha.import_row(other, blob, "CSV", 0)
    with pytest.raises(NotFoundError, match="no such upload"):
        aha.import_row(pmm, "00/00/" + "0" * 64 + ".csv", "CSV", 0)
    with uow_factory() as uow:
        assert uow.solutions.list_all() == []


def uploads_audited(uow_factory: UnitOfWorkFactory) -> list[AuditEventView]:
    """Every ``import.aha_uploaded`` event, oldest first."""
    page = ActivityService(uow_factory).list_events(
        AuditFilters(action_prefix="import.aha_uploaded"), limit=100
    )
    return list(reversed(page.items))


def test_the_first_upload_of_a_file_is_audited_with_its_key_and_size_and_nothing_else(
    aha: AhaImportService, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(HEADERS, ROW)

    blob = upload(aha, pmm, data, "Quarterly export.csv")

    (event,) = uploads_audited(uow_factory)
    assert (event.actor_user_id, event.entity_type) == (pmm.id, "aha_upload")
    with uow_factory() as uow:
        record = uow.aha_uploads.get(pmm.id, blob)
    assert record is not None
    assert event.entity_id == record.id
    assert event.details == {"blob_key": blob, "size": len(data)}
    flat = json.dumps(event.details)
    assert "Quarterly" not in flat  # not the file's name
    assert not any(cell in flat for cell in ROW)  # and not a cell's text


def test_previewing_the_same_file_again_writes_no_second_event_but_another_person_gets_their_own(
    aha: AhaImportService, pmm: Actor, other: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    data = csv_bytes(HEADERS, ROW, ["Beta", "", "Red", ""])

    upload(aha, pmm, data)
    aha.preview(pmm, "export.csv", data, row=1)  # looking at another row of the same file
    assert len(uploads_audited(uow_factory)) == 1

    upload(aha, other, data)  # the same bytes, another person: their own upload
    assert [e.actor_user_id for e in uploads_audited(uow_factory)] == [pmm.id, other.id]


def test_a_failed_audit_event_leaves_no_upload_record(
    uow_factory: UnitOfWorkFactory,
    audit_fails: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    pmm: Actor,
) -> None:
    failing = build_service(audit_fails, catalog, settings)
    data = csv_bytes(HEADERS, ROW)

    with pytest.raises(RuntimeError, match="audit failed"):
        failing.preview(pmm, "export.csv", data)

    blob_key = LocalBlobStore(settings.storage_dir / "blobs").put(data, suffix=".csv").key
    with uow_factory() as uow:
        assert uow.aha_uploads.get(pmm.id, blob_key) is None  # so nobody can import from it


def test_two_people_uploading_the_same_bytes_each_own_it(
    aha: AhaImportService, pmm: Actor, other: Actor
) -> None:
    data = csv_bytes(HEADERS, ROW)

    mine, theirs = upload(aha, pmm, data), upload(aha, other, data)

    assert mine == theirs  # one stored file ...
    assert aha.import_row(pmm, mine, "CSV", 0).created_solution  # ... and each may import from it
    assert aha.import_row(other, theirs, "CSV", 0).created_solution
    assert upload(aha, pmm, data) == mine  # uploading again is not an error


def test_a_failed_audit_event_rolls_the_whole_import_back(
    uow_factory: UnitOfWorkFactory,
    audit_fails: UnitOfWorkFactory,
    catalog: CatalogService,
    settings: Settings,
    aha: AhaImportService,
    pmm: Actor,
) -> None:
    blob = upload(aha, pmm, csv_bytes(HEADERS, ROW))
    failing = build_service(audit_fails, catalog, settings)

    with pytest.raises(RuntimeError, match="audit failed"):
        failing.import_row(pmm, blob, "CSV", 0)

    with uow_factory() as uow:
        assert uow.solutions.list_all() == []  # the solution, its source and its facts all rolled back
