"""The deck template is opened once when the catalog loads (S40c): a layout name it does not have, or a file
that is not a PowerPoint file, is a catalog error, so it fails the start-up, a reload and
``gtm catalog validate`` instead of a download. The templates here are python-pptx's own default deck."""

from io import BytesIO
from pathlib import Path

import pytest
from pptx import Presentation
from typer.testing import CliRunner

from gtm_studio.catalog.source import FileCatalogSource, check_catalog
from gtm_studio.cli import app
from gtm_studio.domain.identity import Actor
from gtm_studio.render.template import TemplateUnreadable, layout_names
from gtm_studio.services.catalog import CatalogService, CatalogStartupError
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT

ADMIN_ID = "00000000-0000-4000-8000-000000000001"
TEMPLATE = "brand/templates/deck.pptx"
WHERE = "brand/visual.yaml: office.layouts"
DEFAULT_LAYOUTS = [
    "Title Slide",
    "Title and Content",
    "Section Header",
    "Two Content",
    "Comparison",
    "Title Only",
    "Blank",
    "Content with Caption",
    "Picture with Caption",
    "Title and Vertical Text",
    "Vertical Title and Text",
]
runner = CliRunner()


def _deck(title: str = "") -> bytes:
    """python-pptx's default template; ``title`` makes two decks differ without changing a layout."""
    deck = Presentation()
    deck.core_properties.title = title
    out = BytesIO()
    deck.save(out)
    return out.getvalue()


def _office(root: Path, layouts: dict[str, str], template: bytes | None = None) -> Path:
    """``catalog_min`` with an ``office`` block naming ``layouts`` and, with bytes, a deck template file."""
    visual = root / "brand" / "visual.yaml"
    mapping = ", ".join(f"{key}: {name}" for key, name in layouts.items())
    visual.write_text(
        visual.read_text(encoding="utf-8")
        + f"office:\n  deck_template: {TEMPLATE}\n  layouts: {{{mapping}}}\n",
        encoding="utf-8",
    )
    if template is not None:
        (root / TEMPLATE).parent.mkdir(parents=True, exist_ok=True)
        (root / TEMPLATE).write_bytes(template)
    return root


def _admin(uow_factory: UnitOfWorkFactory) -> Actor:
    actor = IdentityService(uow_factory).get_actor(ADMIN_ID)
    assert actor is not None
    return actor


def test_layout_names_lists_the_templates_layouts_in_order() -> None:
    assert layout_names(_deck()) == DEFAULT_LAYOUTS


@pytest.mark.parametrize("data", [b"", b"not a deck", b"PK\x03\x04 and then nothing useful"])
def test_layout_names_refuses_what_is_not_a_pptx_with_one_exception_type(data: bytes) -> None:
    with pytest.raises(TemplateUnreadable):
        layout_names(data)


def test_names_the_template_has_are_no_issue(catalog_min_copy: Path) -> None:
    root = _office(catalog_min_copy, {"title": "Title Slide", "section": "Title and Content"}, _deck())

    _, issues = check_catalog(root, strict=True)

    assert issues == []


def test_a_layout_name_the_template_lacks_is_an_error_that_lists_the_names_it_has(
    catalog_min_copy: Path,
) -> None:
    root = _office(catalog_min_copy, {"title": "Cover", "section": "Title and Content"}, _deck())

    catalog, issues = check_catalog(root)

    assert catalog is not None
    assert [(i.level, i.where) for i in issues] == [("error", f"{WHERE}.title")]
    message = issues[0].message
    assert message.startswith("the deck template has no layout named 'Cover'")
    assert all(f"'{name}'" in message for name in DEFAULT_LAYOUTS)


def test_every_wrong_name_is_its_own_error_in_key_order(catalog_min_copy: Path) -> None:
    root = _office(
        catalog_min_copy, {"title": "Cover", "bullets": "Title and Content", "section": "Body"}, _deck()
    )

    _, issues = check_catalog(root)

    assert [i.where for i in issues] == [f"{WHERE}.section", f"{WHERE}.title"]


def test_a_layout_key_the_validator_refuses_is_not_reported_twice(catalog_min_copy: Path) -> None:
    root = _office(catalog_min_copy, {"agenda": "Agenda"}, _deck())

    _, issues = check_catalog(root)

    assert [i.where for i in issues] == [WHERE]  # the validator's error, not a second one for `agenda`


@pytest.mark.parametrize("data", [b"this is not a deck", b""])
def test_a_template_that_is_not_a_pptx_file_is_one_error_not_a_crash(
    catalog_min_copy: Path, data: bytes
) -> None:
    root = _office(catalog_min_copy, {"title": "Title Slide"}, data)

    catalog, issues = check_catalog(root)

    assert catalog is not None
    assert [(i.level, i.where) for i in issues] == [("error", "brand/visual.yaml: office.deck_template")]
    assert "cannot be opened as a PowerPoint file" in issues[0].message


def test_a_template_that_cannot_be_read_is_one_error_not_a_crash(
    catalog_min_copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _office(catalog_min_copy, {"title": "Title Slide"}, _deck())
    real = Path.read_bytes

    def locked(self: Path) -> bytes:
        if self.name == "deck.pptx":
            raise PermissionError("locked by another program")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", locked)

    catalog, issues = check_catalog(root)

    assert catalog is not None
    assert [(i.level, i.where) for i in issues] == [("error", "brand/visual.yaml: office.deck_template")]
    assert issues[0].message == "the deck template cannot be read (PermissionError)"  # no path, no OS text


def test_a_missing_template_file_is_only_the_file_not_found_error(catalog_min_copy: Path) -> None:
    root = _office(catalog_min_copy, {"title": "Cover"})  # names a template that is not there

    _, issues = check_catalog(root)

    assert [(i.where, i.message) for i in issues] == [
        ("brand/visual.yaml: office.deck_template", f"file not found: {TEMPLATE}")
    ]


def test_a_catalog_with_no_template_has_nothing_to_check(catalog_min_dir: Path) -> None:
    _, issues = check_catalog(catalog_min_dir, strict=True)

    assert issues == []


def test_a_wrong_layout_name_stops_start_up_and_names_the_key(
    catalog_min_copy: Path, uow_factory: UnitOfWorkFactory
) -> None:
    root = _office(catalog_min_copy, {"title": "Cover"}, _deck())

    with pytest.raises(CatalogStartupError) as raised:
        CatalogService(FileCatalogSource(root), uow_factory).load_initial()

    assert f"{WHERE}.title: the deck template has no layout named 'Cover'" in str(raised.value)


def test_a_reload_with_a_wrong_name_keeps_the_old_files_and_a_corrected_one_replaces_them(
    catalog_min_copy: Path, uow_factory: UnitOfWorkFactory, seeded: SeedSummary
) -> None:
    first = _deck("first")
    root = _office(catalog_min_copy, {"title": "Title Slide"}, first)
    service = CatalogService(FileCatalogSource(root), uow_factory)
    service.load_initial()
    admin = _admin(uow_factory)
    assert service.office_branding().deck_template == first

    visual = root / "brand" / "visual.yaml"
    visual.write_text(
        visual.read_text(encoding="utf-8").replace("title: Title Slide", "title: Cover"), "utf-8"
    )
    second = _deck("second")
    (root / TEMPLATE).write_bytes(second)
    rejected = service.reload(admin)

    assert not rejected.ok
    assert [i.where for i in rejected.issues if i.level == "error"] == [f"{WHERE}.title"]
    assert service.office_branding().deck_template == first  # the old catalog, with the old files

    visual.write_text(
        visual.read_text(encoding="utf-8").replace("title: Cover", "title: Title Only"), "utf-8"
    )
    fixed = service.reload(admin)

    assert fixed.ok
    assert service.office_branding().layouts == {"title": "Title Only"}
    assert service.office_branding().deck_template == second  # the new bytes, read after the reload


def test_validate_prints_the_wrong_layout_and_exits_1(catalog_min_copy: Path) -> None:
    root = _office(catalog_min_copy, {"title": "Cover"}, _deck())

    result = runner.invoke(app, ["catalog", "validate", "--path", str(root)])

    assert result.exit_code == 1
    assert f"{WHERE}.title" in result.output
    assert "'Title Slide'" in " ".join(result.output.split())


def test_the_real_catalogs_layouts_all_exist_in_its_template() -> None:
    catalog, issues = check_catalog(REPO_ROOT / "gtm_catalog")

    assert catalog is not None
    assert [i for i in issues if i.level == "error"] == []
