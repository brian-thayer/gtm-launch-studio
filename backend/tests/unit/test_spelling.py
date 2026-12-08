"""The US spelling check (S40f): the pure check on a small list, the real catalog's list, the validator's
rules for ``brand/spelling.yaml``, and the file as a catalog file (optional, loaded, hashed, counted for
markers)."""

from pathlib import Path

import pytest

from gtm_studio.catalog.families import KNOWN_FAMILIES, KNOWN_FORMATS
from gtm_studio.catalog.loader import CatalogLoadError, load_catalog, loaded_files
from gtm_studio.catalog.source import check_catalog
from gtm_studio.catalog.todos import count_todos
from gtm_studio.domain.catalog import Catalog, PreferredTerm, ProductName, SpellingPair, Terminology
from gtm_studio.domain.catalog_rules import validate
from gtm_studio.domain.checks import SPELLING_ENDINGS, lint_brand, lint_draft
from gtm_studio.domain.drafting import Claim, GenericDraft, Section
from gtm_studio.settings import REPO_ROOT

PAIRS = [
    SpellingPair(uk="centre", us="center"),
    SpellingPair(uk="colour", us="color"),
    SpellingPair(uk="licence", us="license"),
    SpellingPair(uk="behaviour", us="behavior"),
    SpellingPair(uk="organis", us="organiz"),
    SpellingPair(uk="specialis", us="specializ"),
]
TERMS = Terminology(
    product_names=[ProductName(name="Colourful Hub"), ProductName(name="Widget Hub")],
    preferred=[PreferredTerm(use="contact center", avoid=["contact centre"])],
    banned_external=["coming soon"],
)


def _spelling(
    text: str, *, pairs: list[SpellingPair] = PAIRS, audience: str = "internal"
) -> list[tuple[str, str]]:
    """The ``(written, suggestion)`` of each spelling finding in ``text``."""
    found = lint_brand(text, TERMS, audience, spelling=pairs).soft
    return [(f.matched, f.suggestion) for f in found if f.rule == "spelling"]


# ------------------------------------------------------------------- the check
@pytest.mark.parametrize(
    ("text", "written", "suggestion"),
    [
        ("Our contact centres grew.", "centres", "centers"),
        ("A new colour", "colour", "color"),
        ("Two licences expire.", "licences", "licenses"),
        ("Customer behaviour changed.", "behaviour", "behavior"),
        ("Teams organised the launch.", "organised", "organized"),
        ("Many organisations buy it.", "organisations", "organizations"),
        ("It is behavioural.", "behavioural", "behavioral"),
        ("Re-organising the queue", "organising", "organizing"),
        ("Centre of the page", "Centre", "Center"),
        ("COLOURS", "COLOURS", "COLORS"),
        ("Coloured links", "Coloured", "Colored"),
    ],
)
def test_a_uk_spelling_is_flagged_with_the_us_word_in_the_same_case_and_ending(
    text: str, written: str, suggestion: str
) -> None:
    assert _spelling(text) == [(written, suggestion)]


@pytest.mark.parametrize(
    "text",
    [
        "center",
        "color",
        "We license the software, and it is licensed and licensing is simple.",
        "The behavior changed.",
        "An organization organized it.",
        # A stem is never found inside a longer word, and an ending is never guessed:
        "A specialist in an organism.",
        "Recoloured and discoloured.",
        "centred",  # not in this small list, so not flagged
    ],
)
def test_us_spellings_and_look_alike_words_are_not_flagged(text: str) -> None:
    assert _spelling(text) == []


def test_the_finding_is_soft_for_every_audience_and_never_fails_the_draft() -> None:
    for audience in ("internal", "external"):
        result = lint_brand("The colour.", TERMS, audience, spelling=PAIRS)
        assert result.hard == [] and result.ok
        assert [f.rule for f in result.soft] == ["spelling"]


def test_with_no_list_there_is_no_spelling_check() -> None:
    assert lint_brand("The colour of the centre.", TERMS, "internal").soft == []
    assert _spelling("The colour.", pairs=[]) == []


def test_a_product_name_that_keeps_a_uk_spelling_is_left_alone_and_the_text_around_it_is_not() -> None:
    assert _spelling("Open Colourful Hub, or a colourful page.") == [("colourful", "colorful")]
    assert _spelling("Try Colourful Hub for its colours.") == [("colours", "colors")]
    # The name matches the way the lint matches any term: any case, any run of whitespace.
    assert _spelling("Try COLOURFUL  HUB or colourful hub.") == []


def test_a_fact_id_is_left_alone() -> None:
    text = "See F:doc.2.colour and F:note.1, but not the centre."
    assert _spelling(text) == [("centre", "center")]


@pytest.mark.parametrize(
    "text",
    [
        'The buyer said "our colour is wrong".',
        "The buyer said “our colour is wrong”.",
        "> our colour is wrong",
        "Intro line.\n  > our colour is wrong\nOutro line.",
    ],
)
def test_a_quotation_is_left_alone(text: str) -> None:
    assert _spelling(text) == []


def test_text_outside_a_quotation_is_still_checked() -> None:
    assert _spelling('She said "colour" and then the colour.') == [("colour", "color")]
    assert _spelling("> a colour quote\nthe colour outside") == [("colour", "color")]
    # One stray double quote (an inch mark) does not hide anything.
    assert _spelling('A 5" screen in a new colour.') == [("colour", "color")]


@pytest.mark.parametrize(
    "text", ["> 50% of organisations", ">50% of organisations", "    > a code-indented colour"]
)
def test_a_greater_than_sign_is_not_always_a_block_quote(text: str) -> None:
    """A claim that starts with "more than" a number, and an indented code line, are not quotations."""
    assert len(_spelling(text)) == 1


def test_a_word_a_terminology_flag_covers_is_one_finding_not_two() -> None:
    result = lint_brand("Our contact centre and our centre.", TERMS, "internal", spelling=PAIRS)
    assert [(f.rule, f.matched) for f in result.soft] == [("avoid", "contact centre"), ("spelling", "centre")]


def test_lint_draft_checks_every_visible_string_with_its_path() -> None:
    draft = GenericDraft(
        title="Colour plan",
        sections=[Section(heading="H", claims=[Claim(text="Open a new centre.", fact_ids=["F:note.1"])])],
        missing_inputs=["Which licences"],
    )
    result = lint_draft(draft, TERMS, "internal", spelling=PAIRS)
    found = [(f.path, f.matched) for f in result.soft if f.rule == "spelling"]
    assert sorted(found) == [
        ("missing_inputs[0]", "licences"),
        ("sections[0].claims[0].text", "centre"),
        ("title", "Colour"),
    ]


# ------------------------------------------------------------ the real list
@pytest.fixture(scope="module")
def real() -> Catalog:
    return load_catalog(REPO_ROOT / "gtm_catalog")


def _real(real: Catalog, text: str) -> list[tuple[str, str]]:
    found = lint_brand(text, real.brand.terminology, "external", spelling=real.brand.spelling).soft
    return [(f.matched, f.suggestion) for f in found if f.rule == "spelling"]


def test_the_real_list_flags_the_cards_examples_and_not_their_us_forms(real: Catalog) -> None:
    assert _real(real, "contact centres") == [("centres", "centers")]
    assert _real(real, "colour") == [("colour", "color")]
    assert _real(real, "licences") == [("licences", "licenses")]
    assert _real(real, "behaviour") == [("behaviour", "behavior")]
    assert _real(real, "organised") == [("organised", "organized")]
    assert _real(real, "center, color and to license the software") == []


def test_the_real_list_is_not_empty_and_has_no_pair_that_changes_nothing(real: Catalog) -> None:
    assert len(real.brand.spelling) > 20
    assert all(pair.uk != pair.us for pair in real.brand.spelling)


def test_every_real_stem_with_every_ending_gets_the_same_ending_back(real: Catalog) -> None:
    """The ending-sharing rule holds for every pair, and no stem hides another: each UK form is flagged once
    and the suggestion is the US stem plus the ending. (With no terminology, so that an avoid-term that covers
    the same word, like ``licence``, does not take the finding.)"""
    for pair in real.brand.spelling:
        for ending in ("", *SPELLING_ENDINGS):
            written = pair.uk + ending
            found = lint_brand(written, Terminology(), "external", spelling=real.brand.spelling).soft
            assert [(f.matched, f.suggestion) for f in found] == [(written, pair.us + ending)], (pair, ending)


def test_everyday_words_that_start_like_a_stem_are_not_flagged(real: Catalog) -> None:
    words = (
        "specialist specialists organism organisms optimist optimism realist realism capitalism capitalist "
        "finalist localist analyses emphasis analyze practice practices practicing program programs "
        "programmed programming modeling modeled labeled traveler canceled cancelled cancellation centered "
        "centers color colors colorful behavior favorite check gray judgment inquiry organization recognize "
        "advertise exercise promise compromise surprise enterprise franchise revise supervise license "
        "licensed licensing licensee level fuel channel signal dial"
    )
    assert [word for word in words.split() if _real(real, word)] == []


# ------------------------------------------------------------ the validator
def _issues(catalog: Catalog, pairs: list[SpellingPair]) -> list[tuple[str, str]]:
    changed = catalog.model_copy(update={"brand": catalog.brand.model_copy(update={"spelling": pairs})})
    issues = validate(changed, families=KNOWN_FAMILIES, formats=KNOWN_FORMATS)
    return [(i.where, i.message) for i in issues if i.where.startswith("brand/spelling.yaml")]


def test_a_good_list_is_clean(catalog_min: Catalog) -> None:
    assert _issues(catalog_min, PAIRS) == []


def test_a_pair_with_no_us_form_is_an_error(catalog_min: Catalog) -> None:
    assert _issues(catalog_min, [SpellingPair(uk="colour", us="  ")]) == [
        ("brand/spelling.yaml: colour", "missing the US form: give the spelling to suggest")
    ]


def test_a_stem_listed_twice_is_an_error(catalog_min: Catalog) -> None:
    pairs = [SpellingPair(uk="colour", us="color"), SpellingPair(uk="colour", us="colr")]
    assert ("brand/spelling.yaml: colour", "the UK stem is listed twice") in _issues(catalog_min, pairs)


def test_a_pair_that_changes_nothing_is_an_error(catalog_min: Catalog) -> None:
    (issue,) = _issues(catalog_min, [SpellingPair(uk="color", us="color")])
    assert issue[0] == "brand/spelling.yaml: color" and "the same" in issue[1]


def test_a_us_stem_that_is_also_a_uk_stem_is_an_error(catalog_min: Catalog) -> None:
    pairs = [SpellingPair(uk="aaa", us="bbb"), SpellingPair(uk="bbb", us="ccc")]
    assert _issues(catalog_min, pairs) == [
        ("brand/spelling.yaml: aaa", "the US stem 'bbb' is also listed as a UK stem")
    ]


@pytest.mark.parametrize("stem", ["Colour", "col our", "colour1", "c", "colour-ed", ""])
def test_a_stem_must_be_plain_lower_case_letters(catalog_min: Catalog, stem: str) -> None:
    uk_errors = _issues(catalog_min, [SpellingPair(uk=stem, us="color")])
    assert any("UK stem" in message and "lower-case letters" in message for _, message in uk_errors)
    us_errors = _issues(catalog_min, [SpellingPair(uk="colour", us=stem)])
    assert us_errors, stem


# ------------------------------------------------------------- the file
FILE = """\
# TODO(confirm): the list
spelling:
  - { uk: colour, us: color }
  - { uk: centre, us: center }
"""


def _write(root: Path, text: str = FILE) -> Path:
    path = root / "brand" / "spelling.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_catalog_without_the_file_checks_no_spelling(catalog_min_copy: Path) -> None:
    catalog = load_catalog(catalog_min_copy)
    assert catalog.brand.spelling == []
    assert catalog_min_copy / "brand" / "spelling.yaml" not in loaded_files(catalog_min_copy)


def test_a_file_with_only_comments_is_an_empty_list(catalog_min_copy: Path) -> None:
    _write(catalog_min_copy, "# nothing yet\n")
    assert load_catalog(catalog_min_copy).brand.spelling == []


def test_the_file_is_loaded_and_hashed_and_its_markers_are_counted(catalog_min_copy: Path) -> None:
    before = load_catalog(catalog_min_copy)
    path = _write(catalog_min_copy)
    loaded = load_catalog(catalog_min_copy)

    assert [(p.uk, p.us) for p in loaded.brand.spelling] == [("colour", "color"), ("centre", "center")]
    assert path in loaded_files(catalog_min_copy)
    assert loaded.version_hash != before.version_hash
    path.write_text(FILE.replace("centre", "centres"), encoding="utf-8")
    assert load_catalog(catalog_min_copy).version_hash not in {before.version_hash, loaded.version_hash}
    assert count_todos(catalog_min_copy) == {"brand/spelling.yaml": 1}


def test_a_good_file_passes_catalog_validate_even_when_strict(catalog_min_copy: Path) -> None:
    _write(catalog_min_copy)
    catalog, issues = check_catalog(catalog_min_copy, strict=True)
    assert catalog is not None
    assert [i for i in issues if i.level == "error"] == []


def test_a_pair_missing_its_us_key_is_rejected_by_name(catalog_min_copy: Path) -> None:
    _write(catalog_min_copy, "spelling:\n  - { uk: colour }\n")
    catalog, issues = check_catalog(catalog_min_copy)
    assert catalog is None
    (issue,) = issues
    assert (issue.level, issue.where) == ("error", "brand/spelling.yaml")
    assert "spelling.0.us" in issue.message
    with pytest.raises(CatalogLoadError, match=r"spelling\.yaml"):
        load_catalog(catalog_min_copy)


def test_a_duplicate_stem_in_the_file_is_a_validate_error(catalog_min_copy: Path) -> None:
    _write(catalog_min_copy, FILE + "  - { uk: colour, us: colr }\n")
    catalog, issues = check_catalog(catalog_min_copy)
    assert catalog is not None
    errors = [(i.where, i.message) for i in issues if i.level == "error"]
    assert errors == [("brand/spelling.yaml: colour", "the UK stem is listed twice")]


def test_a_typo_in_a_key_is_an_error_not_silence(catalog_min_copy: Path) -> None:
    _write(catalog_min_copy, "spelling:\n  - { uk: colour, us: color, usa: color }\n")
    catalog, issues = check_catalog(catalog_min_copy)
    assert catalog is None
    assert "spelling.0.usa" in issues[0].message


def test_the_real_catalogs_list_passes_the_validator_strictly() -> None:
    """Other parts of the real catalog still have strict errors (no gold examples yet, S14), so this looks
    only at the spelling file, which must have no error."""
    catalog, issues = check_catalog(REPO_ROOT / "gtm_catalog", strict=True)
    assert catalog is not None
    ours = [i for i in issues if i.where.startswith("brand/spelling.yaml")]
    assert [i.level for i in ours if i.level == "error"] == []
