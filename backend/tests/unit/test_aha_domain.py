"""``domain/aha.py``: header normalisation, how columns are classified, which facts a row makes and the tier
hint. Pure, so no database. The normalisation cases are ported from the old POC's mapping tests."""

import pytest

from gtm_studio.domain.aha import (
    AhaColumnsConfig,
    Cell,
    Concept,
    SheetTable,
    classify_columns,
    normalise_header,
    plan_row,
    row_label,
    slug,
    tier_hint,
)
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.errors import InvalidInputError

CONFIG = AhaColumnsConfig(
    row_name_aliases=("Name", "Solution name", "Opportunity name"),
    concepts=(
        Concept("solution.description", ("Description", "Solution description")),
        Concept("solution.launch_tier", ("Launch tier", "Tier")),
        Concept("aha.target_ga_date", ("Target GA date", "GA date")),
    ),
    ignore_patterns=(r"(?:.* )?comments?", r"(?:.* )?to ?dos?"),
    record_prefixes=("solution", "feature", "epic"),
    tier_context_key="solution.launch_tier",
)


def table(headers: list[str], *rows: list[str]) -> SheetTable:
    """A table from plain strings: an empty string is an empty cell, anything else one piece."""

    def cell(text: str) -> Cell:
        return (text,) if text else ()

    return SheetTable("Sheet", tuple(headers), tuple(tuple(cell(t) for t in row) for row in rows))


# ------------------------------------------------------------------ header normalisation (ported)
@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Reference #", "reference"),
        (" Launch-Tier: ", "launch tier"),
        ("LAUNCH   TIER", "launch tier"),
        ("﻿Solution name", "solution name"),  # a BOM clings to the first header of a CSV
        ("Target GA date", "target ga date"),
        ("Solución", "solución"),  # accents are part of the word
        ("", ""),
    ],
)
def test_headers_are_compared_without_case_or_punctuation(header: str, expected: str) -> None:
    assert normalise_header(header) == expected


@pytest.mark.parametrize(
    ("header", "column"),
    [
        ("Launch tier", "launch_tier"),
        ("Feature launch tier", "feature_launch_tier"),
        ("Launch-Tier:", "launch_tier"),
        ("Tier (1/2/3)", "tier_1_2_3"),
        ("日本語", ""),  # no ASCII letter or digit: the caller falls back to column_<n>
    ],
)
def test_a_slug_is_ascii_with_underscores(header: str, column: str) -> None:
    assert slug(header) == column


def test_a_record_type_prefix_and_punctuation_still_match_an_alias() -> None:
    sheet = table(
        ["Feature launch tier", "Solution Target GA date:", "Description"], ["Tier 1", "2027-01-28", "x"]
    )
    by_header = {c.header: c for c in classify_columns(sheet, CONFIG)}

    assert by_header["Feature launch tier"].context_key == "solution.launch_tier"
    assert by_header["Solution Target GA date:"].context_key == "aha.target_ga_date"
    assert by_header["Description"].context_key == "solution.description"
    assert {c.role for c in by_header.values()} == {"recognised"}


def test_an_exact_alias_beats_a_prefixed_one_and_a_column_feeds_one_concept() -> None:
    sheet = table(["Epic description", "Description", "Solution description"], ["a", "b", "c"])

    tags = [c.context_key for c in classify_columns(sheet, CONFIG)]

    assert tags == [
        None,
        "solution.description",
        None,
    ]  # the plain "Description" won; the others are not tagged


# ------------------------------------------------------------------ classify
def test_aliases_tag_a_fact_without_renaming_or_duplicating_it() -> None:
    sheet = table(["Name", "Launch tier", "Colour"], ["Alpha", "T1", "Blue"])

    drafts = plan_row(sheet, 0, CONFIG)

    assert [(d.keypath, d.label, d.value, d.context_key) for d in drafts] == [
        ("aha.name", "Name", "Alpha", None),
        ("aha.launch_tier", "Launch tier", "T1", "solution.launch_tier"),  # tagged, under its own header
        ("aha.colour", "Colour", "Blue", None),
    ]


def test_comment_and_to_do_columns_are_ignored_by_default_and_included_on_request() -> None:
    sheet = table(["Name", "Solution comments", "To-dos", "Notes"], ["Alpha", "Ask legal", "Call", "Keep"])

    assert [(c.header, c.role) for c in classify_columns(sheet, CONFIG)] == [
        ("Name", "passed_through"),
        ("Solution comments", "ignored"),
        ("To-dos", "ignored"),
        ("Notes", "passed_through"),
    ]
    assert [d.keypath for d in plan_row(sheet, 0, CONFIG)] == ["aha.name", "aha.notes"]
    assert [d.keypath for d in plan_row(sheet, 0, CONFIG, include_ignored=["Solution comments"])] == [
        "aha.name",
        "aha.solution_comments",
        "aha.notes",
    ]


def test_an_ignored_column_is_never_tagged() -> None:
    config = AhaColumnsConfig(
        concepts=(Concept("solution.description", ("Comments",)),), ignore_patterns=("comments?",)
    )

    (column,) = classify_columns(table(["Comments"], ["x"]), config)

    assert (column.role, column.context_key) == ("ignored", None)


def test_an_excluded_column_gives_no_fact_whatever_its_role() -> None:
    sheet = table(["Name", "Launch tier", "Colour"], ["Alpha", "T1", "Blue"])

    drafts = plan_row(sheet, 0, CONFIG, exclude=["Launch tier", "Colour"])

    assert [d.keypath for d in drafts] == ["aha.name"]


def test_two_headers_that_slug_alike_get_distinct_keypaths_in_header_order() -> None:
    sheet = table(["Launch Tier", "launch-tier", "", "Launch tier!"], ["a", "b", "c", "d"])

    assert [c.slug for c in classify_columns(sheet, AhaColumnsConfig())] == [
        "launch_tier",
        "launch_tier_2",
        "column_3",
        "launch_tier_3",
    ]


# ------------------------------------------------------------------ plan_row
def test_every_non_empty_cell_becomes_a_fact_whatever_the_columns_are() -> None:
    headers = ["Zorp", "Quux level", "?!", "Ünï cödé"]
    sheet = table(headers, ["one", "", "three", "four"])

    drafts = plan_row(sheet, 0, AhaColumnsConfig())

    assert [(d.keypath, d.label, d.value, d.context_key) for d in drafts] == [
        ("aha.zorp", "Zorp", "one", None),
        ("aha.column_3", "?!", "three", None),
        ("aha.uni_code", "Ünï cödé", "four", None),
    ]


def test_a_cell_in_pieces_is_numbered_and_labelled_by_part() -> None:
    sheet = SheetTable("S", ("Notes", "Name"), (((("first", "second", "third")), ("Alpha",)),))

    drafts = plan_row(sheet, 0, CONFIG)

    assert [(d.keypath, d.label, d.value) for d in drafts] == [
        ("aha.notes.1", "Notes (part 1 of 3)", "first"),
        ("aha.notes.2", "Notes (part 2 of 3)", "second"),
        ("aha.notes.3", "Notes (part 3 of 3)", "third"),
        ("aha.name", "Name", "Alpha"),
    ]


def test_the_row_index_is_never_part_of_a_keypath() -> None:
    sheet = table(["Name"], ["Alpha"], ["Beta"], ["Gamma"])

    assert [plan_row(sheet, i, CONFIG)[0].keypath for i in range(3)] == ["aha.name"] * 3


@pytest.mark.parametrize("index", [-1, 1, 99])
def test_a_row_outside_the_table_is_refused(index: int) -> None:
    with pytest.raises(InvalidInputError, match="no such row"):
        plan_row(table(["Name"], ["Alpha"]), index, CONFIG)


def test_a_very_long_header_is_clipped_to_fit_a_label() -> None:
    (draft,) = plan_row(table(["H" * 400], ["x"]), 0, CONFIG)

    assert len(draft.label) <= 200
    assert len(draft.keypath) <= 200


# ------------------------------------------------------------------ row_label
def test_a_row_is_named_by_the_first_alias_with_a_value() -> None:
    sheet = table(
        ["Opportunity name", "Solution name"], ["Faster setup", "Guided setup"], ["Scheduled exports", ""]
    )

    assert row_label(sheet, 0, CONFIG) == "Guided setup"  # "Solution name" ranks above "Opportunity name"
    assert (
        row_label(sheet, 1, CONFIG) == "Scheduled exports"
    )  # the empty cell falls through to the next alias


def test_a_row_has_no_label_without_a_name_column() -> None:
    assert row_label(table(["Colour"], ["Blue"]), 0, CONFIG) is None


def test_a_row_label_is_one_line() -> None:
    assert row_label(table(["Name"], ["  Alpha\n  beta\t gamma "]), 0, CONFIG) == "Alpha beta gamma"


# ------------------------------------------------------------------ config
def test_a_concept_the_catalog_lacks_is_dropped_and_reported() -> None:
    config, skipped = CONFIG.restricted_to({"solution.description"})

    assert [c.context_key for c in config.concepts] == ["solution.description"]
    assert skipped == ("solution.launch_tier", "aha.target_ga_date")
    assert config.tier_context_key is None


# ------------------------------------------------------------------ tier hint (against the real catalog)
@pytest.fixture(scope="module")
def real_tiers() -> list:  # type: ignore[type-arg]
    from gtm_studio.catalog.loader import load_catalog
    from gtm_studio.settings import REPO_ROOT

    catalog: Catalog = load_catalog(REPO_ROOT / "gtm_catalog")
    return catalog.tiers_by_rank()


@pytest.mark.parametrize(
    ("value", "key"),
    [
        ("Tier 1", "t1"),
        ("T1", "t1"),
        ("t1", "t1"),
        ("1", "t1"),
        (" tier 2 ", "t2"),
        ("T3", "t3"),
        ("3", "t3"),
        ("Tier 1 - strategic", "t1"),
        ("T1: Strategic launch", "t1"),  # the catalog's own label
    ],
)
def test_a_tier_value_maps_to_the_catalog_tier(real_tiers: list, value: str, key: str) -> None:  # type: ignore[type-arg]
    assert tier_hint(value, real_tiers) == key


@pytest.mark.parametrize(
    "value",
    ["", "   ", "soon", "Tier 7", "12", "Q1 launch", "T", "1st", "Tier", "3 months", "2 weeks before GA"],
)
def test_anything_that_is_not_a_tier_gives_no_hint(real_tiers: list, value: str) -> None:  # type: ignore[type-arg]
    assert tier_hint(value, real_tiers) is None
