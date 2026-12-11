"""The user's real Aha! exports, when they are on this machine (``gtm_catalog/sources/`` is git-ignored and
confidential, so CI and a fresh clone skip this file). The committed stand-ins in ``tests/fixtures/aha/``
carry the same headers with invented text and are covered by the other Aha! tests.

Every row of every real export is planned (no database), and a few are imported through the service with the
shipped ``config/aha_columns.yaml`` on the real catalog. The rule under test is the importer's promise: no
non-empty cell is dropped, and nothing in an export makes it fail.

Since S17b (ADR-0010) an export must carry the Aha! ``Solution ID`` and ``Solution reference #`` columns. An
export made before that has neither: its tests are **skipped, with that reason** until the user re-exports
it. The launch import is tried on every export that has them.
"""

from pathlib import Path
from typing import Any

import pytest

from gtm_studio.adapters.aha import LocalAhaTableReader, load_aha_columns
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.storage import LocalBlobStore
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.domain.aha import AhaLimits, SheetTable, classify_columns, plan_row, required_columns
from gtm_studio.domain.identity import Actor
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT, Settings

SAMPLES = REPO_ROOT / "gtm_catalog" / "sources" / "Aha Export Samples"
ALL_EXPORTS = sorted(SAMPLES.glob("*.csv")) + sorted(SAMPLES.glob("*.xlsx"))
PMM_ID = "00000000-0000-4000-8000-000000000003"
OLD_EXPORT = (
    "an export from before S17b: it has no Solution ID and Solution reference # columns (re-export it)"
)

pytestmark = pytest.mark.skipif(not ALL_EXPORTS, reason="no real Aha! exports in gtm_catalog/sources/")


def _tables(path: Path) -> list[SheetTable]:
    return LocalAhaTableReader(AhaLimits()).read(path.name, path.read_bytes())


def _has_identifiers(path: Path) -> bool:
    config = load_aha_columns(REPO_ROOT / "config" / "aha_columns.yaml")
    return any(not required_columns(table, config) for table in _tables(path))


def _export(path: Path) -> Any:
    """A pytest parameter: the export, skipped with a reason when it predates the identifier columns."""
    return pytest.param(
        path,
        id=path.stem.split("_20")[0],
        marks=[] if _has_identifiers(path) else pytest.mark.skip(reason=OLD_EXPORT),
    )


REAL_EXPORTS = [_export(path) for path in ALL_EXPORTS]


@pytest.fixture
def real_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"catalog_dir": REPO_ROOT / "gtm_catalog"})


@pytest.fixture
def aha(uow_factory: UnitOfWorkFactory, real_settings: Settings, seeded: SeedSummary) -> AhaImportService:
    catalog = CatalogService(FileCatalogSource(real_settings.catalog_dir), uow_factory)
    catalog.load_initial()
    assert catalog.state == "ok"
    limits = AhaLimits()
    return AhaImportService(
        uow_factory,
        catalog,
        load_aha_columns(REPO_ROOT / "config" / "aha_columns.yaml"),
        naming=load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml"),
        blobs=LocalBlobStore(real_settings.storage_dir / "blobs"),
        reader=LocalAhaTableReader(limits),
        limits=limits,
    )


@pytest.mark.parametrize("path", REAL_EXPORTS)
def test_every_row_of_a_real_export_plans_with_no_non_empty_cell_dropped(path: Path) -> None:
    config = load_aha_columns(REPO_ROOT / "config" / "aha_columns.yaml")
    for table in _tables(path):
        columns = classify_columns(table, config)
        kept = [c.header for c in columns if c.role != "ignored"]
        for index, row in enumerate(table.rows):
            drafts = plan_row(table, index, config)
            expected = sum(
                len(cell) for cell, header in zip(row, table.headers, strict=True) if header in kept
            )
            assert len(drafts) == expected  # one fact per non-empty, non-ignored cell (more for a long one)
            assert len({d.keypath for d in drafts}) == len(drafts)
            assert all(d.value.strip() for d in drafts)
            assert all(len(d.keypath) <= 200 and len(d.label) <= 200 for d in drafts)


@pytest.mark.parametrize("path", REAL_EXPORTS)
def test_a_real_export_previews_and_imports_without_error(
    aha: AhaImportService, uow_factory: UnitOfWorkFactory, path: Path
) -> None:
    actor: Actor | None = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None

    preview = aha.preview(actor, path.name, path.read_bytes())

    assert preview.selected is not None
    assert all(sheet.rows for sheet in preview.sheets if sheet.row_count)
    # The first row, the last, and the row with the most pieces: three solutions from one upload.
    sheet = preview.sheets[0]
    table = next(t for t in _tables(path) if t.name == sheet.name)
    longest = max(range(len(table.rows)), key=lambda i: sum(len(c) for c in table.rows[i]))
    for index in sorted({0, len(table.rows) - 1, longest}):
        result = aha.import_row(actor, preview.blob_key, sheet.name, index)
        assert result.created_solution
        assert result.added
        with uow_factory() as uow:
            stored = uow.context.current_facts(result.solution_id)
        assert len(stored) == len(result.added)
        assert all(f.id in result.added for f in stored)
