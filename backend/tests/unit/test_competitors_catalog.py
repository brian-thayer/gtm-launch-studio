"""``competitors.yaml`` as a catalog file (S13c): optional, loaded and hashed with the catalog, counted for
``TODO(confirm)`` markers, and checked by ``check_catalog`` (what ``gtm catalog validate`` runs)."""

from pathlib import Path

import pytest

from gtm_studio.catalog.loader import CatalogLoadError, load_catalog, loaded_files
from gtm_studio.catalog.source import check_catalog
from gtm_studio.catalog.todos import count_todos

PROFILE_FILE = """\
fields:
  - { key: summary, label: Summary, context_key: facts.audience }
  - { key: strengths, label: Strengths, context_key: facts.audience }
competitors:
  - key: acme
    name: Acme
    source: Analyst report
    date: 2026-11-02
    values:
      summary: Acme sells widgets.
      strengths: [Fast, Cheap]
"""


@pytest.fixture
def root(catalog_min_copy: Path) -> Path:
    """``catalog_min`` where ``facts.audience`` accepts the profile as a source (the validator needs it)."""
    keys = catalog_min_copy / "context_keys.yaml"
    keys.write_text(
        keys.read_text(encoding="utf-8").replace("sources: [note, qa]", "sources: [note, qa, profile]")
    )
    return catalog_min_copy


def _write(root: Path, text: str = PROFILE_FILE) -> Path:
    path = root / "competitors.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_catalog_without_the_file_has_an_empty_profile(root: Path) -> None:
    catalog = load_catalog(root)
    assert catalog.competitors.competitors == []
    assert catalog.competitors.facts() == []
    assert root / "competitors.yaml" not in loaded_files(root)


def test_a_file_with_only_comments_is_an_empty_profile(root: Path) -> None:
    _write(root, "# nothing yet\n")
    assert load_catalog(root).competitors.competitors == []


def test_the_profile_is_loaded_and_editing_it_changes_the_catalog_version_hash(root: Path) -> None:
    before = load_catalog(root)
    path = _write(root)
    loaded = load_catalog(root)

    assert [c.key for c in loaded.competitors.competitors] == ["acme"]
    assert path in loaded_files(root)
    assert loaded.version_hash != before.version_hash

    path.write_text(PROFILE_FILE.replace("Fast, Cheap", "Fast, Cheap, Large"), encoding="utf-8")
    assert load_catalog(root).version_hash not in {before.version_hash, loaded.version_hash}


def test_a_comment_only_edit_to_the_file_also_changes_the_hash_but_line_endings_do_not(root: Path) -> None:
    path = _write(root)
    plain = load_catalog(root).version_hash
    path.write_bytes(PROFILE_FILE.replace("\n", "\r\n").encode("utf-8"))
    assert load_catalog(root).version_hash == plain
    path.write_text("# a note\n" + PROFILE_FILE, encoding="utf-8")
    assert load_catalog(root).version_hash != plain


def test_a_good_profile_passes_the_validator_and_its_markers_are_counted(root: Path) -> None:
    _write(root, "# TODO(confirm): the date\n" + PROFILE_FILE)
    catalog, issues = check_catalog(root, strict=True)
    assert catalog is not None
    assert [i for i in issues if i.level == "error"] == []
    assert count_todos(root) == {"competitors.yaml": 1}


def test_an_entry_without_a_date_is_rejected_by_name(root: Path) -> None:
    _write(root, PROFILE_FILE.replace("    date: 2026-11-02\n", ""))
    catalog, issues = check_catalog(root)
    assert catalog is None
    (issue,) = issues
    assert (issue.level, issue.where) == ("error", "competitors.yaml")
    assert "competitors.0.date" in issue.message
    with pytest.raises(CatalogLoadError, match=r"competitors\.yaml"):
        load_catalog(root)


def test_an_entry_with_a_date_that_is_not_one_is_rejected(root: Path) -> None:
    _write(root, PROFILE_FILE.replace("2026-11-02", "last spring"))
    catalog, issues = check_catalog(root)
    assert catalog is None
    assert "competitors.0.date" in issues[0].message


def test_an_entry_without_a_source_is_rejected_by_the_validator(root: Path) -> None:
    _write(root, PROFILE_FILE.replace("    source: Analyst report\n", '    source: ""\n'))
    catalog, issues = check_catalog(root)
    assert catalog is not None
    errors = [(i.where, i.message) for i in issues if i.level == "error"]
    assert errors == [
        (
            "competitors.yaml: competitors[acme].source",
            "an entry needs a source: where its values were taken from",
        )
    ]


def test_an_entry_with_no_source_key_at_all_is_rejected(root: Path) -> None:
    _write(root, PROFILE_FILE.replace("    source: Analyst report\n", ""))
    catalog, issues = check_catalog(root)
    assert catalog is None
    assert "competitors.0.source" in issues[0].message


def test_a_field_the_catalog_does_not_accept_a_profile_for_is_an_error(catalog_min_copy: Path) -> None:
    _write(catalog_min_copy)  # facts.audience does not list `profile` here
    _, issues = check_catalog(catalog_min_copy)
    messages = {i.message for i in issues if i.level == "error"}
    assert "context key 'facts.audience' does not list 'profile' among its sources" in messages


def test_a_typo_in_the_file_is_an_error_not_silence(root: Path) -> None:
    _write(root, PROFILE_FILE.replace("name: Acme", "name: Acme\n    nmae: oops"))
    catalog, issues = check_catalog(root)
    assert catalog is None
    assert "competitors.0.nmae" in issues[0].message
