"""The files the renderers read from the catalog folder are read once per loaded catalog (S40c). A counter on
the ``CatalogSource`` port counts each file read, on the real catalog (its template, fonts and icons)."""

import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest

from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.domain.catalog import Catalog, Issue
from gtm_studio.domain.catalog_rules import SERVED_SUFFIXES
from gtm_studio.render.theme import brand_theme, office_theme, slide_counter
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT

ADMIN_ID = "00000000-0000-4000-8000-000000000001"


class CountingSource:
    """A ``FileCatalogSource`` that counts ``read_asset`` calls by path."""

    def __init__(self, delay: float = 0.0) -> None:
        self._inner = FileCatalogSource(REPO_ROOT / "gtm_catalog")
        self._delay = delay
        self._lock = threading.Lock()
        self.reads: Counter[str] = Counter()

    def present(self) -> bool:
        return self._inner.present()

    def check(self) -> tuple[Catalog | None, list[Issue]]:
        return self._inner.check()

    def todo_count(self) -> int:
        return self._inner.todo_count()

    def read_asset(self, relative: str, suffixes: tuple[str, ...] = SERVED_SUFFIXES) -> bytes | None:
        with self._lock:
            self.reads[relative] += 1
        time.sleep(self._delay)  # widens the window for two threads to ask at once
        return self._inner.read_asset(relative, suffixes)


@pytest.fixture
def source() -> CountingSource:
    return CountingSource()


@pytest.fixture
def service(source: CountingSource, uow_factory: UnitOfWorkFactory) -> CatalogService:
    service = CatalogService(source, uow_factory)
    service.load_initial()
    assert service.state == "ok"
    return service


def _template(service: CatalogService) -> str:
    relative = service.current.brand.visual.office.deck_template
    assert relative
    return relative


def test_loading_reads_no_renderer_file_until_one_is_asked_for(
    service: CatalogService, source: CountingSource
) -> None:
    assert source.reads == Counter()


def test_two_reads_of_the_office_branding_read_the_template_and_fonts_once(
    service: CatalogService, source: CountingSource
) -> None:
    first, second = service.office_branding(), service.office_branding()

    assert first.deck_template and first.deck_template == second.deck_template
    assert first.font_files and first.font_files == second.font_files
    files = service.current.brand.visual.office.font_files
    assert source.reads[_template(service)] == 1
    assert {source.reads[path] for path in files.values()} == {1}


def test_two_reads_of_the_writer_icons_read_each_icon_file_once(
    service: CatalogService, source: CountingSource
) -> None:
    icons = service.current.brand.icons
    assert icons  # the real catalog's library: the test would prove nothing without it

    first, second = service.writer_icons(), service.writer_icons()

    assert set(first) == {icon.key for icon in icons} == set(second)
    assert {source.reads[icon.file] for icon in icons} == {1}


def test_what_a_caller_gets_is_a_copy_so_it_cannot_change_the_cache(service: CatalogService) -> None:
    icons = service.writer_icons()
    some = next(iter(icons))
    icons.pop(some)
    fonts = service.office_branding().font_files
    fonts.clear()

    assert some in service.writer_icons()
    assert service.office_branding().font_files


def test_the_office_theme_without_files_reads_neither_the_template_nor_the_fonts(
    service: CatalogService, source: CountingSource
) -> None:
    bare = service.office_branding(with_files=False)

    assert bare.deck_template is None and bare.font_files == {}
    assert bare.layouts == service.current.brand.visual.office.layouts  # the names are still there
    assert source.reads[_template(service)] == 0


@pytest.mark.parametrize("fmt", ["md", "json", "html", "docx", "pdf"])
def test_a_theme_for_a_format_that_does_not_draw_slides_reads_no_template(
    service: CatalogService, source: CountingSource, fmt: str
) -> None:
    theme = brand_theme(service, [fmt])

    assert theme.office.deck_template is None and theme.office.font_files == {}
    assert theme.office.fonts and theme.icons  # the rest of the brand is there
    assert source.reads[_template(service)] == 0


def test_a_theme_for_pptx_loads_the_template_once_however_often_it_is_built(
    service: CatalogService, source: CountingSource
) -> None:
    themes = [brand_theme(service, ["pptx"]) for _ in range(3)]

    assert all(theme.office.deck_template for theme in themes)
    assert source.reads[_template(service)] == 1


def test_a_theme_with_no_formats_given_loads_everything(
    service: CatalogService, source: CountingSource
) -> None:
    assert brand_theme(service).office.deck_template
    assert office_theme(service).deck_template == brand_theme(service, ["md", "pptx"]).office.deck_template
    assert source.reads[_template(service)] == 1


def test_counting_slides_for_many_drafts_reads_the_template_once(
    service: CatalogService, source: CountingSource
) -> None:
    count = slide_counter(service)
    content = {"title": "Brief", "sections": [], "missing_inputs": []}

    results = [count("generic_doc", content) for _ in range(4)]

    assert results == [1] * 4  # a title slide
    assert source.reads[_template(service)] == 1


def test_threads_that_ask_at_once_still_cause_one_read(uow_factory: UnitOfWorkFactory) -> None:
    slow = CountingSource(delay=0.05)
    service = CatalogService(slow, uow_factory)
    service.load_initial()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: service.office_branding().deck_template, range(8)))

    assert all(result == results[0] and result for result in results)
    assert slow.reads[_template(service)] == 1


def test_a_reload_starts_a_fresh_cache(
    service: CatalogService, source: CountingSource, uow_factory: UnitOfWorkFactory, seeded: SeedSummary
) -> None:
    admin = IdentityService(uow_factory).get_actor(ADMIN_ID)
    assert admin is not None
    service.office_branding()
    assert source.reads[_template(service)] == 1

    assert service.reload(admin).ok
    service.office_branding()

    assert source.reads[_template(service)] == 2  # once per loaded catalog
