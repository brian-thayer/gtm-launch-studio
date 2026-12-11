"""``domain/aha.py``'s identifier and launch-name parts (S17b, ADR-0010): which columns a sheet needs, the
Solution ID and reference # of a row, the launch name with its precedence, and how a row matches a stored
solution. Pure, so no database."""

from gtm_studio.domain.aha import (
    AhaColumnsConfig,
    Cell,
    MissingColumnsError,
    RowField,
    RowMatch,
    SheetTable,
    expected_headers,
    file_duplicates,
    launch_value,
    match_row,
    required_columns,
    row_columns,
    row_ids,
)

CONFIG = AhaColumnsConfig(
    record_prefixes=("solution",),
    solution_id=RowField(("Solution ID",), required=True),
    solution_reference=RowField(("Solution reference #",), required=True),
    launch_name=RowField(("Product launch name", "Roll-up product launch name", "Release")),
)
HEADERS = [
    "Solution name",
    "Product launch name",
    "Solution ID",
    "Solution reference #",
    "Roll-up product launch name",
]


def table(headers: list[str], *rows: list[str]) -> SheetTable:
    def cell(text: str) -> Cell:
        return (text,) if text else ()

    return SheetTable("Sheet", tuple(headers), tuple(tuple(cell(t) for t in row) for row in rows))


# ------------------------------------------------------------------ required columns
def test_a_sheet_with_both_identifier_columns_needs_nothing() -> None:
    assert required_columns(table(HEADERS), CONFIG) == []


def test_a_sheet_without_either_column_names_each_header_it_lacks_in_config_order() -> None:
    sheet = table(["Solution name", "Product launch name"])

    assert required_columns(sheet, CONFIG) == ["Solution ID", "Solution reference #"]
    assert required_columns(table(["Solution ID"]), CONFIG) == ["Solution reference #"]


def test_headers_match_by_case_punctuation_and_a_record_prefix() -> None:
    assert required_columns(table(["solution id", "SOLUTION REFERENCE"]), CONFIG) == []
    assert required_columns(table(["ID", "Reference #"]), CONFIG) == ["Solution ID", "Solution reference #"]


def test_a_config_that_requires_nothing_asks_for_nothing() -> None:
    assert required_columns(table(["Name"]), AhaColumnsConfig()) == []
    assert not AhaColumnsConfig().reads_identifiers


def test_the_missing_columns_error_names_them_and_carries_the_headers_to_add() -> None:
    error = MissingColumnsError(["Solution ID", "Solution reference #"], expected_headers(CONFIG))

    assert "Solution ID and Solution reference # columns" in error.detail
    assert error.extra["missing_required"] == ["Solution ID", "Solution reference #"]
    assert error.extra["expected_headers"] == {
        "solution_id": ["Solution ID"],
        "solution_reference": ["Solution reference #"],
    }  # the launch name is not required, so it is not asked for
    assert "column." in MissingColumnsError(["Solution ID"], {}).detail


# ------------------------------------------------------------------ one row's identifiers
def test_row_ids_are_both_values_trimmed_to_one_line() -> None:
    sheet = table(HEADERS, ["A", "R1.2027", " 7689120923765999231 ", "CSP-4", ""])

    assert row_ids(sheet, 0, CONFIG) == ("7689120923765999231", "CSP-4")


def test_a_row_with_either_identifier_blank_has_none() -> None:
    sheet = table(HEADERS, ["A", "R1", "", "CSP-4", ""], ["B", "R1", "77", "", ""])

    assert row_ids(sheet, 0, CONFIG) is None
    assert row_ids(sheet, 1, CONFIG) is None


def test_a_config_with_no_identifier_fields_reads_none() -> None:
    assert row_ids(table(HEADERS, ["A", "R1", "7", "X", ""]), 0, AhaColumnsConfig()) is None


def test_an_identifier_over_the_limit_is_refused_rather_than_cut() -> None:
    sheet = table(HEADERS, ["A", "R1", "9" * 101, "X-1", ""])

    assert row_ids(sheet, 0, CONFIG) is None


# ------------------------------------------------------------------ the launch name
def test_the_launch_name_is_the_first_filled_column_in_precedence_order() -> None:
    sheet = table(
        HEADERS,
        ["A", "R1.2027", "1", "X-1", "R9.2027"],  # the product launch name wins
        ["B", "", "2", "X-2", "R2.2027"],  # blank, so the roll-up name counts
        ["C", "", "3", "X-3", ""],  # neither
    )

    assert [launch_value(sheet, i, CONFIG) for i in range(3)] == ["R1.2027", "R2.2027", None]


def test_the_launch_name_is_one_line_and_trimmed() -> None:
    sheet = SheetTable("S", ("Product launch name",), (((" R1\n  2027 ",),),))

    assert launch_value(sheet, 0, CONFIG) == "R1 2027"


def test_columns_are_found_once_per_table_and_can_be_reused() -> None:
    sheet = table(HEADERS, ["A", "R1", "7", "X", ""])
    where = row_columns(sheet, CONFIG)

    assert (where.solution_id, where.reference, where.launch) == ((2,), (3,), (1, 4))
    assert row_ids(sheet, 0, CONFIG, where) == ("7", "X")


# ------------------------------------------------------------------ matching a row to a solution
def test_a_row_with_no_identifiers_is_missing_an_id() -> None:
    assert match_row(None, {}, {}) == RowMatch("missing_id")


def test_unknown_identifiers_are_new() -> None:
    assert match_row(("7", "X-1"), {"8": "s1"}, {"X-2": "s1"}) == RowMatch("new")


def test_a_known_id_with_its_stored_reference_is_an_update() -> None:
    assert match_row(("7", "X-1"), {"7": "s1"}, {"X-1": "s1"}) == RowMatch("update", "s1")


def test_a_known_id_under_a_new_reference_is_a_reference_change() -> None:
    assert match_row(("7", "X-9"), {"7": "s1"}, {"X-1": "s1"}) == RowMatch("reference_changed", "s1")


def test_an_id_and_a_reference_that_belong_to_two_solutions_conflict() -> None:
    assert match_row(("7", "X-2"), {"7": "s1"}, {"X-2": "s2"}).kind == "conflict"


def test_an_unknown_id_whose_reference_is_taken_conflicts() -> None:
    assert match_row(("9", "X-1"), {"7": "s1"}, {"X-1": "s1"}).kind == "conflict"


def test_matching_is_by_the_aha_id_and_never_by_a_name() -> None:
    # Nothing in the signature takes a name: two rows with the same name and other IDs are two solutions.
    assert match_row(("7", "X-1"), {}, {}).kind == "new" == match_row(("8", "X-2"), {}, {}).kind


# ------------------------------------------------------------------ repeats inside one file
def test_a_later_row_with_an_earlier_rows_id_or_reference_is_a_repeat() -> None:
    ids = [("1", "A"), None, ("1", "B"), ("2", "A"), ("3", "C"), ("3", "C")]

    assert file_duplicates(ids) == {2, 3, 5}  # the first of each stays


def test_a_file_without_repeats_has_none() -> None:
    assert file_duplicates([("1", "A"), ("2", "B"), None]) == set()
