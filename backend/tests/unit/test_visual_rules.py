"""The ``brand/visual.yaml`` rules the app theme depends on (ADR-0008), breaking ``catalog_min`` in memory."""

from typing import Any

import pytest

from gtm_studio.domain.catalog import Catalog, Visual, VisualOffice, VisualUi
from gtm_studio.domain.catalog_rules import served_path_problem, validate

FAMILIES = {"generic_doc", "classification"}
FORMATS = {"md", "html", "docx", "pdf"}
WHERE = "brand/visual.yaml"


def _visual(catalog: Catalog, **update: Any) -> Catalog:
    visual = catalog.brand.visual.model_copy(update=update)
    return catalog.model_copy(update={"brand": catalog.brand.model_copy(update={"visual": visual})})


def _errors(catalog: Catalog) -> list[tuple[str, str]]:
    issues = validate(catalog, families=FAMILIES, formats=FORMATS)
    return [(i.where, i.message) for i in issues if i.level == "error"]


def test_catalog_min_with_a_full_ui_block_is_clean(catalog_min: Catalog) -> None:
    ui = VisualUi(gradient=["primary", "accent"], icons={"documents": "brand/assets/icons/Doc.svg"})
    assert _errors(_visual(catalog_min, logo="brand/assets/logo.svg", ui=ui)) == []


@pytest.mark.parametrize("value", ["red", "#12345", "#1234567", "#12345G", "#123456; x: y"])
def test_a_colour_must_be_hex(catalog_min: Catalog, value: str) -> None:
    errors = _errors(_visual(catalog_min, colors={"primary": value}))
    assert errors == [(f"{WHERE}: colors.primary", f"{value!r} is not a #RRGGBB colour")]


@pytest.mark.parametrize("value", ["Sans; color: red", "Sans}", "url(x)", "Sans\nSerif"])
def test_a_font_stack_holds_no_css_syntax(catalog_min: Catalog, value: str) -> None:
    errors = _errors(_visual(catalog_min, fonts={"body": value}))
    assert [where for where, _ in errors] == [f"{WHERE}: fonts.body"]


def test_a_font_stack_may_quote_names(catalog_min: Catalog) -> None:
    assert _errors(_visual(catalog_min, fonts={"body": "'Spezia Wide', Roboto-Mono, sans-serif"})) == []


def test_gradient_names_must_be_colours(catalog_min: Catalog) -> None:
    errors = _errors(_visual(catalog_min, ui=VisualUi(gradient=["primary", "peach"])))
    assert errors == [(f"{WHERE}: ui.gradient", "'peach' is not a key of colors")]


@pytest.mark.parametrize("names", [["primary"], ["primary", "accent", "primary", "accent"]])
def test_a_gradient_has_two_or_three_colours(catalog_min: Catalog, names: list[str]) -> None:
    errors = _errors(_visual(catalog_min, ui=VisualUi(gradient=names)))
    assert errors == [(f"{WHERE}: ui.gradient", f"has {len(names)} colours: use 2 or 3")]


def test_an_icon_slot_is_a_plain_key(catalog_min: Catalog) -> None:
    errors = _errors(_visual(catalog_min, ui=VisualUi(icons={"Bad-Slot": "a.svg"})))
    assert [where for where, _ in errors] == [f"{WHERE}: ui.icons"]


@pytest.mark.parametrize(
    ("path", "problem"),
    [
        ("/etc/logo.svg", "relative path"),
        ("\\server\\logo.svg", "relative path"),
        ("C:/logo.svg", "relative path"),
        ("brand/../../secrets.svg", "relative path"),
        ("brand\\..\\x.svg", "relative path"),
        ("", "relative path"),
        ("brand/assets/logo.gif", ".svg or .png"),
        ("brand/assets/logo.svg.html", ".svg or .png"),
    ],
)
def test_served_paths_stay_inside_the_folder_and_are_images(path: str, problem: str) -> None:
    found = served_path_problem(path)
    assert found is not None and problem in found


def test_logo_and_icon_paths_are_checked(catalog_min: Catalog) -> None:
    ui = VisualUi(icons={"error": "../x.png"})
    errors = _errors(_visual(catalog_min, logo="logo.jpg", ui=ui))
    assert [where for where, _ in errors] == [f"{WHERE}: logo", f"{WHERE}: ui.icons.error"]


def test_files_lists_the_logo_then_icons_by_slot() -> None:
    visual = Visual(colors={}, logo="l.svg", ui=VisualUi(icons={"b": "b.svg", "a": "a.png"}))
    assert visual.files() == [("logo", "l.svg"), ("ui.icons.a", "a.png"), ("ui.icons.b", "b.svg")]


# ------------------------------------------------------------------ office (S40)
def test_a_full_office_block_is_clean(catalog_min: Catalog) -> None:
    office = VisualOffice(
        fonts={"heading": "Montserrat Medium", "body": "Roboto Light"},
        font_files={"Montserrat Medium": "brand/fonts/Montserrat-Medium.ttf", "Roboto Light": "r.otf"},
        deck_template="brand/templates/deck.pptx",
        layouts={"title": "Cover", "section": "One column"},
        theme_colors={"accent1": "primary", "dk1": "accent"},
    )
    assert _errors(_visual(catalog_min, office=office)) == []


def test_office_values_are_checked(catalog_min: Catalog) -> None:
    office = VisualOffice(
        fonts={"body": "Roboto, Arial"},
        deck_template="brand/templates/deck.potx",
        layouts={"agenda": "Agenda"},
        theme_colors={"accent9": "primary", "dk1": "no_such_role"},
    )
    errors = _errors(_visual(catalog_min, office=office))
    assert errors == [
        (f"{WHERE}: office.deck_template", "'brand/templates/deck.potx' must be a .pptx file"),
        (f"{WHERE}: office.fonts.body", "name one font family, with no commas"),
        (f"{WHERE}: office.layouts", "'agenda' is not a slide layout hint or 'section'"),
        (f"{WHERE}: office.theme_colors", "'accent9' is not a theme colour slot"),
        (f"{WHERE}: office.theme_colors.dk1", "'no_such_role' is not a key of colors"),
    ]


def test_a_font_file_names_a_family_the_catalog_uses_and_a_ttf_or_otf_inside_the_folder(
    catalog_min: Catalog,
) -> None:
    office = VisualOffice(
        fonts={"heading": "Montserrat Medium"},
        font_files={
            "Montserrat Medium": "brand/fonts/m.woff2",
            "Other Family": "brand/fonts/o.ttf",
            "Roboto": "../outside/r.ttf",
        },
    )
    assert _errors(_visual(catalog_min, office=office)) == [
        (
            f"{WHERE}: office.font_files.Montserrat Medium",
            "'brand/fonts/m.woff2' must be a .ttf or .otf file",
        ),
        (f"{WHERE}: office.font_files.Other Family", "name a family that office.fonts uses"),
        (
            f"{WHERE}: office.font_files.Roboto",
            "'../outside/r.ttf' must be a relative path inside the catalog folder",
        ),
        (f"{WHERE}: office.font_files.Roboto", "name a family that office.fonts uses"),
    ]
