"""The font files text is measured with (S40b): the catalog names them, the service reads them, and the
slide counter the writer is given uses them. The real catalog's fonts are what is tested."""

from pathlib import Path

from gtm_studio.catalog.source import FileCatalogSource, check_catalog
from gtm_studio.render.theme import office_theme, slide_counter
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT

TRUETYPE = b"\x00\x01\x00\x00"
OFFICE = """
office:
  fonts: {heading: Test Sans}
  font_files: {Test Sans: brand/fonts/test.ttf}
"""


def _real(uow_factory: UnitOfWorkFactory) -> CatalogService:
    service = CatalogService(FileCatalogSource(REPO_ROOT / "gtm_catalog"), uow_factory)
    service.load_initial()
    assert service.state == "ok"
    return service


def _with_office(root: Path) -> Path:
    visual = root / "brand" / "visual.yaml"
    visual.write_text(visual.read_text(encoding="utf-8") + OFFICE, encoding="utf-8")
    return root


def test_the_real_catalog_names_a_file_for_each_office_font_it_measures(
    uow_factory: UnitOfWorkFactory,
) -> None:
    branding = _real(uow_factory).office_branding()

    assert set(branding.font_files) == {branding.fonts["heading"], branding.fonts["body"]}
    assert all(content.startswith(TRUETYPE) for content in branding.font_files.values())
    assert set(office_theme(_real(uow_factory)).font_files) == set(branding.font_files)


def test_a_missing_font_file_is_a_catalog_error(catalog_min_copy: Path) -> None:
    _, issues = check_catalog(_with_office(catalog_min_copy))

    assert [(i.level, i.where) for i in issues] == [
        ("error", "brand/visual.yaml: office.font_files.Test Sans")
    ]
    assert issues[0].message == "file not found: brand/fonts/test.ttf"


def test_a_font_file_is_read_once_so_one_that_goes_missing_after_loading_is_still_served(
    catalog_min_copy: Path, uow_factory: UnitOfWorkFactory
) -> None:
    root = _with_office(catalog_min_copy)
    font = root / "brand" / "fonts" / "test.ttf"
    font.parent.mkdir()
    font.write_bytes(TRUETYPE + b"not really a font")
    service = CatalogService(FileCatalogSource(root), uow_factory)
    service.load_initial()
    assert service.office_branding().font_files == {"Test Sans": TRUETYPE + b"not really a font"}

    font.unlink()  # S40c: the bytes are kept for the life of the loaded catalog; a reload looks again
    assert service.office_branding().font_files == {"Test Sans": TRUETYPE + b"not really a font"}


def test_a_font_file_that_was_missing_when_the_catalog_loaded_is_left_out(
    catalog_min_copy: Path, uow_factory: UnitOfWorkFactory
) -> None:
    root = _with_office(catalog_min_copy)
    font = root / "brand" / "fonts" / "test.ttf"
    font.parent.mkdir()
    font.write_bytes(TRUETYPE)
    service = CatalogService(FileCatalogSource(root), uow_factory)
    service.load_initial()
    font.unlink()  # gone before anything read it

    assert service.office_branding().font_files == {}  # the renderer estimates instead


def test_the_slide_counter_counts_a_pptx_family_and_is_silent_about_the_rest(
    uow_factory: UnitOfWorkFactory,
) -> None:
    count = slide_counter(_real(uow_factory))
    claim = {"text": "A claim.", "fact_ids": ["F:note.1"]}
    content = {
        "title": "Brief",
        "sections": [{"heading": "One", "claims": [claim]}, {"heading": "Two", "claims": [claim]}],
        "missing_inputs": [],
    }

    assert count("generic_doc", content) == 3  # a title slide and one per section
    assert count("classification", content) is None  # no PPTX renderer for the family
    assert count("generic_doc", {"not": "a draft"}) is None  # advisory: never an error
