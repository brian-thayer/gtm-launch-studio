"""``domain/changes.py`` and the retirement helpers in ``domain/aha.py`` (S17c): pure, no database.

What is pinned: the change ratio is the card's formula and is not fooled by a long text; one rule says
whether a fact version is added, changed or retired; a launch sees a moved solution as moved in or out; and
only an Aha! fact of a column the import covers is ever retired.
"""

import pytest

from gtm_studio.domain.aha import ColumnInfo, column_slug, protected_slugs, retired_keypaths
from gtm_studio.domain.changes import (
    FactStep,
    ImportSolutionRow,
    change_ratio,
    changes_by_solution,
    fact_change,
    outcome_in,
    summarize,
)


# ------------------------------------------------------------------ change_ratio
def test_the_ratio_is_zero_for_the_same_text_and_one_for_nothing_in_common() -> None:
    assert change_ratio("same", "same") == 0.0
    assert change_ratio("abc", "xyz") == 1.0
    assert change_ratio("", "anything") == 1.0


def test_the_ratio_is_one_minus_the_sequence_matcher_ratio_to_two_places() -> None:
    assert change_ratio("abcd", "abce") == 0.25  # 1 - 2 * 3 / 8


def test_a_one_word_edit_to_a_long_text_is_a_small_change() -> None:
    """With difflib's ``autojunk`` on, a text over 200 characters treats its commonest characters as noise
    and this edit would read as 0.86. It is one word in sixty."""
    old = "The assistant helps teams set up their workspace quickly. " * 6
    new = old.replace("quickly", "slowly", 1)

    assert change_ratio(old, new) < 0.05


# ------------------------------------------------------------------ fact_change
def step(
    value: str = "new",
    *,
    retired: bool = False,
    previous: str | None = None,
    previous_retired: bool = False,
    keypath: str = "aha.x",
    solution: str = "s1",
) -> FactStep:
    return FactStep(solution, keypath, "X", value, retired, previous, previous_retired)


def test_a_first_version_is_added() -> None:
    change = fact_change(step("Hello"))

    assert (change.kind, change.old, change.new, change.change_ratio) == ("added", None, "Hello", 1.0)


def test_a_new_version_after_a_value_is_changed_with_old_and_new() -> None:
    change = fact_change(step("abce", previous="abcd"))

    assert (change.kind, change.old, change.new, change.change_ratio) == ("changed", "abcd", "abce", 0.25)


def test_a_tombstone_is_retired_and_carries_the_value_it_retired() -> None:
    change = fact_change(step("", retired=True, previous="Gone"))

    assert (change.kind, change.old, change.new, change.change_ratio) == ("retired", "Gone", None, 1.0)


def test_a_value_supplied_again_after_a_tombstone_is_added_not_changed() -> None:
    change = fact_change(step("Back", previous="", previous_retired=True))

    assert (change.kind, change.old, change.new) == ("added", None, "Back")


def test_changes_are_grouped_by_solution_with_pieces_in_numeric_order() -> None:
    steps = [
        step("a", keypath="aha.text.10"),
        step("b", keypath="aha.text.2"),
        step("c", keypath="aha.name", solution="s2"),
        step("d", keypath="aha.text.1"),
    ]

    grouped = changes_by_solution(steps)

    assert [c.keypath for c in grouped["s1"]] == ["aha.text.1", "aha.text.2", "aha.text.10"]
    assert [c.keypath for c in grouped["s2"]] == ["aha.name"]


# ------------------------------------------------------------------ rows and summaries
def row(
    outcome: str = "updated",
    *,
    launch: str | None = "L1",
    came_from: str | None = "L1",
    moved: bool = False,
    added: int = 0,
    changed: int = 0,
    retired: int = 0,
    solution: str = "s1",
) -> ImportSolutionRow:
    return ImportSolutionRow(solution, outcome, launch, came_from, moved, added, changed, retired)  # type: ignore[arg-type]


def test_a_launch_sees_a_moved_solution_as_moved_in_or_out() -> None:
    moved = row(launch="L2", came_from="L1", moved=True)

    assert outcome_in(moved, "L2") == "moved_in"
    assert outcome_in(moved, "L1") == "moved_out"
    assert outcome_in(moved, "L3") == "updated"  # a launch it never touched has no view of the move
    assert outcome_in(moved, None) == "updated"  # no launch: the stored outcome stands


def test_a_solution_that_did_not_move_keeps_its_stored_outcome_in_its_launch() -> None:
    assert outcome_in(row("created", came_from=None), "L1") == "created"
    assert outcome_in(row("unchanged"), "L1") == "unchanged"


def test_a_summary_counts_each_solution_once_by_its_outcome_and_sums_the_facts() -> None:
    rows = [
        row("created", added=5, solution="a"),
        row("updated", added=1, changed=2, retired=3, solution="b"),
        row("updated", changed=1, solution="c"),
        row("unchanged", solution="d"),
    ]

    assert summarize(rows).as_dict() == {
        "solutions_created": 1,
        "solutions_updated": 2,
        "solutions_unchanged": 1,
        "facts_added": 6,
        "facts_changed": 3,
        "facts_retired": 3,
    }
    assert summarize([]).as_dict() == dict.fromkeys(summarize([]).as_dict(), 0)


# ------------------------------------------------------------------ retirement
@pytest.mark.parametrize(
    ("keypath", "slug"),
    [
        ("aha.description", "description"),
        ("aha.description.2", "description"),
        ("aha.a_b_2.10", "a_b_2"),
        ("note.3", None),
        ("doc.1.intro", None),
        ("competitor.acme.pricing", None),
        ("aha.", None),
    ],
)
def test_only_an_aha_keypath_has_a_column_slug(keypath: str, slug: str | None) -> None:
    assert column_slug(keypath) == slug


def test_a_cell_that_grows_into_pieces_retires_the_whole_cell_fact() -> None:
    assert retired_keypaths(["aha.x"], ["aha.x.1", "aha.x.2", "aha.x.3"]) == ["aha.x"]


def test_a_cell_that_shrinks_retires_every_piece() -> None:
    assert retired_keypaths(["aha.x.1", "aha.x.2", "aha.x.3"], ["aha.x"]) == [
        "aha.x.1",
        "aha.x.2",
        "aha.x.3",
    ]


def test_a_column_the_row_lacks_or_emptied_is_retired_and_one_it_still_has_is_not() -> None:
    previous = ["aha.name", "aha.limits", "aha.price"]

    assert retired_keypaths(previous, ["aha.name", "aha.price"]) == ["aha.limits"]


def test_a_note_a_document_and_the_profile_are_never_retired() -> None:
    previous = ["note.1", "doc.2.intro", "competitor.acme.price", "aha.gone"]

    assert retired_keypaths(previous, []) == ["aha.gone"]


def test_a_column_left_out_on_purpose_keeps_its_facts_and_a_repeat_is_listed_once() -> None:
    previous = ["aha.keep.1", "aha.keep.2", "aha.drop", "aha.drop"]

    assert retired_keypaths(previous, [], protected=["keep"]) == ["aha.drop"]


def column(header: str, slug: str, role: str = "recognised") -> ColumnInfo:
    return ColumnInfo(header, slug, role, None)  # type: ignore[arg-type]


def test_protected_slugs_are_the_excluded_columns_and_the_ignored_ones_not_asked_for() -> None:
    columns = [
        column("Name", "name"),
        column("Colour", "colour"),
        column("Comments", "comments", "ignored"),
        column("Todos", "todos", "ignored"),
    ]

    assert protected_slugs(columns) == {"comments", "todos"}
    assert protected_slugs(columns, include_ignored=["Todos"]) == {"comments"}
    assert protected_slugs(columns, include_ignored=["Todos"], exclude=["Colour"]) == {"comments", "colour"}
