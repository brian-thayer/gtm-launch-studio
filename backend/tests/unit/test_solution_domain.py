import hashlib
import unicodedata

import pytest

from gtm_studio.domain.solution import (
    FactView,
    SourceRef,
    fact_display_id,
    normalise_text,
    slugify,
    snapshot_hash,
    value_hash,
)


def _fact(keypath: str, value: str, *, version: int = 1, source_seq: int = 1) -> FactView:
    return FactView(
        keypath=keypath,
        label=keypath,
        value=value,
        value_hash=value_hash(value),
        version=version,
        version_id=f"fv-{keypath}-{version}",
        context_key=None,
        confirmed=True,
        source=SourceRef(id=f"src-{source_seq}", kind="note", label="Note", seq=source_seq),
    )


# ------------------------------------------------------------------ identity
def test_a_fact_is_shown_as_f_and_its_keypath() -> None:
    assert fact_display_id("note.1") == "F:note.1"
    assert _fact("aha.target_ga_date", "x").id == "F:aha.target_ga_date"


# ------------------------------------------------------------------ value_hash
def test_value_hash_is_the_sha256_of_the_normalised_text() -> None:
    assert value_hash("hello world") == hashlib.sha256(b"hello world").hexdigest()


@pytest.mark.parametrize(
    "variant",
    [
        "  The  launch\tdate   is soon ",  # surrounding and repeated spaces, a tab
        "The launch date\nis soon\n\n",  # line breaks are whitespace too
        "The\u00a0launch\u2003date is soon",  # a no-break space and an em space
    ],
)
def test_value_hash_ignores_surrounding_and_repeated_whitespace(variant: str) -> None:
    assert value_hash(variant) == value_hash("The launch date is soon")


def test_value_hash_ignores_unicode_normalisation() -> None:
    composed = "café"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed
    assert value_hash(composed) == value_hash(decomposed)


@pytest.mark.parametrize(
    "different",
    [
        "the launch date is soon",  # letter case counts
        "The launch date is soon.",  # so does punctuation
        "The launch-date is soon",
        "The launchdate is soon",  # whitespace between words is collapsed, never removed
        "",
    ],
)
def test_value_hash_differs_for_anything_else(different: str) -> None:
    assert value_hash(different) != value_hash("The launch date is soon")


def test_normalise_text_keeps_the_words_and_their_case() -> None:
    assert normalise_text("  A\n B\t\tc ") == "A B c"


# ------------------------------------------------------------------ slugify
@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Target GA date", "target_ga_date"),
        ("  --Why it matters!!  ", "why_it_matters"),
        ("Café déjà vu", "cafe_deja_vu"),
        ("a.b/c", "a_b_c"),  # never a "." : it separates keypath segments
        ("日本語", ""),  # nothing ASCII is left: the caller picks a fallback
        ("", ""),
    ],
)
def test_slugify(text: str, slug: str) -> None:
    assert slugify(text) == slug


def test_slugify_cuts_at_the_limit_without_a_trailing_separator() -> None:
    assert slugify("word " * 30, max_length=10) == "word_word"
    assert len(slugify("x" * 200)) == 60


# ------------------------------------------------------------------ snapshot_hash
def test_snapshot_hash_does_not_depend_on_order() -> None:
    a, b, c = _fact("note.1", "one"), _fact("note.2", "two"), _fact("aha.status", "Ready")
    assert snapshot_hash([a, b, c]) == snapshot_hash([c, a, b])


def test_snapshot_hash_changes_when_a_value_changes() -> None:
    before = snapshot_hash([_fact("note.1", "one"), _fact("note.2", "two")])
    assert snapshot_hash([_fact("note.1", "one"), _fact("note.2", "TWO")]) != before


def test_snapshot_hash_changes_when_a_fact_is_added_or_removed() -> None:
    base = [_fact("note.1", "one")]
    assert snapshot_hash([*base, _fact("note.2", "two")]) != snapshot_hash(base)
    assert snapshot_hash([]) != snapshot_hash(base)


def test_snapshot_hash_is_about_content_not_versions_or_sources() -> None:
    first = _fact("note.1", "one", version=1, source_seq=1)
    again = _fact("note.1", "one  ", version=3, source_seq=4)  # same content, said again later
    assert snapshot_hash([first]) == snapshot_hash([again])


def test_snapshot_hash_tells_apart_which_fact_holds_which_value() -> None:
    swapped = snapshot_hash([_fact("note.1", "two"), _fact("note.2", "one")])
    assert swapped != snapshot_hash([_fact("note.1", "one"), _fact("note.2", "two")])
